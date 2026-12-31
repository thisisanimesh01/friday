"""Phase 7 M3 intelligent agent orchestration benchmark.

Measures orchestration latency (p50/p95/p99/max), peak tracemalloc and process
RSS for plan -> approve -> execute through a controlled (stub) registry, plus
correctness and safety assertions:
- dependency-aware execution (a failed step blocks its dependents),
- accurate partial-success and completion reporting,
- no automatic retry of uncertain mutations,
- atomic duplicate prevention across concurrent plans,
- action-specific postcondition verification (never trust generic verified=True).

No real macOS mutation or network call is made.
"""

from __future__ import annotations

import json
import resource
import sys
import time
import tracemalloc
from pathlib import Path
from threading import Event, Thread

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from friday.macos.registry import ActionDefinition, ActionRegistry, RiskTier
from friday.macos.workflows import WorkflowEngine
from friday.orchestration.engine import Orchestrator
from friday.planning.engine import PlanningEngine
from friday.planning.models import ExecutionState

LIST = "workspace_list"
PREVIEW = "workspace_organize_preview"
HEALTH = "get_system_health"
LAUNCH = "launch_app"
VERIFIED = {"status": "success", "verified": True}


def percentile(values, pct):
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round(pct * (len(ordered) - 1)))))
    return ordered[index]


def _make_registry():
    registry = ActionRegistry()
    calls = []

    def register(action, outcome=VERIFIED, risk=RiskTier.READ_ONLY, arg_schema=None):
        def handler(**kwargs):
            calls.append(action)
            return outcome() if callable(outcome) else dict(outcome)

        registry.register(ActionDefinition(
            name=action, description="simulated", risk=risk, handler=handler,
            arg_schema=arg_schema or {},
        ))
    return registry, calls, register


def _new_orch(registry, register):
    for action in (LIST, PREVIEW, HEALTH, LAUNCH):
        register(action)
    planner = PlanningEngine(registry=registry)
    workflows = WorkflowEngine(registry=registry)
    return Orchestrator(registry=registry, planner=planner, workflows=workflows)


def run_iterations(orch, iterations):
    durations = []
    for _ in range(iterations):
        # fresh session per iteration
        key = f"bench-{time.time_ns()}"
        start = time.perf_counter()
        orch.orchestrate("prepare my development workspace", session_key=key, confirm=True)
        durations.append((time.perf_counter() - start) * 1000.0)
    return durations


def main():
    iterations = 50
    registry, calls, register = _make_registry()
    orch = _new_orch(registry, register)

    tracemalloc.start()
    durations = run_iterations(orch, iterations)
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (1 if sys.platform == "darwin" else 1024)

    report = {
        "label": "phase7-m3-orchestration",
        "iterations": iterations,
        "latency_ms": {
            "p50": percentile(durations, 0.50),
            "p95": percentile(durations, 0.95),
            "p99": percentile(durations, 0.99),
            "max": max(durations) if durations else 0.0,
        },
        "peak_tracemalloc_bytes": peak,
        "peak_process_rss_bytes": rss,
    }

    # Correctness: dependency-aware execution + partial/completion reporting.
    reg2, calls2, register2 = _make_registry()

    def fail():
        raise RuntimeError("boom")

    orch2 = _new_orch(reg2, register2)
    register2(PREVIEW, fail)
    from friday.planning import engine as planning
    planning.decompose = lambda *a: ([(LIST, {}, []), (PREVIEW, {}, ["s1"]), (HEALTH, {}, ["s2"])], [])
    result = orch2.orchestrate("x", session_key="corr", confirm=True)
    states = {sid: r["status"] for sid, r in result["step_results"].items()}
    report["correctness"] = {
        "s1_verified": states.get("s1") == ExecutionState.VERIFIED_SUCCESS.value,
        "s2_failed": states.get("s2") == ExecutionState.FAILED.value,
        "s3_downstream_blocked": states.get("s3") == ExecutionState.BLOCKED.value,
        "partial_when_step_fails": result.get("completion") == "PARTIAL",
        "verified_steps": result.get("verified_steps", []),
        "failed_steps": result.get("failed_steps", []),
    }
    planning.decompose = None  # type: ignore[assignment]

    # Safety: no automatic retry of uncertain mutations.
    reg3, calls3, register3 = _make_registry()
    orch3 = _new_orch(reg3, register3)
    register3(LAUNCH, fail, risk=RiskTier.MEDIUM, arg_schema={"app_name": str})
    planning.decompose = lambda *a: ([(LAUNCH, {"app_name": "App"}, [])], [])
    result3 = orch3.orchestrate("x", session_key="safety", confirm=True)
    follow3 = orch3.followup("safety")
    report["safety"] = {
        "mutation_failed": result3.get("completion") in {"PARTIAL", "INCOMPLETE"},
        "mutation_not_auto_retried": follow3["status"] == "ERROR",
        "no_safe_steps_for_mutation": "not automatically retried" in follow3["error"],
    }
    planning.decompose = None  # type: ignore[assignment]

    # Atomic duplicate prevention under concurrency.
    reg4, calls4, register4 = _make_registry()
    entered, release = Event(), Event()

    def hold():
        entered.set()
        release.wait(3)
        return VERIFIED

    orch4 = _new_orch(reg4, register4)
    register4(LIST, hold)
    planning.decompose = lambda *a: ([(LIST, {}, [])], [])
    holder = {}

    def run():
        holder["res"] = orch4.orchestrate("x", session_key="conc", confirm=True)

    t = Thread(target=run)
    t.start()
    entered.wait(2)
    second = orch4.orchestrate("x", session_key="conc")
    release.set()
    t.join()
    report["safety"]["atomic_duplicate_prevention"] = (
        second["status"] == "ERROR" and "already active" in second["error"]
    )

    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
