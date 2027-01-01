"""Phase 10 M1 product polish regression tests."""

from pathlib import Path

from friday.audio.lifecycle import AudioLifecycle, AudioState
from friday.runtime_mode import ConnectivityStatus

REPO_ROOT = Path(__file__).resolve().parent.parent


def _repo_path(*parts: str) -> Path:
    return REPO_ROOT.joinpath(*parts)


def test_app_registers_audio_state_observer():
    src = _repo_path("src", "friday", "app.py").read_text(encoding="utf-8")
    assert "lifecycle.add_observer(make_audio_state_observer())" in src
    assert "def make_audio_state_observer" in src


def test_app_prints_truthful_startup_connectivity_indicator():
    src = _repo_path("src", "friday", "app.py").read_text(encoding="utf-8")
    assert 'print(startup_connectivity_indicator(_connectivity_status), flush=True)' in src


def test_startup_connectivity_indicator_maps_statuses():
    from friday.app import startup_connectivity_indicator

    cases = {
        ConnectivityStatus.AVAILABLE: "online",
        ConnectivityStatus.PROVIDERS_UNAVAILABLE: "degraded (local inference only)",
        ConnectivityStatus.UNAVAILABLE: "offline",
        ConnectivityStatus.UNCERTAIN: "unknown",
        ConnectivityStatus.STRICT_OFFLINE: "offline (strict offline)",
    }
    for status, label in cases.items():
        line = startup_connectivity_indicator(status)
        assert line.startswith("[Connectivity: ")
        assert label in line


def test_audio_lifecycle_notifies_observers_on_valid_transition():
    lifecycle = AudioLifecycle()
    seen = []
    lifecycle.add_observer(seen.append)
    lifecycle.transition(AudioState.LISTENING)
    assert seen == [AudioState.LISTENING]
    # IDLE -> SPEAKING is not a valid transition: no notification, no state change.
    lifecycle.transition(AudioState.SPEAKING)
    assert lifecycle.state is AudioState.LISTENING
    assert len(seen) == 1


def test_audio_lifecycle_remove_observer():
    lifecycle = AudioLifecycle()
    seen = []
    observer = seen.append
    lifecycle.add_observer(observer)
    lifecycle.remove_observer(observer)
    lifecycle.transition(AudioState.LISTENING)
    assert seen == []


def test_interactive_dry_run_uses_current_startup_output():
    src = _repo_path("scripts", "interactive_dry_run_10_turns.py").read_text(encoding="utf-8")
    assert 'assert "Friday is ready." in output' in src
    assert "friday is online!" not in src
    assert "[Connectivity:" in src
