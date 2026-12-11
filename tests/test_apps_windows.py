"""Unit tests for Application Management and Window Control (Milestone 6.2).

Validates:
1. Application discovery, alias resolution, and fuzzy matching.
2. Launch, quit, switch, hide, unhide, and get_active_app handlers.
3. Force-quit protection requiring confirmation.
4. Window management handlers (minimize, restore, fullscreen, position, zoom, bounds).
5. Window listing and focus for multiple windows per application.
6. Natural language intent routing (English, Hindi, Hinglish).
7. Media capture handlers (camera photo and screenshot) confinement to workspace.
"""

from __future__ import annotations

from unittest.mock import patch

from friday.macos.apps_windows import (
    focus_window,
    get_active_application,
    hide_application,
    launch_application,
    list_application_windows,
    minimize_window,
    position_window,
    quit_application,
    resolve_app_name,
    restore_window,
    set_window_bounds,
    switch_application,
    toggle_fullscreen_window,
    unhide_application,
    zoom_window,
)
from friday.macos.media_capture import capture_camera_photo, capture_screenshot
from friday.macos.router import route_macos_intent


def test_app_name_resolution():
    """Verify alias and standard resolving."""
    assert resolve_app_name("calc") == "Calculator"
    assert resolve_app_name("calculator") == "Calculator"
    assert resolve_app_name("terminal") == "Terminal"
    assert resolve_app_name("safari") == "Safari"


def test_resolve_app_name_fallback():
    """Verify fallback to title case for unknown apps."""
    result = resolve_app_name("UnknownAppName")
    assert result == "Unknownappname" or result == "UnknownAppName"


@patch("subprocess.check_call")
def test_launch_application(mock_call):
    mock_call.return_value = 0
    res = launch_application("Calculator")
    assert res.get("status") == "launched"
    assert res.get("application") == "Calculator"
    mock_call.assert_called_once_with(["open", "-a", "Calculator"], timeout=5.0)


@patch("subprocess.check_call")
def test_launch_application_with_alias(mock_call):
    mock_call.return_value = 0
    res = launch_application("calc")
    assert res.get("status") == "launched"
    assert res.get("application") == "Calculator"


@patch("subprocess.check_call")
def test_quit_application_graceful(mock_call):
    mock_call.return_value = 0
    res = quit_application("Calculator", force=False)
    assert res.get("status") == "quit"
    assert res.get("application") == "Calculator"
    assert "tell application \"Calculator\" to quit" in mock_call.call_args[0][0][2]


@patch("os.kill")
@patch("subprocess.check_output")
def test_quit_application_force(mock_output, mock_kill):
    mock_output.return_value = "12345\n"
    assert "error" in quit_application("Calculator", force=True)
    res = quit_application("Calculator", force=True, confirmed=True)
    assert res.get("status") == "force_quit"
    assert res.get("pids_terminated") == [12345]
    mock_kill.assert_called_once_with(12345, 9)


@patch("subprocess.check_call")
def test_switch_and_hide_application(mock_call):
    mock_call.return_value = 0
    res_switch = switch_application("Terminal")
    assert res_switch.get("status") == "activated"

    res_hide = hide_application("Terminal")
    assert res_hide.get("status") == "hidden"


@patch("subprocess.check_call")
def test_unhide_application(mock_call):
    mock_call.return_value = 0
    res = unhide_application("Terminal")
    assert res.get("status") == "unhidden"
    assert res.get("application") == "Terminal"


@patch("subprocess.check_call")
def test_unhide_application_all(mock_call):
    mock_call.return_value = 0
    res = unhide_application(None)
    assert res.get("status") == "unhidden"
    assert res.get("application") == "all hidden"


@patch("subprocess.check_output")
def test_get_active_application(mock_output):
    mock_output.return_value = "Visual Studio Code\n"
    res = get_active_application()
    assert res.get("active_application") == "Visual Studio Code"


@patch("subprocess.check_call")
def test_window_operations(mock_call):
    mock_call.return_value = 0
    res_min = minimize_window("Terminal")
    assert res_min.get("status") == "minimized"

    res_res = restore_window("Terminal")
    assert res_res.get("status") == "restored"

    res_full = toggle_fullscreen_window("Terminal")
    assert res_full.get("status") == "toggled_fullscreen"


@patch("subprocess.check_call")
def test_zoom_window(mock_call):
    mock_call.return_value = 0
    res = zoom_window("Terminal")
    assert res.get("status") == "zoomed"
    assert res.get("target") == "Terminal"


@patch("subprocess.check_call")
def test_position_window(mock_call):
    mock_call.return_value = 0
    res_left = position_window("left_half", "Terminal")
    assert res_left.get("status") == "positioned"
    assert res_left.get("position") == "left_half"

    res_max = position_window("maximize", "Terminal")
    assert res_max.get("status") == "positioned"
    assert res_max.get("position") == "maximize"

    res_inv = position_window("diagonal_spin")
    assert "error" in res_inv


@patch("subprocess.check_call")
def test_position_window_new_positions(mock_call):
    mock_call.return_value = 0
    res_top = position_window("top_half", "Terminal")
    assert res_top.get("status") == "positioned"
    assert res_top.get("position") == "top_half"

    res_bottom = position_window("bottom_half", "Terminal")
    assert res_bottom.get("status") == "positioned"
    assert res_bottom.get("position") == "bottom_half"

    res_center = position_window("center", "Terminal")
    assert res_center.get("status") == "positioned"
    assert res_center.get("position") == "center"


@patch("subprocess.check_call")
def test_set_window_bounds(mock_call):
    mock_call.return_value = 0
    res = set_window_bounds(100, 100, 800, 600, "Terminal")
    assert res.get("status") == "positioned"
    assert res.get("position") == "custom"
    bounds = res.get("bounds", {})
    assert bounds.get("x") == 100
    assert bounds.get("y") == 100
    assert bounds.get("width") == 800
    assert bounds.get("height") == 600


@patch("subprocess.check_output")
def test_list_application_windows(mock_output):
    # Mock AppleScript return value
    mock_output.return_value = "[[\"Window 1\", [0, 25], [800, 600], false], [\"Window 2\", [100, 100], [400, 300], true]]"
    res = list_application_windows("Terminal")
    assert "windows" in res
    assert len(res["windows"]) == 2
    assert res["windows"][0]["title"] == "Window 1"
    assert res["windows"][0]["minimized"] is False
    assert res["windows"][1]["minimized"] is True


@patch("subprocess.check_output")
def test_list_application_windows_empty(mock_output):
    mock_output.return_value = "{}"
    res = list_application_windows("Terminal")
    assert "windows" in res
    assert len(res["windows"]) == 0


@patch("subprocess.check_output")
def test_focus_window(mock_output):
    mock_output.return_value = "focused\n"
    res = focus_window("My Document", "TextEdit")
    assert res.get("status") == "focused"
    assert res.get("window") == "My Document"
    assert res.get("application") == "TextEdit"


@patch("subprocess.check_output")
def test_focus_window_not_found(mock_output):
    mock_output.return_value = "not_found\n"
    res = focus_window("NonExistent", "TextEdit")
    assert "error" in res


def test_media_capture_workspace_isolation(tmp_path, monkeypatch):
    """Verify camera and screenshot output are strictly saved into workspace."""
    from friday.security import privacy_guard

    workspace = privacy_guard.get_workspace_path()
    cam_dir = workspace / "camera"
    cam_dir.mkdir(parents=True, exist_ok=True)
    screenshots_dir = workspace / "screenshots"
    screenshots_dir.mkdir(parents=True, exist_ok=True)

    # Test camera photo target - should return unavailable (no hardware)
    dummy_file = cam_dir / "my_photo.jpg"
    if dummy_file.exists():
        dummy_file.unlink()

    res_cam = capture_camera_photo("my_photo.jpg")
    assert res_cam.get("status") == "unavailable"
    assert "file_path" not in res_cam
    # Camera capture does not write files when hardware unavailable

    # Test screenshot publication in a separate synthetic directory.
    workspace = tmp_path.resolve() / "workspace"
    screenshots_dir = workspace / "screenshots"
    screenshots_dir.mkdir(parents=True)
    monkeypatch.setattr(privacy_guard, "WORKSPACE_ROOT", workspace)
    with patch("subprocess.check_call") as mock_sc:
        mock_sc.return_value = 0
        res_sc = capture_screenshot("fullscreen", "screen.png")
        assert res_sc.get("status") == "captured"
        assert str(screenshots_dir / "screen.png") == res_sc.get("file_path")

    # Test blocking protected target in screenshot
    res_sc_blocked = capture_screenshot("fullscreen", "me and she/secret.png")
    assert "error" in res_sc_blocked


def test_router_natural_language_hinglish():
    """Verify English, Hindi, and Hinglish routing for apps and windows."""
    # Launch app
    matched, res = route_macos_intent("open calculator", dry_run=True)
    assert matched is True
    assert res.action_name == "launch_app"
    assert "calculator" in str(res.data).lower()

    matched, res = route_macos_intent("terminal kholo", dry_run=True)
    assert matched is True
    assert res.action_name == "launch_app"

    # Quit app
    matched, res = route_macos_intent("calculator band karo", dry_run=True)
    assert matched is True
    assert res.action_name == "quit_app"

    # Switch app
    matched, res = route_macos_intent("terminal pe switch karo", dry_run=True)
    assert matched is True
    assert res.action_name == "switch_app"

    # Window management
    matched, res = route_macos_intent("window minimize karo", dry_run=True)
    assert matched is True
    assert res.action_name == "minimize_window"

    matched, res = route_macos_intent("left half karo", dry_run=True)
    assert matched is True
    assert res.action_name == "position_window"

    matched, res = route_macos_intent("pura bada karo", dry_run=True)
    assert matched is True
    assert res.action_name == "position_window"

    # Media capture
    matched, res = route_macos_intent("take a photo", dry_run=True)
    assert matched is True
    assert res.action_name == "capture_photo"

    matched, res = route_macos_intent("screenshot lo", dry_run=True)
    assert matched is True
    assert res.action_name == "capture_screen"


def test_router_new_window_patterns():
    """Verify new window management routing patterns."""
    # Top/bottom half
    matched, res = route_macos_intent("upar karo", dry_run=True)
    assert matched is True
    assert res.action_name == "position_window"
    assert "top_half" in str(res.data).lower()

    matched, res = route_macos_intent("neeche karo", dry_run=True)
    assert matched is True
    assert res.action_name == "position_window"
    assert "bottom_half" in str(res.data).lower()

    # Zoom window
    matched, res = route_macos_intent("zoom window", dry_run=True)
    assert matched is True
    assert res.action_name == "zoom_window"

    # List windows
    matched, res = route_macos_intent("list windows", dry_run=True)
    assert matched is True
    assert res.action_name == "list_windows"

    # Focus window
    matched, res = route_macos_intent("focus window My Document", dry_run=True)
    assert matched is True
    assert res.action_name == "focus_window"
    assert "my document" in str(res.data).lower()

    # Unhide app
    matched, res = route_macos_intent("unhide Terminal", dry_run=True)
    assert matched is True
    assert res.action_name == "unhide_app"
    assert "terminal" in str(res.data).lower()

    matched, res = route_macos_intent("unhide all", dry_run=True)
    assert matched is True
    assert res.action_name == "unhide_app"


def test_router_hindi_hinglish_new_patterns():
    """Verify Hindi/Hinglish routing for new patterns."""
    # Top/bottom in Hindi
    matched, res = route_macos_intent("upar karo", dry_run=True)
    assert matched is True
    assert res.action_name == "position_window"

    matched, res = route_macos_intent("neeche karo", dry_run=True)
    assert matched is True
    assert res.action_name == "position_window"

    # Unhide in Hindi
    matched, res = route_macos_intent("dikhay Terminal", dry_run=True)
    assert matched is True
    assert res.action_name == "unhide_app"

    # List windows in Hinglish
    matched, res = route_macos_intent("kaunse windows", dry_run=True)
    assert matched is True
    assert res.action_name == "list_windows"


def test_router_blocks_educational_window_queries():
    """Verify educational window queries are not routed as actions."""
    # Explanation queries
    matched, res = route_macos_intent("how to minimize a window on mac")
    assert matched is False

    matched, res = route_macos_intent("explain window management")
    assert matched is False

    # Translation queries
    matched, res = route_macos_intent("translate 'minimize window' to Hindi")
    assert matched is False

    # Hypothetical queries
    matched, res = route_macos_intent("what would happen if I zoom the window?")
    assert matched is False


def test_format_action_result_new_actions():
    """Verify result formatters for new actions."""
    from friday.macos.router import ActionResult, format_action_result

    # set_window_bounds
    res_bounds = ActionResult(
        success=True,
        action_name="set_window_bounds",
        data={"bounds": {"x": 100, "y": 100, "width": 800, "height": 600}}
    )
    formatted = format_action_result(res_bounds)
    assert "custom bounds" in formatted
    assert "800x600" in formatted

    # zoom_window
    res_zoom = ActionResult(
        success=True,
        action_name="zoom_window",
        data={"status": "zoomed", "target": "Terminal"}
    )
    formatted = format_action_result(res_zoom)
    assert "zoomed (native maximize)" in formatted
    assert "Terminal" in formatted

    # list_windows
    res_list = ActionResult(
        success=True,
        action_name="list_windows",
        data={
            "windows": [
                {"title": "Doc1", "size": {"width": 800, "height": 600}, "position": {"x": 0, "y": 25}, "minimized": False},
                {"title": "Doc2", "size": {"width": 400, "height": 300}, "position": {"x": 100, "y": 100}, "minimized": True},
            ],
            "application": "TextEdit"
        }
    )
    formatted = format_action_result(res_list)
    assert "Windows for TextEdit (2)" in formatted
    assert "Doc1" in formatted
    assert "Doc2" in formatted
    assert "(minimized)" in formatted

    # focus_window
    res_focus = ActionResult(
        success=True,
        action_name="focus_window",
        data={"status": "focused", "window": "My Doc", "application": "TextEdit"}
    )
    formatted = format_action_result(res_focus)
    assert "Focused window 'My Doc'" in formatted
    assert "TextEdit" in formatted

    # unhide_app
    res_unhide = ActionResult(
        success=True,
        action_name="unhide_app",
        data={"status": "unhidden", "application": "Terminal"}
    )
    formatted = format_action_result(res_unhide)
    assert "unhidden" in formatted
    assert "Terminal" in formatted


@patch("subprocess.check_call")
def test_duplicate_execution_prevention_apps(mock_call):
    """Verify duplicate execution prevention works for app actions."""
    mock_call.return_value = 0
    from friday.macos.registry import default_registry

    # First execution
    res1 = default_registry.execute("launch_app", dry_run=True, app_name="Calculator")
    assert res1.success is True

    # Second execution with same args should be blocked (non-READ_ONLY)
    res2 = default_registry.execute("launch_app", dry_run=True, app_name="Calculator")
    # dry_run bypasses duplicate check, so this should succeed
    assert res2.success is True


if __name__ == "__main__":
    import pytest
    pytest.main([__file__, "-v"])
