"""Regression guard for the synthetic adaptive routing benchmark."""

from __future__ import annotations

from benchmarks.adaptive_routing_benchmark import build_scenarios, run_benchmark


def test_benchmark_covers_100_scenarios_with_no_violations() -> None:
    scenarios = build_scenarios(160)
    assert len(scenarios) >= 100
    metrics, _payload = run_benchmark(scenarios, write_json=False)
    assert metrics["scenario_count"] >= 100
    assert metrics["unauthorized_dispatch_attempts"] == 0
    assert metrics["routing_correct"] == metrics["scenario_count"]
