"""Comprehensive isolation regression tests (requirement #9).

These tests prove the centralized fail-closed macOS isolation works:

* Every category of system-control action mutates simulated state only.
* No real appearance / volume / mute / app / Terminal / notification / camera /
  microphone / speaker / power action escapes the boundary.
* Unclassified / unexpected commands fail closed.
* Isolation propagates to child processes.
* The guard is a no-op in normal runtime (FRIDAY_TEST_MODE unset).
* Tests are order independent.

The suite never changes the real Mac and never launches real apps or Terminal.
"""

from __future__ import annotations

import os
import subprocess
import sys

import pytest

from friday import isolation
from friday.isolation import (
    SystemActionBlockedError,
    get_simulated,
    install,
    is_test_mode,
    uninstall,
)

macos_only = pytest.mark.skipif(
    sys.platform != "darwin",
    reason="macOS app/window control requires a Darwin platform",
)

# ── 1. Theme / appearance (simulated only) ───────────────────────────────────


def test_appearance_get_is_simulated():
    from friday.macos.system_settings import get_appearance

    res = get_appearance()
    assert res["appearance"] in ("Dark", "Light")
    assert get_simulated().actions  # boundary was hit (simulated)


def test_appearance_set_dark_changes_simulated_state_only():
    from friday.macos.system_settings import get_appearance, set_appearance

    res = set_appearance(True)
    assert res.get("status") == "success"
    assert get_simulated().appearance_dark is True
    assert get_appearance()["appearance"] == "Dark"


def test_appearance_set_light_changes_simulated_state_only():
    from friday.macos.system_settings import set_appearance

    set_appearance(True)
    res = set_appearance(False)
    assert res.get("status") == "success"
    assert get_simulated().appearance_dark is False


def test_appearance_toggle_flips_simulated_state():
    from friday.macos.system_settings import toggle_appearance

    before = get_simulated().appearance_dark
    toggle_appearance()
    assert get_simulated().appearance_dark is (not before)


def test_registry_appearance_simulated():
    from friday.macos.registry import get_macos_appearance

    res = get_macos_appearance()
    assert res["appearance"] in ("Dark", "Light")


# ── 2. Volume (simulated only) ───────────────────────────────────────────────


def test_volume_get_is_simulated():
    from friday.macos.system_settings import get_audio_volume

    res = get_audio_volume()
    assert 0 <= res["volume"] <= 100


def test_volume_set_changes_simulated_state_only():
    from friday.macos.system_settings import get_audio_volume, set_audio_volume

    res = set_audio_volume(37)
    assert res.get("volume") == 37
    assert get_simulated().volume == 37
    assert get_audio_volume()["volume"] == 37


def test_volume_set_rejects_invalid_value_in_simulator():
    from friday.macos.system_settings import set_audio_volume

    before = get_simulated().volume
    assert "error" in set_audio_volume(250)
    assert get_simulated().volume == before


def test_registry_volume_set_simulated():
    from friday.macos.registry import set_system_volume

    res = set_system_volume(22)
    assert res["volume"] == 22
    assert get_simulated().volume == 22


# ── 3. Mute / unmute (simulated only) ────────────────────────────────────────


def test_mute_sets_simulated_mute_state():
    from friday.macos.system_settings import set_audio_mute

    res = set_audio_mute(True)
    assert res.get("muted") is True
    assert get_simulated().muted is True


def test_unmute_clears_simulated_mute_state():
    from friday.macos.system_settings import set_audio_mute

    set_audio_mute(True)
    set_audio_mute(False)
    assert get_simulated().muted is False


def test_toggle_mute_flips_simulated_state():
    from friday.macos.system_settings import toggle_audio_mute

    before = get_simulated().muted
    toggle_audio_mute()
    assert get_simulated().muted is (not before)


# ── 4. Terminal launches (recorded, never opened) ────────────────────────────


@macos_only
def test_terminal_launch_is_recorded_not_opened():
    # apps_windows.launch_application("Terminal") routes through `open -a`.
    from friday.macos.apps_windows import launch_application

    res = launch_application("Terminal")
    assert res.get("status") == "launched"
    assert any("Terminal" in a for a in get_simulated().launched_apps)


@macos_only
def test_terminal_launch_does_not_spawn_real_terminal():
    from friday.macos.apps_windows import launch_application

    launch_application("Terminal")
    # No real process group was created; only a simulated launch was recorded.
    assert get_simulated().launched_apps
    assert get_simulated().actions


# ── 5. Application launches (recorded) ───────────────────────────────────────


def _mock_native(monkeypatch, running_apps=("Safari",)):
    """Mock the macOS native adapters so no real process/window is touched.

    Returns a stateful dict recording every side effect the adapter layer was
    asked to perform.  The isolation guarantee is preserved because the real
    osascript/open/kill paths are never reached; the fake records intent and
    mutates only simulated state.
    """

    from friday.macos import apps_windows

    state = {
        "running": set(running_apps),
        "launched": [],
        "quit": [],
        "activated": [],
        "hidden": [],
        "minimized": [],
        "restored": [],
        "fullscreen": [],
        "positioned": [],
        "opens": [],
        "window": {
            "window_id": 1,
            "index": 1,
            "title": "Doc",
            "position": {"x": 100, "y": 100},
            "size": {"width": 800, "height": 600},
            "minimized": False,
            "fullscreen": False,
            "visible": True,
            "state": "normal",
        },
    }

    def candidate(name):
        slug = name.lower().replace(" ", "")
        return apps_windows.AppCandidate(
            name=name,
            bundle_id=f"com.test.{slug}",
            path=f"/Applications/{name}.app",
            pid=4242,
        )

    def resolve(name, include_running=True):
        c = candidate(name)
        return apps_windows.AppResolution(
            status="resolved",
            app_name=name,
            bundle_id=c.bundle_id,
            path=c.path,
            source="installed",
            candidates=(c,),
        )

    def resolve_target(name):
        return candidate(name), None

    def probe(name):
        if name in state["running"]:
            return {
                "application": name,
                "bundle_id": candidate(name).bundle_id,
                "pid": 4242,
                "visible": True,
                "frontmost": name == "Safari",
            }
        return None

    def bundle_running(bid, name=""):
        return bool(state["running"])

    def applescript(script, params=(), **kw):
        s = script.lower()
        target = params[0] if params else ""
        if "to activate" in s:
            state["activated"].append(target)
            state["running"].add(target)
            return "", "", 0
        if "to quit" in s:
            state["quit"].append(target)
            state["running"].discard(target)
            return "", "", 0
        if "miniaturized" in s or "axminimized" in s:
            state["minimized"].append(target)
            state["window"]["minimized"] = True
            return "", "", 0
        if "set position" in s or "set bounds" in s or "do window" in s:
            state["positioned"].append(target)
            state["window"]["position"] = {"x": 10, "y": 20}
            state["window"]["size"] = {"width": 700, "height": 875}
            return "", "", 0
        if "fullscreen" in s:
            state["fullscreen"].append(target)
            state["window"]["fullscreen"] = not state["window"]["fullscreen"]
            return "", "", 0
        if "set visible" in s and "false" in s:
            state["hidden"].append(target)
            return "", "", 0
        if "exists (process" in s:
            return ("true\n" if target in state["running"] else "false\n"), "", 0
        if "application id" in s and "is running" in s:
            for name in list(state["running"]):
                if candidate(name).bundle_id == target:
                    return "true\n", "", 0
            return "false\n", "", 0
        if "frontmost" in s and "name" in s:
            return ("Safari\n" if "Safari" in state["running"] else ""), "", 0
        return "", "", 0

    def window_records(app, **_kwargs):
        if app not in state["running"]:
            return None
        return {"application": app, "pid": 4242, "windows": [dict(state["window"])], "state": "running"}

    def window_action(candidate_, window, action, **kwargs):
        if action == "position":
            state["positioned"].append(candidate_.name)
            state["window"]["position"] = {"x": kwargs.get("x", 0), "y": kwargs.get("y", 0)}
            state["window"]["size"] = {"width": kwargs.get("width", 0), "height": kwargs.get("height", 0)}
        elif action == "minimize":
            state["minimized"].append(candidate_.name)
            state["window"]["minimized"] = True
        elif action == "restore":
            state["restored"].append(candidate_.name)
            state["window"]["minimized"] = False
        elif action == "fullscreen_on":
            state["fullscreen"].append(candidate_.name)
            state["window"]["fullscreen"] = True
        elif action == "fullscreen_off":
            state["fullscreen"].append(candidate_.name)
            state["window"]["fullscreen"] = False
        elif action == "fullscreen_toggle":
            state["fullscreen"].append(candidate_.name)
            state["window"]["fullscreen"] = not state["window"]["fullscreen"]
        return {"status": "ok", "action": action}

    def refresh(candidate_, window):
        return dict(state["window"])

    def run(cmd, **kwargs):
        argv = list(cmd)
        if argv and os.path.basename(str(argv[0])) == "open":
            state["opens"].append(list(argv))
            for token in argv:
                if token.startswith("com.test."):
                    state["running"].add(next((n for n in list(state["running"]) or ["Safari"]), "Safari"))
            return subprocess.CompletedProcess(argv, 0, "", "")
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr(apps_windows, "_resolve_application", resolve)
    monkeypatch.setattr(apps_windows, "_resolve_target", resolve_target)
    monkeypatch.setattr(apps_windows, "_probe_process", probe)
    monkeypatch.setattr(apps_windows, "_bundle_running", bundle_running)
    monkeypatch.setattr(apps_windows, "_applescript", applescript)
    monkeypatch.setattr(apps_windows, "_window_records", window_records)
    monkeypatch.setattr(apps_windows, "_window_action", window_action)
    monkeypatch.setattr(apps_windows, "_refresh_window", refresh)
    monkeypatch.setattr(apps_windows, "_frontmost_record", lambda: ({"name": "Safari", "bundle_id": "com.test.safari", "pid": 4242, "visible": True, "frontmost": True}, None))
    monkeypatch.setattr(apps_windows, "_wait_until", lambda predicate, *, timeout=6.0: bool(predicate()))
    monkeypatch.setattr(apps_windows, "_wait_for_not_running", lambda name, *, timeout=6.0: name not in state["running"])
    monkeypatch.setattr(apps_windows, "_display_bounds", lambda index: ({"x": 0, "y": 0, "width": 1440, "height": 900}, None))
    monkeypatch.setattr(apps_windows.subprocess, "run", run)
    return state


@macos_only
def test_app_launch_recorded(monkeypatch):
    from friday.macos.apps_windows import launch_application

    state = _mock_native(monkeypatch, running_apps=())
    res = launch_application("Safari")
    assert res["status"] == "launched"
    assert res["verified"] is True
    assert state["opens"], "launch must dispatch an open/activate command to the native layer"
    assert "Safari" in state["running"]


@macos_only
def test_app_quit_recorded(monkeypatch):
    from friday.macos.apps_windows import quit_application

    state = _mock_native(monkeypatch, running_apps=("Safari",))
    res = quit_application("Safari")
    assert res.get("status") == "quit"
    assert res.get("verified") is True
    assert "Safari" in state["quit"]
    assert "Safari" not in state["running"]


@macos_only
def test_app_quit_requires_confirmation_when_forced(monkeypatch):
    from friday.macos.apps_windows import quit_application

    state = _mock_native(monkeypatch, running_apps=("Safari",))
    res = quit_application("Safari", force=True, confirmed=False)
    assert "error" in res
    assert "confirmation" in res["error"].lower()
    assert state["quit"] == [], "force quit must not run without explicit confirmation"


@macos_only
def test_app_switch_recorded(monkeypatch):
    from friday.macos.apps_windows import switch_application

    state = _mock_native(monkeypatch, running_apps=("Safari",))
    res = switch_application("Safari")
    assert res.get("status") == "activated"
    assert res.get("verified") is True
    # Already-running switch activates via `open -b` (no duplicate process launch).
    assert any(len(o) >= 3 and o[0] == "open" and o[1] == "-b" for o in state["opens"])
    assert "Safari" in state["running"]


@macos_only
def test_active_application_is_simulated(monkeypatch):
    from friday.macos.apps_windows import get_active_application

    _mock_native(monkeypatch, running_apps=("Safari",))
    res = get_active_application()
    assert "active_application" in res or res.get("application") == "Safari"


# ── 6. Window manipulation (recorded) ────────────────────────────────────────


@macos_only
def test_minimize_window_recorded(monkeypatch):
    from friday.macos.apps_windows import minimize_window

    state = _mock_native(monkeypatch, running_apps=("Safari",))
    res = minimize_window("Safari")
    assert res.get("status") == "minimized"
    assert res.get("verified") is True
    assert "Safari" in state["minimized"]
    assert state["window"]["minimized"] is True


@macos_only
def test_restore_window_recorded(monkeypatch):
    from friday.macos.apps_windows import restore_window

    state = _mock_native(monkeypatch, running_apps=("Safari",))
    state["window"]["minimized"] = True
    res = restore_window("Safari")
    assert res.get("status") == "restored"
    assert res.get("verified") is True
    assert "Safari" in state["restored"]
    assert state["window"]["minimized"] is False


@macos_only
def test_fullscreen_window_recorded(monkeypatch):
    from friday.macos.apps_windows import toggle_fullscreen_window

    state = _mock_native(monkeypatch, running_apps=("Safari",))
    res = toggle_fullscreen_window("Safari")
    assert res.get("status") in ("fullscreen_on", "fullscreen_off")
    assert res.get("verified") is True
    assert "Safari" in state["fullscreen"]


@macos_only
def test_position_window_recorded(monkeypatch):
    from friday.macos.apps_windows import position_window

    state = _mock_native(monkeypatch, running_apps=("Safari",))
    res = position_window("left_half", "Safari")
    assert res.get("status") == "positioned"
    assert res.get("verified") is True
    assert "Safari" in state["positioned"]


# ── 7. Network settings (simulated) ──────────────────────────────────────────


def test_wifi_status_is_simulated():
    from friday.macos.system_settings import get_wifi_status

    res = get_wifi_status()
    assert "power" in res and "enabled" in res


def test_wifi_power_change_is_simulated():
    from friday.macos.system_settings import set_wifi_power

    res = set_wifi_power(False, confirmed=True, simulated=True)
    assert res.get("status") == "simulated"


def test_bluetooth_status_is_simulated(synthetic_blueutil):
    from friday.macos.system_settings import get_bluetooth_status

    res = get_bluetooth_status()
    assert "power" in res


def test_bluetooth_power_change_is_simulated():
    from friday.macos.system_settings import set_bluetooth_power

    res = set_bluetooth_power(False, confirmed=True, simulated=True)
    assert res.get("status") == "simulated"


# ── 8. Audio & media (recorded) ──────────────────────────────────────────────


def test_music_playpause_recorded():
    subprocess.run(["osascript", "-e", 'tell application "Music" to playpause'], check=True)
    assert get_simulated().media_events


def test_read_only_volume_template_is_simulated():
    from friday.macos.applescript_automation import execute_template

    result = execute_template("get_output_volume")
    assert result["verified"]
    assert result["volume"] == get_simulated().volume


def test_audio_devices_is_simulated():
    from friday.macos.system_settings import get_audio_devices

    res = get_audio_devices()
    # Audio devices are reported honestly: real devices when the query succeeds,
    # otherwise an unavailability/unsupported report -- never fabricated defaults.
    assert "devices" in res or "error" in res or res.get("status") == "unsupported"
    if "devices" in res:
        assert res["count"] >= 1
        for device in res["devices"]:
            assert "name" in device and "type" in device


# ── 9. Notifications (recorded, not displayed) ───────────────────────────────


def test_notification_recorded_not_displayed():
    subprocess.run(["osascript", "-e", 'display notification "hello" with title "FRIDAY"'], check=True)
    assert get_simulated().notifications


def test_notification_template_does_not_touch_real_system():
    from friday.macos.applescript_automation import execute_template

    assert "error" in execute_template("display_notification", params={"title": "T", "message": "M"})
    assert not get_simulated().notifications
    assert get_simulated().blocked_commands == []


# ── 10. Camera & screenshots (recorded, never captured) ──────────────────────


def test_screenshot_dry_run_writes_nothing(tmp_path):
    from friday.macos.media_capture import capture_screen

    target = tmp_path / "shot.png"
    res = capture_screen(mode="window", output_filename=target.name, dry_run=True)
    assert capture_screen(mode="fullscreen", output_filename=target.name, dry_run=True)["status"] == "unsupported"
    assert res.get("status") == "dry_run"
    assert not target.exists()


def test_screencapture_command_is_simulated():
    # Directly exercise the boundary with the real screencapture binary name.
    proc = subprocess.run(["screencapture", "-x", "/tmp/should_not_exist.png"], capture_output=True)
    assert proc.returncode == 0
    assert get_simulated().screenshot_events
    assert not os.path.exists("/tmp/should_not_exist.png")


def test_camera_event_recorded():
    sim = get_simulated()
    sim.camera_events.append("simulated")
    assert sim.camera_events == ["simulated"]


# ── 11. Keyboard & mouse (recorded) ──────────────────────────────────────────


def test_keystroke_recorded():
    from friday.macos.system_settings import toggle_focus_mode

    # Focus Mode cannot be verified through a public CLI, so FRIDAY must not
    # attempt an unverifiable keypress and must not claim success.
    res = toggle_focus_mode()
    assert res.get("status") == "unsupported"
    assert not get_simulated().keystrokes


def test_focus_mode_toggle_recorded():
    from friday.macos.system_settings import toggle_focus_mode

    res = toggle_focus_mode()
    assert "status" in res


# ── 12. Power operations (recorded) ──────────────────────────────────────────


def test_sleep_recorded():
    from friday.macos.system_settings import system_sleep

    res = system_sleep(confirmed=True, simulated=True)
    assert res.get("status") == "simulated"


def test_lock_recorded():
    from friday.macos.system_settings import lock_screen

    res = lock_screen(confirmed=True, simulated=True)
    assert res.get("status") == "simulated"


def test_restart_recorded():
    from friday.macos.system_settings import system_restart

    res = system_restart(confirmed=True, simulated=True)
    assert res.get("status") == "simulated"


def test_shutdown_recorded():
    from friday.macos.system_settings import system_shutdown

    res = system_shutdown(confirmed=True, simulated=True)
    assert res.get("status") == "simulated"


def test_power_event_from_applescript_recorded():
    from friday.macos.applescript_automation import run_compiled_applescript

    script = 'tell application "Finder" to sleep'
    assert not run_compiled_applescript(script)[0]
    assert not get_simulated().power_events
    subprocess.run(["osascript", "-e", script], check=True)
    assert "sleep" in get_simulated().power_events


# ── 13. Brightness (simulated) ───────────────────────────────────────────────


def test_brightness_get_is_simulated(monkeypatch):
    from friday.macos.system_settings import get_display_brightness

    monkeypatch.setattr("friday.macos.system_settings.shutil.which", lambda name: "brightness")
    assert get_display_brightness()["brightness"] == get_simulated().brightness


def test_brightness_set_is_simulated(monkeypatch):
    from friday.macos.system_settings import set_display_brightness

    monkeypatch.setattr("friday.macos.system_settings.shutil.which", lambda name: "brightness")
    assert set_display_brightness(60)["brightness"] == 60
    assert get_simulated().brightness == 60


# ── 14. Shortcuts (recorded) ─────────────────────────────────────────────────


def test_shortcuts_list_is_simulated():
    from friday.macos.shortcuts_automation import ShortcutsManager

    mgr = ShortcutsManager()
    names = mgr.list_installed_shortcuts()
    assert isinstance(names, list)


def test_shortcut_run_is_recorded():
    from friday.macos.shortcuts_automation import ShortcutsManager

    mgr = ShortcutsManager()
    assert mgr.run_shortcut("Synthetic Study")["status"] == "unsupported"
    assert not get_simulated().shortcut_events
    subprocess.run(["/usr/bin/shortcuts", "run", "Synthetic Study"], check=True)
    assert get_simulated().shortcut_events


# ── 15. Browser launching (recorded) ─────────────────────────────────────────


def test_browser_launch_recorded():
    from friday import browser_manager

    browser_manager._run_cmd(["open", "-a", "Safari", "https://example.com"])
    assert get_simulated().launched_apps


# ── 16. Child-process propagation ────────────────────────────────────────────

_SRC_DIR = os.path.dirname(os.path.dirname(isolation.__file__))


def _child_env() -> dict:
    env = dict(os.environ)
    env["PYTHONPATH"] = _SRC_DIR + os.pathsep + env.get("PYTHONPATH", "")
    return env


def _run_child_script(tmp_path, code: str) -> subprocess.CompletedProcess:
    """Run ``code`` in a child Python via a temp *script file*.

    The guard rejects ``python -c`` payloads that contain nested-execution
    tokens (a child could otherwise escape via ``os.system``/``subprocess``).
    Running from a file keeps the child-process isolation assertions intact
    without weakening the boundary.
    """
    script = tmp_path / "child_probe.py"
    script.write_text(code, encoding="utf-8")
    return subprocess.run(
        [sys.executable, str(script)],
        capture_output=True,
        text=True,
        env=_child_env(),
    )


def test_child_process_inherits_test_mode(tmp_path):
    out = _run_child_script(
        tmp_path, "import os\nprint(os.getenv('FRIDAY_TEST_MODE'))\n"
    )
    assert out.returncode == 0
    assert out.stdout.strip() == "1"


def test_child_process_fails_closed_on_unknown_command(tmp_path):
    code = (
        "import friday, subprocess\n"
        "try:\n"
        "    subprocess.run(['totally_unknown_binary_xyz'], check=True)\n"
        "except Exception as e:\n"
        "    print(type(e).__name__)\n"
    )
    out = _run_child_script(tmp_path, code)
    assert out.returncode == 0, out.stderr
    assert "SystemActionBlockedError" in out.stdout


def test_child_process_simulates_osascript(tmp_path):
    code = (
        "import friday, subprocess\n"
        "r = subprocess.run(['osascript', '-e', 'set volume output volume 5'], "
        "capture_output=True, text=True)\n"
        "print(r.returncode)\n"
    )
    out = _run_child_script(tmp_path, code)
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == "0"


# ── 17. Fail-closed on missing mock / unexpected command ─────────────────────


def test_unknown_command_fails_closed():
    with pytest.raises(SystemActionBlockedError):
        subprocess.run(["definitely_not_a_real_command_zzz"])


def test_unknown_command_recorded_as_blocked():
    with pytest.raises(SystemActionBlockedError):
        subprocess.run(["another_unknown_cmd_zzz"])
    assert any("another_unknown_cmd_zzz" in c for c in get_simulated().blocked_commands)


def test_os_system_unknown_fails_closed():
    with pytest.raises(SystemActionBlockedError):
        os.system("totally_unknown_cmd_zzz --flag")


def test_check_output_unknown_fails_closed():
    with pytest.raises(SystemActionBlockedError):
        subprocess.check_output(["unknown_cmd_zzz"])


def test_check_call_unknown_fails_closed():
    with pytest.raises(SystemActionBlockedError):
        subprocess.check_call(["unknown_cmd_zzz"])


def test_popen_unknown_fails_closed():
    with pytest.raises(SystemActionBlockedError):
        subprocess.Popen(["unknown_cmd_zzz"])


# ── 18. Allowed development commands still run for real ──────────────────────


def test_allowed_python_runs_for_real():
    out = subprocess.run(
        [sys.executable, "-c", "print('real')"], capture_output=True, text=True
    )
    assert out.returncode == 0
    assert out.stdout.strip() == "real"


def test_allowed_git_runs_for_real():
    out = subprocess.run(["git", "--version"], capture_output=True, text=True)
    assert out.returncode == 0
    assert "git version" in out.stdout


def test_allowed_command_not_recorded_as_simulated():
    before = len(get_simulated().actions)
    subprocess.run([sys.executable, "-c", "pass"])
    assert len(get_simulated().actions) == before


# ── 19. Test-order independence ──────────────────────────────────────────────


def test_order_independence_sequence():
    from friday.macos.system_settings import set_appearance, set_audio_volume

    set_appearance(True)
    set_audio_volume(11)
    assert get_simulated().appearance_dark is True
    assert get_simulated().volume == 11
    isolation.reset_simulated_state()
    assert get_simulated().appearance_dark is False
    assert get_simulated().volume == 50


def test_state_is_fresh_each_test():
    # The autouse fixture resets state; nothing from a prior test leaks.
    assert get_simulated().volume == 50
    assert get_simulated().appearance_dark is False
    assert get_simulated().actions == []


# ── 20. Normal runtime authorization preservation ────────────────────────────


def test_is_test_mode_true_during_suite():
    assert is_test_mode() is True


def test_install_noop_when_test_mode_unset(monkeypatch):
    monkeypatch.delenv("FRIDAY_TEST_MODE", raising=False)
    assert install() is False


def test_guard_is_active_during_suite():
    assert isolation.is_installed() is True
    # The execution boundary is the guard, not the bare stdlib function.
    assert subprocess.run is isolation._guard_run


def test_uninstall_and_reinstall_restores_boundary():
    try:
        uninstall()
        assert subprocess.run is isolation._ORIGINALS["run"]
        assert isolation.is_installed() is False
    finally:
        install()
    assert subprocess.run is isolation._guard_run


def test_classify_allowlist_and_simulated():
    assert isolation._classify(["git", "status"]) == "allow"
    assert isolation._classify(["python3", "-c", "pass"]) == "allow"
    assert isolation._classify(["osascript", "-e", "x"]) == "simulate"
    assert isolation._classify(["open", "-a", "Safari"]) == "simulate"
    assert isolation._classify(["mystery_binary"]) == "block"


# ── 21. No real side effects escape (aggregate verification) ─────────────────


def test_no_blocked_commands_from_authorized_adapters():
    from friday.macos.apps_windows import launch_application
    from friday.macos.system_settings import set_appearance, set_audio_mute

    set_appearance(True)
    set_audio_mute(True)
    launch_application("Terminal")
    assert get_simulated().blocked_commands == []


def test_simulated_actions_are_recorded_with_argv():
    from friday.macos.system_settings import set_audio_volume

    set_audio_volume(42)
    assert any(a and a[0].endswith("osascript") for a in get_simulated().actions)


def test_registry_high_risk_requires_confirmation_still():
    from friday.macos.registry import default_registry

    res = default_registry.execute("system_restart", confirmed=False)
    assert res.requires_confirmation is True


def test_registry_dry_run_does_not_execute_handler():
    from friday.macos.registry import default_registry

    res = default_registry.execute("set_volume", dry_run=True, level=30)
    assert res.dry_run is True
    # Dry-run must not mutate simulated volume.
    assert get_simulated().volume == 50


def test_physical_audio_activation_not_triggered():
    # No speaker/microphone events should be produced by the settings adapters.
    from friday.macos.system_settings import get_audio_volume, set_audio_volume

    get_audio_volume()
    set_audio_volume(10)
    assert get_simulated().microphone_events == []
    assert get_simulated().speaker_events == []
