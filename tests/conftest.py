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
import tempfile
from pathlib import Path

# ── Verified disposable state root (fix_issue_01 Stage 01-A) ─────────────────
# This MUST be set before any friday module that can initialize persistent
# storage is imported, so import-time database initialization (memory_manager
# and memory.local) never targets the owner's real memory.db. Child processes
# inherit these variables through the environment.
_ISO_STATE_ROOT = Path(tempfile.mkdtemp(prefix="friday-fix-issue-01-isolation-"))
os.environ.setdefault("FRIDAY_TEST_STATE_ROOT", str(_ISO_STATE_ROOT))
os.environ["FRIDAY_TEST_MODE"] = "1"
os.environ["FRIDAY_DB"] = str(_ISO_STATE_ROOT / "memory.db")
os.environ["PYTHON_DOTENV_DISABLED"] = "1"

# Establish the verified disposable root before any friday memory module is
# imported, so DB = resolve_db_path(None) targets disposable storage.
from friday.memory.local import _establish_verified_disposable_root  # noqa: E402

_establish_verified_disposable_root()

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


def pytest_configure(config):
    """Ensure the guard is active once pytest has fully configured."""
    install()


def pytest_unconfigure(config):
    """Restore the real execution boundary at the end of the session."""
    uninstall()


@pytest.fixture(autouse=True)
def _isolation_reset():
    """Reset simulated macOS state around every test for order independence."""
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
