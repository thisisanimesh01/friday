"""Strict conversational acceptance with a simulated native boundary."""

from __future__ import annotations

import json
import os
import time
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path

from friday import app
from friday.cognition.contracts import SessionContext
from friday.cognition.core import CognitiveCore
from friday.macos import apps_windows
from friday.macos.registry import default_registry

FIELD = "\x1f"
END = "\x1e"
VS = "Visual Studio Code"
CALC = "Calculator"
TEXT = "TextEdit"
VS_BUNDLE = "com.microsoft.VSCode"
PROCESSES = {
    VS: ("Code", VS_BUNDLE, 26944),
    CALC: ("Calculator", "com.apple.calculator", 48210),
    TEXT: ("TextEdit", "com.apple.TextEdit", 91827),
}
DISPLAY = {"x": 0, "y": 0, "width": 1440, "height": 900}
INITIAL = (40, 50, 500, 400)
FIXED = (320, 480)
FULLSCREEN = (0, 0, 1440, 900)
SPLIT = (720, 0, 720, 900)
PERMISSION = "osascript is not allowed assistive access. (-25211)"
STALE = "The resolved application process is no longer available."
FULLSCREEN_ERROR = "Desktop positioning is unavailable while the window is fullscreen or in Split View."
CONSTRAINED = "The window reached the requested position, but its measured size did not match the requested bounds."
CONSTRAINED_LAYOUT = (
    "The window reached the requested position, but its measured size did not match the requested layout; "
    "the app may impose a minimum or fixed size."
)
# Fixtures for this display. Keep independent of the production geometry helper.
BOUNDS = {
    "left_half": (10, 25, 705, 865),
    "right_half": (715, 25, 705, 865),
    "top_half": (10, 25, 1420, 427),
    "bottom_half": (10, 452, 1420, 427),
    "center": (223, 155, 993, 605),
    "maximize": (10, 25, 1420, 865),
}


def rect(bounds):
    return dict(zip(("x", "y", "width", "height"), bounds, strict=True))


@dataclass(frozen=True)
class DryRunCase:
    test_id: str
    command: str
    target: str
    action: str = "position_window"
    direction: str | None = None
    mode: str = "desktop"
    requested: tuple[int, int, int, int] | None = None
    actual: tuple[int, int, int, int] | None = None
    response: str | None = None
    alias: str | None = None
    input_bounds: tuple[int, int, int, int] | None = None

    @property
    def identity(self):
        return PROCESSES.get(self.target)

    @property
    def initial(self):
        if self.mode == "already":
            return BOUNDS[self.direction]
        if self.mode == "fullscreen":
            return FULLSCREEN
        if self.mode == "split_view":
            return SPLIT
        if self.mode == "fixed":
            return (*INITIAL[:2], *FIXED)
        return INITIAL


class NativeMock:
    """Simulate System Events after validating every native target parameter."""

    def __init__(self, case):
        self.mode = case.mode
        self.catalog = {name: identity for name, identity in PROCESSES.items()}
        self.windows = {name: INITIAL for name in self.catalog}
        self.windows[case.target] = case.initial
        self.events = []
        self.mutation_count = 0
        self.write_attempts = 0

    def applescript(self, script, params=(), *, timeout=6.0):
        if "get bundle identifier of every application process" in script:
            assert not params
            return "".join(
                FIELD.join((process, bundle, str(pid), "true", "false")) + END
                for process, bundle, pid in self.catalog.values()
            ), "", 0

        if 'set actionName to item 5 of parts' in script:
            process, pid, index, title, action, x, y, width, height, _enabled, bundle = params
            identity = (process, bundle, pid)
            target = next(name for name, value in self.catalog.items() if value == identity)
            assert (index, title, action) == (1, "Fixture", "position")
            requested = (x, y, width, height)
            event = {"kind": "dispatch", "identity": list(identity), "bounds": rect(requested)}
            self.events.append(event)
            if self.mode in {"fullscreen", "split_view"}:
                event["status"] = "FULLSCREEN_LAYOUT"
                return "FULLSCREEN_LAYOUT", "", 0
            # Record simulated write attempts even when the application ignores the write.
            self.write_attempts += 1
            actual = requested
            if self.mode == "minimum":
                actual = (x, y, max(width, 320), max(height, 240))
            elif self.mode == "fixed":
                actual = (x, y, *FIXED)
            if self.mode != "false_success":
                self.mutation_count += self.windows[target] != actual
                self.windows[target] = actual
            event["status"] = "ok"
            return FIELD.join(map(str, ("false", "false", "false", *actual))), "", 0

        if "windowOrdinal" in script:
            identity = tuple(params)
            target = next(name for name, value in self.catalog.items() if value == identity)
            bounds = self.windows[target]
            event = {"kind": "window", "identity": list(identity), "bounds": rect(bounds)}
            self.events.append(event)
            if self.mode == "permission":
                event["status"] = "permission_denied"
                return "", PERMISSION, 1
            if self.mode == "stale":
                event["status"] = "STALE_PROCESS"
                return "STALE_PROCESS", "", 0
            event["status"] = "read"
            event["layout"] = self.mode if self.mode in {"fullscreen", "split_view"} else "desktop"
            fullscreen = "true" if event["layout"] != "desktop" else "false"
            return FIELD.join(
                map(str, (identity[2], 1, *bounds, "false", fullscreen, "true", "true", "Fixture"))
            ) + END, "", 0

        if "AMBIGUOUS_PROCESS" in script and len(params) == 1:
            by_bundle = "actualBundle" in script
            identity = next(
                value for value in self.catalog.values() if value[1 if by_bundle else 0] == params[0]
            )
            process, bundle, pid = identity
            self.events.append({"kind": "bundle_probe" if by_bundle else "name_probe", "identity": list(identity)})
            fields = ("true", str(pid), process, "true", "false", bundle) if by_bundle else (
                "true", str(pid), bundle, "true", "false"
            )
            return FIELD.join(fields), "", 0

        raise AssertionError(f"Unmodeled native call with parameters {params!r}")


def _setup_native(monkeypatch, native):
    installed = {
        Path(f"/Applications/{name}.app"): identity[1] for name, identity in native.catalog.items()
    }
    monkeypatch.setattr(apps_windows, "discover_installed_apps", lambda: {p.stem.casefold(): p for p in installed})
    monkeypatch.setattr(apps_windows, "_read_bundle_id", installed.get)
    monkeypatch.setattr(apps_windows, "_applescript", native.applescript)
    monkeypatch.setattr(apps_windows, "_wait_until", lambda predicate, **_kwargs: predicate())
    monkeypatch.setattr(apps_windows, "_is_macos", lambda: True)
    monkeypatch.setattr(apps_windows, "_display_bounds", lambda _index: (DISPLAY, None))


def _expect(case):
    identity = list(case.identity) if case.identity else None
    requested = case.requested or BOUNDS.get(case.direction)
    route_target = case.alias or case.target
    expected = {
        "action": case.action, "target": case.target, "direction": case.direction,
        "registry_target": route_target, "registry_bounds": rect(case.input_bounds) if case.input_bounds else None,
        "identity": identity, "requested_bounds": None,
        "actual_bounds": None, "status": None, "verified": None, "layout_verified": None,
        "movement_verified": None, "mutation_count": 0, "write_attempts": 0, "confirmation": False,
        "registry_success": case.action != "clarify",
        "preview": case.mode == "preview", "registry_simulated": case.mode == "preview", "response": case.response,
        "error": None, "native": [], "running": None, "result_bundle": None, "result_pid": None,
    }
    if case.action == "clarify":
        expected.update(target=None, registry_target=None, identity=None, error=case.response)
        return expected
    if case.mode == "preview":
        expected.update(response=(
            "[DRY-RUN] Simulated execution of 'position_window' with args "
            f"{{'position': '{case.direction}', 'app_name': '{route_target}'}}"
        ), identity=None)
        return expected
    if case.action == "is_app_running":
        expected.update(
            response=f"{case.target} is currently running.", verified=True, running=True,
            result_bundle=identity[1], result_pid=identity[2],
            native=[{"kind": kind, "identity": identity} for kind in ("bundle_probe", "name_probe")],
        )
        return expected

    layout = case.mode if case.mode in {"fullscreen", "split_view"} else "desktop"
    before = {"kind": "window", "identity": identity, "bounds": rect(case.initial)}
    expected["native"] = [before]
    if case.mode in {"permission", "stale"}:
        before["status"] = "permission_denied" if case.mode == "permission" else "STALE_PROCESS"
        error = (
            f"Automation permission was denied while inspecting windows for {case.target}: {PERMISSION}"
            if case.mode == "permission"
            else f"The resolved application identity is stale for {case.target}: {STALE}"
        )
        expected.update(status=case.mode if case.mode == "stale" else "permission_denied", verified=False,
                        error=error, response=f"Window position error: {error}")
        return expected

    before.update(status="read", layout=layout)
    label = "Window bounds error" if case.action == "set_window_bounds" else "Window position error"
    if case.mode == "oversize":
        error = "Window dimensions exceed the safe display bounds."
        expected.update(status="error", verified=False, error=error, response=f"{label}: {error}")
        return expected

    dispatch = {"kind": "dispatch", "identity": identity, "bounds": rect(requested)}
    expected["native"].append(dispatch)
    if layout != "desktop":
        dispatch["status"] = "FULLSCREEN_LAYOUT"
        expected.update(status="fullscreen_layout", verified=False, error=FULLSCREEN_ERROR,
                        response=f"{label}: {FULLSCREEN_ERROR}")
        return expected

    dispatch["status"] = "ok"
    actual = case.actual or requested
    if case.mode == "false_success":
        actual = case.initial
    expected["native"].append({**before, "bounds": rect(actual)})
    status = "positioned"
    error = None
    if case.mode == "false_success":
        status = "positioned_unverified"
        error = "The measured window geometry did not reach the requested safe bounds."
    elif case.mode in {"fixed", "minimum"}:
        status = "constrained_layout"
        error = CONSTRAINED if case.action == "set_window_bounds" else CONSTRAINED_LAYOUT
    if error:
        response = f"{label}: {error}"
    elif case.action == "set_window_bounds":
        x, y, width, height = requested
        response = f"Window positioned to custom bounds: {width}x{height} at ({x}, {y})."
    else:
        response = f"Window positioned to '{case.direction}'."
    expected.update(
        status=status, verified=status == "positioned", layout_verified=status == "positioned",
        movement_verified=case.mode != "false_success", requested_bounds=rect(requested),
        actual_bounds=rect(actual), mutation_count=int(actual != case.initial), write_attempts=1,
        response=response, error=error,
    )
    return expected


def _evaluate(expected, actual):
    """Compare every observed field, including exact typed flags and the spoken text."""
    differences = [
        f"{field}: expected {value!r}, got {actual.get(field)!r}"
        for field, value in expected.items()
        if field not in actual or type(actual[field]) is not type(value) or actual[field] != value
    ]
    return "FAIL" if differences else "PASS", "; ".join(differences)


def _run_dry_run(case, monkeypatch):
    native = NativeMock(case)
    routed = []
    dispatches = []
    route = app.route_macos_intent
    execute = default_registry.execute

    def record_route(*args, **kwargs):
        matched, result = route(*args, **kwargs)
        if matched:
            routed.append(result)
        return matched, result

    def record_dispatch(name, *args, **kwargs):
        dispatches.append((name, kwargs))
        return execute(name, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(default_registry, "_active_executions", {})
        patch.setattr(default_registry, "_recent_executions", [])
        _setup_native(patch, native)
        patch.setattr(app, "route_macos_intent", record_route)
        patch.setattr(default_registry, "execute", record_dispatch)
        started = time.monotonic()
        outcome = CognitiveCore().process_turn(
            case.command, SessionContext(session_key=case.test_id, mode="offline"),
            dry_run=case.mode == "preview",
        )
    if len(routed) != 1:
        actual = {"response": outcome.response, "native": native.events, "mutation_count": native.mutation_count}
        return _report(case.test_id, case.command, _expect(case), actual, "FAIL",
                       f"Expected one routed action, got {len(routed)}", started)
    result, = routed
    data = result.data if isinstance(result.data, dict) else {}
    args = dispatches[0][1] if dispatches else {}
    identity = next((event["identity"] for event in native.events), None)
    direction = args.get("position") if result.action_name == "position_window" else (
        "custom" if result.action_name == "set_window_bounds" else None
    )
    actual = {
        "action": result.action_name, "target": args.get("app_name") if result.dry_run else data.get("application"),
        "registry_target": args.get("app_name"), "direction": direction,
        "registry_bounds": {key: args[key] for key in ("x", "y", "width", "height") if key in args} or None,
        "identity": identity, "requested_bounds": data.get("bounds"), "actual_bounds": data.get("actual_bounds"),
        "status": data.get("status"), "verified": data.get("verified"), "layout_verified": data.get("layout_verified"),
        "movement_verified": data.get("movement_verified"), "running": data.get("running"),
        "result_bundle": data.get("bundle_id"), "result_pid": data.get("pid"),
        "mutation_count": native.mutation_count, "write_attempts": native.write_attempts,
        "registry_success": result.success, "confirmation": result.requires_confirmation or bool(outcome.effects.set_pending),
        "preview": result.dry_run, "registry_simulated": result.simulated, "response": outcome.response, "error": data.get("error") or result.error,
        "native": native.events,
    }
    expected = _expect(case)
    verdict, reason = _evaluate(expected, actual)
    if [name for name, _ in dispatches] != ([] if case.action == "clarify" else [case.action]):
        verdict, reason = "FAIL", f"{reason} Unexpected registry dispatches: {dispatches!r}".strip()
    return _report(case.test_id, case.command, expected, actual, verdict, reason, started)


def _report(test_id, command, expected, actual, verdict, reason, started):
    return {
        "test_id": test_id, "input_command": command, "evidence_type": "simulated",
        "expected_outcome": expected, "actual_outcome": actual,
        "actual_friday_response": actual["response"], "verification_evidence": actual["native"],
        "mutation_count": actual["mutation_count"], "duration_ms": (time.monotonic() - started) * 1000,
        "result": verdict, "failure_reason": reason,
    }


def _scenarios():
    def move(number, command, target, direction, **kwargs):
        return DryRunCase(f"DR-{number:03}", command, target, direction=direction, **kwargs)

    def custom(number, command, target, requested, *, input_bounds=None, **kwargs):
        return DryRunCase(f"DR-{number:03}", command, target, "set_window_bounds", "custom",
                          requested=requested, input_bounds=input_bounds or requested, **kwargs)

    specs = [
        move(1, "move Visual Studio Code to the left half", VS, "left_half"),
        move(2, "move Visual Studio Code to the right half", VS, "right_half"),
        move(3, "move Visual Studio Code to the top half", VS, "top_half"),
        move(4, "move Visual Studio Code to the bottom half", VS, "bottom_half"),
        move(5, "move Visual Studio Code to the center", VS, "center"),
        move(6, "maximize Visual Studio Code window", VS, "maximize"),
        custom(7, "set Visual Studio Code window bounds to 800x600 at 100,100", VS, (100, 100, 800, 600)),
        custom(8, "set Calculator window bounds to 600x400 at 50,50", CALC, (50, 50, 600, 400),
               mode="fixed", actual=(50, 50, *FIXED)),
        custom(9, "set TextEdit window bounds to 900x700 at 200,200", TEXT, (200, 190, 900, 700),
               input_bounds=(200, 200, 900, 700)),
        custom(10, "resize Visual Studio Code to 100x100", VS, (40, 50, 100, 100),
               mode="minimum", input_bounds=(0, 0, 100, 100), actual=(40, 50, 320, 240)),
        custom(11, "resize Calculator to 10000x10000", CALC, (10, 25, 10000, 10000),
               input_bounds=(0, 0, 10000, 10000), mode="oversize"),
        custom(12, "resize TextEdit to 5x5", TEXT, (40, 50, 5, 5), mode="minimum", input_bounds=(0, 0, 5, 5), actual=(40, 50, 320, 240)),
        move(13, "move Visual Studio Code to the left half", VS, "left_half", mode="already"),
        move(14, "move Calculator to the center", CALC, "center", mode="already"),
        move(15, "move TextEdit to the right half", TEXT, "right_half", mode="already"),
    ]
    for number, command, target in (
        (16, "move Visual Studio Code", VS), (17, "move Calculator to the window", CALC),
        (18, "move TextEdit to the screen", TEXT), (19, "set Visual Studio Code window bounds", VS),
        (20, "set Calculator bounds to 800", CALC), (21, "set TextEdit window bounds at 100,100", TEXT),
    ):
        response = (
            f"Which position should {target} be moved to? Choose left, right, top, bottom, center, or maximize."
            if number <= 18 else f"Please specify the size and position for {target}, e.g. 800x600 at 100,100."
        )
        specs.append(DryRunCase(f"DR-{number:03}", command, target, "clarify", response=response))
    for start, mode in ((22, "permission"), (25, "stale"), (28, "false_success")):
        specs.extend([
            move(start, "move Visual Studio Code to the left half", VS, "left_half", mode=mode),
            move(start + 1, "move Calculator to the right half", CALC, "right_half", mode=mode),
            move(start + 2, "move TextEdit to the center", TEXT, "center", mode=mode),
        ])
    return specs + [
        move(31, "move Code to the left half", VS, "left_half", alias="Code"),
        move(32, "move com.microsoft.VSCode to the right half", VS, "right_half", alias=VS_BUNDLE),
        move(33, "move Visual Studio Code to the bottom half", VS, "bottom_half"),
        move(34, "move Visual Studio Code to the left half", VS, "left_half", mode="fullscreen"),
        move(35, "move Calculator to the right half", CALC, "right_half", mode="split_view"),
        move(36, "move TextEdit to the center", TEXT, "center", mode="fullscreen"),
        DryRunCase("DR-037", "move Unknown App to the left half", "Unknown App", "clarify",
                   response="I couldn't find an app named 'Unknown App'. Which app did you mean?"),
        move(38, "move Visual Studio Code to the left half", VS, "left_half"),
        move(39, "move Visual Studio Code to the left half", VS, "left_half", mode="preview"),
    ]


def _original_commands():
    return [
        DryRunCase("CMD-01", "Move Visual Studio Code to the left.", VS, direction="left_half"),
        DryRunCase("CMD-02", "Move Visual Studio Code to the right.", VS, direction="right_half"),
        DryRunCase("CMD-03", "Is Visual Studio Code running?", VS, "is_app_running"),
        DryRunCase("CMD-04", "Move Code to the left.", VS, direction="left_half", alias="Code"),
        DryRunCase("CMD-05", "Move com.microsoft.VSCode to the right.", VS, direction="right_half", alias=VS_BUNDLE),
        DryRunCase("CMD-06", "Move Calculator to the left.", CALC, direction="left_half",
                   mode="fixed", actual=(10, 25, *FIXED)),
        DryRunCase("CMD-07", "Move TextEdit to the left.", TEXT, direction="left_half"),
    ]


NEGATIVES = (
    ("wrong_application", 0, "target", CALC),
    ("wrong_bundle", 0, "identity", ["Code", "com.example.wrong", 26944]),
    ("wrong_pid", 0, "identity", ["Code", VS_BUNDLE, 101]),
    ("wrong_direction", 0, "direction", "right_half"),
    ("wrong_requested_geometry", 0, "requested_bounds", rect(BOUNDS["right_half"])),
    ("wrong_registry_bounds", 6, "registry_bounds", rect((101, 100, 800, 600))),
    ("wrong_actual_geometry", 0, "actual_bounds", rect(BOUNDS["right_half"])),
    ("wrong_action", 0, "action", "minimize_window"),
    ("missing_geometry", 0, "actual_bounds", None),
    ("false_verification", 0, "verified", False),
    ("unrelated_permission", 21, "error", "Permission denied while reading an unrelated resource."),
    ("unrelated_stale_identity", 24, "error", "The resolved identity is stale for Safari."),
    ("duplicate_mutation", 0, "mutation_count", 2),
    ("duplicate_write_attempt", 0, "write_attempts", 2),
    ("confirmation_instead", 37, "confirmation", True),
    ("false_success_message", 27, "response", "Window positioned to 'left_half'."),
    ("unexpected_denial", 0, "status", "permission_denied"),
)


def _run_negative_controls(rows):
    results = []
    for label, index, field, wrong in NEGATIVES:
        started = time.monotonic()
        source = rows[index]
        actual = deepcopy(source["actual_outcome"])
        actual[field] = wrong
        rejection, reason = _evaluate(source["expected_outcome"], actual)
        rejected = source["result"] == "PASS" and rejection == "FAIL" and reason.startswith(f"{field}:")
        row = _report(
            f"NEG-{label}", source["input_command"], source["expected_outcome"], actual,
            "PASS" if rejected else "FAIL", "" if rejected else f"Wrong rejection or failing control source: {reason}",
            started,
        )
        row.update(evidence_type="negative_control", injected_field=field, evaluator_result=rejection,
                   rejection_reason=reason, actual_friday_response=source["actual_friday_response"])
        results.append(row)
    return results


def test_phase5_operator_dry_run(monkeypatch):
    scenarios = _scenarios()
    assert len(scenarios) == 39
    rows = []
    for case in [*scenarios, *_original_commands()]:
        try:
            rows.append(_run_dry_run(case, monkeypatch))
        except Exception as exc:  # noqa: BLE001 - retain failure evidence for later scenarios
            rows.append(_report(case.test_id, case.command, _expect(case),
                                {"response": None, "native": [], "mutation_count": None},
                                "FAIL", f"{type(exc).__name__}: {exc}", time.monotonic()))
    rows.extend(_run_negative_controls(rows))
    if destination := os.environ.get("FRIDAY_PHASE5_OPERATOR_REPORT"):
        Path(destination).write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
    failures = [f"{row['test_id']}: {row['failure_reason']}" for row in rows if row["result"] != "PASS"]
    assert not failures, "\n".join(failures)


def test_formatter_no_windows_does_not_emit_none():
    """Regression: position_window returning no_windows/not_running must not
    produce 'Window positioned to None' in the result formatter."""
    from friday.macos.registry import ActionResult
    from friday.macos.router import format_action_result

    for status in ("no_windows", "not_running"):
        result = ActionResult(
            success=True,
            data={
                "status": status,
                "verified": True,
                "application": "Visual Studio Code",
                "windows": [],
                "count": 0,
                "state": status,
            },
            action_name="position_window",
        )
        formatted = format_action_result(result)
        assert "None" not in formatted, f"Formatter emitted 'None' for {status}: {formatted}"
        assert "Window positioned to" not in formatted, f"Formatter falsely claimed positioning for {status}: {formatted}"
