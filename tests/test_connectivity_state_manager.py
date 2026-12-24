"""Phase 3 M3 regression coverage for the connectivity state manager.

These tests exercise ``ConnectivityStateManager`` (requested vs effective mode,
hysteresis, backoff, listeners, monitor lifecycle) in isolation with the
bounded connectivity probe monkeypatched. No real sockets are opened and no
live inference is performed.
"""

from __future__ import annotations

import threading
from unittest.mock import Mock

import pytest

from friday.diagnostics import get_collector
from friday.runtime_mode import (
    ConnectivityState,
    ConnectivityStateManager,
    ConnectivityStatus,
)


def _fresh(
    hysteresis_failures: int = 2,
    hysteresis_successes: int = 2,
    min_backoff_s: float = 0.0,
    probe_timeout: float = 0.5,
) -> ConnectivityStateManager:
    """Return a manager with deterministic hysteresis/backoff settings."""
    return ConnectivityStateManager(
        hysteresis_failures=hysteresis_failures,
        hysteresis_successes=hysteresis_successes,
        min_backoff_s=min_backoff_s,
        probe_timeout=probe_timeout,
    )


def _install_status(monkeypatch, status: ConnectivityStatus) -> None:
    """Monkeypatch the bounded probe used by ``assess()``."""
    monkeypatch.setattr(
        "friday.runtime_mode.assess_connectivity",
        lambda timeout: status,
    )


# ── Startup initialization ───────────────────────────────────────────────


def test_startup_from_strict_offline(monkeypatch):
    mgr = _fresh()
    mgr.set_requested_mode("hybrid")
    mgr.set_state_from_startup(ConnectivityStatus.STRICT_OFFLINE, "hybrid")
    assert mgr.state == ConnectivityState.OFFLINE
    assert mgr.effective_mode == "offline"
    assert mgr.transition_reason == "startup:strict_offline"
    assert mgr.requested_mode == "hybrid"


def test_startup_from_unavailable(monkeypatch):
    mgr = _fresh()
    mgr.set_requested_mode("online")
    mgr.set_state_from_startup(ConnectivityStatus.UNAVAILABLE, "online")
    assert mgr.state == ConnectivityState.OFFLINE
    assert mgr.effective_mode == "offline"
    assert mgr.transition_reason == "startup:internet_unavailable"


def test_startup_from_providers_unavailable(monkeypatch):
    mgr = _fresh()
    mgr.set_requested_mode("hybrid")
    mgr.set_state_from_startup(ConnectivityStatus.PROVIDERS_UNAVAILABLE, "hybrid")
    assert mgr.state == ConnectivityState.DEGRADED
    assert mgr.effective_mode == "offline"
    assert mgr.transition_reason == "startup:providers_unavailable"


def test_startup_from_available_online(monkeypatch):
    mgr = _fresh()
    mgr.set_requested_mode("online")
    mgr.set_state_from_startup(ConnectivityStatus.AVAILABLE, "online")
    assert mgr.state == ConnectivityState.ONLINE
    assert mgr.effective_mode == "online"
    assert mgr.transition_reason == "startup:available"


def test_startup_from_available_hybrid(monkeypatch):
    mgr = _fresh()
    mgr.set_requested_mode("hybrid")
    mgr.set_state_from_startup(ConnectivityStatus.AVAILABLE, "hybrid")
    assert mgr.state == ConnectivityState.ONLINE
    assert mgr.effective_mode == "online"
    assert mgr.transition_reason == "startup:available"


def test_startup_from_available_offline_requested(monkeypatch):
    mgr = _fresh()
    mgr.set_requested_mode("offline")
    mgr.set_state_from_startup(ConnectivityStatus.AVAILABLE, "offline")
    assert mgr.state == ConnectivityState.ONLINE
    assert mgr.effective_mode == "offline"


def test_startup_from_uncertain(monkeypatch):
    mgr = _fresh()
    mgr.set_requested_mode("hybrid")
    mgr.set_state_from_startup(ConnectivityStatus.UNCERTAIN, "hybrid")
    assert mgr.state == ConnectivityState.UNKNOWN
    assert mgr.effective_mode == "offline"
    assert mgr.transition_reason == "startup:uncertain"


# ── Requested versus effective mode ─────────────────────────────────────


def test_requested_mode_normalizes_auto_to_hybrid():
    mgr = _fresh()
    assert mgr.set_requested_mode("auto") == "hybrid"
    assert mgr.requested_mode == "hybrid"


def test_requested_mode_rejects_invalid():
    mgr = _fresh()
    with pytest.raises(ValueError, match="Unsupported mode"):
        mgr.set_requested_mode("satellite")


def test_private_requested_always_effective_private_even_when_available():
    mgr = _fresh()
    mgr.set_requested_mode("private")
    mgr.set_state_from_startup(ConnectivityStatus.AVAILABLE, "private")
    assert mgr.effective_mode == "private"
    assert mgr.state == ConnectivityState.ONLINE


def test_offline_requested_always_effective_offline():
    mgr = _fresh()
    mgr.set_requested_mode("offline")
    mgr.set_state_from_startup(ConnectivityStatus.AVAILABLE, "offline")
    assert mgr.effective_mode == "offline"


def test_assess_derives_effective_from_requested_and_status(monkeypatch):
    mgr = _fresh(min_backoff_s=0.0, hysteresis_failures=1, hysteresis_successes=1)
    mgr.set_requested_mode("hybrid")
    _install_status(monkeypatch, ConnectivityStatus.AVAILABLE)
    state = mgr.assess()
    assert state == ConnectivityState.ONLINE
    assert mgr.effective_mode == "online"

    _install_status(monkeypatch, ConnectivityStatus.UNAVAILABLE)
    mgr.assess()
    assert mgr.state == ConnectivityState.OFFLINE
    assert mgr.effective_mode == "offline"


# ── State transition hysteresis ─────────────────────────────────────────


def test_hysteresis_requires_consecutive_failures_before_offline(monkeypatch):
    mgr = _fresh(hysteresis_failures=3, min_backoff_s=0.0)
    mgr.set_requested_mode("hybrid")
    mgr.set_state_from_startup(ConnectivityStatus.AVAILABLE, "hybrid")
    _install_status(monkeypatch, ConnectivityStatus.UNAVAILABLE)
    mgr.assess()
    assert mgr.state == ConnectivityState.ONLINE  # not yet ready
    mgr.assess()
    assert mgr.state == ConnectivityState.ONLINE  # not yet ready
    mgr.assess()
    assert mgr.state == ConnectivityState.OFFLINE  # 3 failures reached


def test_hysteresis_requires_consecutive_successes_before_online(monkeypatch):
    mgr = _fresh(hysteresis_successes=3, min_backoff_s=0.0)
    mgr.set_requested_mode("hybrid")
    mgr.set_state_from_startup(ConnectivityStatus.UNAVAILABLE, "hybrid")
    _install_status(monkeypatch, ConnectivityStatus.AVAILABLE)
    mgr.assess()
    assert mgr.state == ConnectivityState.OFFLINE  # not yet ready
    mgr.assess()
    assert mgr.state == ConnectivityState.OFFLINE  # not yet ready
    mgr.assess()
    assert mgr.state == ConnectivityState.ONLINE  # 3 successes reached


# ── Connectivity flapping ───────────────────────────────────────────────


def test_rapid_flapping_does_not_transition_until_hysteresis_met(monkeypatch):
    mgr = _fresh(hysteresis_failures=2, hysteresis_successes=2, min_backoff_s=0.0)
    mgr.set_requested_mode("hybrid")
    mgr.set_state_from_startup(ConnectivityStatus.AVAILABLE, "hybrid")
    statuses = [
        ConnectivityStatus.UNAVAILABLE,
        ConnectivityStatus.AVAILABLE,
        ConnectivityStatus.UNAVAILABLE,
        ConnectivityStatus.AVAILABLE,
    ]
    for status in statuses:
        _install_status(monkeypatch, status)
        mgr.assess()
    # Alternating statuses never reach 2 consecutive of either kind.
    assert mgr.state == ConnectivityState.ONLINE


# ── Backoff ─────────────────────────────────────────────────────────────


def test_min_backoff_delays_transition(monkeypatch):
    mgr = _fresh(hysteresis_failures=1, hysteresis_successes=1, min_backoff_s=60.0)
    mgr.set_requested_mode("hybrid")
    mgr.set_state_from_startup(ConnectivityStatus.UNAVAILABLE, "hybrid")
    assert mgr.state == ConnectivityState.OFFLINE

    now = [1000.0]
    monkeypatch.setattr(
        "friday.runtime_mode.time",
        type("T", (), {"monotonic": staticmethod(lambda: now[0])})(),
    )
    # Simulate a transition just now, so backoff is not yet elapsed.
    mgr._last_transition_time = now[0]

    _install_status(monkeypatch, ConnectivityStatus.AVAILABLE)
    mgr.assess()  # ready (1 success) but backoff not elapsed
    assert mgr.state == ConnectivityState.OFFLINE  # backoff blocks transition

    now[0] += 60.0
    mgr.assess()  # backoff elapsed -> transition
    assert mgr.state == ConnectivityState.ONLINE


# ── Listener registration and cleanup ───────────────────────────────────


def test_state_listener_notified_on_transition(monkeypatch):
    mgr = _fresh(hysteresis_failures=1, min_backoff_s=0.0)
    mgr.set_requested_mode("hybrid")
    mgr.set_state_from_startup(ConnectivityStatus.AVAILABLE, "hybrid")
    events = []

    def cb(old, new, reason):
        events.append((old, new, reason))

    mgr.register_state_listener(cb)
    _install_status(monkeypatch, ConnectivityStatus.UNAVAILABLE)
    mgr.assess()
    assert events == [(ConnectivityState.ONLINE, ConnectivityState.OFFLINE, "internet_unavailable")]


def test_duplicate_state_listener_not_registered_twice(monkeypatch):
    mgr = _fresh(hysteresis_failures=1, min_backoff_s=0.0)
    mgr.set_requested_mode("hybrid")
    mgr.set_state_from_startup(ConnectivityStatus.AVAILABLE, "hybrid")
    cb = Mock()
    mgr.register_state_listener(cb)
    mgr.register_state_listener(cb)
    _install_status(monkeypatch, ConnectivityStatus.UNAVAILABLE)
    mgr.assess()
    assert cb.call_count == 1


def test_state_listener_cleanup_stops_notifications(monkeypatch):
    mgr = _fresh(hysteresis_failures=1, min_backoff_s=0.0)
    mgr.set_requested_mode("hybrid")
    mgr.set_state_from_startup(ConnectivityStatus.AVAILABLE, "hybrid")
    events = []

    def cb(old, new, reason):
        events.append((old, new, reason))

    mgr.register_state_listener(cb)
    mgr.unregister_state_listener(cb)
    _install_status(monkeypatch, ConnectivityStatus.UNAVAILABLE)
    mgr.assess()
    assert events == []


def test_mode_listener_notified_on_effective_change(monkeypatch):
    mgr = _fresh(hysteresis_failures=1, min_backoff_s=0.0)
    mgr.set_requested_mode("hybrid")
    mgr.set_state_from_startup(ConnectivityStatus.AVAILABLE, "hybrid")
    events = []

    def cb(frm, to, reason):
        events.append((frm, to, reason))

    mgr.register_mode_listener(cb)
    _install_status(monkeypatch, ConnectivityStatus.UNAVAILABLE)
    mgr.assess()
    assert any(to == "offline" for _, to, _ in events)


# ── Callback failures ───────────────────────────────────────────────────


def test_state_callback_exception_does_not_break_notify_or_assess(monkeypatch):
    mgr = _fresh(hysteresis_failures=1, min_backoff_s=0.0)
    mgr.set_requested_mode("hybrid")
    mgr.set_state_from_startup(ConnectivityStatus.AVAILABLE, "hybrid")

    def boom(_old, _new, _reason):
        raise RuntimeError("listener boom")

    def good(_old, _new, _reason):
        good.calls += 1

    good.calls = 0
    mgr.register_state_listener(boom)
    mgr.register_state_listener(good)
    _install_status(monkeypatch, ConnectivityStatus.UNAVAILABLE)
    # Must not raise; the good listener still fires and assess completes.
    state = mgr.assess()
    assert state == ConnectivityState.OFFLINE
    assert good.calls == 1


def test_mode_callback_exception_does_not_break_notify_or_assess(monkeypatch):
    mgr = _fresh(hysteresis_failures=1, min_backoff_s=0.0)
    mgr.set_requested_mode("hybrid")
    mgr.set_state_from_startup(ConnectivityStatus.AVAILABLE, "hybrid")

    def boom(_frm, _to, _reason):
        raise RuntimeError("mode listener boom")

    mgr.register_mode_listener(boom)
    _install_status(monkeypatch, ConnectivityStatus.UNAVAILABLE)
    state = mgr.assess()
    assert state == ConnectivityState.OFFLINE


# ── Concurrent state changes ────────────────────────────────────────────


def test_concurrent_assess_calls_are_thread_safe(monkeypatch):
    mgr = _fresh(hysteresis_failures=2, hysteresis_successes=2, min_backoff_s=0.0)
    mgr.set_requested_mode("hybrid")
    _install_status(monkeypatch, ConnectivityStatus.AVAILABLE)

    errors = []
    results = []

    def worker():
        try:
            for _ in range(50):
                results.append(mgr.assess())
        except Exception as exc:  # pragma: no cover - defensive
            errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert not errors, errors
    assert mgr.state in (ConnectivityState.ONLINE, ConnectivityState.OFFLINE)
    assert mgr.effective_mode in ("online", "offline")


# ── Duplicate monitor prevention ────────────────────────────────────────


def test_start_monitor_prevents_duplicates(monkeypatch):
    monkeypatch.delenv("FRIDAY_TEST_MODE", raising=False)
    mgr = _fresh(min_backoff_s=0.0)
    _install_status(monkeypatch, ConnectivityStatus.AVAILABLE)
    mgr.start_monitor(interval_seconds=0.02)
    first_thread = mgr._monitor_thread
    assert first_thread is not None and first_thread.is_alive()
    # A second start must not create another monitor thread.
    mgr.start_monitor(interval_seconds=0.02)
    assert mgr._monitor_thread is first_thread
    threads = [t for t in threading.enumerate() if t.name == "friday-connectivity-state"]
    assert len(threads) == 1
    mgr.stop_monitor()
    first_thread.join(timeout=2)
    assert not first_thread.is_alive()
    assert mgr._monitor_thread is None or not mgr._monitor_thread.is_alive()


# ── Offline and private isolation ───────────────────────────────────────


def test_offline_requested_never_effective_online_even_when_available(monkeypatch):
    mgr = _fresh(min_backoff_s=0.0, hysteresis_failures=1, hysteresis_successes=1)
    mgr.set_requested_mode("offline")
    mgr.set_state_from_startup(ConnectivityStatus.AVAILABLE, "offline")
    # Startup with offline requested keeps effective offline despite availability.
    assert mgr.state == ConnectivityState.ONLINE
    assert mgr.effective_mode == "offline"
    _install_status(monkeypatch, ConnectivityStatus.AVAILABLE)
    mgr.assess()
    assert mgr.effective_mode == "offline"


def test_private_requested_never_effective_online_even_when_available(monkeypatch):
    mgr = _fresh(min_backoff_s=0.0, hysteresis_failures=1, hysteresis_successes=1)
    mgr.set_requested_mode("private")
    _install_status(monkeypatch, ConnectivityStatus.AVAILABLE)
    mgr.assess()
    assert mgr.state == ConnectivityState.ONLINE
    assert mgr.effective_mode == "private"


def test_strict_offline_forces_offline_regardless_of_requested(monkeypatch):
    mgr = _fresh(min_backoff_s=0.0, hysteresis_failures=1, hysteresis_successes=1)
    mgr.set_requested_mode("online")
    _install_status(monkeypatch, ConnectivityStatus.STRICT_OFFLINE)
    mgr.assess()
    assert mgr.state == ConnectivityState.OFFLINE
    assert mgr.effective_mode == "offline"


# ── Provider failure isolation ──────────────────────────────────────────


def test_provider_failure_marks_degraded_not_offline(monkeypatch):
    mgr = _fresh(hysteresis_failures=1, min_backoff_s=0.0)
    mgr.set_requested_mode("hybrid")
    mgr.set_state_from_startup(ConnectivityStatus.AVAILABLE, "hybrid")
    _install_status(monkeypatch, ConnectivityStatus.PROVIDERS_UNAVAILABLE)
    mgr.assess()
    assert mgr.state == ConnectivityState.DEGRADED
    assert mgr.effective_mode == "offline"
    # Internet is up; only the provider is unreachable. Not a full offline.


def test_http_429_provider_outage_is_degraded_not_offline(monkeypatch):
    mgr = _fresh(hysteresis_failures=1, min_backoff_s=0.0)
    mgr.set_requested_mode("online")
    mgr.set_state_from_startup(ConnectivityStatus.AVAILABLE, "online")
    _install_status(monkeypatch, ConnectivityStatus.PROVIDERS_UNAVAILABLE)
    mgr.assess()
    assert mgr.state == ConnectivityState.DEGRADED


# ── Diagnostics accuracy ────────────────────────────────────────────────


def test_snapshot_reflects_requested_effective_and_transition(monkeypatch):
    mgr = _fresh(min_backoff_s=0.0)
    mgr.set_requested_mode("hybrid")
    mgr.set_state_from_startup(ConnectivityStatus.AVAILABLE, "hybrid")
    snap = mgr.snapshot()
    assert snap["requested_mode"] == "hybrid"
    assert snap["effective_mode"] == "online"
    assert snap["state"] == ConnectivityState.ONLINE.value
    assert snap["transition_reason"] == "startup:available"
    assert snap["startup_assessed"] is True


def test_snapshot_after_transition(monkeypatch):
    mgr = _fresh(hysteresis_failures=1, min_backoff_s=0.0)
    mgr.set_requested_mode("hybrid")
    mgr.set_state_from_startup(ConnectivityStatus.AVAILABLE, "hybrid")
    _install_status(monkeypatch, ConnectivityStatus.UNAVAILABLE)
    mgr.assess()
    snap = mgr.snapshot()
    assert snap["effective_mode"] == "offline"
    assert snap["state"] == ConnectivityState.OFFLINE.value
    assert snap["transition_reason"] == "internet_unavailable"
    assert snap["consecutive_failures"] >= 1


# ── Repeated session startup and shutdown ───────────────────────────────


def test_repeated_start_stop_monitor_is_clean(monkeypatch):
    monkeypatch.delenv("FRIDAY_TEST_MODE", raising=False)
    mgr = _fresh(min_backoff_s=0.0)
    for _ in range(3):
        mgr.start_monitor(interval_seconds=0.02)
        assert mgr._monitor_thread is not None and mgr._monitor_thread.is_alive()
        mgr.stop_monitor()
    assert mgr._monitor_thread is None or not mgr._monitor_thread.is_alive()


def test_repeated_startup_assessment_resets_state(monkeypatch):
    mgr = _fresh(min_backoff_s=0.0)
    mgr.set_requested_mode("online")
    mgr.set_state_from_startup(ConnectivityStatus.UNAVAILABLE, "online")
    assert mgr.effective_mode == "offline"

    # Second startup with available status resets to online.
    mgr.set_state_from_startup(ConnectivityStatus.AVAILABLE, "online")
    assert mgr.state == ConnectivityState.ONLINE
    assert mgr.effective_mode == "online"
    assert mgr.transition_reason == "startup:available"


# ── Production / diagnostics integration ────────────────────────────────


def test_diagnostics_snapshot_includes_connectivity_fields():
    collector = get_collector()
    snapshot = collector.collect_snapshot()
    assert hasattr(snapshot, "requested_mode")
    assert hasattr(snapshot, "effective_mode")
    assert hasattr(snapshot, "transition_reason")
    assert hasattr(snapshot, "cloud_auth_status")
    assert hasattr(snapshot, "mic_stream_active")
    assert hasattr(snapshot, "playback_stream_active")
    assert isinstance(snapshot.mic_stream_active, bool)
    assert isinstance(snapshot.playback_stream_active, bool)
    assert snapshot.cloud_auth_status in {
        "authorized",
        "connectivity_blocked",
        "not_allowed",
        "unknown",
        "denied",
    }


def test_connectivity_state_requested_mode_reflected_in_diagnostics(monkeypatch):
    from friday.runtime_mode import connectivity_state

    previous = connectivity_state.requested_mode
    try:
        connectivity_state.set_requested_mode("private")
        collector = get_collector()
        snapshot = collector.collect_snapshot()
        assert snapshot.requested_mode == "private"
    finally:
        connectivity_state.set_requested_mode(previous)
