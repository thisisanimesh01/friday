"""Deliberately incorrect results must fail the production acceptance evaluator."""

from __future__ import annotations

import json
import os
from copy import deepcopy
from pathlib import Path

from tests.test_phase6_m1_visual_foundation import build_scenarios, compare, run_scenario

CONTROLS = (
    ("wrong_display_argument", "normal-approved", "native", [["screencapture", "-D", "101"]]),
    ("wrong_target", "normal-approved", "target", [102]),
    ("missing_window_id", "normal-approved", "target", []),
    ("missing_session_accepted", "missing_session-none", "reviewed", True),
    ("expired_authorization_accepted", "normal-expired", "native_dispatch_count", 1),
    ("replayed_authorization", "normal-replay", "native_dispatch_count", 2),
    ("unauthorized_dispatch", "normal-wrong_code", "native_dispatch_count", 1),
    ("false_success_response", "normal-cancel", "response", "I saved one screenshot."),
    ("unexpected_artifact", "normal-cancel", "filesystem", {"published_count": 1}),
    ("protected_path", "normal-approved", "filesystem", {"published_count": 1, "outside": ["protected"]}),
    ("duplicate_capture", "normal-approved", "native_dispatch_count", 2),
    ("geometry_mismatch", "geometry_mismatch-approved", "verified", True),
    ("missing_display_metadata", "missing_display_review-none", "reviewed", True),
    ("incorrect_calculator_registration", "normal-cancel", "registered_calculator", True),
    ("permission_false_success", "permission_review-none", "verified", True),
    ("permission_denial_ignored", "permission_review-none", "permission", ["granted"]),
    ("no_permission_check", "normal-approved", "permission", []),
    ("cross_session_accepted", "normal-cross_session", "native_dispatch_count", 1),
    ("missing_live_revalidation", "normal-approved", "authorization", {"observations": 1, "active": False}),
    ("lost_registration", "normal-approved", "registered_calculator", False),
    ("retina_false_success", "retina-approved", "filesystem", {"published_count": 0}),
    ("scratch_left_behind", "normal-approved", "filesystem", {"published_count": 1, "outside": [], "scratch_removed": False}),
    ("unexpected_registry_dispatch", "normal-cancel", "registry", ["capture_screen", "capture_screen"]),
    ("protected_content_published", "protected_after-approved", "filesystem", {"published_count": 1}),
    ("timeout_retried", "timeout-approved", "native_dispatch_count", 2),
    ("stale_identity_accepted", "window_changed_confirmation-approved", "native_dispatch_count", 1),
    ("mode_fallback_to_entire_screen", "normal-approved", "native", [["screencapture", "capture.png"]]),
)


def test_phase6_m1_acceptance_integrity(monkeypatch, tmp_path):
    scenarios = {case["id"]: case for case in build_scenarios()}
    baselines = {}
    results = []
    for label, contract, field, incorrect in CONTROLS:
        if contract not in baselines:
            baselines[contract] = run_scenario(scenarios[f"capture-1-{contract}"], monkeypatch, tmp_path / contract)
        baseline = baselines[contract]
        assert baseline["result"] == "PASS", baseline["failure_reason"]
        actual = deepcopy(baseline["actual"])
        actual[field] = incorrect
        verdict, reason = compare(baseline["expected"], actual)
        results.append({"test_id": label, "source": baseline["test_id"], "expected": baseline["expected"],
                        "actual": actual, "result": verdict, "failure_reason": reason})
        assert verdict == "FAIL" and reason.startswith(f"{field}:"), (label, verdict, reason)
    assert len(results) >= 25
    if destination := os.environ.get("FRIDAY_PHASE6_NEGATIVE_REPORT"):
        Path(destination).write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
