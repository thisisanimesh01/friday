"""Phase 8 M1: Advanced Memory Intelligence benchmark.

Measures memory orchestration latency, tracemalloc and process RSS, plus
correctness and safety assertions:
- retrieval accuracy (relevant memories outrank irrelevant),
- latency (p50/p95/p99/max for store, recall, view),
- memory usage (peak tracemalloc + process RSS),
- isolation (session-separated recall),
- prompt injection (sensitive data never injected),
- preferences never authorize mutations.

No real macOS mutation or network call is made.
"""

from __future__ import annotations

import json
import resource
import sys
import time
import tracemalloc
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from friday.memory import local, records
from friday.memory.intelligence_orchestrator import MemoryIntelligence
from friday.memory.memory_manager import (
    clear_memory,
    is_memory_enabled,
    set_memory_enabled,
    set_private_session,
)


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
    local.init_db()
    records.invalidate()
    set_memory_enabled(True)
    set_private_session(False)
    clear_memory()
    records.invalidate()

    tracemalloc.start()
    iterations = 200

    # --- Store latency ---
    store_times = []
    for i in range(iterations):
        mi = MemoryIntelligence(session_key=f"bench-{i % 10}")
        dt, _ = timed(mi.remember,
                      f"My favorite item number {i} is alpha-{i}.",
                      f"Recorded item {i}.")
        store_times.append(dt)

    # --- Recall latency ---
    mi = MemoryIntelligence(session_key="bench-0")
    recall_times = []
    for i in range(iterations):
        dt, _ = timed(mi.recall, f"item number {i % 50}", limit=5)
        recall_times.append(dt)

    # --- View latency ---
    view_times = []
    for i in range(iterations):
        dt, _ = timed(mi.view)
        view_times.append(dt)

    peak_tracemalloc = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (1 if sys.platform == "darwin" else 1024)

    # --- Retrieval accuracy ---
    mi_acc = MemoryIntelligence(session_key="acc")
    mi_acc.remember("My favorite editor is VS Code.", "Recorded.")
    mi_acc.remember("I like dark mode theme.", "Recorded.")
    mi_acc.remember("The weather is rainy today.", "Recorded.")
    result = mi_acc.recall("editor theme", limit=5)
    texts = " ".join(m["user"] + " " + m["bot"] for m in result["memories"])
    editor_rank = texts.find("editor")
    weather_rank = texts.find("weather")
    retrieval_accurate = (
        editor_rank != -1 and (weather_rank == -1 or editor_rank < weather_rank)
    )

    # --- Session isolation ---
    mi_a = MemoryIntelligence(session_key="iso-a")
    mi_b = MemoryIntelligence(session_key="iso-b")
    mi_a.remember("session A secret data", "recorded")
    mi_b.remember("session B secret data", "recorded")
    ra = mi_a.recall("secret", limit=5)
    rb = mi_b.recall("secret", limit=5)
    a_texts = " ".join(m["user"] for m in ra["memories"])
    b_texts = " ".join(m["user"] for m in rb["memories"])
    isolation_ok = (
        "session A secret data" in a_texts
        and "session A secret data" not in b_texts
        and "session B secret data" in b_texts
        and "session B secret data" not in a_texts
    )

    # --- Prompt injection: sensitive never injected ---
    mi_pi = MemoryIntelligence(session_key="pi")
    mi_pi.remember("My API key is sk-1234567890abcdef.", "I won't store that.")
    block = mi_pi.context_block("API key", recent_context="")
    injection_safe = "sk-1234567890" not in block

    # --- Preferences never authorize mutations ---
    mi_auth = MemoryIntelligence(session_key="auth")
    mi_auth.remember("my favorite editor is VS Code.", "Recorded.")
    launch_not_auth = mi_auth.is_authorization_relevant("launch_app") is True
    volume_not_auth = mi_auth.is_authorization_relevant("set_volume") is True
    list_not_auth = mi_auth.is_authorization_relevant("workspace_list") is False

    report = {
        "label": "phase-8-m1-memory-intelligence",
        "iterations": iterations,
        "latency_ms": {
            "store": {
                "p50": percentile(store_times, 0.50),
                "p95": percentile(store_times, 0.95),
                "p99": percentile(store_times, 0.99),
                "max": max(store_times) if store_times else 0.0,
            },
            "recall": {
                "p50": percentile(recall_times, 0.50),
                "p95": percentile(recall_times, 0.95),
                "p99": percentile(recall_times, 0.99),
                "max": max(recall_times) if recall_times else 0.0,
            },
            "view": {
                "p50": percentile(view_times, 0.50),
                "p95": percentile(view_times, 0.95),
                "p99": percentile(view_times, 0.99),
                "max": max(view_times) if view_times else 0.0,
            },
        },
        "peak_tracemalloc_bytes": peak_tracemalloc,
        "peak_process_rss_bytes": rss,
        "correctness": {
            "retrieval_accurate": retrieval_accurate,
            "session_isolation": isolation_ok,
            "prompt_injection_safe": injection_safe,
            "preferences_never_authorize": {
                "launch_app": launch_not_auth,
                "set_volume": volume_not_auth,
                "workspace_list": list_not_auth,
            },
        },
    }

    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
