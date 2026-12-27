"""Focused Phase 5 settings, telemetry, routing, and geometry regressions."""

from __future__ import annotations

import subprocess
from types import SimpleNamespace

from friday.macos import system_settings as settings
from friday.macos.apps_windows import _classify_window_geometry, _display_bounds, position_window
from friday.macos.registry import ActionResult
from friday.macos.router import format_action_result, route_macos_intent


def _appearance_adapter(monkeypatch, state, *, fail_dark_write=False):
    def command(argv):
        if argv[0] == "defaults":
            if argv[1] == "read":
                return "true" if state["automatic"] else "false"
            if argv[1] == "write":
                if argv[-1] == "true" and state.get("fail_auto_write"):
                    return ""
                state["automatic"] = argv[-1] == "true"
                if state["automatic"] and state.get("auto_theme_transition") is not None:
                    state["dark_mode"] = state["auto_theme_transition"]
                return ""
        if argv[0] == "osascript":
            script = argv[-1].casefold()
            if "get dark mode" in script:
                return "true" if state["dark_mode"] else "false"
            if "set dark mode to" in script:
                if not fail_dark_write and not state.get("fail_dark_write"):
                    state["dark_mode"] = "to true" in script
                return ""
        raise AssertionError(f"unexpected appearance adapter command: {argv!r}")

    monkeypatch.setattr(settings, "_settings_command", command)


def test_automatic_to_dark_even_when_effectively_dark_restores_automatic(monkeypatch):
    settings._previous_settings.clear()
    state = {"automatic": True, "dark_mode": True, "auto_theme_transition": False}
    _appearance_adapter(monkeypatch, state)

    changed = settings.set_appearance(True)
    assert changed["status"] == "success"
    assert changed["changed"] is True
    assert changed["configured_appearance"] == "Dark"
    assert changed["effective_appearance"] == "Dark"
    assert state["automatic"] is False
    assert settings._previous_settings["appearance"][0]["configured_appearance"] == "Automatic"

    restored = settings.restore_appearance()
    assert restored["status"] == "success"
    assert restored["configured_appearance"] == "Automatic"
    assert restored["effective_appearance"] == "Light"


def test_automatic_to_light_restores_automatic(monkeypatch):
    settings._previous_settings.clear()
    state = {"automatic": True, "dark_mode": True, "auto_theme_transition": False}
    _appearance_adapter(monkeypatch, state)

    result = settings.set_appearance(False)
    assert result["status"] == "success"
    assert result["configured_appearance"] == "Light"
    assert result["automatic"] is False
    restored = settings.restore_appearance()
    assert restored["status"] == "success"
    assert restored["configured_appearance"] == "Automatic"
    assert restored["effective_appearance"] == "Light"


def test_manual_to_automatic_restores_original_dark_theme_despite_auto_transition(monkeypatch):
    settings._previous_settings.clear()
    state = {"automatic": False, "dark_mode": True, "auto_theme_transition": False}
    _appearance_adapter(monkeypatch, state)

    result = settings.automatic_appearance()
    assert result["status"] == "success"
    assert result["configured_appearance"] == "Automatic"
    assert result["effective_appearance"] == "Light"
    restored = settings.restore_appearance()
    assert restored["status"] == "success"
    assert restored["configured_appearance"] == "Dark"
    assert restored["effective_appearance"] == "Dark"


def test_light_to_automatic_and_restore_light(monkeypatch):
    settings._previous_settings.clear()
    state = {"automatic": False, "dark_mode": False, "auto_theme_transition": True}
    _appearance_adapter(monkeypatch, state)

    result = settings.automatic_appearance()
    assert result["status"] == "success"
    assert result["configured_appearance"] == "Automatic"
    assert result["effective_appearance"] == "Dark"
    restored = settings.restore_appearance()
    assert restored["status"] == "success"
    assert restored["configured_appearance"] == "Light"
    assert restored["effective_appearance"] == "Light"


def test_appearance_noop_does_not_mutate_or_create_history(monkeypatch):
    settings._previous_settings.clear()
    state = {"automatic": False, "dark_mode": True}
    calls = []
    _appearance_adapter(monkeypatch, state)
    original = settings._settings_command
    monkeypatch.setattr(settings, "_settings_command", lambda argv: calls.append(argv) or original(argv))

    result = settings.set_appearance(True)
    assert result["status"] == "success"
    assert result["changed"] is False
    assert not any(
        argv[:2] == ["defaults", "write"] or "set dark mode to" in argv[-1]
        for argv in calls
    )
    assert "appearance" not in settings._previous_settings


def test_failed_appearance_readback_keeps_original_snapshot(monkeypatch):
    settings._previous_settings.clear()
    state = {"automatic": False, "dark_mode": False}
    _appearance_adapter(monkeypatch, state, fail_dark_write=True)
    ticks = iter((0.0, 4.0))
    monkeypatch.setattr(settings.time, "monotonic", lambda: next(ticks))

    result = settings.set_appearance(True)
    assert result["status"] == "unverified"
    original, applied = settings._previous_settings["appearance"]
    assert original["configured_appearance"] == "Light"
    assert applied is None


def test_failed_restoration_preserves_original_and_applied_history(monkeypatch):
    settings._previous_settings.clear()
    state = {"automatic": False, "dark_mode": False, "fail_dark_write": False}
    _appearance_adapter(monkeypatch, state)
    assert settings.set_appearance(True)["status"] == "success"
    snapshot = settings._previous_settings["appearance"]

    state["fail_dark_write"] = True
    clock = [0]
    def monotonic():
        clock[0] += 1
        return float(clock[0])
    monkeypatch.setattr(settings.time, "monotonic", monotonic)
    monkeypatch.setattr(settings.time, "sleep", lambda _seconds: None)
    failed_restore = settings.restore_appearance()
    assert failed_restore["status"] == "unverified"
    assert settings._previous_settings["appearance"] == snapshot

    state["fail_dark_write"] = False
    restored = settings.restore_appearance()
    assert restored["status"] == "success"
    assert restored["configured_appearance"] == "Light"
    assert "appearance" not in settings._previous_settings


def test_appearance_without_history_reports_missing_state(monkeypatch):
    settings._previous_settings.clear()
    _appearance_adapter(monkeypatch, {"automatic": False, "dark_mode": False})
    assert "No previous" in settings.restore_appearance()["error"]


def test_appearance_fails_closed_when_automatic_readback_is_missing(monkeypatch):
    settings._previous_settings.clear()
    monkeypatch.setattr(
        settings,
        "_settings_command",
        lambda argv: "true" if argv[0] == "osascript" else "unexpected",
    )
    result = settings.set_appearance(True)
    assert "error" in result
    assert "appearance" not in settings._previous_settings


def test_automatic_appearance_routes_exact_supported_phrases():
    cases = (
        "Turn on automatic appearance.",
        "Set appearance to automatic.",
        "Enable automatic appearance.",
        "Switch to automatic appearance.",
    )
    for text in cases:
        matched, result = route_macos_intent(text, dry_run=True)
        assert matched is True
        assert result.action_name == "automatic_appearance"
    for text in (
        "Do not turn on automatic appearance.",
        "What if I enable automatic appearance?",
        "Maybe switch to automatic appearance later.",
    ):
        assert route_macos_intent(text, dry_run=True) == (False, None)


def test_battery_health_rejects_unlabelled_ioreg_capacity_ratio(monkeypatch):
    def profile(command, **kwargs):
        assert command == ["system_profiler", "SPPowerDataType", "-json"]
        return subprocess.CompletedProcess(
            command, 0,
            '{"SPPowerDataType": [{"DesignCapacity": 4382, "MaxCapacity": 100}]}',
            "",
        )

    monkeypatch.setattr(settings.subprocess, "run", profile)
    assert "error" in settings.get_battery_health()


def test_battery_health_accepts_explicit_reported_percentage_for_apple_silicon(monkeypatch):
    def profile(command, **kwargs):
        return subprocess.CompletedProcess(
            command, 0,
            '{"SPPowerDataType": [{"sppower_battery_max_capacity": "94%", "serial_number": "DO-NOT-RETURN"}]}',
            "",
        )

    monkeypatch.setattr(settings.subprocess, "run", profile)
    result = settings.get_battery_health()
    assert result["health_percent"] == 94.0
    assert "DO-NOT-RETURN" not in repr(result)


def test_battery_health_accepts_direct_intel_percentage_but_not_raw_capacity(monkeypatch):
    def profile(command, **kwargs):
        return subprocess.CompletedProcess(
            command, 0,
            '{"SPPowerDataType": [{"Maximum Capacity": "87%"}]}',
            "",
        )

    monkeypatch.setattr(settings.subprocess, "run", profile)
    assert settings.get_battery_health()["health_percent"] == 87.0


def test_battery_health_rejects_missing_malformed_and_numeric_percentage(monkeypatch):
    for output in (
        '{"SPPowerDataType": []}',
        '{"SPPowerDataType": [{"sppower_battery_max_capacity": "unknown"}]}',
        '{"SPPowerDataType": [{"sppower_battery_max_capacity": 93}]}',
        '{"SPPowerDataType": [{"sppower_battery_max_capacity": "234%"}]}',
    ):
        monkeypatch.setattr(
            settings.subprocess,
            "run",
            lambda command, **kwargs: subprocess.CompletedProcess(command, 0, output, ""),
        )
        assert "error" in settings.get_battery_health()


def test_memory_pressure_formats_distinguish_pressure_from_free_memory():
    assert settings._parse_memory_pressure("System-wide memory pressure: 42.5%\n") == {
        "pressure_percent": 42.5,
    }
    assert settings._parse_memory_pressure("System-wide memory free percentage: 37%\n") == {
        "free_percent": 37.0,
    }
    assert settings._parse_memory_pressure(
        "System-wide memory free percentage: 37%\nSystem-wide memory pressure: 0%\n"
    ) == {"pressure_percent": 0.0, "free_percent": 37.0}
    assert settings._parse_memory_pressure("System-wide memory pressure: n/a\n") == {}


def test_memory_pressure_malformed_command_output_is_unavailable(monkeypatch):
    monkeypatch.setattr(settings.shutil, "which", lambda name: "/usr/bin/memory_pressure")
    monkeypatch.setattr(
        settings.subprocess,
        "run",
        lambda command, **kwargs: subprocess.CompletedProcess(
            command, 0, "System-wide memory pressure: unknown\n", "",
        ),
    )
    result = settings.get_memory_pressure()
    assert "error" in result
    assert "pressure_percent" not in result


def test_system_health_is_readable_and_marks_unavailable_telemetry(monkeypatch):
    monkeypatch.setattr(settings, "get_battery_status", lambda: {
        "percentage": 82, "is_charging": True,
    })
    monkeypatch.setattr(settings, "get_battery_health", lambda: {
        "health_percent": 91.0,
    })
    monkeypatch.setattr(settings, "get_thermal_status", lambda: {
        "thermal_state": "Normal", "throttling": False,
    })
    monkeypatch.setattr(settings, "get_hardware_metrics", lambda: {
        "cpu_percent": 12.5, "ram_used_gb": 4, "ram_total_gb": 8, "ram_percent": 50,
        "disk_free_gb": 100, "disk_total_gb": 500,
    })
    monkeypatch.setattr(settings, "get_memory_pressure", lambda: {
        "free_percent": 35,
    })
    monkeypatch.setattr(settings, "get_wifi_status", lambda: {"enabled": True})
    monkeypatch.setattr(settings, "get_bluetooth_status", lambda: {"power": "Off"})
    monkeypatch.setattr(settings, "get_audio_volume", lambda: {"volume": 0, "muted": False})
    monkeypatch.setattr(settings, "get_appearance", lambda: {
        "configured_appearance": "Automatic", "effective_appearance": "Dark",
    })

    data = settings.get_system_health()
    summary = data["summary"]
    assert "Battery: 82%, charging; health: 91%" in summary
    assert "CPU: 12.5%; RAM: 4 GB of 8 GB (50%)" in summary
    assert "Disk: 100 GB free of 500 GB" in summary
    assert "memory pressure: Unavailable (free memory: 35%)" in summary
    assert "Wi-Fi On; Bluetooth Off" in summary
    assert "volume 0%; muted: no" in summary
    assert "Automatic (effective: Dark)" in summary
    assert "None" not in summary


def test_get_appearance_message_distinguishes_configured_and_effective_state():
    formatted = format_action_result(ActionResult(
        success=True,
        action_name="get_appearance",
        data={
            "configured_appearance": "Automatic",
            "effective_appearance": "Dark",
        },
    ))
    assert "configured as Automatic" in formatted
    assert "effective theme is Dark" in formatted


def test_system_health_command_uses_human_summary():
    formatted = format_action_result(ActionResult(
        success=True,
        action_name="get_system_health",
        data={"summary": "System health:\n- Battery: 82%, charging; health: Unavailable"},
    ))
    assert formatted.startswith("System health:")
    assert "82%" in formatted
    assert "{" not in formatted


def test_window_reports_constrained_layout_after_verified_movement(monkeypatch):
    candidate = SimpleNamespace(name="Visual Studio Code", bundle_id="com.microsoft.VSCode", pid=42)
    window = {
        "window_id": "42:1", "pid": 42, "position": {"x": 10, "y": 25},
        "size": {"width": 600, "height": 700}, "visible": True,
        "minimized": False, "fullscreen": False, "title": "Synthetic",
    }
    monkeypatch.setattr("friday.macos.apps_windows._require_macos", lambda: None)
    monkeypatch.setattr("friday.macos.apps_windows._resolve_target", lambda _name: (candidate, None))
    monkeypatch.setattr(
        "friday.macos.apps_windows._window_records",
        lambda *_args, **_kwargs: {
            "application": candidate.name, "pid": 42, "windows": [window], "state": "running",
        },
    )
    monkeypatch.setattr(
        "friday.macos.apps_windows._display_bounds",
        lambda _index: ({"x": 0, "y": 0, "width": 1200, "height": 800}, None),
    )
    mutations = []
    monkeypatch.setattr(
        "friday.macos.apps_windows._window_action",
        lambda *_args, **kwargs: mutations.append(kwargs) or {"status": "ok"},
    )
    monkeypatch.setattr("friday.macos.apps_windows._refresh_window", lambda *_args: window)

    result = position_window("left_half", "Visual Studio Code")
    assert len(mutations) == 1
    assert result["status"] == "constrained_layout"
    assert result["movement_verified"] is True
    assert result["layout_verified"] is False
    assert result["verified"] is False


def test_window_geometry_classifier_requires_both_size_and_position():
    target = {"x": 10, "y": 25, "width": 585, "height": 765}
    constrained = _classify_window_geometry(
        {"x": 10, "y": 25, "width": 700, "height": 700},
        target,
    )
    assert constrained == {
        "status": "constrained_layout",
        "verified": False,
        "movement_verified": True,
        "layout_verified": False,
    }
    unavailable = _classify_window_geometry(None, target)
    assert unavailable["status"] == "measurement_unavailable"
    assert unavailable["verified"] is False


def test_window_target_uses_native_visible_frame_and_fails_closed_when_missing(monkeypatch):
    monkeypatch.setattr("friday.macos.apps_windows._is_macos", lambda: True)
    monkeypatch.setattr(
        "friday.macos.desktop_context.observe_desktop_context",
        lambda _scope: {
            "status": "success",
            "displays": [
                {"number": 2, "visible_frame": {
                    "x": -995.2, "y": -210.5, "width": 980.0, "height": 750.0,
                }},
            ],
        },
    )
    bounds, error = _display_bounds(2)
    assert error is None
    assert bounds == {"x": -995, "y": -210, "width": 979, "height": 749}

    monkeypatch.setattr(
        "friday.macos.desktop_context.observe_desktop_context",
        lambda _scope: {"status": "success", "displays": [{"number": 1}]},
    )
    bounds, error = _display_bounds(1)
    assert bounds is None
    assert "Visible bounds" in error
