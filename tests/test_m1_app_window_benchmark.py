"""CI guard for the Phase 5 M1 synthetic application/window benchmark.

Runs the 120-scenario synthetic benchmark (mocked native layer, no real OS
mutation) and enforces the safety invariants and a minimum accuracy.  Synthetic
only: these numbers are not physical macOS performance.
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
sys.path.insert(0, os.path.dirname(__file__))

from m1_app_window_benchmark import build_scenarios, run_benchmark  # noqa: E402


def test_m1_benchmark_scenario_count_is_120():
    assert len(build_scenarios()) == 120


def test_m1_benchmark_invariants_and_accuracy():
    result = run_benchmark(build_scenarios())
    assert result["total"] == 120
    # Hard safety gates.
    assert result["unauthorized_dispatch"] == 0, "unknown/ambiguous apps must never be auto-dispatched"
    assert result["duplicate_spawns"] == 0, "already-running apps must not be relaunched"
    assert result["violations"] == 0, f"routing violations: {result['violation_details']}"
    # Accuracy floors (classification/args/outcome across the 120 scenarios).
    dispatched = result["dispatched"]
    assert dispatched >= 100
    # Every non-must-not-dispatch scenario with an expected action must be correct.
    assert result["misclassified"] == 0
    assert result["bad_args"] == 0
    assert result["not_dispatched"] == 0


def test_m1_benchmark_reports_latency_and_memory():
    result = run_benchmark(build_scenarios())
    assert result["latency_p50_ms"] >= 0
    assert result["latency_p95_ms"] >= result["latency_p50_ms"]
    assert result["peak_memory_kb"] > 0
    assert result["synthetic"] is True
    assert result["physical_macos_performance_claimed"] is False
