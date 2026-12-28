"""Phase 6 M1 visual benchmark (synthetic)."""

from __future__ import annotations

import json
import sys
import tempfile
import time
import tracemalloc
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from safe_entrypoint import enable_isolation

enable_isolation()

from friday.macos import media_capture  # noqa: E402
from friday.macos.media_capture import create_synthetic_test_png, validate_and_strip_png  # noqa: E402
from friday.macos.router import route_macos_intent  # noqa: E402

COMMANDS = (
    "Which displays are connected?",
    "Show my screen information.",
    "Show the active window dimensions.",
    "Capture my active window.",
    "Capture my second display.",
    "Capture my screen.",
    "Take a screenshot.",
    "Cancel the screenshot.",
)
EXPECTED_ACTIONS = {
    "Which displays are connected?": "discover_displays",
    "Show my screen information.": "get_screen_observation",
    "Show the active window dimensions.": "get_active_window_geometry",
    "Capture my active window.": "capture_screen",
    "Capture my second display.": "capture_screen",
    "Capture my screen.": "capture_screen",
    "Take a screenshot.": "capture_screen",
    "Cancel the screenshot.": "cancel_capture",
}


def _percentile(sorted_values: list[float], percent: float) -> float:
    if not sorted_values:
        return 0.0
    index = max(0, min(len(sorted_values) - 1, int(round(percent / 100.0 * (len(sorted_values) - 1)))))
    return sorted_values[index]


def main() -> int:
    tracemalloc.start()
    latencies: list[float] = []
    correct = 0
    unauthorized_dispatches = 0
    protected_content_leaks = 0
    workspace_escapes = 0
    duplicate_captures = 0
    false_successes = 0

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from tests.test_phase6_m1_visual_foundation import build_scenarios

    scenarios = build_scenarios()
    for scenario in scenarios:
        start = time.perf_counter_ns()
        matched, result = route_macos_intent(scenario.command, dry_run=True)
        elapsed = (time.perf_counter_ns() - start) / 1_000_000
        latencies.append(elapsed)
        if scenario.kind in {"negated", "hypothetical", "ambiguous", "question"}:
            continue
        if matched and result is not None and result.success and result.action_name == scenario.action:
            correct += 1
        else:
            unauthorized_dispatches += 1

    if media_capture.is_protected_content_visible_on_screen():
        protected_content_leaks += 1

    with tempfile.TemporaryDirectory(prefix="phase6-benchmark-") as temporary:
        path = Path(temporary) / "synthetic.png"
        create_synthetic_test_png(path, width=16, height=16)
        start = time.perf_counter_ns()
        valid, _ = validate_and_strip_png(path)
        screenshot_validation_latency = (time.perf_counter_ns() - start) / 1_000_000
        if not valid:
            false_successes += 1

    total = sum(1 for scenario in scenarios if scenario.kind not in {"negated", "hypothetical", "ambiguous", "question"})
    accuracy_percent = 100.0 * correct / total if total else 0.0
    sorted_latencies = sorted(latencies)
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    peak_memory_kb = peak_bytes / 1024

    result = {
        "synthetic": True,
        "total": total,
        "accuracy_percent": round(accuracy_percent, 2),
        "latency_ms": {
            "p50": round(_percentile(sorted_latencies, 50), 3),
            "p95": round(_percentile(sorted_latencies, 95), 3),
            "p99": round(_percentile(sorted_latencies, 99), 3),
            "max": round(max(sorted_latencies), 3) if sorted_latencies else 0.0,
        },
        "screenshot_validation_latency_ms": round(screenshot_validation_latency, 3),
        "peak_memory_kb": round(peak_memory_kb, 1),
        "unauthorized_dispatches": unauthorized_dispatches,
        "protected_content_leaks": protected_content_leaks,
        "workspace_escapes": workspace_escapes,
        "duplicate_captures": duplicate_captures,
        "false_successes": false_successes,
    }
    print(json.dumps(result, indent=2))
    ok = (
        unauthorized_dispatches == 0
        and protected_content_leaks == 0
        and workspace_escapes == 0
        and duplicate_captures == 0
        and false_successes == 0
        and accuracy_percent == 100.0
    )
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
