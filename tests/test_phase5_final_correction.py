"""Production-path regressions for the Phase 5 final live correction."""

from __future__ import annotations

from types import SimpleNamespace

from friday.macos.apps_windows import (
    WORKFLOW_APP_BUNDLES,
    position_window,
)
from friday.macos.registry import create_default_registry
from friday.macos.router import route_workflow_intent
from friday.macos.system_settings import (
    _previous_settings,
    get_system_health,
    restore_appearance,
    restore_volume,
    set_appearance,
)
from friday.macos.workflows import WorkflowEngine


def test_textedit_and_general_app_workflow_resolution(monkeypatch):
    assert WORKFLOW_APP_BUNDLES["com.apple.TextEdit"] == "TextEdit"
    resolution = SimpleNamespace(
        status="resolved",
        resolved=True,
        candidates=[SimpleNamespace(bundle_id="com.apple.TextEdit", name="TextEdit")],
    )
    monkeypatch.setattr("friday.macos.apps_windows.resolve_application", lambda _name: resolution)

    matched, proposal = route_workflow_intent(
        "Open TextEdit and move it to the left.",
        dry_run=True,
    )
    assert matched is True
    assert proposal.success is True
    assert proposal.data["steps"][0]["args"]["bundle_id"] == "com.apple.TextEdit"
    assert proposal.data["steps"][1]["args"]["position"] == "left_half"


def test_position_window_uses_bounded_readback(monkeypatch):
    candidate = SimpleNamespace(name="TextEdit", bundle_id="com.apple.TextEdit", pid=42)
    monkeypatch.setattr("friday.macos.apps_windows._require_macos", lambda: None)
    monkeypatch.setattr("friday.macos.apps_windows._resolve_target", lambda _name: (candidate, None))
    monkeypatch.setattr(
        "friday.macos.apps_windows._window_records",
        lambda *_args, **_kwargs: {
            "application": "TextEdit",
            "pid": 42,
            "state": "running",
            "windows": [{
                "window_id": "7",
                "pid": 42,
                "position": {"x": 10, "y": 25},
                "size": {"width": 500, "height": 700},
                "visible": True,
                "minimized": False,
                "fullscreen": False,
            }],
        },
    )
    monkeypatch.setattr("friday.macos.apps_windows._window_action", lambda *_args, **_kwargs: {"status": "ok"})
    monkeypatch.setattr(
        "friday.macos.apps_windows._display_bounds",
        lambda _index: ({"x": 0, "y": 0, "width": 1200, "height": 800}, None),
    )
    result = position_window("left_half", "TextEdit")
    assert result["verified"] is False
    assert result["status"] == "measurement_unavailable"
    assert result["error"]


def test_system_health_is_deterministic_read_only(monkeypatch):
    monkeypatch.setattr(
        "friday.macos.system_settings.get_battery_status",
        lambda: {"percentage": 81, "is_charging": True},
    )
    monkeypatch.setattr(
        "friday.macos.system_settings.get_thermal_status",
        lambda: {"thermal_state": "Normal", "throttling": False},
    )
    monkeypatch.setattr(
        "friday.macos.system_settings.get_hardware_metrics",
        lambda: {"cpu_percent": 12.0, "ram_percent": 40.0},
    )
    report = get_system_health()
    assert report["status"] == "success"
    assert report["battery"]["percentage"] == 81
    assert report["thermal"]["thermal_state"] == "Normal"


def test_volume_and_mute_combined_restoration_snapshot(monkeypatch):
    _previous_settings.clear()
    states = [{"volume": 55, "muted": False}]
    monkeypatch.setattr(
        "friday.macos.system_settings.get_audio_volume",
        lambda: dict(states[0]),
    )
    monkeypatch.setattr(
        "friday.macos.system_settings._write_setting",
        lambda _command, _read, _before, expected: {
            "status": "success",
            "changed": True,
            **expected,
        },
    )
    from friday.macos.system_settings import set_audio_volume
    changed = set_audio_volume(40)
    assert changed["status"] == "success"
    states[0] = {"volume": 40, "muted": False}
    restored = restore_volume()
    assert restored["status"] == "success"
    assert restored["volume"] == 55
    assert restored["muted"] is False


def test_external_audio_change_blocks_restore(monkeypatch):
    _previous_settings.clear()
    before = {"volume": 55, "muted": False}
    applied = {"volume": 40, "muted": False, "status": "success"}
    _previous_settings["audio"] = (before, applied)
    monkeypatch.setattr(
        "friday.macos.system_settings.get_audio_volume",
        lambda: {"volume": 73, "muted": False},
    )
    restored = restore_volume()
    assert "changed since" in restored["error"]


def test_appearance_restoration_preserves_light_snapshot(monkeypatch):
    _previous_settings.clear()
    state = {
        "appearance": "Light",
        "configured_appearance": "Light",
        "effective_appearance": "Light",
        "dark_mode": False,
        "automatic": False,
    }
    monkeypatch.setattr("friday.macos.system_settings.get_appearance", lambda: dict(state))
    def settings_command(command):
        script = " ".join(command)
        if "set dark mode to true" in script:
            state.update(appearance="Dark", configured_appearance="Dark", effective_appearance="Dark", dark_mode=True)
        elif "set dark mode to false" in script:
            state.update(appearance="Light", configured_appearance="Light", effective_appearance="Light", dark_mode=False)
        return ""
    monkeypatch.setattr("friday.macos.system_settings._settings_command", settings_command)
    changed = set_appearance(True)
    assert changed["status"] == "success"
    state.update(appearance="Dark", dark_mode=True)
    restored = restore_appearance()
    assert restored["status"] == "success"
    assert state["dark_mode"] is False


def test_repeated_workflow_approval_is_consumed_once():
    engine = WorkflowEngine(create_default_registry())
    review = engine.propose(
        "Read battery",
        [{"id": "s1", "action": "get_battery", "args": {}, "depends_on": []}],
        dry_run=True,
    )
    token = review["workflow_id"]
    first = engine.execute_reviewed(token, confirmed=True, dry_run=True)
    replay = engine.execute_reviewed(token, confirmed=True, dry_run=True)
    assert first["status"] == "COMPLETED"
    assert "already been used" in replay["error"]
