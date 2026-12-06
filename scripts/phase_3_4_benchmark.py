#!/usr/bin/env python3
"""Phase 3.4 — Relationship & Context Continuity benchmark.

Measures, on a synthetic dataset with difficult distractors (similar names,
overlapping projects, conflicting facts):

* entity-resolution accuracy and false-association rate;
* contextual retrieval precision@5 / recall@5 / F1 with relationships ON vs OFF
  (identical threshold, top-K and dataset);
* retrieval latency and prompt-token overhead.

Safety: synthetic data only, isolated temp DB, fail-closed isolation enabled
before importing friday. No real user memory, no macOS action. FRIDAY process
isolation only, not an OS sandbox.

Run:  .venv/bin/python scripts/phase_3_4_benchmark.py
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__)))
from safe_entrypoint import enable_isolation  # noqa: E402

enable_isolation()

_TMP = tempfile.mkdtemp(prefix="friday-p34-bench-")
os.environ["FRIDAY_DB"] = os.path.join(_TMP, "bench.db")
os.environ["FRIDAY_MEMORY_ENABLED"] = "true"
os.environ.pop("FRIDAY_PRIVATE_SESSION", None)
os.environ["FRIDAY_MODE"] = "offline"

from friday.memory import local, records, relationships, retrieval  # noqa: E402
from friday.memory.embedder import embed  # noqa: E402
from friday.memory.memory_manager import set_memory_enabled, set_private_session  # noqa: E402

set_memory_enabled(True)
set_private_session(False)

# (text, expected_entity_key or None for abstain, relevant_text_substring)
FACTS = [
    ("my name is Anvesh", ("person", "anvesh"), "Anvesh"),
    ("my name is Ravi", ("person", "ravi"), "Ravi"),
    ("my name is Anvesh Kumar", ("person", "anvesh kumar"), "Anvesh Kumar"),
    ("my project is Project Helios", ("project", "project helios"), "Helios"),
    ("I am building Project Zephyr", ("project", "project zephyr"), "Zephyr"),
    ("my favorite color is black", ("preference", "color"), "black"),
    ("my favorite language is Python", ("preference", "language"), "Python"),
    ("my goal is to run a marathon", ("goal", "to run a marathon"), "marathon"),
    ("I work at Acme", ("activity", "acme"), "Acme"),
    ("my project uses PostgreSQL", None, "PostgreSQL"),
    ("the weather is nice", None, "weather"),
    ("I like pizza", None, "pizza"),
]
# Extra distractor facts (no entity) to make retrieval non-trivial.
for i in range(20):
    FACTS.append((f"synthetic distractor fact {i} about topic{i}", None, f"topic{i}"))

# (query, recent_context, expected_entity_key or None)
QUERIES = [
    ("tell me about anvesh", "", ("person", "anvesh")),
    ("tell me about ravi", "", ("person", "ravi")),
    ("what about anvesh kumar", "", None),  # ambiguous (contains both names)
    ("what about project helios", "", ("project", "project helios")),
    ("what about project zephyr", "", ("project", "project zephyr")),
    ("what about it?", "we discussed project helios", ("project", "project helios")),
    ("what is my favorite color", "", ("preference", "color")),
    ("what language do I prefer", "", ("preference", "language")),
    ("my goal", "", ("goal", "to run a marathon")),
    ("where do I work", "", ("activity", "acme")),
    ("what is the weather", "", None),
    ("tell me about pizza", "", None),
]


def _add_fact(text: str) -> int:
    emb = embed(text)
    cid = local.save_local(text, "ok", json.dumps(emb))
    uid = records.record_turn(user=text, bot="ok", source_conversation_id=cid,
                              category=records.Category.FACT, explicit=True,
                              embedding=json.dumps(emb))
    if uid:
        relationships.record_from_text(text, uid)
    return cid


def _prf(ret, rel_ids, k):
    ret_set = set(ret)
    rel = ret_set & rel_ids
    prec = len(rel) / len(ret_set) if ret_set else 0.0
    rec = len(rel) / len(rel_ids) if rel_ids else None
    f1 = (2 * prec * rec / (prec + rec)) if (rec and (prec + rec) > 0) else 0.0
    return round(prec, 4), (round(rec, 4) if rec is not None else None), round(f1, 4)


def main() -> int:
    local.clear_all_memory()
    records.invalidate()
    id_by_text: dict[str, int] = {}
    for text, _key, _sub in FACTS:
        id_by_text[text] = _add_fact(text)
    records.invalidate()

    # Entity-resolution accuracy / false associations.
    correct = total = false_assoc = abstain_ok = 0
    for query, ctx, expected in QUERIES:
        res = relationships.resolve_query_entity(query, ctx)
        total += 1
        if expected is None:
            if not res.ok:
                abstain_ok += 1
        else:
            want = relationships._eid(*expected)
            if res.ok and res.eid == want:
                correct += 1
            elif res.ok and res.eid != want:
                false_assoc += 1

    # Retrieval P/R/F1 with relationships ON vs OFF (matched threshold/top-K).
    k, mr = 5, 0.10
    agg = {"on": {"p": [], "r": [], "f": [], "ms": []},
           "off": {"p": [], "r": [], "f": [], "ms": []}}
    token_costs = []
    for query, ctx, _expected in QUERIES:
        # relevant = the fact whose text matches the query's expected entity fact.
        rel_ids = set()
        for text, key, _sub in FACTS:
            if key is not None and key == _expected:
                rel_ids.add(id_by_text[text])
        for mode, flag in (("on", True), ("off", False)):
            cfg = retrieval.RetrievalConfig(relationships=flag, min_relevance=mr, top_k=k)
            t0 = time.perf_counter()
            hits = retrieval.hybrid_retrieve(query, config=cfg, recent_context=ctx)
            ms = (time.perf_counter() - t0) * 1000.0
            ids = [h.id for h in hits]
            p, r, f = _prf(ids, rel_ids, k)
            agg[mode]["p"].append(p); agg[mode]["ms"].append(ms)
            if r is not None:
                agg[mode]["r"].append(r); agg[mode]["f"].append(f)
            if mode == "on":
                token_costs.append(retrieval.estimate_tokens(
                    retrieval.build_memory_prompt_block(query, config=cfg, recent_context=ctx)))

    def _avg(xs):
        return round(sum(xs) / len(xs), 4) if xs else 0.0

    out = {
        "phase": "3.4-relationships",
        "methodology": (
            "Synthetic dataset with difficult distractors (similar names, overlapping "
            "projects, conflicting facts). Entity resolution is explicit-only and "
            "abstains on ambiguity. Retrieval ON vs OFF uses identical threshold "
            "(0.10), top-K (5) and dataset. Synthetic only; isolated temp DB; "
            "fail-closed; offline."
        ),
        "entity_resolution": {
            "accuracy": round(correct / total, 4) if total else 0.0,
            "false_associations": false_assoc,
            "abstain_correct": abstain_ok,
            "total": total,
        },
        "retrieval": {
            "relationships_on": {
                "precision_at_k": _avg(agg["on"]["p"]),
                "recall_at_k": _avg(agg["on"]["r"]),
                "f1_at_k": _avg(agg["on"]["f"]),
                "latency_ms_avg": _avg(agg["on"]["ms"]),
                "prompt_tokens_avg": _avg(token_costs),
            },
            "relationships_off": {
                "precision_at_k": _avg(agg["off"]["p"]),
                "recall_at_k": _avg(agg["off"]["r"]),
                "f1_at_k": _avg(agg["off"]["f"]),
                "latency_ms_avg": _avg(agg["off"]["ms"]),
            },
        },
        "relationship_stats": relationships.stats(),
    }
    out_path = os.path.join(os.path.dirname(__file__), "..", "tests", "phase_3_4_benchmark.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)
    print(json.dumps(out, indent=2))
    print(f"Wrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())