"""Regression tests for Application Management and Window Control (Phase 5 M1).

All native macOS calls are mocked.  Zero physical applications are launched,
activated, hidden, or quit, and no real window state is mutated.
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from friday.macos.apps_windows import (
    APP_ALIASES,
    BUNDLE_ID_ALIASES,
    WORKFLOW_APP_BUNDLES,
    _bundle_running,
    _list_windows_script,
    _parse_window_records,
    _probe_process,
    _window_action,
    _window_records,
    check_accessibility_permission,
    focus_window,
    hide_application,
    is_application_running,
    launch_application,
    list_application_windows,
    minimize_window,
    position_window,
    quit_application,
    resolve_app_name,
    resolve_application,
    restore_window,
    set_fullscreen_window,
    set_window_bounds,
    switch_application,
    zoom_window,
)

pytestmark = pytest.mark.skipif(
    sys.platform != "darwin",
    reason="macOS application/window control requires a Darwin platform",
)


class _Native:
    """Fake native layer consuming osascript/open responses in call order."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, list[Any], float]] = []
        self.queue: list[tuple[str, str, int]] = []
        self.open_calls: list[list[str]] = []

    def enqueue(self, out: str, err: str = "", code: int = 0) -> None:
        self.queue.append((out, err, code))

    def applescript(self, script: str, params=(), *, timeout: float = 6.0):
        self.calls.append((script, list(params), timeout))
        if self.queue:
            return self.queue.pop(0)
        if "whose bundle identifier is" in script or "whose name is" in script:
            return ("false", "", 0)
        return ("", "", 0)

    def run_open(self, command: list[str]):
        self.open_calls.append(list(command))
        return SimpleNamespace(returncode=0, stdout="", stderr="")


@pytest.fixture
def native(monkeypatch):
    n = _Native()
    monkeypatch.setattr("friday.macos.apps_windows._applescript", n.applescript)
    monkeypatch.setattr("friday.macos.apps_windows.subprocess.run", lambda *a, **k: n.run_open(a[0]))
    monkeypatch.setattr(
        "friday.macos.apps_windows._wait_until",
        lambda predicate, *, timeout=6.0: bool(predicate()),
    )
    return n


def _installed(monkeypatch, name: str, bundle: str, path: str = "/Applications/X.app"):
    monkeypatch.setattr(
        "friday.macos.apps_windows.discover_installed_apps",
        lambda: {name.casefold(): Path(path)},
    )
    monkeypatch.setattr(
        "friday.macos.apps_windows._read_bundle_id",
        lambda p: bundle,
    )


# ── Discovery / resolution ─────────────────────────────────────────────────


def test_resolve_alias_and_installed(native, monkeypatch):
    _installed(monkeypatch, "Calculator", "com.apple.calculator", "/Applications/Calculator.app")
    assert resolve_app_name("calc") == "Calculator"
    assert resolve_app_name("calculator") == "Calculator"
    assert resolve_app_name("VISUAL STUDIO CODE") == "Visual Studio Code"
    r = resolve_application("Calculator")
    assert r.status == "resolved"
    assert r.app_name == "Calculator"
    assert r.bundle_id == "com.apple.calculator"


def test_resolve_unknown_is_truthful_error(native):
    r = resolve_application("NoSuchAppXyzzy")
    assert r.status == "unknown"
    assert r.error and "No installed or running application" in r.error
    assert resolve_app_name("NoSuchAppXyzzy") is None
    from friday.macos.apps_windows import find_matching_apps

    assert find_matching_apps("NoSuchAppXyzzy") == []


def test_resolve_ambiguous_requests_clarification(native, monkeypatch):
    monkeypatch.setattr(
        "friday.macos.apps_windows.discover_installed_apps",
        lambda: {
            "microsoft word": Path("/Applications/Microsoft Word.app"),
            "microsoft excel": Path("/Applications/Microsoft Excel.app"),
        },
    )
    r = resolve_application("microsoft")
    assert r.status == "ambiguous"
    assert "ambiguous" in r.error.lower()
    assert "multiple applications match" in r.error.lower()
    assert launch_application("microsoft")["status"] == "clarify"


def test_case_insensitive_and_aliases(native, monkeypatch):
    _installed(monkeypatch, "Visual Studio Code", "com.microsoft.VSCode", "/Applications/Visual Studio Code.app")
    assert resolve_app_name("vscode") == "Visual Studio Code"
    assert resolve_app_name("vs code") == "Visual Studio Code"
    assert resolve_app_name("visual studio code") == "Visual Studio Code"


def test_bundle_identifier_resolution(native, monkeypatch):
    _installed(monkeypatch, "Safari", "com.apple.Safari", "/Applications/Safari.app")
    r = resolve_application("com.apple.Safari")
    assert r.status == "resolved"
    assert r.app_name == "Safari"
    assert r.bundle_id == "com.apple.Safari"


def test_installed_and_running_calculator_reconcile_by_bundle(native, monkeypatch):
    _installed(monkeypatch, "Calculator", "com.apple.calculator", "/Applications/Calculator.app")
    monkeypatch.setattr(
        "friday.macos.apps_windows._discover_running_records",
        lambda: ([{
            "name": "Calculator",
            "process_name": "Calculator",
            "bundle_id": "com.apple.calculator",
            "pid": 4242,
            "visible": False,
            "frontmost": False,
        }], None),
    )
    r = resolve_application("Calculator")
    assert r.status == "resolved"
    assert r.app_name == "Calculator"
    assert r.bundle_id == "com.apple.calculator"
    assert r.path == "/Applications/Calculator.app"
    assert r.candidates[0].pid == 4242
    assert r.candidates[0].visible is False
    assert r.candidates[0].source == "installed_running"


def test_distinct_same_name_installations_remain_ambiguous(native, monkeypatch):
    from friday.macos.apps_windows import AppCandidate, _finalize_candidates

    r = _finalize_candidates(
        (
            AppCandidate(name="Productivity", bundle_id="com.example.productivity", path="/Applications/Productivity.app", source="installed"),
            AppCandidate(name="Productivity", bundle_id="com.example.productivity", path="/Applications/Admin/Productivity.app", source="installed"),
            AppCandidate(name="Productivity", bundle_id="com.example.productivity", pid=100, source="running"),
        ),
        "Productivity",
    )
    assert r.status == "ambiguous"


def test_probe_native_failure_is_unavailable_not_not_running(native):
    from friday.macos import apps_windows

    native.enqueue("", "Application is not authorized to control System Events (-1743).", 1)
    probe = apps_windows._probe_process("Calculator")
    assert probe is not None
    assert probe["verified"] is False
    assert probe["running"] is None
    assert probe["state"] == "permission_denied"


def test_probe_malformed_response_is_unavailable(native):
    from friday.macos import apps_windows

    native.enqueue("malformed-response", "", 0)
    probe = apps_windows._probe_process("Calculator")
    assert probe is not None
    assert probe["verified"] is False
    assert probe["running"] is None
    assert probe["state"] == "enumeration_failed"


@pytest.mark.parametrize("error_number", [-1719, -1728])
def test_process_lookup_native_errors_are_not_absence(native, error_number):
    native.enqueue("", f"System Events lookup failed ({error_number}).", 1)

    probe = _probe_process("TextEdit")

    assert probe is not None
    assert probe["state"] == "enumeration_failed"
    assert probe["running"] is None
    assert probe["verified"] is False


def test_is_running_permission_error_is_not_false_negative(native, monkeypatch):
    _installed(monkeypatch, "Calculator", "com.apple.calculator", "/Applications/Calculator.app")
    monkeypatch.setattr(
        "friday.macos.apps_windows._discover_running_records",
        lambda: ([], "Permission denied while inspecting running applications."),
    )
    monkeypatch.setattr(
        "friday.macos.apps_windows._probe_process",
        lambda name: {
            "application": name,
            "state": "permission_denied",
            "running": None,
            "verified": False,
            "error": "Permission denied.",
        },
    )
    res = is_application_running("Calculator")
    assert res["verified"] is False
    assert res["running"] is None


# ── Lifecycle ──────────────────────────────────────────────────────────────


def _mock_lifecycle(monkeypatch, running: bool = False, bundle: str = "com.apple.calculator", pid: int = 1234):
    state = {"running": running}

    def probe(name):
        if state["running"]:
            return {"application": "Calculator", "bundle_id": bundle, "pid": pid, "visible": True, "frontmost": True}
        return None

    def bundle_running(bid):
        return state["running"]

    monkeypatch.setattr("friday.macos.apps_windows._probe_process", probe)
    monkeypatch.setattr("friday.macos.apps_windows._bundle_running", bundle_running)
    return state


def test_launch_installed_application_verified(native, monkeypatch):
    _installed(monkeypatch, "Calculator", "com.apple.calculator", "/Applications/Calculator.app")
    state = _mock_lifecycle(monkeypatch, running=False)
    # Not running after launch -> unverified, never falsely reported as launched.
    res = launch_application("Calculator")
    assert res["status"] == "unverified"
    assert res["verified"] is False
    assert len(native.open_calls) == 1
    # Now running -> activate, no duplicate launch.
    state["running"] = True
    res = launch_application("Calculator")
    assert res["status"] == "already_running"
    assert res["verified"] is True
    assert res["application"] == "Calculator"
    assert res["bundle_id"] == "com.apple.calculator"
    assert any("-b" in cmd for cmd in native.open_calls)


def test_launch_already_running_no_duplicate(native, monkeypatch):
    _installed(monkeypatch, "Safari", "com.apple.Safari", "/Applications/Safari.app")
    _mock_lifecycle(monkeypatch, bundle="com.apple.Safari", running=True)
    res = launch_application("Safari")
    assert res["status"] == "already_running"
    assert res["verified"] is True
    assert res["application"] == "Safari"
    assert res["bundle_id"] == "com.apple.Safari"
    assert len(native.open_calls) == 1


def test_launch_does_not_dispatch_when_native_running_check_fails(native, monkeypatch):
    _installed(monkeypatch, "Calculator", "com.apple.calculator", "/Applications/Calculator.app")
    monkeypatch.setattr("friday.macos.apps_windows._bundle_running", lambda _bundle: None)
    monkeypatch.setattr(
        "friday.macos.apps_windows._probe_process",
        lambda name: {
            "application": name,
            "state": "enumeration_failed",
            "running": None,
            "verified": False,
            "error": "Native process lookup failed (-1719).",
        },
    )

    result = launch_application("Calculator")

    assert result["status"] == "enumeration_failed"
    assert result["verified"] is False
    assert native.open_calls == []


def test_bundle_running_script_is_fixed_and_parameterized(native):
    native.enqueue("true")

    assert _bundle_running("com.apple.calculator") is True

    script, params, _ = native.calls[-1]
    assert "com.apple.calculator" not in script
    assert params == ["com.apple.calculator"]


def test_launch_unknown_refused(native):
    res = launch_application("NoSuchAppXyzzy")
    assert res["status"] == "error"
    assert res["verified"] is False


def test_launch_ambiguous_refused(native, monkeypatch):
    monkeypatch.setattr(
        "friday.macos.apps_windows.discover_installed_apps",
        lambda: {
            "microsoft word": Path("/Applications/Microsoft Word.app"),
            "microsoft excel": Path("/Applications/Microsoft Excel.app"),
        },
    )
    res = launch_application("microsoft")
    assert res["status"] == "clarify"
    assert res["verified"] is False


def test_is_application_running_truthful(native, monkeypatch):
    _installed(monkeypatch, "TextEdit", "com.apple.TextEdit", "/Applications/TextEdit.app")
    state = _mock_lifecycle(monkeypatch, bundle="com.apple.TextEdit", running=True)
    res = is_application_running("TextEdit")
    assert res["running"] is True
    assert res["verified"] is True

    state["running"] = False
    res = is_application_running("TextEdit")
    assert res["running"] is False
    assert res["verified"] is True


def test_quit_graceful_preserves_unsaved(native, monkeypatch):
    _installed(monkeypatch, "TextEdit", "com.apple.TextEdit", "/Applications/TextEdit.app")
    _mock_lifecycle(monkeypatch, bundle="com.apple.TextEdit", running=True)
    monkeypatch.setattr(
        "friday.macos.apps_windows._applescript",
        lambda script, params=(), *, timeout=6.0: ("", "", 0),
    )
    # The app remains running after the quit request (unsaved-work dialog).
    res = quit_application("TextEdit", force=False)
    assert res["status"] == "quit_uncertain"
    assert res["verified"] is False
    assert "unsaved" in (res.get("error") or "").lower()


def test_quit_graceful_success(native, monkeypatch):
    _installed(monkeypatch, "Calculator", "com.apple.calculator", "/Applications/Calculator.app")
    state = _mock_lifecycle(monkeypatch, bundle="com.apple.calculator", running=True)

    def applescript(script, params=(), *, timeout=6.0):
        if "to quit" in script:
            state["running"] = False
        return ("", "", 0)

    monkeypatch.setattr("friday.macos.apps_windows._applescript", applescript)
    res = quit_application("Calculator", force=False)
    assert res["status"] == "quit"
    assert res["verified"] is True


def test_quit_force_requires_confirmation(native):
    res = quit_application("Calculator", force=True, confirmed=False)
    assert res["status"] == "confirmation_required"
    assert res["verified"] is False
    assert "confirmation" in (res.get("error") or "").lower()


def test_quit_force_protects_essential_processes(native, monkeypatch):
    _installed(monkeypatch, "kernel_task", "com.apple.kernel_task", "/System/Applications/kernel_task.app")
    _mock_lifecycle(monkeypatch, running=True, bundle="com.apple.kernel_task", pid=1)
    res = quit_application("kernel_task", force=True, confirmed=True)
    assert res["status"] == "error"
    assert res["verified"] is False


def test_switch_application_activated(native, monkeypatch):
    _installed(monkeypatch, "Terminal", "com.apple.Terminal", "/Applications/Terminal.app")
    _mock_lifecycle(monkeypatch, running=True, bundle="com.apple.Terminal")
    monkeypatch.setattr(
        "friday.macos.apps_windows._frontmost_record",
        lambda: ({"name": "Terminal", "bundle_id": "com.apple.Terminal", "pid": 55}, None),
    )
    res = switch_application("Terminal")
    assert res["status"] == "activated"
    assert res["verified"] is True


def test_hide_application(native, monkeypatch):
    _installed(monkeypatch, "Finder", "com.apple.finder", "/System/Library/CoreServices/Finder.app")
    _mock_lifecycle(monkeypatch, running=True, bundle="com.apple.finder")
    monkeypatch.setattr(
        "friday.macos.apps_windows._applescript",
        lambda script, params=(), *, timeout=6.0: ("", "", 0),
    )
    monkeypatch.setattr(
        "friday.macos.apps_windows._probe_process",
        lambda name: {"application": "Finder", "bundle_id": "com.apple.finder", "pid": 7, "visible": False, "frontmost": False},
    )
    res = hide_application("Finder")
    assert res["status"] == "hidden"
    assert res["verified"] is True


# ── Window management ─────────────────────────────────────────────────────


WINDOW = {
    "window_id": "111:1",
    "index": 1,
    "title": "Window 1",
    "position": {"x": 100, "y": 200},
    "size": {"width": 800, "height": 600},
    "minimized": False,
    "fullscreen": False,
    "visible": True,
    "frontmost": True,
    "state": "normal",
    "application": "Terminal",
}


def _mock_windows(monkeypatch, window: dict[str, Any] | None = None, records=None):
    win = dict(window or WINDOW)
    if records is None:
        records = {"application": "Terminal", "pid": 111, "windows": [win], "state": "normal"}
    monkeypatch.setattr("friday.macos.apps_windows._window_records", lambda app, **_kwargs: records)
    monkeypatch.setattr("friday.macos.apps_windows._probe_process", lambda name: {"pid": 111, "visible": True})


def test_list_windows(native, monkeypatch):
    _installed(monkeypatch, "Terminal", "com.apple.Terminal", "/Applications/Terminal.app")
    _mock_windows(monkeypatch)
    res = list_application_windows("Terminal")
    assert res["status"] == "listed"
    assert res["verified"] is True
    assert res["count"] == 1
    win = res["windows"][0]
    assert win["window_id"] == "111:1"
    assert win["position"] == {"x": 100, "y": 200}
    assert win["size"] == {"width": 800, "height": 600}


def test_list_windows_script_keeps_ordinal_out_of_system_events_scope():
    script = _list_windows_script()
    system_events_scope = script.index('tell application "System Events"')
    assert script.index("set windowOrdinal to 0") < system_events_scope
    assert "set my windowOrdinal to (my windowOrdinal) + 1" in script
    assert "repeat (my windowCount) times" in script
    assert "set my currentWindow to item (my windowOrdinal) of (my windowList)" in script
    assert "get name of (my currentWindow)" in script
    assert 'attribute "AXFocused"' in script
    assert "repeat with windowRef" not in script
    assert "name of (my windowRef)" not in script
    assert "set index to 0" not in script


def test_window_record_parser_preserves_native_identity_and_bounds():
    record = "\x1f".join(
        ["123", "1", "0", "25", "640", "480", "false", "true", "true", "true", "Calculator"]
    )
    windows = _parse_window_records(record + "\x1e", "Calculator")
    assert windows == [
        {
            "window_id": "123:1",
            "application": "Calculator",
            "pid": 123,
            "index": 1,
            "title": "Calculator",
            "position": {"x": 0, "y": 25},
            "size": {"width": 640, "height": 480},
            "minimized": False,
            "fullscreen": True,
            "visible": True,
            "frontmost": True,
        }
    ]


def test_window_script_failure_minus_10006_is_not_permission_denial(native, monkeypatch):
    monkeypatch.setattr(
        "friday.macos.apps_windows._resolve_application",
        lambda *_args, **_kwargs: SimpleNamespace(
            status="resolved",
            candidates=[SimpleNamespace(name="Calculator", bundle_id="com.apple.calculator", pid=123)],
        ),
    )
    monkeypatch.setattr(
        "friday.macos.apps_windows._probe_process",
        lambda _name: {"state": "running", "running": True, "verified": True, "pid": 123},
    )
    native.enqueue("", "Can't set index to 0. (-10006)", 1)

    result = list_application_windows("Calculator")

    assert result["status"] == "enumeration_failed"
    assert result["verified"] is False
    assert "-10006" in result["error"]
    assert "permission" not in result["error"].casefold()
    script, params, _ = native.calls[-1]
    assert "Calculator" not in script
    assert params == ["Calculator", "com.apple.calculator", 123]


def test_window_script_failure_minus_1700_is_native_enumeration_failure(native):
    native.enqueue(
        "",
        "Can't make name of windowRef of «script» into type Unicode text. (-1700)",
        1,
    )

    records = _window_records("Calculator", bundle_id="com.apple.calculator", pid=123)

    assert records is not None
    assert records["state"] == "enumeration_failed"
    assert "-1700" in records["error"]
    assert "permission" not in records["error"].casefold()
    script, params, _ = native.calls[-1]
    assert "Calculator" not in script
    assert params == ["Calculator", "com.apple.calculator", 123]


def test_window_script_permission_error_is_classified_separately(native, monkeypatch):
    native.enqueue("", "Not authorized to send Apple events (-1743)", 1)
    records = _window_records("Calculator")
    assert records is not None
    assert records["state"] == "permission_denied"
    assert "-1743" in records["error"]


def test_window_parser_keeps_title_optional_and_never_fabricates_geometry():
    record = "\x1f".join(
        ["123", "1", "", "", "", "", "false", "false", "true", "false", ""]
    )

    windows = _parse_window_records(record + "\x1e", "Calculator", expected_pid=123)

    assert len(windows) == 1
    assert windows[0]["title"] == ""
    assert windows[0]["position"] is None
    assert windows[0]["size"] is None


def test_window_parser_preserves_unavailable_ax_state_as_unknown():
    record = "\x1f".join(["123", "1", "", "", "", "", "", "", "", "", ""])

    windows = _parse_window_records(record + "\x1e", "Calculator")

    assert windows[0]["minimized"] is None
    assert windows[0]["fullscreen"] is None
    assert windows[0]["visible"] is None
    assert windows[0]["frontmost"] is None


def test_window_parser_rejects_mixed_pid_and_malformed_geometry():
    record = "\x1f".join(
        ["123", "1", "0", "25", "640", "480", "false", "false", "true", "false", ""]
    )

    assert _parse_window_records(record + "\x1e", "Calculator", expected_pid=124) == []
    malformed = record.replace("640", "NaN")
    assert _parse_window_records(malformed + "\x1e", "Calculator") == []


@pytest.mark.parametrize(
    ("native_marker", "expected_state"),
    [("NO_PROCESS", "not_running"), ("NO_WINDOWS", "no_windows"), ("AMBIGUOUS_PROCESS", "ambiguous")],
)
def test_window_enumeration_distinguishes_process_and_window_outcomes(native, native_marker, expected_state):
    native.enqueue(native_marker)

    records = _window_records("Calculator")

    assert records is not None
    assert records["state"] == expected_state
    assert records["windows"] == []


def test_multiple_running_apps_keep_window_identity_separate(monkeypatch):
    from friday.macos.apps_windows import AppCandidate, AppResolution

    candidates = {
        "Calculator": AppCandidate(name="Calculator", bundle_id="com.apple.calculator", pid=111),
        "Safari": AppCandidate(name="Safari", bundle_id="com.apple.Safari", pid=222),
    }

    def resolve(name, include_running=True):
        candidate = candidates[name]
        return AppResolution(status="resolved", app_name=name, candidates=(candidate,))

    monkeypatch.setattr("friday.macos.apps_windows._resolve_application", resolve)
    monkeypatch.setattr(
        "friday.macos.apps_windows._probe_process",
        lambda name: {
            "state": "running",
            "running": True,
            "verified": True,
            "pid": candidates[name].pid,
            "bundle_id": candidates[name].bundle_id,
        },
    )
    monkeypatch.setattr(
        "friday.macos.apps_windows._window_records",
        lambda name, **_kwargs: {
            "application": name,
            "pid": candidates[name].pid,
            "windows": [
                dict(
                    WINDOW,
                    application=name,
                    pid=candidates[name].pid,
                    window_id=f"{candidates[name].pid}:1",
                    title=f"{name} window",
                )
            ],
            "state": "running",
        },
    )

    calculator = list_application_windows("Calculator")
    safari = list_application_windows("Safari")

    assert calculator["windows"][0]["window_id"] == "111:1"
    assert calculator["windows"][0]["title"] == "Calculator window"
    assert safari["windows"][0]["window_id"] == "222:1"
    assert safari["windows"][0]["title"] == "Safari window"


def test_window_action_uses_fixed_script_and_parses_native_state(native):
    window = dict(WINDOW, title='Window"; do shell script "unsafe"')
    native.enqueue("true\x1ffalse\x1ffalse\x1f10\x1f20\x1f300\x1f400")

    result = _window_action(
        SimpleNamespace(name="Terminal", bundle_id="com.apple.Terminal", pid=111),
        window,
        "position",
        x=10,
        y=20,
        width=300,
        height=400,
    )

    assert result == {
        "status": "ok",
        "verified": True,
        "application": "Terminal",
        "minimized": True,
        "fullscreen": False,
        "zoomed": False,
        "position": {"x": 10, "y": 20},
        "size": {"width": 300, "height": 400},
    }
    script, params, _ = native.calls[-1]
    assert window["title"] not in script
    assert params[3] == window["title"]
    assert params[10] == "com.apple.Terminal"


def test_minimize_window_verified(native, monkeypatch):
    _installed(monkeypatch, "Terminal", "com.apple.Terminal", "/Applications/Terminal.app")
    win = dict(WINDOW, minimized=False)
    records = {"application": "Terminal", "pid": 111, "windows": [win], "state": "normal"}
    refreshed = dict(WINDOW, minimized=True)

    def action(candidate, window, action, **kwargs):
        assert action == "minimize"
        return {"status": "ok", "verified": True, "minimized": True}

    monkeypatch.setattr("friday.macos.apps_windows._window_records", lambda app, **_kwargs: records)
    monkeypatch.setattr("friday.macos.apps_windows._probe_process", lambda name: {"pid": 111})
    monkeypatch.setattr("friday.macos.apps_windows._window_action", action)
    monkeypatch.setattr(
        "friday.macos.apps_windows._refresh_window",
        lambda candidate, window: refreshed,
    )
    res = minimize_window("Terminal")
    assert res["status"] == "minimized"
    assert res["verified"] is True


def test_minimize_window_does_not_claim_success_when_reread_fails(native, monkeypatch):
    _installed(monkeypatch, "Terminal", "com.apple.Terminal", "/Applications/Terminal.app")
    monkeypatch.setattr(
        "friday.macos.apps_windows._resolve_target",
        lambda _app: (SimpleNamespace(name="Terminal", bundle_id="com.apple.Terminal", pid=111), None),
    )
    monkeypatch.setattr(
        "friday.macos.apps_windows._window_records",
        lambda _app, **_kwargs: {"application": "Terminal", "windows": [dict(WINDOW)], "state": "running"},
    )
    monkeypatch.setattr(
        "friday.macos.apps_windows._window_action",
        lambda *_args, **_kwargs: {"status": "ok", "verified": True},
    )
    monkeypatch.setattr("friday.macos.apps_windows._refresh_window", lambda *_args: None)

    result = minimize_window("Terminal")

    assert result["status"] == "unverified"
    assert result["verified"] is False


def test_minimize_preserves_native_reread_error_without_permission_guidance(monkeypatch):
    candidate = SimpleNamespace(name="Terminal", bundle_id="com.apple.Terminal", pid=111)
    current_window = dict(WINDOW, pid=111)
    window_reads = iter(
        [
            {"application": "Terminal", "windows": [current_window], "state": "running"},
            {
                "application": "Terminal",
                "windows": [],
                "state": "enumeration_failed",
                "error": "Can't set index to 0. (-10006)",
            },
        ]
    )
    monkeypatch.setattr(
        "friday.macos.apps_windows._resolve_target",
        lambda _app: (candidate, None),
    )
    monkeypatch.setattr(
        "friday.macos.apps_windows._window_records",
        lambda _app, **_kwargs: next(window_reads),
    )
    monkeypatch.setattr(
        "friday.macos.apps_windows._window_action",
        lambda *_args, **_kwargs: {"status": "ok", "verified": True},
    )

    result = minimize_window("Terminal")

    assert result["status"] == "enumeration_failed"
    assert result["verified"] is False
    assert "-10006" in result["error"]
    assert "permission" not in result["error"].casefold()


def test_restore_window_verified(native, monkeypatch):
    _installed(monkeypatch, "Terminal", "com.apple.Terminal", "/Applications/Terminal.app")
    win = dict(WINDOW, minimized=True, visible=True)
    records = {"application": "Terminal", "pid": 111, "windows": [win], "state": "normal"}
    refreshed = dict(WINDOW, minimized=False)

    def action(candidate, window, action, **kwargs):
        assert action == "restore"
        return {"status": "ok", "verified": True}

    monkeypatch.setattr("friday.macos.apps_windows._window_records", lambda app, **_kwargs: records)
    monkeypatch.setattr("friday.macos.apps_windows._probe_process", lambda name: {"pid": 111})
    monkeypatch.setattr("friday.macos.apps_windows._window_action", action)
    monkeypatch.setattr(
        "friday.macos.apps_windows._refresh_window",
        lambda candidate, window: refreshed,
    )
    res = restore_window("Terminal")
    assert res["status"] == "restored"
    assert res["verified"] is True


def test_position_window_left_half_verified(native, monkeypatch):
    _installed(monkeypatch, "Terminal", "com.apple.Terminal", "/Applications/Terminal.app")
    monkeypatch.setattr(
        "friday.macos.apps_windows._safe_rect",
        lambda display, position: ({"x": 20, "y": 25, "width": 700, "height": 875}, None),
    )
    monkeypatch.setattr(
        "friday.macos.apps_windows._display_bounds",
        lambda _index: ({"x": 0, "y": 0, "width": 1440, "height": 900}, None),
    )
    win = dict(WINDOW, minimized=False)
    records = {"application": "Terminal", "pid": 111, "windows": [win], "state": "normal"}
    refreshed = dict(WINDOW, position={"x": 20, "y": 25}, size={"width": 700, "height": 875})

    def action(candidate, window, action, **kwargs):
        assert action == "position"
        return {"status": "ok", "verified": True}

    monkeypatch.setattr("friday.macos.apps_windows._window_records", lambda app, **_kwargs: records)
    monkeypatch.setattr("friday.macos.apps_windows._probe_process", lambda name: {"pid": 111})
    monkeypatch.setattr("friday.macos.apps_windows._window_action", action)
    monkeypatch.setattr(
        "friday.macos.apps_windows._refresh_window",
        lambda candidate, window: refreshed,
    )
    res = position_window("left_half", "Terminal")
    assert res["status"] == "positioned"
    assert res["verified"] is True
    assert res["position"] == "left_half"


def test_fixed_size_window_never_reports_resize_success_and_mutates_once(native, monkeypatch):
    candidate = SimpleNamespace(name="Terminal", bundle_id="com.apple.Terminal", pid=111)
    window = dict(WINDOW, pid=111, window_id="111:1")
    records = {"application": "Terminal", "pid": 111, "windows": [window], "state": "running"}
    monkeypatch.setattr("friday.macos.apps_windows._resolve_target", lambda _app: (candidate, None))
    monkeypatch.setattr("friday.macos.apps_windows._window_records", lambda _app, **_kwargs: records)
    monkeypatch.setattr(
        "friday.macos.apps_windows._display_bounds",
        lambda _index: ({"x": 0, "y": 0, "width": 1440, "height": 900}, None),
    )
    native.enqueue("UNSUPPORTED")

    result = position_window("left_half", "Terminal")

    assert result["status"] == "unsupported"
    assert result["verified"] is False
    assert len(native.calls) == 1


def test_minimize_with_unavailable_ax_state_is_not_verified(native, monkeypatch):
    candidate = SimpleNamespace(name="Terminal", bundle_id="com.apple.Terminal", pid=111)
    window = dict(WINDOW, pid=111, minimized=None)
    records = {"application": "Terminal", "pid": 111, "windows": [window], "state": "running"}
    monkeypatch.setattr("friday.macos.apps_windows._resolve_target", lambda _app: (candidate, None))
    monkeypatch.setattr("friday.macos.apps_windows._window_records", lambda _app, **_kwargs: records)
    monkeypatch.setattr(
        "friday.macos.apps_windows._window_action",
        lambda *_args, **_kwargs: {"status": "ok", "verified": True},
    )
    monkeypatch.setattr(
        "friday.macos.apps_windows._refresh_window",
        lambda *_args: dict(window),
    )

    result = minimize_window("Terminal")

    assert result["status"] == "minimized_unverified"
    assert result["verified"] is False


def test_ambiguous_window_selection_does_not_mutate(native, monkeypatch):
    candidate = SimpleNamespace(name="Terminal", bundle_id="com.apple.Terminal", pid=111)
    windows = [
        dict(WINDOW, pid=111, frontmost=None),
        dict(WINDOW, pid=111, index=2, window_id="111:2", title="Window 2", frontmost=None),
    ]
    records = {"application": "Terminal", "pid": 111, "windows": windows, "state": "running"}
    monkeypatch.setattr("friday.macos.apps_windows._resolve_target", lambda _app: (candidate, None))
    monkeypatch.setattr("friday.macos.apps_windows._window_records", lambda _app, **_kwargs: records)

    result = minimize_window("Terminal")

    assert result["status"] == "clarify"
    assert result["verified"] is False
    assert len(result["candidates"]) == 2
    assert native.calls == []


def test_fullscreen_toggle_requires_readable_before_state(native, monkeypatch):
    candidate = SimpleNamespace(name="Terminal", bundle_id="com.apple.Terminal", pid=111)
    window = dict(WINDOW, pid=111, fullscreen=None)
    records = {"application": "Terminal", "pid": 111, "windows": [window], "state": "running"}
    monkeypatch.setattr("friday.macos.apps_windows._resolve_target", lambda _app: (candidate, None))
    monkeypatch.setattr("friday.macos.apps_windows._window_records", lambda _app, **_kwargs: records)

    result = set_fullscreen_window("Terminal", enabled=None)

    assert result["status"] == "unverified"
    assert result["verified"] is False
    assert native.calls == []


def test_position_window_without_native_geometry_is_unverified(native, monkeypatch):
    candidate = SimpleNamespace(name="Terminal", bundle_id="com.apple.Terminal", pid=111)
    initial = dict(WINDOW, pid=111, window_id="111:1")
    reread = dict(initial, position=None, size=None)
    reads = iter(
        [
            {"application": "Terminal", "pid": 111, "windows": [initial], "state": "running"},
            {"application": "Terminal", "pid": 111, "windows": [reread], "state": "running"},
        ]
    )
    monkeypatch.setattr("friday.macos.apps_windows._resolve_target", lambda _app: (candidate, None))
    monkeypatch.setattr("friday.macos.apps_windows._window_records", lambda _app, **_kwargs: next(reads))
    monkeypatch.setattr(
        "friday.macos.apps_windows._display_bounds",
        lambda _index: ({"x": 0, "y": 0, "width": 1440, "height": 900}, None),
    )
    monkeypatch.setattr(
        "friday.macos.apps_windows._window_action",
        lambda *_args, **_kwargs: {"status": "ok", "verified": True},
    )

    result = position_window("left_half", "Terminal")

    assert result["status"] == "measurement_unavailable"
    assert result["verified"] is False
    assert result["actual_bounds"] is None
    assert "unavailable" in result["error"]


def test_position_window_invalid_rejected(native, monkeypatch):
    _installed(monkeypatch, "Terminal", "com.apple.Terminal", "/Applications/Terminal.app")
    res = position_window("diagonal_spin", "Terminal")
    assert res["status"] == "error"
    assert res["verified"] is False


def test_set_window_bounds_verified(native, monkeypatch):
    _installed(monkeypatch, "Terminal", "com.apple.Terminal", "/Applications/Terminal.app")
    monkeypatch.setattr(
        "friday.macos.apps_windows._display_bounds",
        lambda index: ({"x": 0, "y": 0, "width": 1440, "height": 900}, None),
    )
    win = dict(WINDOW, minimized=False)
    records = {"application": "Terminal", "pid": 111, "windows": [win], "state": "normal"}
    refreshed = dict(WINDOW, position={"x": 100, "y": 100}, size={"width": 800, "height": 600})

    def action(candidate, window, action, **kwargs):
        assert action == "position"
        return {"status": "ok", "verified": True}

    monkeypatch.setattr("friday.macos.apps_windows._window_records", lambda app, **_kwargs: records)
    monkeypatch.setattr("friday.macos.apps_windows._probe_process", lambda name: {"pid": 111})
    monkeypatch.setattr("friday.macos.apps_windows._window_action", action)
    monkeypatch.setattr(
        "friday.macos.apps_windows._refresh_window",
        lambda candidate, window: refreshed,
    )
    res = set_window_bounds(100, 100, 800, 600, "Terminal")
    assert res["status"] == "positioned"
    assert res["verified"] is True


def test_zoom_window_verified(native, monkeypatch):
    _installed(monkeypatch, "Terminal", "com.apple.Terminal", "/Applications/Terminal.app")
    win = dict(WINDOW, minimized=False)
    records = {"application": "Terminal", "pid": 111, "windows": [win], "state": "normal"}
    refreshed = dict(WINDOW, fullscreen=True)

    def action(candidate, window, action, **kwargs):
        assert action == "zoom"
        return {"status": "ok", "verified": True, "zoomed": True}

    monkeypatch.setattr("friday.macos.apps_windows._window_records", lambda app, **_kwargs: records)
    monkeypatch.setattr("friday.macos.apps_windows._probe_process", lambda name: {"pid": 111})
    monkeypatch.setattr("friday.macos.apps_windows._window_action", action)
    monkeypatch.setattr(
        "friday.macos.apps_windows._refresh_window",
        lambda candidate, window: refreshed,
    )
    res = zoom_window("Terminal")
    assert res["status"] == "zoomed"
    assert res["verified"] is True


def test_fullscreen_enter_verified(native, monkeypatch):
    _installed(monkeypatch, "Terminal", "com.apple.Terminal", "/Applications/Terminal.app")
    win = dict(WINDOW, minimized=False)
    records = {"application": "Terminal", "pid": 111, "windows": [win], "state": "normal"}
    refreshed = dict(WINDOW, fullscreen=True)

    def action(candidate, window, action, **kwargs):
        assert action == "fullscreen_on"
        return {"status": "ok", "verified": True}

    monkeypatch.setattr("friday.macos.apps_windows._window_records", lambda app, **_kwargs: records)
    monkeypatch.setattr("friday.macos.apps_windows._probe_process", lambda name: {"pid": 111})
    monkeypatch.setattr("friday.macos.apps_windows._window_action", action)
    monkeypatch.setattr(
        "friday.macos.apps_windows._refresh_window",
        lambda candidate, window: refreshed,
    )
    res = set_fullscreen_window("Terminal", enabled=True)
    assert res["status"] == "fullscreen_on"
    assert res["verified"] is True


def test_fullscreen_exit_verified(native, monkeypatch):
    _installed(monkeypatch, "Terminal", "com.apple.Terminal", "/Applications/Terminal.app")
    win = dict(WINDOW, minimized=False, fullscreen=True)
    records = {"application": "Terminal", "pid": 111, "windows": [win], "state": "fullscreen"}
    refreshed = dict(WINDOW, fullscreen=False)

    def action(candidate, window, action, **kwargs):
        assert action == "fullscreen_off"
        return {"status": "ok", "verified": True}

    monkeypatch.setattr("friday.macos.apps_windows._window_records", lambda app, **_kwargs: records)
    monkeypatch.setattr("friday.macos.apps_windows._probe_process", lambda name: {"pid": 111})
    monkeypatch.setattr("friday.macos.apps_windows._window_action", action)
    monkeypatch.setattr(
        "friday.macos.apps_windows._refresh_window",
        lambda candidate, window: refreshed,
    )
    res = set_fullscreen_window("Terminal", enabled=False)
    assert res["status"] == "fullscreen_off"
    assert res["verified"] is True


def test_focus_window_uses_fixed_script_and_verifies_foreground(native, monkeypatch):
    candidate = SimpleNamespace(name="Terminal", bundle_id="com.apple.Terminal", pid=111)
    records = {
        "application": "Terminal",
        "pid": 111,
        "windows": [
            dict(WINDOW, pid=111),
            dict(WINDOW, pid=111, index=2, window_id="111:2", title="Window 2"),
        ],
        "state": "running",
    }
    monkeypatch.setattr(
        "friday.macos.apps_windows._resolve_target",
        lambda _app: (candidate, None),
    )
    monkeypatch.setattr("friday.macos.apps_windows._window_records", lambda _app, **_kwargs: records)
    monkeypatch.setattr(
        "friday.macos.apps_windows._frontmost_record",
        lambda: (
            {
                "name": "Terminal",
                "bundle_id": "com.apple.Terminal",
                "pid": 111,
                "visible": True,
                "frontmost": True,
            },
            None,
        ),
    )
    native.enqueue("true")

    result = focus_window("Window 2", "Terminal", window_id="111:2")

    assert result["status"] == "focused"
    assert result["verified"] is True
    script, params, _ = native.calls[-1]
    assert script.index("set processRef to missing value") < script.index(
        'tell application "System Events"'
    )
    assert "Terminal" not in script
    assert params == ["Terminal", "com.apple.Terminal", 111, 2, "Window 2"]


def test_window_not_running(native, monkeypatch):
    _installed(monkeypatch, "Terminal", "com.apple.Terminal", "/Applications/Terminal.app")
    monkeypatch.setattr(
        "friday.macos.apps_windows._resolve_target",
        lambda _app: (SimpleNamespace(name="Terminal", bundle_id="com.apple.Terminal", pid=None), None),
    )
    native.enqueue("NO_PROCESS")
    res = minimize_window("Terminal")
    assert res["status"] == "not_running"
    assert res["verified"] is True


# ── Permission ─────────────────────────────────────────────────────────────


def test_check_accessibility_reports_unavailable(monkeypatch):
    monkeypatch.setattr(
        "friday.macos.apps_windows.subprocess.run",
        lambda *a, **k: SimpleNamespace(returncode=1, stdout="", stderr=""),
    )
    acc = check_accessibility_permission()
    assert acc["authorized"] is False
    assert acc["status"] == "unavailable"


def test_check_accessibility_reports_available(monkeypatch):
    monkeypatch.setattr(
        "friday.macos.apps_windows.subprocess.run",
        lambda *a, **k: SimpleNamespace(returncode=0, stdout="Terminal\n", stderr=""),
    )
    acc = check_accessibility_permission()
    assert acc["authorized"] is True
    assert acc["status"] == "available"


# ── Static allowlist data ──────────────────────────────────────────────────


def test_aliases_and_bundles_are_static_data():
    assert APP_ALIASES.get("calc") == "Calculator"
    assert APP_ALIASES.get("vscode") == "Visual Studio Code"
    assert APP_ALIASES.get("finder") == "Finder"
    assert BUNDLE_ID_ALIASES.get("com.apple.calculator") == "Calculator"
    assert WORKFLOW_APP_BUNDLES.get("com.apple.Safari") == "Safari"
    for key in APP_ALIASES:
        assert all(ch.isalnum() or ch in " " for ch in key)


# ── Routing ────────────────────────────────────────────────────────────────


def test_routing_matrix():
    from friday.macos.router import route_macos_intent

    cases = [
        ("Open Calculator.", "launch_app", {"app_name": "Calculator"}),
        ("Launch Visual Studio Code.", "launch_app", {"app_name": "Visual Studio Code"}),
        ("Which applications are running?", "list_apps", {}),
        ("Switch to Calculator.", "switch_app", {"app_name": "Calculator"}),
        ("Minimize Calculator.", "minimize_window", {"app_name": "Calculator"}),
        ("Hide Calculator.", "hide_app", {"app_name": "Calculator"}),
        ("Quit Calculator.", "quit_app_graceful", {"app_name": "Calculator", "force": False}),
        ("Force quit Calculator.", "quit_app", {"app_name": "Calculator", "force": True}),
        ("Enter fullscreen.", "fullscreen_window", {"enabled": True}),
        ("Exit fullscreen.", "fullscreen_window", {"enabled": False}),
        ("Move Calculator to the left half of my screen.", "position_window", {"app_name": "Calculator", "position": "left_half"}),
        ("Restore its window.", "clarify", {}),
        ("How do I open Calculator?", None, None),
        ("What would happen if I opened Calculator?", None, None),
        ("Don't open Calculator.", None, None),
        ('"Open Calculator."', None, None),
    ]
    for text, action, args in cases:
        matched, result = route_macos_intent(text, dry_run=True)
        if action is None:
            assert matched is False or (result is not None and result.action_name == "clarify"), text
        else:
            assert matched is True, text
            assert result is not None and result.action_name == action, (text, getattr(result, "action_name", None))
            data = result.data if isinstance(result.data, dict) else {}
            for k, v in args.items():
                if isinstance(result.data, dict):
                    assert data.get(k) == v, (text, k, data.get(k))
                else:
                    assert str(v) in str(result.data), (text, k, result.data)


def test_applescript_templates_qualify_all_parts_items(native, monkeypatch):
    import re

    from friday.macos.apps_windows import _list_windows_script, _window_action, focus_window

    captured_scripts: list[str] = [_list_windows_script()]
    _installed(monkeypatch, "Calculator", "com.apple.calculator", "/System/Applications/Calculator.app")
    candidate = SimpleNamespace(name="Calculator", bundle_id="com.apple.calculator", pid=111)
    monkeypatch.setattr(
        "friday.macos.apps_windows._resolve_target",
        lambda _app: (candidate, None),
    )

    native.enqueue("false\x1ffalse\x1ffalse\x1f0\x1f0\x1f400\x1f500")
    _window_action(candidate, {"pid": 111, "index": 1, "title": "Calculator", "window_id": "111:1"}, "minimize")
    captured_scripts.append(native.calls[-1][0])

    monkeypatch.setattr(
        "friday.macos.apps_windows._window_records",
        lambda _app, **_kwargs: {
            "application": "Calculator",
            "pid": 111,
            "windows": [
                {
                    "window_id": "111:1",
                    "application": "Calculator",
                    "pid": 111,
                    "index": 1,
                    "title": "Calculator",
                    "position": {"x": 0, "y": 0},
                    "size": {"width": 400, "height": 500},
                    "minimized": False,
                    "fullscreen": False,
                    "visible": True,
                    "frontmost": True,
                }
            ],
            "state": "running",
        },
    )
    monkeypatch.setattr(
        "friday.macos.apps_windows._frontmost_record",
        lambda: (
            {
                "name": "Calculator",
                "bundle_id": "com.apple.calculator",
                "pid": 111,
                "visible": True,
                "frontmost": True,
            },
            None,
        ),
    )
    native.enqueue("true")
    focus_window("Calculator", "Calculator", window_id="111:1")
    captured_scripts.append(native.calls[-1][0])

    assert "set expectedPid to (item 3 of parts as integer)" in captured_scripts[0]
    assert "set expectedPid to (item 2 of parts as integer)" in captured_scripts[1]
    assert "set expectedIndex to (item 3 of parts as integer)" in captured_scripts[1]
    assert "set xPos to (item 6 of parts as integer)" in captured_scripts[1]
    assert "set yPos to (item 7 of parts as integer)" in captured_scripts[1]
    assert "set wSize to (item 8 of parts as integer)" in captured_scripts[1]
    assert "set hSize to (item 9 of parts as integer)" in captured_scripts[1]
    assert "set enabledValue to (item 10 of parts as text)" in captured_scripts[1]
    assert "set expectedPid to (item 3 of parts as integer)" in captured_scripts[2]
    assert "set expectedIndex to (item 4 of parts as integer)" in captured_scripts[2]

    bare_item_re = re.compile(r"\bitem\s+\d+\b(?!\s+of\b)")
    for script in captured_scripts:
        assert bare_item_re.search(script) is None, f"Unqualified item reference in script:\n{script}"


def test_get_active_and_running_apps_do_not_pass_check_to_check_output(monkeypatch):
    import subprocess
    import sys

    from friday.macos.apps_windows import get_active_application, get_running_applications

    calls: list[dict[str, object]] = []

    def fake_check_output(argv, **kwargs):
        calls.append({"argv": argv, "kwargs": kwargs})
        if "check" in kwargs:
            # Mirror stdlib subprocess.check_output validation
            raise ValueError("check argument not allowed, it will be overridden.")
        if "frontmost is true" in argv[-1]:
            return "Calculator\n"
        return "Calculator\nFinder\n"

    monkeypatch.setattr("friday.macos.apps_windows._is_macos", lambda: True)
    monkeypatch.setattr("friday.macos.apps_windows.subprocess.check_output", fake_check_output)
    monkeypatch.setattr(
        "friday.macos.apps_windows._frontmost_record",
        lambda: ({"name": "Calculator", "bundle_id": "com.apple.calculator", "pid": 111}, None),
    )

    active = get_active_application()
    running = get_running_applications()

    assert active["verified"] is True
    assert active["application"] == "Calculator"
    assert running == ["Calculator", "Finder"]
    assert all("check" not in call["kwargs"] for call in calls)

    # Also verify stdlib subprocess.check_output itself rejects check=False on this Python runtime.
    import pytest

    with pytest.raises(ValueError, match="check argument not allowed"):
        subprocess.check_output([sys.executable, "-c", "pass"], check=False)


def test_get_active_and_running_apps_fail_closed_on_called_process_error(monkeypatch):
    import subprocess

    from friday.macos.apps_windows import get_active_application, get_running_applications

    def failing_check_output(*_args, **_kwargs):
        raise subprocess.CalledProcessError(1, ["osascript"], output="osascript error")

    monkeypatch.setattr("friday.macos.apps_windows._is_macos", lambda: True)
    monkeypatch.setattr("friday.macos.apps_windows.subprocess.check_output", failing_check_output)

    active = get_active_application()
    running = get_running_applications()

    assert active["verified"] is False
    assert active["application"] is None
    assert "osascript error" in active["error"]
    assert isinstance(running, dict) and "osascript error" in running["error"]


def test_list_windows_script_uses_axfocused_or_axmain_when_process_frontmost():
    from friday.macos.apps_windows import _list_windows_script

    script = _list_windows_script()
    assert "(frontmost of (my processRef)) is false" in script
    assert 'attribute "AXFocused" of (my currentWindow)' in script
    assert 'attribute "AXMain" of (my currentWindow)' in script
    assert "if (my windowFocused) is true or (my windowMain) is true then" in script


def test_focus_window_fails_closed_when_frontmost_state_unverified(native, monkeypatch):
    from friday.macos.apps_windows import focus_window

    _installed(monkeypatch, "Calculator", "com.apple.calculator", "/System/Applications/Calculator.app")
    candidate = SimpleNamespace(name="Calculator", bundle_id="com.apple.calculator", pid=111)
    win = {
        "window_id": "111:1",
        "application": "Calculator",
        "pid": 111,
        "index": 1,
        "title": "Calculator",
        "position": {"x": 0, "y": 0},
        "size": {"width": 400, "height": 500},
        "minimized": False,
        "fullscreen": False,
        "visible": True,
        "frontmost": False,
    }
    monkeypatch.setattr("friday.macos.apps_windows._resolve_target", lambda _app: (candidate, None))
    monkeypatch.setattr(
        "friday.macos.apps_windows._window_records",
        lambda _app, **_kwargs: {"application": "Calculator", "pid": 111, "windows": [dict(win)], "state": "running"},
    )
    monkeypatch.setattr(
        "friday.macos.apps_windows._frontmost_record",
        lambda: ({"name": "Calculator", "bundle_id": "com.apple.calculator", "pid": 111, "visible": True, "frontmost": True}, None),
    )

    # Unavailable AX state (None) must fail closed, never pass.
    monkeypatch.setattr("friday.macos.apps_windows._refresh_window", lambda *_args: dict(win, frontmost=None))
    native.enqueue("true")
    res_none = focus_window("Calculator", "Calculator", window_id="111:1")
    assert res_none["status"] == "unverified"
    assert res_none["verified"] is False

    # False frontmost state must also fail closed.
    monkeypatch.setattr("friday.macos.apps_windows._refresh_window", lambda *_args: dict(win, frontmost=False))
    native.enqueue("true")
    res_false = focus_window("Calculator", "Calculator", window_id="111:1")
    assert res_false["status"] == "unverified"
    assert res_false["verified"] is False


def test_applescript_preserves_control_delimiters_for_empty_window_action_fields(monkeypatch):
    from friday.macos.apps_windows import _applescript, _window_action

    monkeypatch.setattr(
        "friday.macos.apps_windows.subprocess.run",
        lambda *_a, **_k: SimpleNamespace(stdout="\x1f\x1f\x1f\x1f\x1f\x1f\n", stderr="", returncode=0),
    )
    out, err, code = _applescript("return \"\"", [])
    assert code == 0
    assert err == ""
    assert out == "\x1f\x1f\x1f\x1f\x1f\x1f"

    cand = SimpleNamespace(name="TextEdit", bundle_id="com.apple.TextEdit", pid=222)
    action_res = _window_action(cand, {"pid": 222, "index": 1, "title": "Untitled"}, "fullscreen_on")
    assert action_res["status"] == "ok"
    assert action_res["fullscreen"] is None


def test_window_action_rejects_malformed_result_output(native):
    cand = SimpleNamespace(name="TextEdit", bundle_id="com.apple.TextEdit", pid=222)
    native.enqueue("malformed_without_delimiters")
    res = __import__("friday.macos.apps_windows", fromlist=["_window_action"])._window_action(
        cand,
        {"pid": 222, "index": 1, "title": "Untitled"},
        "fullscreen_on",
    )
    assert res["status"] == "unverified"
    assert res["verified"] is False
    assert "could not be parsed" in res["error"]


@pytest.mark.parametrize(
    ("enabled", "before", "after", "expected_status"),
    [
        (True, False, True, "fullscreen_on"),
        (False, True, False, "fullscreen_off"),
    ],
)
def test_fullscreen_handles_transient_no_windows_and_delayed_transition_without_retrying_mutation(
    monkeypatch, enabled, before, after, expected_status
):
    from friday.macos.apps_windows import set_fullscreen_window

    cand = SimpleNamespace(name="TextEdit", bundle_id="com.apple.TextEdit", pid=222)
    win = dict(WINDOW, application="TextEdit", pid=222, window_id="222:1", fullscreen=before)
    action_calls = []

    def fake_action(candidate, window, action, **_kwargs):
        action_calls.append(action)
        return {"status": "ok", "verified": True, "fullscreen": None}

    reads = iter(
        [
            {"application": "TextEdit", "pid": None, "windows": [], "state": "no_windows", "error": None},
            dict(win, fullscreen=before),
            dict(win, fullscreen=after),
        ]
    )
    monkeypatch.setattr("friday.macos.apps_windows._resolve_target", lambda _app: (cand, None))
    monkeypatch.setattr(
        "friday.macos.apps_windows._window_records",
        lambda _app, **_kwargs: {"application": "TextEdit", "pid": 222, "windows": [win], "state": "running"},
    )
    monkeypatch.setattr("friday.macos.apps_windows._window_action", fake_action)
    monkeypatch.setattr("friday.macos.apps_windows._refresh_window", lambda *_args: next(reads))
    monkeypatch.setattr("friday.macos.apps_windows.time.sleep", lambda _s: None)

    res = set_fullscreen_window("TextEdit", enabled=enabled, window_id="222:1")

    assert res["status"] == expected_status
    assert res["verified"] is True
    assert len(action_calls) == 1


def test_fullscreen_fails_closed_on_identity_change_and_timeout(monkeypatch):
    from friday.macos.apps_windows import set_fullscreen_window

    cand = SimpleNamespace(name="TextEdit", bundle_id="com.apple.TextEdit", pid=222)
    win = dict(WINDOW, application="TextEdit", pid=222, window_id="222:1", fullscreen=False)

    monkeypatch.setattr("friday.macos.apps_windows._resolve_target", lambda _app: (cand, None))
    monkeypatch.setattr(
        "friday.macos.apps_windows._window_records",
        lambda _app, **_kwargs: {"application": "TextEdit", "pid": 222, "windows": [win], "state": "running"},
    )
    monkeypatch.setattr(
        "friday.macos.apps_windows._window_action",
        lambda *_args, **_kwargs: {"status": "ok", "verified": True},
    )
    monkeypatch.setattr("friday.macos.apps_windows.time.sleep", lambda _s: None)

    # Identity change ("stale") fails closed immediately.
    monkeypatch.setattr(
        "friday.macos.apps_windows._refresh_window",
        lambda *_args: {"application": "TextEdit", "pid": None, "windows": [], "state": "stale", "error": "Process changed."},
    )
    stale_res = set_fullscreen_window("TextEdit", enabled=True, window_id="222:1")
    assert stale_res["status"] == "stale"
    assert stale_res["verified"] is False

    # Persistent no_windows until timeout fails closed as unverified (never quit/success).
    ticks = iter([0.0, 0.5, 10.0])
    monkeypatch.setattr("friday.macos.apps_windows.time.monotonic", lambda: next(ticks))
    monkeypatch.setattr(
        "friday.macos.apps_windows._refresh_window",
        lambda *_args: {"application": "TextEdit", "pid": None, "windows": [], "state": "no_windows", "error": None},
    )
    timeout_res = set_fullscreen_window("TextEdit", enabled=True, window_id="222:1")
    assert timeout_res["status"] == "unverified"
    assert timeout_res["verified"] is False

    # Postcondition mismatch at timeout fails closed.
    ticks2 = iter([0.0, 10.0])
    monkeypatch.setattr("friday.macos.apps_windows.time.monotonic", lambda: next(ticks2))
    monkeypatch.setattr("friday.macos.apps_windows._refresh_window", lambda *_args: dict(win, fullscreen=False))
    mismatch_res = set_fullscreen_window("TextEdit", enabled=True, window_id="222:1")
    assert mismatch_res["status"] == "fullscreen_off"
    assert mismatch_res["verified"] is False
