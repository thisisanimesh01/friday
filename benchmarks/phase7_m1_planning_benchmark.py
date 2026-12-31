"""Phase 7 M1 planning benchmark.

Measures goal decomposition planning latency (p50/p95/p99/max), peak
tracemalloc, and process RSS for synthetic (stub-registry) and native
(production registry) runs.  Planning must not dispatch any action.
"""

from __future__ import annotations

import json
import resource
import sys
import time
import tracemalloc
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))

from friday.planning.engine import PlanningEngine


class FakeRegistry:
    def __init__(self):
        from friday.macos.registry import default_registry

        self._real = default_registry
        self.dispatches = 0

    def get(self, name):
        return self._real.get(name)

    def list_actions(self):
        return self._real.list_actions()

    def execute(self, name, **kwargs):
        self.dispatches += 1
        raise AssertionError("planning must not dispatch")


def percentile(values, pct):
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round(pct * (len(ordered) - 1)))))
    return ordered[index]


def run(engine, request, params=None, iterations=25):
    durations = []
    for _ in range(iterations):
        start = time.perf_counter()
        engine.plan(request, params=params, session_key="bench")
        durations.append((time.perf_counter() - start) * 1000.0)
    return durations


def measure(registry_factory, requests, iterations=25):
    tracemalloc.start()
    engine = PlanningEngine(registry=registry_factory())
    all_durations = []
    for request, params in requests:
        durations = run(engine, request, params, iterations)
        all_durations.extend(durations)
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (1 if sys.platform == "darwin" else 1024)
    return {
        "latency_ms": {
            "p50": percentile(all_durations, 0.50),
            "p95": percentile(all_durations, 0.95),
            "p99": percentile(all_durations, 0.99),
            "max": max(all_durations) if all_durations else 0.0,
        },
        "peak_tracemalloc_bytes": peak,
        "peak_process_rss_bytes": rss,
        "iterations": len(all_durations),
    }


def main():
    requests = [
        ("prepare my development workspace", {}),
        ("check system health", {}),
        ("list my workspaces", {}),
        ("inspect a workspace document", {"file": "notes.txt"}),
        ("calculate a document total", {"col": "total", "file": "table.csv"}),
        ("open my editor", {"app": "Safari"}),
    ]
    synthetic = {"label": "synthetic", **measure(FakeRegistry, requests)}
    from friday.macos.registry import default_registry

    native = {"label": "native", **measure(lambda: default_registry, requests)}
    report = {"synthetic": synthetic, "native": native}
    print(json.dumps(report, indent=1))
    fake = FakeRegistry()
    engine = PlanningEngine(registry=fake)
    for request, params in requests:
        engine.plan(request, params=params, session_key="check")
    assert fake.dispatches == 0, "planning dispatched actions"
    print("no action dispatches during planning")


if __name__ == "__main__":
    main()
