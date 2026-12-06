#!/usr/bin/env python3
"""Phase 3.4 — Relationship & Context Continuity benchmark (finalization).

Measures, on a synthetic dataset with difficult distractors (overlapping names,
aliases, projects, conflicting facts, ambiguous pronouns, multilingual
references):

* entity-resolution accuracy, correct-abstention rate, coverage and
  false-association rate (reported separately);
* entity-dependent contextual retrieval (alias / pronoun / type queries) where
  relationship tracking ON vs OFF shows a measurable difference (identical
  threshold, top-K and dataset);
* retrieval precision@5 / recall@5 / F1 (micro-averaged over cases), latency and
  prompt-token overhead.

Safety: synthetic data only; isolated temp DB; fail-closed isolation enabled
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

# (text, expected_entity_key or None, ground-truth relevant substring)
FACTS = [
    ("my name is Anvesh", ("person", "anvesh"), "Anvesh"),
    ("Anvesh, also known as Avi", ("person", "anvesh"), "Anvesh"),
    ("my name is Anvesh Kumar", ("person", "anvesh kumar"), "Anvesh Kumar"),
    ("my project is Project Helios", ("project", "project helios"), "Helios"),
    ("I am building Project Zephyr", ("project", "project zephyr"), "Zephyr"),
    ("my favorite color is black", ("preference", "color"), "black"),
    ("my favorite language is Python", ("preference", "language"), "Python"),
    ("my goal is to run a marathon", ("goal", "to run a marathon"), "marathon"),
    ("I work at Acme", ("activity", "acme"), "Acme"),
    ("my favorite color is green", ("preference", "color"), "green"),
]
for i in range(24):
    FACTS.append((f"synthetic distractor fact {i} about topic{i}", None, f"topic{i}"))

# (query, recent_context, expected_entity_key or None, relevant substring or None)
QUERIES = [
    ("tell me about avi", "", ("person", "anvesh"), "Anvesh"),                # alias
    ("what about it?", "we discussed project helios", ("project", "project helios"), "Helios"),  # pronoun
    ("my goal", "", ("goal", "to run a marathon"), "marathon"),               # type
    ("where do I work", "", ("activity", "acme"), "Acme"),                    # type
    ("tell me about anvesh", "", ("person", "anvesh"), "Anvesh"),
    ("what about anvesh kumar", "", None, None),                              # ambiguous -> abstain
    ("what about project zephyr", "", ("project", "project zephyr"), "Zephyr"),
    ("what about project helios", "", ("project", "project helios"), "Helios"),
    ("mera naam anvesh", "", ("person", "anvesh"), "Anvesh"),                 # multilingual
    ("what is the weather", "", None, None),                                  # irrelevant
    ("tell me about pizza", "", None, None),                                  # irrelevant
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


def _prf(ret, rel_ids):
    ret_set = set(ret)
    rel = ret_set & rel_ids
    prec = len(rel) / len(ret_set) if ret_set else 0.0
    rec = (len(rel) / len(rel_ids)) if rel_ids else None
    f1 = (2 * prec * rec / (prec + rec)) if (rec and (prec + rec) > 0) else 0.0
    return round(prec, 4), (round(rec, 4) if rec is not None else None), round(f1, 4)


def main() -> int:
    local.clear_all_memory()
    records.invalidate()
    id_by_text: dict[str, int] = {}
    for text, _key, _sub in FACTS:
        id_by_text[text] = _add_fact(text)
    records.invalidate()

    # ── Entity-resolution metrics (reported separately) ──
    resolvable = correct = wrong = abstain_cases = correct_abstain = abstained = 0
    for _q, _ctx, expected, _sub in QUERIES:
        res = relationships.resolve_query_entity(_q, _ctx)
        if not res.ok:
            abstained += 1
        if expected is None:
            abstain_cases += 1
            if not res.ok:
                correct_abstain += 1
        else:
            resolvable += 1
            want = relationships._eid(*expected)
            if res.ok and res.eid == want:
                correct += 1
            elif res.ok:
                wrong += 1

    # ── Entity-dependent retrieval: ON vs OFF (matched threshold/top-K) ──
    k, mr = 5, 0.05
    agg = {"on": {"p": [], "r": [], "f": [], "ms": []},
           "off": {"p": [], "r": [], "f": [], "ms": []}}
    token_costs = []
    cases = []
    for query, ctx, _expected, sub in QUERIES:
        rel_ids = {id_by_text[t] for t, _k, s in FACTS if sub and s == sub}
        row = {"query": query, "relevant": sorted(rel_ids)}
        for mode, flag in (("on", True), ("off", False)):
            cfg = retrieval.RetrievalConfig(relationships=flag, min_relevance=mr, top_k=k)
            t0 = time.perf_counter()
            hits = retrieval.hybrid_retrieve(query, config=cfg, recent_context=ctx)
            ms = (time.perf_counter() - t0) * 1000.0
            ids = [h.id for h in hits]
            p, r, f = _prf(ids, rel_ids)
            agg[mode]["p"].append(p); agg[mode]["ms"].append(ms)
            if r is not None:
                agg[mode]["r"].append(r); agg[mode]["f"].append(f)
            row[mode] = {"retrieved": ids, "precision": p, "recall": r, "f1": f}
            if mode == "on":
                token_costs.append(retrieval.estimate_tokens(
                    retrieval.build_memory_prompt_block(query, config=cfg, recent_context=ctx)))
        cases.append(row)

    # Boost must not bypass the relevance threshold: an unrelated query stays empty ON.
    unrelated_on = retrieval.hybrid_retrieve(
        "xylophone nebula", config=retrieval.RetrievalConfig(relationships=True, min_relevance=mr, top_k=k))

    def _avg(xs):
        return round(sum(xs) / len(xs), 4) if xs else 0.0

    out = {
        "phase": "3.4-relationships-final",
        "methodology": (
            "Synthetic dataset with difficult distractors (overlapping names, aliases, "
            "projects, conflicting facts, ambiguous pronouns, multilingual references). "
            "Entity-resolution metrics are reported separately. Retrieval ON vs OFF uses "
            "identical threshold (0.05), top-K (5) and dataset; overall P/R/F1 are "
            "micro-averages over case-level scores. Synthetic only; isolated temp DB; "
            "fail-closed; offline."
        ),
        "entity_resolution": {
            "total_queries": len(QUERIES),
            "resolvable_queries": resolvable,
            "correct_resolutions": correct,
            "accuracy": round(correct / resolvable, 4) if resolvable else 0.0,
            "coverage": round((correct + wrong) / resolvable, 4) if resolvable else 0.0,
            "false_associations": wrong,
            "false_association_rate": round(wrong / resolvable, 4) if resolvable else 0.0,
            "abstain_cases": abstain_cases,
            "correct_abstentions": correct_abstain,
            "abstention_rate": round(abstained / len(QUERIES), 4) if QUERIES else 0.0,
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
            "boost_does_not_bypass_threshold": unrelated_on == [],
            "cases": cases,
        },
        "relationship_stats": relationships.stats(),
    }
    out_path = os.path.join(os.path.dirname(__file__), "..", "tests", "phase_3_4_benchmark.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)
    print(json.dumps({k: v for k, v in out.items() if k != "cases"}, indent=2))
    print(f"Wrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())