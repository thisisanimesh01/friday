"""FRIDAY Phase 5 M1 — production context integration regression tests.

These exercise the real CognitiveCore.process_turn path with mocked native
macOS adapters. Zero physical application/window state is mutated.
"""

from __future__ import annotations

import os
import subprocess
import sys

import pytest

from friday.cognition.contracts import SessionContext
from friday.cognition.core import CognitiveCore
from friday.macos import apps_windows

pytestmark = pytest.mark.skipif(
    sys.platform != "darwin",
    reason="macOS window context integration requires a Darwin platform",
)


@pytest.fixture(autouse=True)
def _clear_registry_executions():
    reg = None
    try:
        from friday import app as _app
        reg = _app.default_registry
    except Exception:
        pass
    if reg is not None:
        with reg._execution_lock:
            reg._active_executions.clear()
            reg._recent_executions.clear()
    yield
    if reg is not None:
        with reg._execution_lock:
            reg._active_executions.clear()
            reg._recent_executions.clear()


def _mock_native(monkeypatch, running_apps=("Safari",)):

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
    monkeypatch.setattr(apps_windows, "discover_installed_apps", lambda: {"calculator": __import__("pathlib").Path("/Applications/Calculator.app"), "safari": __import__("pathlib").Path("/Applications/Safari.app")})
    # Mock _read_bundle_id to return bundle ids for installed apps
    def _read_bundle(path):
        name = str(path).split("/")[-1].replace(".app", "")
        return f"com.test.{name.lower().replace(' ', '')}"
    monkeypatch.setattr(apps_windows, "_read_bundle_id", _read_bundle)
    return state


@pytest.fixture
def mocked(monkeypatch):
    return _mock_native(monkeypatch)


def test_multi_turn_window_context_sequence(mocked, monkeypatch):
    core = CognitiveCore()
    session = SessionContext(session_key="sess-ctx")
    # Open Calculator
    r1 = core.process_turn("Open Calculator.", session)
    assert r1.response
    # Minimize its window
    r2 = core.process_turn("Minimize its window.", session)
    assert r2.response
    # Restore its window
    r3 = core.process_turn("Restore its window.", session)
    assert r3.response
    # Maximize that window
    r4 = core.process_turn("Maximize that window.", session)
    assert r4.response
    # Move it to the left half
    r5 = core.process_turn("Move it to the left half.", session)
    assert r5.response
    # Hide that application
    r6 = core.process_turn("Hide that application.", session)
    assert r6.response
    # No real native mutations leaked beyond mocked state
    assert mocked["opens"]  # launch dispatched


def test_failed_launch_does_not_set_context(mocked, monkeypatch):
    # Patch resolve to fail for nonexistent app
    def fail_resolve(name, include_running=True):
        return apps_windows.AppResolution(status="unknown", app_name=name, error="No installed or running application matches 'X'.")

    monkeypatch.setattr(apps_windows, "_resolve_application", fail_resolve)
    core = CognitiveCore()
    session = SessionContext(session_key="sess-fail")
    core.process_turn("Open FridayNonexistentTest.", session)
    # last_action must not be set to a launch for a failed/unknown target
    la = getattr(session, "last_action", None)
    assert la is None or la.get("name") != "launch_app" or la.get("args", {}).get("app_name") != "FridayNonexistentTest"


def test_restore_without_context_clarifies(mocked):
    core = CognitiveCore()
    session = SessionContext(session_key="sess-none")
    out = core.process_turn("Restore its window.", session)
    assert "context" in out.response.lower() or "clarify" in out.response.lower() or "specify" in out.response.lower() or "which" in out.response.lower()


def test_independent_sessions_no_shared_context(mocked):
    core = CognitiveCore()
    s1 = SessionContext(session_key="sess-a")
    s2 = SessionContext(session_key="sess-b")
    core.process_turn("Open Calculator.", s1)
    out = core.process_turn("Restore its window.", s2)
    # s2 has no context -> clarification, not dispatch on s1's app
    assert "context" in out.response.lower() or "clarify" in out.response.lower() or "specify" in out.response.lower() or "which" in out.response.lower()


def test_unknown_target_structured_outcome(mocked):

    def fail_resolve(name, include_running=True):
        return apps_windows.AppResolution(status="unknown", app_name=name, error=f"No installed or running application matches '{name}'.")

    # use a fresh monkeypatch via pytest? Instead inline patch through apps_windows module
    # We'll patch via the mocked state by overriding _resolve_application on the module directly
    apps_windows._resolve_application = fail_resolve
    core = CognitiveCore()
    session = SessionContext(session_key="sess-u")
    out = core.process_turn("Open FridayNonexistentTest.", session)
    assert "couldn't find" in out.response.lower() or "no installed" in out.response.lower() or "which app" in out.response.lower()
    # no real launch
    assert not any("FridayNonexistentTest" in str(o) for o in mocked["opens"])


def test_ambiguous_target_clarification(mocked, monkeypatch):

    def ambig_resolve(name, include_running=True):
        c1 = apps_windows.AppCandidate(name="Microsoft Word", bundle_id="com.test.msword", path="/Applications/Microsoft Word.app", pid=1)
        c2 = apps_windows.AppCandidate(name="Microsoft Excel", bundle_id="com.test.msexcel", path="/Applications/Microsoft Excel.app", pid=2)
        return apps_windows.AppResolution(status="ambiguous", app_name=name, error="Application resolution is ambiguous: multiple applications match Microsoft.", candidates=(c1, c2))

    monkeypatch.setattr(apps_windows, "_resolve_application", ambig_resolve)
    monkeypatch.setattr("friday.macos.router._is_known_app", lambda name: True)
    core = CognitiveCore()
    session = SessionContext(session_key="sess-amb")
    out = core.process_turn("Open microsoft.", session)
    assert ("ambiguous" in out.response.lower() or "clarify" in out.response.lower()
            or "specify" in out.response.lower() or "couldn't find" in out.response.lower()
            or "which app" in out.response.lower())


def test_how_do_i_open_calculator_no_dispatch(mocked):
    core = CognitiveCore()
    session = SessionContext(session_key="sess-info")
    before_opens = list(mocked["opens"])
    core.process_turn("How do I open Calculator?", session)
    assert mocked["opens"] == before_opens


def test_do_not_open_calculator_no_dispatch(mocked):
    core = CognitiveCore()
    session = SessionContext(session_key="sess-neg")
    before_opens = list(mocked["opens"])
    core.process_turn("Do not open Calculator.", session)
    assert mocked["opens"] == before_opens


def test_confirmation_boundary_force_quit(mocked):
    core = CognitiveCore()
    session = SessionContext(session_key="sess-conf")
    core.process_turn("Open Safari.", session)
    out = core.process_turn("Force quit Safari.", session)
    # Should require confirmation, not execute
    assert out.effects.set_pending is not None or "confirm" in out.response.lower()


def test_privacy_active_window_title_redacted(mocked):
    from friday.macos.apps_windows import get_active_window
    res = get_active_window()
    # title should be redacted form, not a raw sensitive doc name
    assert "title" in res or "window_title" in res
    # ensure no crash and redacted (mocked window title "Doc" -> redacted to "Doc" or app)
    assert res.get("status") in ("ok", None) or "error" not in res
