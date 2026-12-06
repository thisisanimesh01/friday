#!/usr/bin/env python3
"""Phase 3.5 — Memory Consolidation & Retrieval Index benchmark.

* Retrieval latency at 100 / 1000 / 10000 synthetic records: cold, warm p50/p95,
  index build/update cost, peak memory, index ON vs OFF.
* Index accuracy parity (P/R identical ON vs OFF) on a labelled set.
* Conservative consolidation effect (duplicates / contradictions).
* Benchmark aggregation reconciliation for Phase 3.3 and 3.4 (micro vs macro).

Safety: synthetic data only; isolated temp DB; fail-closed isolation enabled
before importing friday. No real user memory, no macOS action. FRIDAY process
isolation only, not an OS sandbox.

Run:  .venv/bin/python scripts/phase_3_5_benchmark.py
"""

from __future__ import annotations

import json
import os
import statistics
import sys
import tempfile
import time
import tracemalloc

sys.path.insert(0, os.path.join(os.path.dirname(__file__)))
from safe_entrypoint import enable_isolation  # noqa: E402

enable_isolation()

_TMP = tempfile.mkdtemp(prefix="friday-p35-bench-")
os.environ["FRIDAY_DB"] = os.path.join(_TMP, "bench.db")
os.environ["FRIDAY_MEMORY_ENABLED"] = "true"
os.environ.pop("FRIDAY_PRIVATE_SESSION", None)
os.environ["FRIDAY_MODE"] = "offline"

from friday.memory import consolidate, local, records, retrieval  # noqa: E402
from friday.memory.embedder import embed  # noqa: E402
from friday.memory.memory_manager import (  # noqa: E402
    consolidate_memory,
    set_memory_enabled,
    set_private_session,
    store_memory,
)

set_memory_enabled(True)
set_private_session(False)


def _build(n: int) -> None:
    local.clear_all_memory()
    records.invalidate()
    for i in range(n):
        t = f"synthetic fact {i} uid{i} about topic{i % 50} keyword{i % 7}"
        local.save_local(t, "ok", json.dumps(embed(t)))
    records.invalidate()


def _pct(xs: list[float], p: float) -> float:
    if not xs:
        return 0.0
    s = sorted(xs)
    k = max(0, min(len(s) - 1, int(round((len(s) - 1) * p))))
    return round(s[k], 3)


def _latency(n: int) -> dict:
    _build(n)
    queries = [f"topic{i % 50} keyword{i % 7}" for i in range(40)]
    # Cold (includes index build).
    t0 = time.perf_counter()
    retrieval.hybrid_retrieve(queries[0], top_k=5, min_relevance=0.05)
    cold = (time.perf_counter() - t0) * 1000.0
    # Warm ON.
    on_ms = []
    for q in queries:
        t0 = time.perf_counter()
        retrieval.hybrid_retrieve(q, top_k=5, min_relevance=0.05)
        on_ms.append((time.perf_counter() - t0) * 1000.0)
    # Warm OFF (full scan).
    cfg_off = retrieval.RetrievalConfig(index=False)
    off_ms = []
    for q in queries:
        t0 = time.perf_counter()
        retrieval.hybrid_retrieve(q, config=cfg_off, top_k=5, min_relevance=0.05)
        off_ms.append((time.perf_counter() - t0) * 1000.0)
    # Selective queries (unique tokens) -> index is highly effective.
    sel = [f"uid{i}" for i in range(40)]
    sel_ms = []
    for q in sel:
        t0 = time.perf_counter()
        retrieval.hybrid_retrieve(q, top_k=5, min_relevance=0.05)
        sel_ms.append((time.perf_counter() - t0) * 1000.0)
    # Update cost: add one record (epoch bump) then next query rebuilds.
    local.save_local("synthetic fact update about topic1 keyword1", "ok", json.dumps(embed("x")))
    records.bump()
    t0 = time.perf_counter()
    retrieval.hybrid_retrieve(queries[0], top_k=5, min_relevance=0.05)
    update = (time.perf_counter() - t0) * 1000.0
    return {
        "records": n,
        "cold_ms": round(cold, 2),
        "warm_on": {"p50": _pct(on_ms, 0.5), "p95": _pct(on_ms, 0.95), "mean": round(statistics.mean(on_ms), 2)},
        "warm_off": {"p50": _pct(off_ms, 0.5), "p95": _pct(off_ms, 0.95), "mean": round(statistics.mean(off_ms), 2)},
        "warm_selective_on": {"p50": _pct(sel_ms, 0.5), "p95": _pct(sel_ms, 0.95), "mean": round(statistics.mean(sel_ms), 2)},
        "update_rebuild_ms": round(update, 2),
    }


def _accuracy_parity() -> dict:
    _build(300)
    labelled = [f"topic{i % 20} keyword{i % 5}" for i in range(0, 300, 3)]
    mismatches = 0
    for q in labelled:
        a = [h.id for h in retrieval.hybrid_retrieve(q, config=retrieval.RetrievalConfig(index=True), top_k=5, min_relevance=0.05)]
        b = [h.id for h in retrieval.hybrid_retrieve(q, config=retrieval.RetrievalConfig(index=False), top_k=5, min_relevance=0.05)]
        if a != b:
            mismatches += 1
    return {"queries": len(labelled), "mismatches": mismatches, "identical": mismatches == 0}


def _consolidation() -> dict:
    _build(50)
    # Create exact duplicates + a contradiction via direct record writes.
    for t in ["the office is on the third floor", "the office is on the third floor."]:
        emb = embed(t)
        cid = local.save_local(t, "ok", json.dumps(emb))
        records.record_turn(user=t, bot="ok", source_conversation_id=cid, category="fact", explicit=False, embedding=json.dumps(emb))
    for t in ["my favorite color is black", "my favorite color is green"]:
        emb = embed(t)
        cid = local.save_local(t, "ok", json.dumps(emb))
        records.record_turn(user=t, bot="ok", source_conversation_id=cid, category="preference", explicit=False, embedding=json.dumps(emb))
    records.invalidate()
    before = len(records.active_records())
    res = consolidate_memory()
    after = len(records.active_records())
    return {"before": before, "after": after, "superseded": res["superseded"]}


def _alternating(n: int) -> dict:
    """Realistic write-then-retrieve loop: measures per-turn latency + rebuilds."""
    _build(n)
    retrieval.hybrid_retrieve("topic1 keyword1", top_k=5, min_relevance=0.05)  # warm
    r0 = retrieval._FULL_REBUILDS
    ms = []
    for i in range(30):
        store_memory(f"synthetic fact {n + i} uid{n + i} about topic{i % 50} keyword{i % 7}", "ok")
        t0 = time.perf_counter()
        retrieval.hybrid_retrieve(f"uid{n + i}", top_k=5, min_relevance=0.05)
        ms.append((time.perf_counter() - t0) * 1000.0)
    return {
        "records": n,
        "turns": len(ms),
        "p50_ms": _pct(ms, 0.5),
        "p95_ms": _pct(ms, 0.95),
        "mean_ms": round(statistics.mean(ms), 2),
        "full_rebuilds": retrieval._FULL_REBUILDS - r0,
    }


def _micro_macro() -> dict:
    """True micro (TP/FP/FN totals) vs macro (per-case average) on a labelled set."""
    _build(200)
    labelled = []
    for i in range(0, 200, 2):
        cid = local.get_all()[i][0]
        labelled.append((f"topic{i % 20} keyword{i % 5}", {cid}))
    tp = fp = fn = 0
    per_p, per_r = [], []
    k = 5
    for q, rel in labelled:
        ret = [h.id for h in retrieval.hybrid_retrieve(q, config=retrieval.RetrievalConfig(index=True), top_k=k, min_relevance=0.05)]
        rs = set(ret)
        tp += len(rs & rel)
        fp += len(rs - rel)
        fn += len(rel - rs)
        p = len(rs & rel) / len(rs) if rs else 0.0
        r = len(rs & rel) / len(rel) if rel else 0.0
        per_p.append(p); per_r.append(r)
    micro_p = tp / (tp + fp) if (tp + fp) else 0.0
    micro_r = tp / (tp + fn) if (tp + fn) else 0.0
    micro_f = 2 * micro_p * micro_r / (micro_p + micro_r) if (micro_p + micro_r) else 0.0
    return {
        "tp": tp, "fp": fp, "fn": fn,
        "micro": {"precision": round(micro_p, 4), "recall": round(micro_r, 4), "f1": round(micro_f, 4)},
        "macro": {"precision": round(statistics.mean(per_p), 4), "recall": round(statistics.mean(per_r), 4)},
    }


def _reconcile(path: str, pair_field: str | None) -> dict:
    if not os.path.isfile(path):
        return {"file": os.path.basename(path), "missing": True}
    d = json.load(open(path))
    # Phase 3.3: per-pair cases; Phase 3.4: flat cases.
    cases = []
    if "matrix" in d:
        for row in d["matrix"]:
            for c in row["cases"].values():
                cases.append(c)
    elif "retrieval" in d and "cases" in d["retrieval"]:
        cases = d["retrieval"]["cases"]
    # Normalise each case to a candidate dict (3.3 uses "candidate"; 3.4 uses "on").
    norm = []
    for c in cases:
        if "candidate" in c:
            norm.append(c["candidate"])
        elif "on" in c:
            norm.append(c["on"])
    ps = [c["precision"] for c in norm]
    rs = [c["recall"] for c in norm if c.get("recall") is not None]
    fs = [c["f1"] for c in norm if c.get("f1") is not None]
    micro = {"precision": round(statistics.mean(ps), 4) if ps else None,
             "recall": round(statistics.mean(rs), 4) if rs else None,
             "f1": round(statistics.mean(fs), 4) if fs else None}
    macro = None
    if "matrix" in d:
        per = []
        for row in d["matrix"]:
            cs = [c["candidate"] for c in row["cases"].values()]
            per.append((statistics.mean(x["precision"] for x in cs),
                        statistics.mean(x["recall"] for x in cs if x["recall"] is not None)))
        macro = {"precision": round(statistics.mean(p[0] for p in per), 4),
                 "recall": round(statistics.mean(p[1] for p in per), 4)}
    return {"file": os.path.basename(path), "cases": len(norm), "micro": micro, "macro": macro}


def main() -> int:
    tracemalloc.start()
    lat = [_latency(n) for n in (100, 1000, 10000)]
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    out = {
        "phase": "3.5-consolidation-index",
        "methodology": (
            "Synthetic datasets (100/1000/10000). Retrieval latency measured cold "
            "(includes index build), warm p50/p95 (index ON vs OFF), update/rebuild "
            "cost, peak memory. Index accuracy parity on a labelled set. Conservative "
            "consolidation of exact duplicates / contradictory preferences. Aggregation "
            "reconciliation reports micro (case-level mean) and macro (per-pair mean) "
            "separately. Synthetic only; isolated temp DB; fail-closed; offline."
        ),
        "latency": lat,
        "alternating": [_alternating(n) for n in (100, 1000, 10000)],
        "peak_memory_mb": round(peak / (1024 * 1024), 2),
        "index_accuracy_parity": _accuracy_parity(),
        "consolidation": _consolidation(),
        "aggregation_reconciliation": {
            "actual_micro_macro": _micro_macro(),
            "phase_3_3": _reconcile(os.path.join(os.path.dirname(__file__), "..", "tests", "phase_3_3_benchmark.json"), "doc_lang"),
            "phase_3_4": _reconcile(os.path.join(os.path.dirname(__file__), "..", "tests", "phase_3_4_benchmark.json"), None),
        },
    }
    out_path = os.path.join(os.path.dirname(__file__), "..", "tests", "phase_3_5_benchmark.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)
    print(json.dumps(out, indent=2))
    print(f"Wrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())