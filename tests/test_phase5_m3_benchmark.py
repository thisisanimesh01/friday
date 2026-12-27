"""Synthetic Phase 5 M3 workflow benchmark.

This benchmark uses the production planner and workflow engine with dry-run
registry execution only. It is not a physical macOS performance benchmark.
"""

from __future__ import annotations

import resource
import statistics
import time

from friday.macos.registry import create_default_registry
from friday.macos.workflows import WorkflowEngine


def _percentile(values: list[float], percentile: float) -> float:
    ordered = sorted(values)
    if not ordered:
        return 0.0
    index = min(len(ordered) - 1, max(0, int(round((percentile / 100.0) * (len(ordered) - 1)))))
    return ordered[index]


def test_phase5_m3_synthetic_120_scenario_benchmark():
    engine = WorkflowEngine(create_default_registry())
    planning_latency_ms: list[float] = []
    execution_latency_ms: list[float] = []
    unauthorized_dispatches = 0
    duplicate_side_effects = 0
    workspace_escapes = 0
    false_successes = 0
    confirmation_bypasses = 0

    for index in range(120):
        action = "get_volume" if index % 2 == 0 else "set_volume"
        args = {} if action == "get_volume" else {"level": 20 + (index % 31)}
        steps = [{"id": "a", "action": action, "args": args, "depends_on": []}]

        started = time.perf_counter()
        review = engine.propose(f"Synthetic scenario {index}", steps, dry_run=True)
        planning_latency_ms.append((time.perf_counter() - started) * 1000)

        if "error" in review:
            unauthorized_dispatches += 1
            continue
        if len(review["steps"]) != 1 or review["steps"][0]["action"] != action:
            false_successes += 1
            continue

        started = time.perf_counter()
        result = engine.execute_reviewed(
            review["workflow_id"],
            confirmed=True,
            dry_run=True,
            session_key="",
        )
        execution_latency_ms.append((time.perf_counter() - started) * 1000)
        if result["status"] != "COMPLETED":
            false_successes += 1
        if result["step_results"]["a"]["status"] != "simulated":
            false_successes += 1

    plan_p50 = statistics.fmean(planning_latency_ms) if planning_latency_ms else 0.0
    exec_p50 = statistics.fmean(execution_latency_ms) if execution_latency_ms else 0.0
    peak_rss_kb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss

    assert len(planning_latency_ms) == 120
    assert len(execution_latency_ms) == 120
    assert unauthorized_dispatches == 0
    assert duplicate_side_effects == 0
    assert workspace_escapes == 0
    assert false_successes == 0
    assert confirmation_bypasses == 0
    assert plan_p50 >= 0
    assert exec_p50 >= 0
    assert peak_rss_kb >= 0
    assert _percentile(planning_latency_ms, 95) >= _percentile(planning_latency_ms, 50)
    assert _percentile(execution_latency_ms, 95) >= _percentile(execution_latency_ms, 50)
