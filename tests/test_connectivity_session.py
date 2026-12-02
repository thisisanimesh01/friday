from queue import Queue
from threading import Event
from threading import enumerate as threads
from time import monotonic

import pytest
import requests

from friday import runtime_mode


def wait_for_status(expected):
    deadline = monotonic() + 2
    while runtime_mode.get_connectivity_status() != expected:
        if monotonic() >= deadline:
            pytest.fail(f"Connectivity did not transition to {expected}")
        Event().wait(0.005)


@pytest.fixture(autouse=True)
def reset_monitor(monkeypatch):
    runtime_mode.stop_connectivity_monitor()
    monkeypatch.setenv("FRIDAY_MODE", "hybrid")
    monkeypatch.delenv("FRIDAY_PRIVATE_SESSION", raising=False)
    yield
    runtime_mode.stop_connectivity_monitor()


def test_background_monitor_detects_loss_and_recovers_in_same_session(monkeypatch):
    outcomes = Queue()
    observed = Queue()

    def probe(endpoint, timeout):
        observed.put(endpoint)
        if not outcomes.get(timeout=2):
            raise OSError("synthetic service unavailable")
        return EventConnection()

    monkeypatch.setattr(runtime_mode.socket, "create_connection", probe)
    try:
        outcomes.put(True)
        runtime_mode.start_connectivity_monitor(interval_seconds=0.05)
        wait_for_status("connected")
        runtime_mode.start_connectivity_monitor(interval_seconds=0.05)
        assert len([t for t in threads() if t.name == "friday-connectivity"]) == 1
        assert runtime_mode.external_network_available()
        assert observed.get(timeout=1) == ("1.1.1.1", 443)

        outcomes.put(False)
        wait_for_status("unavailable")
        assert not runtime_mode.external_network_available()
        assert runtime_mode.external_network_allowed()
        with pytest.raises(requests.RequestException, match="unavailable"):
            runtime_mode.legacy_external_get("https://example.com", timeout=0.1)

        outcomes.put(True)
        wait_for_status("connected")
        assert runtime_mode.external_network_available()
        assert runtime_mode.get_mode() == "hybrid"
        assert not runtime_mode.cloud_fallback_allowed()
    finally:
        outcomes.put(True)
        runtime_mode.stop_connectivity_monitor()
    assert not any(t.name == "friday-connectivity" for t in threads())
    assert runtime_mode.get_connectivity_status() == "unknown"


class EventConnection:
    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


@pytest.mark.parametrize("mode", ["offline", "private"])
def test_explicit_restrictions_keep_monitor_from_opening_sockets(monkeypatch, mode):
    monkeypatch.setenv("FRIDAY_MODE", mode)
    called = Event()

    def probe(*args, **kwargs):
        called.set()
        raise OSError

    monkeypatch.setattr(runtime_mode.socket, "create_connection", probe)
    runtime_mode.start_connectivity_monitor(interval_seconds=0.01)
    assert runtime_mode.get_connectivity_status() == "blocked"
    assert not runtime_mode.external_network_available()
    assert not runtime_mode.check_connectivity()
    assert not called.wait(0.04)


def test_availability_lookup_does_not_wait_for_live_probe(monkeypatch):
    active = Event()
    release = Event()

    def probe(*args, **kwargs):
        active.set()
        assert release.wait(2)
        return EventConnection()

    monkeypatch.setattr(runtime_mode.socket, "create_connection", probe)
    runtime_mode.start_connectivity_monitor()
    try:
        assert active.wait(1)
        assert runtime_mode.get_connectivity_status() == "unknown"
        assert runtime_mode.external_network_available()
    finally:
        release.set()


def test_cached_failure_expires_without_overriding_authorization(monkeypatch):
    timestamp = 100.0
    attempts = []

    def probe(endpoint, timeout):
        attempts.append((endpoint, timeout))
        raise OSError("synthetic connection failure")

    monkeypatch.setattr(runtime_mode.time, "monotonic", lambda: timestamp)
    monkeypatch.setattr(runtime_mode.socket, "create_connection", probe)
    assert not runtime_mode.check_connectivity()
    assert not runtime_mode.check_connectivity()
    assert len(attempts) == 1
    assert not runtime_mode.external_network_available()

    timestamp += 16.0
    assert runtime_mode.get_connectivity_status() == "unknown"
    assert runtime_mode.external_network_available()
    assert len(attempts) == 1


def test_custom_diagnostic_does_not_pollute_default_connectivity_sample(monkeypatch):
    def probe(endpoint, timeout):
        if endpoint == ("example.invalid", 443):
            raise OSError("synthetic connection failure")
        return EventConnection()

    monkeypatch.setattr(runtime_mode.socket, "create_connection", probe)
    assert runtime_mode.check_connectivity()
    assert not runtime_mode.check_connectivity("example.invalid")
    assert runtime_mode.get_connectivity_status() == "connected"


def test_set_mode_resets_stale_state_and_auto_is_hybrid(monkeypatch):
    def probe(endpoint, timeout):
        raise OSError("synthetic connection failure")

    monkeypatch.setattr(runtime_mode.socket, "create_connection", probe)
    assert not runtime_mode.check_connectivity()
    assert runtime_mode.get_connectivity_status() == "unavailable"
    assert runtime_mode.set_mode("offline") == "offline"
    assert runtime_mode.get_connectivity_status() == "blocked"
    assert runtime_mode.set_mode("auto") == "hybrid"
    assert runtime_mode.get_connectivity_status() == "unknown"
    monkeypatch.setenv("FRIDAY_MODE", "auto")
    assert runtime_mode.get_mode() == "hybrid"


def test_hybrid_registry_requires_confirmation_before_external_handler(monkeypatch):
    from unittest.mock import Mock

    from friday.macos.registry import ActionDefinition, ActionRegistry, RiskTier

    handler = Mock(return_value={"city": "Chandigarh"})
    registry = ActionRegistry()
    registry.register(ActionDefinition(
        "fixture_weather", "Weather fixture", RiskTier.READ_ONLY, handler,
        arg_schema={"city": str}, requires_network=True,
    ))
    monkeypatch.setenv("FRIDAY_MODE", "hybrid")
    denied = registry.execute("fixture_weather", city="Chandigarh")
    assert denied.requires_confirmation
    assert denied.confirmation_args == {"city": "Chandigarh"}
    handler.assert_not_called()
    accepted = registry.execute("fixture_weather", confirmed=True, **denied.confirmation_args)
    assert accepted.success
    handler.assert_called_once_with(city="Chandigarh")

    monkeypatch.setenv("FRIDAY_MODE", "private")
    assert not registry.execute("fixture_weather", confirmed=True, city="Chandigarh").success
    handler.assert_called_once()
