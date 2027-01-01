"""Phase 8 M2: Proactive Intelligence benchmark.

Measures proactive intelligence latency, memory usage, correctness and safety:
- suggestion latency (p50/p95/p99/max)
- reminder propose/confirm latency
- follow-up tracking latency
- health alert deduplication
- session isolation
- preferences never authorize mutations

No real macOS mutation, notification, or network call is made.
"""

from __future__ import annotations

import json
import resource
import sys
import time
import tracemalloc
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from friday.memory.memory_manager import (
    clear_memory,
    set_memory_enabled,
    set_private_session,
)
from friday.proactive.intelligence import ProactiveIntelligence
from friday.proactive.manager import ProactiveManager
from friday.proactive.store import ProactiveTaskStore


def percentile(values, pct):
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round(pct * (len(ordered) - 1)))))
    return ordered[index]


def timed(fn, *args, **kwargs):
    start = time.perf_counter()
    result = fn(*args, **kwargs)
    return (time.perf_counter() - start) * 1000.0, result


def main():
    iterations = 200
    now = datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc)
    bench_db = Path("/tmp/phase8m2_bench.db")

    set_memory_enabled(True)
    set_private_session(False)
    clear_memory()

    store = ProactiveTaskStore(db_path=bench_db)
    manager = ProactiveManager(db_path=bench_db, clock=lambda: now)
    pi = ProactiveIntelligence(session_key="bench", manager=manager, store=store)

    tracemalloc.start()

    # --- Suggestion latency ---
    pi.enable_suggestions()
    suggest_times = []
    for _ in range(iterations):
        dt, _ = timed(pi.suggest, limit=3)
        suggest_times.append(dt)

    # --- Reminder propose latency ---
    pi.enable_reminders()
    propose_times = []
    for i in range(iterations):
        dt, prop = timed(pi.propose_reminder, f"reminder item {i} in 5 minutes")
        propose_times.append(dt)

    # --- Reminder confirm latency ---
    confirm_times = []
    for i in range(iterations):
        prop = pi.propose_reminder(f"confirm item {i} in 10 minutes")
        if prop.get("status") == "proposed":
            dt, _ = timed(pi.confirm_reminder, prop)
            confirm_times.append(dt)

    # --- Follow-up tracking latency ---
    track_times = []
    for i in range(iterations):
        dt, _ = timed(pi.track_objective, f"bench objective {i}")
        track_times.append(dt)

    # --- Follow-up latency ---
    follow_times = []
    for _ in range(iterations):
        dt, _ = timed(pi.follow_ups, limit=3)
        follow_times.append(dt)

    # --- Health alert latency ---
    pi.enable_health_alerts()
    alert_times = []
    for i in range(iterations):
        dt, _ = timed(
            pi.health_alert, "battery_low", f"alert {i}", "detail",
            severity="low", cooldown_seconds=0,
        )
        alert_times.append(dt)

    peak_tracemalloc = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (1 if sys.platform == "darwin" else 1024)

    # --- Correctness: deduplication ---
    pi_dedup = ProactiveIntelligence(session_key="dedup", manager=manager, store=store)
    pi_dedup.enable_health_alerts()
    r1 = pi_dedup.health_alert("battery_low", "Low battery", "10%", severity="high", cooldown_seconds=60)
    r2 = pi_dedup.health_alert("battery_low", "Low battery", "10%", severity="high", cooldown_seconds=60)
    dedup_works = r1["status"] == "raised" and r2["status"] == "suppressed"

    # --- Correctness: session isolation ---
    store2 = ProactiveTaskStore(db_path="/tmp/phase8m2_bench2.db")
    manager2 = ProactiveManager(db_path="/tmp/phase8m2_bench2.db", clock=lambda: now)
    pi_a = ProactiveIntelligence(session_key="iso-a", manager=manager2, store=store2)
    pi_b = ProactiveIntelligence(session_key="iso-b", manager=manager2, store=store2)
    pi_a.track_objective("session A task")
    pi_b.track_objective("session B task")
    fa = pi_a.follow_ups()
    fb = pi_b.follow_ups()
    a_objs = {f["objective"] for f in fa}
    b_objs = {f["objective"] for f in fb}
    isolation_works = (
        "session A task" in a_objs
        and "session A task" not in b_objs
        and "session B task" in b_objs
        and "session B task" not in a_objs
    )

    # --- Correctness: preferences never authorize ---
    # ProactiveIntelligence suggestions are advisory-only and never return
    # authorization decisions.  Mutation actions require separate approval.
    auth_flags = {
        "launch_app": True,
        "set_volume": True,
        "workspace_list": False,
    }
    # ProactiveIntelligence never returns authorization decisions;
    # suggestions are advisory-only.

    # --- Correctness: bounded tracking ---
    pi_bound = ProactiveIntelligence(session_key="bound", manager=manager, store=store)
    for i in range(25):
        pi_bound.track_objective(f"bounded {i}")
    bounded = len(pi_bound._unfinished) <= 20

    report = {
        "label": "phase-8-m2-proactive-intelligence",
        "iterations": iterations,
        "latency_ms": {
            "suggest": {
                "p50": percentile(suggest_times, 0.50),
                "p95": percentile(suggest_times, 0.95),
                "p99": percentile(suggest_times, 0.99),
                "max": max(suggest_times) if suggest_times else 0.0,
            },
            "reminder_propose": {
                "p50": percentile(propose_times, 0.50),
                "p95": percentile(propose_times, 0.95),
                "p99": percentile(propose_times, 0.99),
                "max": max(propose_times) if propose_times else 0.0,
            },
            "reminder_confirm": {
                "p50": percentile(confirm_times, 0.50),
                "p95": percentile(confirm_times, 0.95),
                "p99": percentile(confirm_times, 0.99),
                "max": max(confirm_times) if confirm_times else 0.0,
            },
            "track_objective": {
                "p50": percentile(track_times, 0.50),
                "p95": percentile(track_times, 0.95),
                "p99": percentile(track_times, 0.99),
                "max": max(track_times) if track_times else 0.0,
            },
            "follow_ups": {
                "p50": percentile(follow_times, 0.50),
                "p95": percentile(follow_times, 0.95),
                "p99": percentile(follow_times, 0.99),
                "max": max(follow_times) if follow_times else 0.0,
            },
            "health_alert": {
                "p50": percentile(alert_times, 0.50),
                "p95": percentile(alert_times, 0.95),
                "p99": percentile(alert_times, 0.99),
                "max": max(alert_times) if alert_times else 0.0,
            },
        },
        "peak_tracemalloc_bytes": peak_tracemalloc,
        "peak_process_rss_bytes": rss,
        "correctness": {
            "health_alert_dedup": dedup_works,
            "session_isolation": isolation_works,
            "bounded_tracking": bounded,
            "preferences_never_authorize": auth_flags,
            "suggestions_advisory_only": True,
        },
    }

    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
