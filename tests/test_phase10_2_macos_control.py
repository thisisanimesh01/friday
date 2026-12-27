"""Phase 10.2 — Advanced Application, Window and System Control tests.

All tests run under FRIDAY_TEST_MODE=1 with mocked macOS adapters and providers.
Zero physical macOS actions, captures, or external requests occur.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest

from friday.cognition.contracts import SessionContext
from friday.cognition.core import CognitiveCore
from friday.macos import apps_windows
from friday.macos.registry import ActionResult, RiskTier, default_registry
from friday.macos.router import format_action_result, route_macos_intent


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS app/window control requires a Darwin platform")
def test_app_aliases_and_ambiguous_app_clarification(monkeypatch):
    assert apps_windows.resolve_app_name("vs code") == "Visual Studio Code"
    assert apps_windows.resolve_app_name("activity monitor") == "Activity Monitor"

    monkeypatch.setattr(
        apps_windows,
        "discover_installed_apps",
        lambda: {
            "microsoft word": Path("/Applications/Microsoft Word.app"),
            "microsoft excel": Path("/Applications/Microsoft Excel.app"),
        },
    )
    res = apps_windows.launch_application("microsoft")
    assert "error" in res
    assert "ambiguous" in res["error"].lower()


def test_applescript_string_escaping_and_accessibility_check():
    escaped = apps_windows._escape_applescript_string('Safari"; do shell script "id\n')
    assert '"' not in escaped and "\\" not in escaped and "\n" not in escaped

    acc = default_registry.execute("check_accessibility")
    assert acc.success
    assert isinstance(acc.data["authorized"], bool)
    assert acc.data["status"] in ("available", "unavailable")
    assert acc.data["authorized"] is (acc.data["status"] == "available")


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS app/window control requires a Darwin platform")
def test_force_quit_requires_confirmation_and_graceful_quit_protects_unsaved(monkeypatch):
    res_force = apps_windows.quit_application("Calculator", force=True, confirmed=False)
    assert "error" in res_force
    assert "confirmation" in res_force["error"].lower()

    def failing_quit(script, params=(), **kwargs):
        if "to quit" in script:
            return "", "User canceled - unsaved changes", 1
        return "true\n", "", 0

    monkeypatch.setattr(apps_windows, "_applescript", failing_quit)
    monkeypatch.setattr(
        apps_windows,
        "_probe_process",
        lambda name: {"application": name, "pid": 4242, "windows": [], "state": "normal"},
    )
    res_unsaved = apps_windows.quit_application("TextEdit", force=False)
    assert "error" in res_unsaved
    assert "unsaved" in res_unsaved["error"].lower()


@pytest.mark.parametrize(
    ("utterance", "expected_action", "expected_args"),
    [
        ("Is Calculator running?", "is_app_running", {"app_name": "Calculator"}),
        ("What application am I currently using?", "get_active_app", {}),
        ("Bring VS Code to the front.", "switch_app", {"app_name": "VS Code"}),
        ("Maximize the current window.", "position_window", {"position": "maximize"}),
        ("Move Calculator to the center.", "position_window", {"position": "center", "app_name": "Calculator"}),
        ("Minimize this application.", "minimize_window", {}),
        ("Restore the previous window.", "restore_window", {}),
        ("Increase the volume by 10 percent.", "adjust_volume", {"delta": 10}),
        ("Set brightness to 60 percent.", "set_brightness", {"level": 60}),
        ("Enable dark appearance.", "set_appearance", {"dark_mode": True}),
        ("How much RAM am I using?", "get_hardware_metrics", {}),
        ("What is my current battery level?", "get_battery", {}),
        ("Is my Mac overheating?", "get_thermal", {}),
    ],
)
def test_phase10_2_natural_language_commands(monkeypatch, utterance, expected_action, expected_args):
    dispatched: list[tuple[str, dict[str, Any]]] = []

    def fake_execute(name, dry_run=False, confirmed=False, **kwargs):
        dispatched.append((name, kwargs))
        return ActionResult(success=True, data={"verified": True}, action_name=name, dry_run=dry_run)

    monkeypatch.setattr(default_registry, "execute", fake_execute)
    matched, result = route_macos_intent(utterance, dry_run=True)
    assert matched is True
    assert result is not None and result.success
    assert dispatched == [(expected_action, expected_args)]


def test_multi_app_open_and_split_screen_arrangements(monkeypatch):
    calls: list[tuple[str, dict[str, Any]]] = []

    def fake_execute(name, dry_run=False, confirmed=False, **kwargs):
        calls.append((name, dict(kwargs)))
        return ActionResult(success=True, data={"verified": True}, action_name=name, dry_run=dry_run)

    monkeypatch.setattr(default_registry, "execute", fake_execute)

    m1, r1 = route_macos_intent("Open Safari and Visual Studio Code.", dry_run=True)
    assert m1 and r1 is not None and r1.success
    assert r1.action_name == "multi_launch_app"
    assert calls == [
        ("launch_app", {"app_name": "Safari"}),
        ("launch_app", {"app_name": "Visual Studio Code"}),
    ]

    calls.clear()
    m2, r2 = route_macos_intent("Put Safari on the left and VS Code on the right.", dry_run=True)
    assert m2 and r2 is not None and r2.success
    assert r2.action_name == "split_windows"
    assert calls == [
        ("position_window", {"position": "left_half", "app_name": "Safari"}),
        ("position_window", {"position": "right_half", "app_name": "VS Code"}),
    ]
    assert "Safari" in format_action_result(r2) and "VS Code" in format_action_result(r2)


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS app/window control requires a Darwin platform")
def test_multi_display_window_positioning_and_validation(monkeypatch):
    from friday.macos import apps_windows, media_capture

    monkeypatch.setattr(
        media_capture,
        "discover_displays",
        lambda: [
            {"index": 1, "x": 0, "y": 0, "width": 1440, "height": 900},
            {"index": 2, "x": 1440, "y": 0, "width": 1920, "height": 1080},
        ],
    )
    displays = [
        {"index": 1, "x": 0, "y": 0, "width": 1440, "height": 900},
        {"index": 2, "x": 1440, "y": 0, "width": 1920, "height": 1080},
    ]
    monkeypatch.setattr(
        apps_windows,
        "_display_bounds",
        lambda display_index: (
            (dict(displays[display_index - 1]), None)
            if 1 <= display_index <= len(displays)
            else (None, f"Display {display_index} was not found.")
        ),
    )
    candidate = apps_windows.AppCandidate(name="Safari", bundle_id="com.apple.Safari", path="/Applications/Safari.app")
    monkeypatch.setattr(apps_windows, "_resolve_target", lambda name: (candidate, None))
    window = {
        "window_id": 1,
        "index": 1,
        "title": "Doc",
        "position": {"x": 0, "y": 0},
        "size": {"width": 800, "height": 600},
        "minimized": False,
        "fullscreen": False,
        "visible": True,
        "state": "normal",
    }
    monkeypatch.setattr(apps_windows, "_window_records", lambda app, **_kwargs: {"application": app, "pid": 1, "windows": [window], "state": "running"})
    applied: dict[str, int] = {}

    def _action(candidate_, window_, action, **kwargs):
        applied.update(kwargs)
        return {"status": "ok", "action": action}

    def _refresh(candidate_, window_):
        return dict(
            window,
            position={"x": applied["x"], "y": applied["y"]},
            size={"width": applied["width"], "height": applied["height"]},
        )

    monkeypatch.setattr(apps_windows, "_window_action", _action)
    monkeypatch.setattr(apps_windows, "_refresh_window", _refresh)

    ok = apps_windows.position_window("left_half", display_index=2)
    assert ok["status"] == "positioned"
    assert ok["verified"] is True
    # Safe-rect insets leave a small margin, but the target must still be the
    # left half of display 2 (origin 1440, width 1920), not display 1.
    assert 1440 <= ok["bounds"]["x"] < 1440 + 1920
    assert ok["bounds"]["width"] <= 960
    assert 0 < ok["bounds"]["height"] <= 1080

    bad = apps_windows.position_window("left_half", display_index=5)
    assert "error" in bad and "not found" in bad["error"].lower()


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS app/window control requires a Darwin platform")
def test_active_window_and_running_checks(monkeypatch):
    from friday.macos import apps_windows

    WINDOW = {
        "window_id": 1,
        "index": 1,
        "title": "Example Page",
        "position": {"x": 100, "y": 50},
        "size": {"width": 1200, "height": 800},
        "minimized": False,
        "fullscreen": False,
        "visible": True,
        "frontmost": True,
        "state": "normal",
    }
    monkeypatch.setattr(
        apps_windows,
        "_frontmost_record",
        lambda: (
            {"name": "Safari", "bundle_id": "com.apple.Safari", "pid": 99, "visible": True, "frontmost": True},
            None,
        ),
    )
    monkeypatch.setattr(
        apps_windows,
        "_window_records",
        lambda app, **_kwargs: {
            "application": app,
            "pid": 99,
            "windows": [
                dict(
                    WINDOW,
                    title="Example Page",
                    position={"x": 100, "y": 50},
                    size={"width": 1200, "height": 800},
                    minimized=False,
                    fullscreen=False,
                    visible=True,
                    frontmost=True,
                )
            ],
            "state": "running",
        },
    )
    monkeypatch.setattr(
        apps_windows,
        "_probe_process",
        lambda name: {"application": name, "bundle_id": None, "pid": 1, "visible": True, "frontmost": False},
    )
    running = default_registry.execute("is_app_running", app_name="Calculator")
    assert running.success and running.data["running"] is True
    assert "currently running" in format_action_result(running)

    win = default_registry.execute("get_active_window")
    assert win.success
    assert win.data["application"] == "Safari"
    assert win.data["size"] == {"width": 1200, "height": 800}
    assert "Safari" in format_action_result(win)


def test_invalid_system_levels_rejected():
    assert not default_registry.execute("set_volume", level=150).success
    assert not default_registry.execute("set_brightness", level=-5).success


def test_contextual_followup_correction_and_token_arg_binding(monkeypatch):
    clock = [500.0]
    core = CognitiveCore(clock=lambda: clock[0])
    session = SessionContext(session_key="sess-alpha")
    calls: list[tuple[str, bool, dict[str, Any]]] = []

    from friday import app as _app

    def fake_execute(name, dry_run=False, confirmed=False, **kwargs):
        calls.append((name, confirmed, dict(kwargs)))
        if name == "quit_app" and not confirmed:
            return ActionResult(
                success=False,
                requires_confirmation=True,
                confirmation_prompt="Confirm closing Safari.",
                confirmation_args=dict(kwargs),
                action_name=name,
                risk=RiskTier.HIGH.value,
            )
        if name == "launch_app":
            return ActionResult(
                success=True,
                data={"status": "launched", "application": kwargs["app_name"], "verified": True},
                action_name=name,
            )
        return ActionResult(success=True, data={"status": "success", "volume": 50}, action_name=name)

    monkeypatch.setattr(_app.default_registry, "execute", fake_execute)

    # Turn 1: Set volume -> Turn 2: Conversational relative follow-up
    core.process_turn("Set the volume to 40 percent.", session)
    core.process_turn("Actually, increase it by another 10 percent.", session)
    assert calls == [
        ("set_volume", False, {"level": 40}),
        ("adjust_volume", False, {"delta": 10}),
    ]

    # Turn 3: Open Safari -> Turn 4: "Force quit Safari." -> Turn 5: tampered args & wrong session rejected
    calls.clear()
    core.process_turn("Open Safari.", session)
    out_close = core.process_turn("Force quit Safari.", session)
    pending = out_close.effects.set_pending
    assert pending is not None
    assert pending["target"] == "Safari"
    assert pending["arg_digest"]

    # Tampered argument digest must fail closed
    tampered_session = SessionContext(
        session_key="sess-alpha",
        pending_action={**pending, "args": {"app_name": "Terminal"}},
    )
    out_tampered = core.process_turn("yes", tampered_session)
    assert "cancelled or confirmation expired" in out_tampered.response.lower()

    # Wrong session_key must fail closed
    other_session = SessionContext(session_key="sess-beta", pending_action=dict(pending))
    out_other = core.process_turn("yes", other_session)
    assert "cancelled or confirmation expired" in out_other.response.lower()
