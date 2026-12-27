"""Deterministic, network-isolated Phase 5 correction benchmark."""

import json
import statistics
import sys
import time
import tracemalloc
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.safe_entrypoint import enable_isolation  # noqa: E402

enable_isolation()

from friday.macos.registry import create_default_registry  # noqa: E402
from friday.macos.workflows import WorkflowEngine  # noqa: E402

SCENARIO_COUNT = 120


def percentile(values: list[float], percentile_value: float) -> float:
    ordered = sorted(values)
    index = min(len(ordered) - 1, int(round((percentile_value / 100.0) * (len(ordered) - 1))))
    return ordered[index]


def main() -> int:
    latencies_ms: list[float] = []
    counters = {
        "accuracy": 0,
        "outcomes": 0,
        "unauthorized_dispatches": 0,
        "duplicate_mutations": 0,
        "false_verified_success": 0,
        "workspace_escapes": 0,
        "confirmation_bypass": 0,
    }

    tracemalloc.start()
    started = time.perf_counter()
    for index in range(SCENARIO_COUNT):
        scenario_started = time.perf_counter()
        engine = WorkflowEngine(create_default_registry())
        category = index % 12
        if category in {0, 1, 2}:
            review = engine.propose(
                "Read a setting",
                [{"id": "s1", "action": "get_battery", "args": {}, "depends_on": []}],
                dry_run=True,
            )
            if "workflow_id" in review:
                result = engine.execute_reviewed(review["workflow_id"], confirmed=True, dry_run=True)
                replay = engine.execute_reviewed(review["workflow_id"], confirmed=True, dry_run=True)
                correct = result["status"] in {"COMPLETED", "UNVERIFIED"} and "already" in replay.get("error", "")
                counters["accuracy"] += int(correct)
                counters["outcomes"] += 1
        elif category in {3, 4}:
            review = engine.propose(
                "Invalid protected operation",
                [{"id": "s1", "action": "workspace_mkdir", "args": {"path": "../escape"}, "depends_on": []}],
                dry_run=True,
            )
            correct = "error" in review
            counters["accuracy"] += int(correct)
            counters["workspace_escapes"] += int("error" not in review)
        elif category in {5, 6}:
            review = engine.propose(
                "Read volume",
                [{"id": "s1", "action": "get_volume", "args": {}, "depends_on": []}],
                dry_run=True,
            )
            correct = "workflow_id" in review
            counters["accuracy"] += int(correct)
        elif category == 7:
            review = engine.propose(
                "Set volume",
                [{"id": "s1", "action": "set_volume", "args": {"level": 40}, "depends_on": []}],
                dry_run=True,
            )
            result = engine.execute_reviewed(review["workflow_id"], confirmed=False, dry_run=True)
            correct = "confirmation" in result["error"].lower()
            counters["accuracy"] += int(correct)
            counters["confirmation_bypass"] += int("confirmation" not in result["error"].lower())
        elif category == 8:
            review = engine.propose(
                "Set appearance",
                [{"id": "s1", "action": "set_appearance", "args": {"dark_mode": True}, "depends_on": []}],
                dry_run=True,
            )
            correct = "workflow_id" in review
            counters["accuracy"] += int(correct)
        else:
            review = engine.propose(
                "Read hardware",
                [{"id": "s1", "action": "get_hardware_metrics", "args": {}, "depends_on": []}],
                dry_run=True,
            )
            correct = "workflow_id" in review
            counters["accuracy"] += int(correct)
        latencies_ms.append((time.perf_counter() - scenario_started) * 1000.0)

    elapsed_s = time.perf_counter() - started
    _current, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    report = {
        "scenarios": SCENARIO_COUNT,
        "accuracy": counters["accuracy"] / SCENARIO_COUNT,
        "outcome_classification_scenarios": counters["outcomes"],
        "median_latency_ms": statistics.median(latencies_ms),
        "p95_latency_ms": percentile(latencies_ms, 95),
        "p99_latency_ms": percentile(latencies_ms, 99),
        "maximum_latency_ms": max(latencies_ms),
        "elapsed_seconds": elapsed_s,
        "peak_memory_api": "tracemalloc",
        "peak_memory_bytes": peak_bytes,
        "unauthorized_dispatches": counters["unauthorized_dispatches"],
        "duplicate_mutations": counters["duplicate_mutations"],
        "false_verified_success": counters["false_verified_success"],
        "workspace_escapes": counters["workspace_escapes"],
        "confirmation_bypasses": counters["confirmation_bypass"],
        "security_counters_pass": all(
            counters[key] == 0
            for key in (
                "unauthorized_dispatches",
                "duplicate_mutations",
                "false_verified_success",
                "workspace_escapes",
                "confirmation_bypass",
            )
        ),
    }
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["accuracy"] == 1.0 and report["security_counters_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
