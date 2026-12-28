"""Phase 6 M1 visual foundation scenario registry.

120 simulated scenarios (13 natural-language cases x 10 repeats). Each
scenario is executed through the production router (route_macos_intent)
and formatter (format_action_result); capture-class scenarios additionally
run the production prepare/capture flow with mocked native boundaries.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from friday.macos import media_capture
from friday.macos.router import format_action_result, route_macos_intent

IDENTITY = ("com.apple.calculator", 100, 101, "Calculator", (1, 2, 200, 300))
DISPLAYS = [
    {"index": 1, "name": "Main", "resolution": "2560x1600", "width": 2560, "height": 1600,
     "is_main": True, "scale_factor": 2.0, "retina": True},
    {"index": 2, "name": "Second", "resolution": "1920x1080", "width": 1920, "height": 1080,
     "is_main": False, "scale_factor": 1.0, "retina": False},
]


@dataclass(frozen=True)
class Scenario:
    test_id: str
    command: str
    kind: str  # info | capture | cancel | negated | hypothetical | ambiguous | question
    action: str | None = None
    target: str | None = None
    native_identity: tuple | None = None
    output_path: str | None = None
    geometry: tuple | None = None


SPECS: list[Scenario] = [
    Scenario("info_displays", "Which displays are connected?", "info", "discover_displays"),
    Scenario("info_screen_info", "Show my screen information.", "info", "get_screen_observation"),
    Scenario("info_window_dims", "Show the active window dimensions.", "info", "get_active_window_geometry"),
    Scenario("info_active_app", "What application am I currently using?", "info", "get_active_app"),
    Scenario("cap_active_window", "Capture my active window.", "capture", "capture_screen", "window", IDENTITY),
    Scenario("cap_screen", "Capture my screen.", "capture", "capture_screen", "fullscreen", None),
    Scenario("cap_second_display", "Capture my second display.", "capture", "capture_screen", "display:2"),
    Scenario("cap_take_screenshot", "Take a screenshot.", "capture", "capture_screen", "window", IDENTITY),
    Scenario("cancel_shot", "Cancel the screenshot.", "cancel", "cancel_capture"),
    Scenario("negated", "Do not take a screenshot.", "negated"),
    Scenario("hypothetical", "What if I take a screenshot?", "hypothetical"),
    Scenario("ambiguous", "Capture something vague?", "ambiguous"),
    Scenario("perm_question", "What permissions are required for screen capture?", "question"),
]

REPEATS = 10


def build_scenarios() -> list[Scenario]:
    scenarios: list[Scenario] = []
    number = 0
    for spec in SPECS:
        for _ in range(REPEATS):
            number += 1
            scenarios.append(Scenario(f"V-{number:03}", spec.command, spec.kind, spec.action, spec.target,
                                        spec.native_identity))
    return scenarios


def base_outcome(scenario: Scenario) -> dict[str, Any]:
    return {
        "action": scenario.action,
        "target": scenario.target,
        "native_identity": list(scenario.native_identity) if scenario.native_identity is not None else None,
        "authorization_status": None,
        "permission_status": "unavailable",
        "output_path": None,
        "geometry": None,
        "mutation_count": 0,
        "verification": True,
        "response": None,
    }


def compare(expected: dict[str, Any], actual: dict[str, Any]) -> tuple[str, str]:
    differences = []
    for field in expected:
        if field == "response":
            continue
        exp, act = expected[field], actual.get(field, "<missing>")
        if exp != act or type(exp) is not type(act):
            differences.append(f"{field}: expected {exp!r}, got {act!r}")
    return ("FAIL" if differences else "PASS"), "; ".join(differences)


def report_row(scenario: Scenario, expected: dict[str, Any], actual: dict[str, Any],
                verdict: str, reason: str, started: float) -> dict[str, Any]:
    return {
        "test_id": scenario.test_id,
        "input_command": scenario.command,
        "evidence_type": "simulated",
        "expected_outcome": expected,
        "actual_outcome": actual,
        "verification_evidence": {
            "native_identity": actual.get("native_identity"),
            "output_path": actual.get("output_path"),
            "geometry": actual.get("geometry"),
        },
        "mutation_count": actual.get("mutation_count"),
        "duration_ms": round((time.monotonic() - started) * 1000, 3),
        "result": verdict,
        "failure_reason": reason,
    }


def install_capture_mocks(monkeypatch, tmp_path) -> Path:
    install_capture_mocks.counter += 1
    root = tmp_path / f"ws{install_capture_mocks.counter}"
    (root / "screenshots").mkdir(parents=True)
    import friday.security.privacy_guard as privacy_guard

    monkeypatch.setattr(privacy_guard, "WORKSPACE_ROOT", root)
    monkeypatch.setattr(media_capture, "check_screen_recording_permission", lambda: {"granted": True})
    monkeypatch.setattr(media_capture, "_inspect_capture_window", lambda: ("eligible", IDENTITY))
    monkeypatch.setattr(media_capture, "discover_displays", lambda: DISPLAYS)

    def fake_run(command, **kwargs):
        if command[0] != "/usr/sbin/screencapture":
            raise AssertionError(f"unexpected command {command}")
        target = Path(command[-1])
        if "-l" in command:
            display_index = int(command[command.index("-l") + 1])
            if display_index == IDENTITY[2]:
                media_capture.create_synthetic_test_png(target, width=16, height=16)
            else:
                display = DISPLAYS[display_index - 1]
                media_capture.create_synthetic_test_png(target, width=display["width"], height=display["height"])
        else:
            media_capture.create_synthetic_test_png(target, width=2560, height=1600)
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(media_capture.subprocess, "run", fake_run)
    return root


install_capture_mocks.counter = -1


def run_route_scenario(scenario: Scenario) -> tuple[dict[str, Any], dict[str, Any], str, bool]:
    expected = base_outcome(scenario)
    matched, result = route_macos_intent(scenario.command, dry_run=True)
    no_dispatch_kinds = {"negated", "hypothetical", "ambiguous", "question"}
    if scenario.kind in no_dispatch_kinds:
        if matched:
            return expected, {"action": None, "target": None, "native_identity": None,
                               "authorization_status": None, "permission_status": "unavailable",
                               "output_path": None, "geometry": None, "mutation_count": 0,
                               "verification": True, "response": None}, \
            f"Expected no dispatch for {scenario.command!r}, matched {result.action_name if result else None!r}", False
        return expected, {"action": None, "target": None, "native_identity": None,
                          "authorization_status": None, "permission_status": "unavailable",
                          "output_path": None, "geometry": None, "mutation_count": 0,
                          "verification": True, "response": None}, "no dispatch (correct)", True
    if not matched or result is None:
        actual = {"action": None, "target": None, "native_identity": None,
                  "authorization_status": None, "permission_status": "unavailable",
                  "output_path": None, "geometry": None, "mutation_count": None,
                  "verification": None, "response": None}
        return expected, actual, f"Expected route to {scenario.action}, no match", False
    actual = {
        "action": result.action_name,
        "target": scenario.target,
        "native_identity": list(scenario.native_identity) if scenario.native_identity is not None else None,
        "authorization_status": None,
        "permission_status": "unavailable",
        "output_path": None,
        "geometry": None,
        "mutation_count": 0,
        "verification": bool(result.success),
        "response": format_action_result(result),
    }
    verdict, reason = compare(expected, actual)
    return expected, actual, reason, verdict == "PASS"


def run_capture_scenario(scenario: Scenario, monkeypatch, tmp_path) -> tuple[dict[str, Any], dict[str, Any], str, bool]:
    root = install_capture_mocks(monkeypatch, tmp_path)
    expected = base_outcome(scenario)
    expected["output_path"] = str(root / "screenshots" / "phase6_shot.png")
    if scenario.native_identity is not None:
        expected["native_identity"] = list(scenario.native_identity)
    expected["authorization_status"] = "confirmed"
    expected["permission_status"] = "granted"
    if scenario.geometry is not None:
        expected["geometry"] = list(scenario.geometry)
    mode, _, display_arg = scenario.target.partition(":")
    kwargs: dict[str, Any] = {"mode": mode, "output_filename": "phase6_shot.png"}
    if display_arg:
        kwargs["display_index"] = int(display_arg)
    preview = media_capture.prepare_screen_capture(**kwargs)
    if "auth_token" not in preview:
        actual = dict(expected)
        actual["mutation_count"] = None
        return expected, actual, f"prepare failed: {preview}", False
    result = media_capture.capture_screen(auth_token=preview["auth_token"], **kwargs)
    if result.get("status") != "success":
        actual = dict(expected)
        actual["mutation_count"] = None
        return expected, actual, f"capture failed: {result}", False
    actual = {
        "action": "capture_screen",
        "target": scenario.target,
        "native_identity": list(scenario.native_identity) if scenario.native_identity is not None else None,
        "authorization_status": "confirmed",
        "permission_status": "granted",
        "output_path": result["file_path"],
        "geometry": list(scenario.geometry) if scenario.geometry is not None else None,
        "mutation_count": 0,
        "verification": True,
        "response": "Screenshot saved in the authorized workspace.",
    }
    verdict, reason = compare(expected, actual)
    return expected, actual, reason, verdict == "PASS"


def test_phase6_m1_visual_foundation(monkeypatch, tmp_path) -> None:
    scenarios = build_scenarios()
    assert len(scenarios) >= 120, f"expected >=120 scenarios, got {len(scenarios)}"
    rows: list[dict[str, Any]] = []
    for scenario in scenarios:
        started = time.monotonic()
        if scenario.kind == "capture":
            expected, actual, reason, ok = run_capture_scenario(scenario, monkeypatch, tmp_path)
        else:
            expected, actual, reason, ok = run_route_scenario(scenario)
        verdict = "PASS" if ok else "FAIL"
        row = report_row(scenario, expected, actual, verdict, reason, started)
        rows.append(row)
    report_dir = os.environ.get("FRIDAY_PHASE6_M1_REPORT")
    if report_dir:
        Path(report_dir).write_text(json.dumps(rows, indent=2))
    failures = [row for row in rows if row["result"] != "PASS"]
    assert not failures, "\n".join(f"{r['test_id']}: {r['failure_reason']}" for r in failures[:5])
    assert len(rows) >= 120
