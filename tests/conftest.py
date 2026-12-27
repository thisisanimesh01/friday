"""Centralized automated-testing isolation bootstrap for the FRIDAY suite.

This conftest is the single, automatic entry point that turns on fail-closed
macOS isolation for every test run. It does not rely on a developer remembering
to export an environment variable: importing this module sets FRIDAY_TEST_MODE
before any test module (or the ``friday`` package) is imported, and the guard is
installed at the OS execution boundary.

Isolation guarantees for the whole suite (including child processes, CLI
subprocess tests, background workers and async tasks):

* No real appearance / volume / mute / brightness change.
* No real application or Terminal launch.
* No real notification, camera, screenshot, microphone or speaker activation.
* Unclassified system-changing commands fail closed.

Physical integration testing is intentionally excluded from this default suite
and requires separate, explicit, supervised user authorization.
"""

from __future__ import annotations

import os

os.environ["FRIDAY_TEST_MODE"] = "1"
os.environ["PYTHON_DOTENV_DISABLED"] = "1"

from friday import _storage  # noqa: E402

_storage.check_mode()

import pytest  # noqa: E402

from friday.isolation import (  # noqa: E402
    get_simulated,
    install,
    reset_simulated_state,
    uninstall,
)
from friday.runtime_mode import (  # noqa: E402
    reset_action_registry,
)

# Install the execution-boundary guard for the whole session.
install()


@pytest.hookimpl(tryfirst=True)
def pytest_configure(config):
    """Ensure the guard is active once pytest has fully configured."""
    config.option.basetemp = str(_storage.ROOT / "pytest")
    install()


def pytest_unconfigure(config):
    """Restore the real execution boundary at the end of the session."""
    uninstall()


@pytest.fixture(autouse=True)
def _isolation_reset():
    """Reset simulated macOS state and provider authorization around every test
    for order independence. Provider authorization is global mutable state, so
    it must be reset before each test to avoid cross-test leakage (F132)."""
    reset_simulated_state()
    install()
    # Reset the action-execution registry so the same action can be executed
    # in different tests (order independence).
    reset_action_registry()
    # Reset bounded session-local conversational preferences too, so no preference
    # leaks between tests (order independence).
    try:
        from friday.conversation import reset_preferences

        reset_preferences()
    except Exception:  # noqa: BLE001 - preferences are best-effort
        pass
    # Reset the global provider-authorization registry so no test depends on
    # authorization state left over from a previous test.
    try:
        from friday.privacy import reset_provider_authorization

        reset_provider_authorization()
    except Exception:  # noqa: BLE001
        pass
    # Reset the global quota manager and configure generous budgets for known
    # cloud providers so that pre-existing routing/privacy tests are not masked
    # by unknown-quota fail-closed. Tests that exercise unknown-quota behavior
    # reset the manager and deliberately omit limits for the target provider.
    try:
        from friday.core.provider_quota import get_quota_manager, reset_quota_manager

        reset_quota_manager()
        _qm = get_quota_manager()
        for _provider in ("groq", "gemini", "deepseek", "mock"):
            _qm.configure(_provider, request_limit=10000, token_limit=1000000)
    except Exception:  # noqa: BLE001
        pass
    yield
    reset_simulated_state()
    reset_action_registry()
    try:
        from friday.conversation import reset_preferences

        reset_preferences()
    except Exception:  # noqa: BLE001 - preferences are best-effort
        pass


@pytest.fixture
def simulated_macos():
    """Expose the process-wide simulated macOS state to tests."""
    return get_simulated()


def pytest_terminal_summary(terminalreporter):
    """Emit explicit zeroes for release reports as well as nonzero pytest counts."""
    counts = terminalreporter.stats
    deselected = len(counts.get("deselected", ()))
    collected = terminalreporter._numcollected
    terminalreporter.write_line(
        f"Regression counts: collected={collected}, "
        f"passed={len(counts.get('passed', ()))}, failed={len(counts.get('failed', ()))}, "
        f"skipped={len(counts.get('skipped', ()))}, deselected={deselected}, "
        f"errors={len(counts.get('error', ()))}"
    )


@pytest.fixture
def local_voice_providers(monkeypatch):
    """Use the local provider branches instrumented by the legacy voice fixtures."""
    monkeypatch.setenv("FRIDAY_MODE", "offline")
    monkeypatch.setenv("FRIDAY_LANGUAGE_MODE", "english")
    monkeypatch.setenv("STT_PROVIDER", "local")
    monkeypatch.setenv("TTS_PROVIDER", "local")
    monkeypatch.delenv("TTS_VOICE", raising=False)


@pytest.fixture
def authorized_mock_inference():
    """Authorize only the named providers whose transports the test replaces."""
    from friday.privacy import (
        authorize_cloud_operation,
        authorize_provider,
        verify_zero_cost_eligibility,
    )

    def authorize(*providers):
        for provider in providers:
            authorize_provider(provider)
            authorize_cloud_operation(provider, "inference")
            verify_zero_cost_eligibility(provider)

    return authorize


@pytest.fixture
def synthetic_blueutil(tmp_path, monkeypatch):
    """Expose a disposable blueutil path while the isolation guard simulates execution."""
    import shutil

    binary = tmp_path / "blueutil"
    binary.touch()
    original_which = shutil.which

    def locate(command, *args, **kwargs):
        if command == "blueutil":
            return str(binary)
        return original_which(command, *args, **kwargs)

    monkeypatch.setattr(shutil, "which", locate)


@pytest.fixture
def synthetic_hardware_metrics(monkeypatch):
    """Exercise telemetry formatting with deterministic psutil inputs."""
    import time
    from types import SimpleNamespace

    import psutil

    gib = 1024**3
    monkeypatch.setattr(psutil, "cpu_percent", lambda **kwargs: 12.5)
    monkeypatch.setattr(psutil, "boot_time", lambda: time.time() - 3600)
    monkeypatch.setattr(
        psutil, "virtual_memory",
        lambda: SimpleNamespace(total=16 * gib, available=6 * gib, active=8 * gib, wired=2 * gib),
    )
