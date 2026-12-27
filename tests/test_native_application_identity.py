"""Exercise production resolution, native wire parsing and window dispatch offline."""

from pathlib import Path
from types import SimpleNamespace

import pytest

from friday.macos import apps_windows

FIELD = "\x1f"
END = "\x1e"
BUNDLE = "com.microsoft.VSCode"


def process(name, bundle, pid):
    return FIELD.join((name, bundle, str(pid), "true", "true")) + END


def window(pid, x=40, y=50, width=500, height=400, fullscreen="false"):
    return FIELD.join(
        map(str, (pid, 1, x, y, width, height, "false", fullscreen, "true", "true", "Editor"))
    ) + END


@pytest.fixture
def native(monkeypatch):
    calls = []
    responses = []

    def run(command, **kwargs):
        assert command[:2] == ["osascript", "-e"]
        assert len(command) == 3
        calls.append((command[2], kwargs["env"]["FRIDAY_PARAMS"].split(FIELD)))
        assert responses, "Unexpected native call"
        output = responses.pop(0)
        return SimpleNamespace(stdout=output, stderr="", returncode=0)

    monkeypatch.setattr(apps_windows, "_is_macos", lambda: True)
    monkeypatch.setattr(apps_windows.subprocess, "run", run)
    monkeypatch.setattr(apps_windows, "_read_bundle_id", lambda _path: BUNDLE)
    monkeypatch.setattr(
        apps_windows, "discover_installed_apps",
        lambda: {"visual studio code": Path("/Applications/Visual Studio Code.app")},
    )
    monkeypatch.setattr(
        apps_windows, "_display_bounds",
        lambda _index: ({"x": 0, "y": 0, "width": 1440, "height": 900}, None),
    )
    monkeypatch.setattr(apps_windows, "_wait_until", lambda predicate, **_args: predicate())
    return calls, responses


@pytest.mark.parametrize("query", ["Visual Studio Code", "Code", "vscode", BUNDLE])
def test_resolution_associates_display_name_with_native_process(native, query):
    calls, responses = native
    responses.append(process("Code Helper", BUNDLE + ".helper", 88) + process("Code", BUNDLE, 123))
    result = apps_windows._resolve_application(query)
    assert result.resolved
    candidate, = result.candidates
    assert (candidate.name, candidate.process_name, candidate.bundle_id, candidate.pid) == (
        "Visual Studio Code", "Code", BUNDLE, 123,
    )
    assert candidate.source == "installed_running"
    assert "get name of every application process" in calls[0][0]
    assert "get unix id of every application process" in calls[0][0]


def test_action_refuses_process_that_vanished_between_snapshot_and_dispatch(native):
    calls, responses = native
    responses.extend([process("Code", BUNDLE, 123), window(123), "STALE_PROCESS"])
    result = apps_windows.position_window("left_half", "Code")
    assert result["status"] == "stale"
    assert not result["verified"]
    assert len(calls) == 3
    assert calls[2][1][1] == "123"


def test_changed_pid_after_restart_uses_live_process(native):
    calls, responses = native
    target, _ = apps_windows._safe_rect({"x": 0, "y": 0, "width": 1440, "height": 900}, "left_half")
    responses.extend([
        process("Code", BUNDLE, 456),
        window(456),
        FIELD.join(("false", "false", "false", "40", "50", "500", "400")),
        window(456, **target),
    ])
    result = apps_windows.position_window("left_half", "Code")
    assert result["status"] == "positioned"
    assert result["verified"]
    assert calls[2][1][1] == "456"


@pytest.mark.parametrize("marker", ["IDENTITY_MISMATCH", "STALE_PROCESS"])
def test_window_enumeration_refuses_changed_process(native, marker):
    calls, responses = native
    responses.extend([process("Code", BUNDLE, 123), marker])
    result = apps_windows.position_window("left_half", BUNDLE)
    assert result["status"] == "stale"
    assert not result["verified"]
    assert len(calls) == 2


@pytest.mark.parametrize("records", [
    process("Code", BUNDLE, 123) + process("Code", BUNDLE, 124),
    process("Code", BUNDLE + ".helper", 124) + process("Code", BUNDLE, 123),
])
def test_ambiguous_processes_and_same_name_helpers_never_dispatch(native, records):
    calls, responses = native
    responses.append(records)
    assert apps_windows.position_window("left_half", "Code")["status"] == "clarify"
    assert len(calls) == 1


@pytest.mark.parametrize(
    ("display", "name", "bundle"),
    [
        ("Visual Studio Code", "Code", BUNDLE),
        ("TextEdit", "TextEdit", "com.apple.TextEdit"),
        ("Calculator", "Calculator", "com.apple.calculator"),
    ],
)
@pytest.mark.parametrize("layout", ["left_half", "right_half"])
def test_position_uses_verified_process_and_window_readback(native, monkeypatch, display, name, bundle, layout):
    calls, responses = native
    monkeypatch.setattr(apps_windows, "_read_bundle_id", lambda _path: bundle)
    monkeypatch.setattr(
        apps_windows, "discover_installed_apps", lambda: {display: Path(f"/Applications/{display}.app")},
    )
    target, _ = apps_windows._safe_rect({"x": 0, "y": 0, "width": 1440, "height": 900}, layout)
    responses.extend([
        process(name, bundle, 123), window(123),
        FIELD.join(("false", "false", "false", "40", "50", "500", "400")),
        window(123, **target),
    ])
    result = apps_windows.position_window(layout, display)
    assert result["status"] == "positioned"
    assert result["verified"]
    assert result["application"] == display
    assert result["actual_bounds"] == target
    assert calls[1][1] == calls[3][1] == [name, bundle, "123"]
    assert calls[2][1][:5] == [name, "123", "1", "Editor", "position"]
    assert calls[2][1][10] == bundle
    for script, _params in calls[1:]:
        assert "whose unix id" in script


@pytest.mark.parametrize(
    ("marker", "status"),
    [("STALE", "stale"), ("UNSUPPORTED", "unsupported"), ("FULLSCREEN_LAYOUT", "fullscreen_layout")],
)
def test_native_preflight_or_geometry_failure_is_not_retried(native, marker, status):
    calls, responses = native
    responses.extend([process("Code", BUNDLE, 123), window(123), marker])
    result = apps_windows.position_window("left_half", "Code")
    assert result["status"] == status
    assert not result["verified"]
    assert len(calls) == 3
    script = calls[2][0]
    assert script.index('return "FULLSCREEN_LAYOUT"') < script.index("set position of")
    assert script.index('if (my currentTitle) is not') < script.index("set position of")


def test_same_name_helper_with_other_bundle_requires_clarification(native):
    calls, responses = native
    responses.append(
        process("Code", BUNDLE, 123)
        + process("Code", BUNDLE + ".helper", 124)
    )
    result = apps_windows.is_application_running("Code")
    assert result["status"] == "ambiguous"
    assert not result["verified"]
    assert len(calls) == 1


@pytest.mark.parametrize("query", ["", "NoSuchNativeAppXYZ", BUNDLE + "Typo"])
def test_explicit_unknown_window_target_does_not_use_foreground(native, monkeypatch, query):
    calls, responses = native
    responses.append(process("Code", BUNDLE, 123))

    def unexpected_foreground():
        pytest.fail("An explicit unknown target must never probe the foreground app.")

    monkeypatch.setattr(apps_windows, "_frontmost_record", unexpected_foreground)
    assert apps_windows.position_window("left_half", query)["status"] == "clarify"
    assert len(calls) == bool(query)


@pytest.mark.parametrize(
    ("prompt", "action"),
    [
        (f"Open {BUNDLE}.", "launch_app"),
        (f"Switch to {BUNDLE}", "switch_app"),
        (f"Move {BUNDLE} to the left half.", "position_window"),
    ],
)
def test_bundle_identifier_reaches_the_registry(native, prompt, action):
    from friday.macos.router import route_macos_intent

    calls, responses = native
    responses.append(process("Code", BUNDLE, 123))
    matched, result = route_macos_intent(prompt, dry_run=True)
    assert matched
    assert result.action_name == action
    assert BUNDLE in str(result.data)
    assert len(calls) == 1
