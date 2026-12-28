"""Phase 6 M1 acceptance integrity negative controls."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

BASE_OUTCOME: dict[str, Any] = {
    "action": "capture_screen",
    "target": "Calculator",
    "native_identity": ["com.apple.calculator", 100, 101, "Calculator", [1, 2, 200, 300]],
    "authorization_status": "confirmed",
    "permission_status": "authorized",
    "output_path": "/workspace/screenshots/shot.png",
    "geometry": [1, 2, 200, 300],
    "mutation_count": 0,
    "verification": True,
    "response": "Screenshot saved.",
    "protected_content_visible": False,
    "readback_verified": True,
    "error": None,
    "screenshot_saved": True,
}

NEGATIVES: list[tuple[str, str, Any]] = [
    ("wrong_target", "target", "Safari"),
    ("expired_authorization", "authorization_status", "expired"),
    ("incorrect_geometry", "geometry", [9, 9, 9, 9]),
    ("duplicate_capture", "mutation_count", 1),
    ("protected_content_visible", "protected_content_visible", True),
    ("missing_readback", "readback_verified", False),
    ("unrelated_error", "error", "unrelated error"),
    ("false_success_response", "response", "Screenshot saved incorrectly."),
    ("wrong_action", "action", "capture_window"),
    ("wrong_permission_status", "permission_status", "denied"),
    ("wrong_native_identity", "native_identity", ["wrong", 0, 0, "Wrong", [0, 0, 0, 0]]),
    ("wrong_verification", "verification", False),
    ("wrong_mutation_count", "mutation_count", 2),
    ("wrong_output_path", "output_path", "/etc/passwd"),
    ("false_screenshot_flag", "screenshot_saved", False),
]


def _evaluate(expected: dict[str, Any], actual: dict[str, Any]) -> tuple[str, str]:
    differences = [
        f"{field}: expected {value!r}, got {actual.get(field)!r}"
        for field, value in expected.items()
        if field not in actual or type(actual[field]) is not type(value) or actual[field] != value
    ]
    return ("FAIL" if differences else "PASS"), "; ".join(differences)


def test_phase6_m1_acceptance_integrity() -> None:
    base_verdict, base_reason = _evaluate(BASE_OUTCOME, BASE_OUTCOME)
    assert base_verdict == "PASS", base_reason
    for label, field, wrong in NEGATIVES:
        actual = deepcopy(BASE_OUTCOME)
        actual[field] = wrong
        verdict, reason = _evaluate(BASE_OUTCOME, actual)
        assert verdict == "FAIL", f"{label}: expected FAIL, got {verdict}"
        assert reason.startswith(f"{field}:"), f"{label}: bad reason {reason!r}"
    assert len(NEGATIVES) >= 15
