#!/usr/bin/env python3
"""Phase 3.2 — Semantic Memory retrieval benchmark (baseline vs candidate).

Measures, on **identical synthetic datasets** (100 / 1000 / 10000 records):

* precision@K and recall@K against a known ground-truth relevant record;
* retrieval latency (ms/query) for the existing cosine-only retriever vs the
  Phase 3.2 hybrid retriever;
* process memory (tracemalloc peak, MB);
* prompt-token overhead (memory block tokens/query).

Safety: synthetic data only, isolated temp database, fail-closed isolation
enabled **before** importing ``friday``. No real user memory is read, no macOS
action is performed. This is FRIDAY process isolation, not an OS sandbox.

Run:  .venv/bin/python scripts/phase_3_2_benchmark.py
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import tracemalloc

# ── Isolation + isolated DB must be set before importing friday ───────────────
sys.path.insert(0, os.path.join(os.path.dirname(__file__)))
from safe_entrypoint import enable_isolation  # noqa: E402

enable_isolation()

_TMP = tempfile.mkdtemp(prefix="friday-p32-bench-")
os.environ["FRIDAY_DB"] = os.path.join(_TMP, "bench.db")
os.environ["FRIDAY_MEMORY_ENABLED"] = "true"
os.environ.pop("FRIDAY_PRIVATE_SESSION", None)
os.environ["FRIDAY_MODE"] = "offline"

import numpy as np  # noqa: E402

from friday.memory import local, records, retrieval  # noqa: E402
from friday.memory.embedder import embed  # noqa: E402
from friday.memory.memory_manager import set_memory_enabled, set_private_session  # noqa: E402

set_memory_enabled(True)
set_private_session(False)

# ── Synthetic dataset ─────────────────────────────────────────────────────────
TOPICS = [
    ("python", "coding programming language software develop"),
    ("hiking", "trail mountain outdoors walking nature"),
    ("coffee", "espresso latte caffeine morning drink"),
    ("laptop", "computer hardware keyboard screen portable"),
    ("music", "guitar piano melody song audio band"),
    ("garden", "plant soil flower vegetable growing"),
    ("camera", "photo lens aperture shutter image"),
    ("cycling", "bike ride wheel helmet road"),
    ("cooking", "recipe kitchen bake oven ingredient"),
    ("reading", "book novel author chapter story"),
]

# Paraphrase lexicon (synonym substitution) applied to build queries.
SYNONYMS = {
    "coding": "programming",
    "programming": "coding",
    "develop": "build",
    "software": "code",
    "outdoors": "outside",
    "walking": "hiking",
    "caffeine": "coffee",
    "drink": "beverage",
    "computer": "laptop",
    "hardware": "device",
    "portable": "mobile",
    "melody": "tune",
    "song": "track",
    "audio": "sound",
    "plant": "garden",
    "flower": "bloom",
    "vegetable": "crop",
    "photo": "picture",
    "image": "photo",
    "bike": "bicycle",
    "ride": "cycling",
    "recipe": "cooking",
    "kitchen": "cook",
    "bake": "cook",
    "book": "novel",
    "author": "writer",
    "story": "tale",
}


def _make_record_text(i: int) -> str:
    topic, kw = TOPICS[i % len(TOPICS)]
    return f"{topic} {kw} memory{i}"


def _make_query(target_text: str) -> str:
    words = target_text.split()
    out = []
    for w in words:
        out.append(SYNONYMS.get(w, w))
    return " ".join(out)


def _populate(n: int) -> tuple[list, list[int]]:
    local.clear_all_memory()
    records.invalidate()
    rows = []
    ids: list[int] = []
    for i in range(n):
        text = _make_record_text(i)
        emb = embed(text)
        rid = local.save_local(text, f"reply {i}", json.dumps(emb))
        ids.append(rid)
    records.invalidate()
    rows = local.get_all()
    return rows, ids


def _baseline_retrieve(query: str, rows: list, limit: int) -> list[int]:
    """Existing implementation: raw embedder cosine top-K (ids)."""
    q = np.asarray(embed(query), dtype=float)
    scored = []
    for row in rows:
        try:
            emb = np.asarray(json.loads(row[3]), dtype=float) if row[3] else np.zeros(1)
            if emb.shape != q.shape or np.linalg.norm(emb) == 0:
                s = 0.0
            else:
                s = float(np.dot(q, emb) / (np.linalg.norm(q) * np.linalg.norm(emb)))
        except Exception:
            s = 0.0
        scored.append((s, row[0]))
    scored.sort(reverse=True)
    return [rid for _, rid in scored[:limit]]


def _candidate_retrieve(query: str, limit: int) -> list[int]:
    hits = retrieval.hybrid_retrieve(query, top_k=limit, min_relevance=0.0)
    return [h.id for h in hits]


def _block_tokens_baseline(query: str, ids: list[int], rows_by_id: dict) -> int:
    text = "".join(
        f"User: {rows_by_id[i][1]} Friday: {rows_by_id[i][2]}" for i in ids
    )
    return retrieval.estimate_tokens(text)


def _run_size(n: int, k: int = 5, n_queries: int = 100) -> dict:
    rows, ids = _populate(n)
    rows_by_id = {r[0]: r for r in rows}
    if n > 1000:
        n_queries = 40  # bound O(N) DB-read cost at 10k for a practical runtime
    # Deterministic query sample across distinct targets.
    step = max(1, n // n_queries)
    target_ids = [ids[i] for i in range(0, n, step)][:n_queries]
    queries = [(_make_record_text(i), _make_query(_make_record_text(i)), ids[i])
               for i in range(0, n, step)][:n_queries]

    # Warm caches (embedder is stateless; DB read is per call).
    _baseline_retrieve(queries[0][1], rows, k)
    _candidate_retrieve(queries[0][1], k)

    base_lat, cand_lat = [], []
    base_prec, base_rec = [], []
    cand_prec, cand_rec = [], []
    base_tok, cand_tok = [], []
    irrelevant_empty = 0

    tracemalloc.start()
    for _text, q, target_id in queries:
        t0 = time.perf_counter()
        b_ids = _baseline_retrieve(q, rows, k)
        base_lat.append((time.perf_counter() - t0) * 1000.0)

        t0 = time.perf_counter()
        c_ids = _candidate_retrieve(q, k)
        cand_lat.append((time.perf_counter() - t0) * 1000.0)

        b_hit = 1 if target_id in b_ids else 0
        c_hit = 1 if target_id in c_ids else 0
        base_prec.append(b_hit / k)
        base_rec.append(b_hit)  # one relevant doc per query
        cand_prec.append(c_hit / k)
        cand_rec.append(c_hit)

        base_tok.append(_block_tokens_baseline(q, b_ids, rows_by_id))
        cand_tok.append(
            retrieval.estimate_tokens(
                retrieval.build_memory_prompt_block(q)
            )
        )

    # Irrelevant query must return nothing (no-memory guarantee).
    if retrieval.hybrid_retrieve("xylophone quantum nebula", top_k=k) == []:
        irrelevant_empty = 1

    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    def _avg(xs):
        return round(sum(xs) / len(xs), 4) if xs else 0.0

    return {
        "dataset_size": n,
        "queries": len(queries),
        "k": k,
        "baseline": {
            "precision_at_k": _avg(base_prec),
            "recall_at_k": _avg(base_rec),
            "latency_ms_avg": _avg(base_lat),
            "prompt_tokens_avg": _avg(base_tok),
        },
        "candidate": {
            "precision_at_k": _avg(cand_prec),
            "recall_at_k": _avg(cand_rec),
            "latency_ms_avg": _avg(cand_lat),
            "prompt_tokens_avg": _avg(cand_tok),
        },
        "memory_peak_mb": round(peak / (1024 * 1024), 3),
        "irrelevant_query_returns_nothing": bool(irrelevant_empty),
    }


def main() -> int:
    sizes = [100, 1000, 10000]
    results = []
    for n in sizes:
        print(f"Running dataset size {n} ...", flush=True)
        results.append(_run_size(n))
        print(json.dumps(results[-1], indent=2), flush=True)

    out = {
        "phase": "3.2",
        "methodology": (
            "Identical synthetic datasets; ground-truth single relevant record "
            "per query; baseline = existing raw embedder cosine top-K; candidate "
            "= Phase 3.2 hybrid (lexical + embedder, confidence/provenance/"
            "recency ranking). Synthetic only; isolated temp DB; fail-closed "
            "isolation; offline."
        ),
        "results": results,
    }
    out_path = os.path.join(os.path.dirname(__file__), "..", "tests", "phase_3_2_benchmark.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)
    print(f"\nWrote {out_path}", flush=True)
    return 0


# ── Hard set: difficult distractors, ambiguous queries, multiple relevant ─────
HARD_RECORDS = [
    "the project is called Project Helios",          # 0
    "the project uses PostgreSQL as the database",   # 1  (distractor for name)
    "the project is written in Python",              # 2  (relevant: languages)
    "the favorite language is Python",               # 3  (relevant: languages)
    "Rust is also used for systems work",            # 4  (relevant: languages)
    "the editor is Neovim",                          # 5
    "the theme is dark mode",                        # 6
    "the coffee is espresso",                        # 7
    "the city is Delhi",                             # 8
    "the name is Anvesh",                            # 9
]

# (query, relevant record indices, recent_context or None)
HARD_QUERIES = [
    ("what is the project called", {0}, None),
    ("which programming languages are used", {2, 3, 4}, None),
    ("what database does the project use", {1}, None),
    ("what editor is used", {5}, None),
    ("what about the project", {0}, "we discussed the project name"),
    ("the city name", {8}, None),
    ("coffee preference", {7}, None),
]


def _candidate_retrieve_ctx(query: str, limit: int, ctx: str) -> list[int]:
    hits = retrieval.hybrid_retrieve(
        query, top_k=limit, min_relevance=0.0, recent_context=ctx or ""
    )
    return [h.id for h in hits]


def run_hard(k: int = 5) -> int:
    local.clear_all_memory()
    records.invalidate()
    ids: list[int] = []
    for text in HARD_RECORDS:
        ids.append(local.save_local(text, "ok", json.dumps(embed(text))))
    records.invalidate()
    rows = local.get_all()
    rows_by_id = {r[0]: r for r in rows}
    idx_id = {i: ids[i] for i in range(len(ids))}

    details = []
    base_p, base_r, cand_p, cand_r = [], [], [], []
    for query, rel_idx, ctx in HARD_QUERIES:
        rel_ids = {idx_id[i] for i in rel_idx}
        b_ids = _baseline_retrieve(query, rows, k)
        c_ids = _candidate_retrieve_ctx(query, k, ctx or "")

        def _pr(ret):
            ret_set = set(ret)
            rel = ret_set & rel_ids
            prec = len(rel) / len(ret_set) if ret_set else 0.0
            rec = len(rel) / len(rel_ids) if rel_ids else 0.0
            return round(prec, 4), round(rec, 4)

        bp, br = _pr(b_ids)
        cp, cr = _pr(c_ids)
        base_p.append(bp); base_r.append(br); cand_p.append(cp); cand_r.append(cr)
        details.append(
            {
                "query": query,
                "relevant": sorted(rel_idx),
                "baseline": {"retrieved": b_ids, "precision": bp, "recall": br},
                "candidate": {"retrieved": c_ids, "precision": cp, "recall": cr},
            }
        )

    def _avg(xs):
        return round(sum(xs) / len(xs), 4) if xs else 0.0

    out = {
        "phase": "3.2-hard",
        "methodology": (
            "Difficult distractors (same-topic, different-attribute), ambiguous "
            "queries (contextual reference), and multiple relevant records per "
            "query. Baseline = existing raw embedder cosine top-K (no context); "
            "candidate = Phase 3.2 hybrid + contextual reference. Synthetic only; "
            "isolated temp DB; fail-closed isolation; offline."
        ),
        "k": k,
        "baseline": {"precision_at_k": _avg(base_p), "recall_at_k": _avg(base_r)},
        "candidate": {"precision_at_k": _avg(cand_p), "recall_at_k": _avg(cand_r)},
        "details": details,
    }
    out_path = os.path.join(os.path.dirname(__file__), "..", "tests", "phase_3_2_benchmark_hard.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)
    print(json.dumps({kk: vv for kk, vv in out.items() if kk != "details"}, indent=2))
    print(f"Wrote {out_path}")
    return 0


# ── Multilingual set: nine language pairs, distractors, multiple relevant ─────
ML_LANGS = ("en", "hi", "hinglish")
ML_FACTS = {
    "color": {"en": "my favorite color is black", "hi": "मेरा पसंदीदा रंग काला है", "hinglish": "mera pasandida rang kala hai"},
    "city": {"en": "the city is Delhi", "hi": "शहर दिल्ली है", "hinglish": "sheher delhi hai"},
    "coffee": {"en": "the coffee is espresso", "hi": "कॉफ़ी एस्प्रेसो है", "hinglish": "coffee espresso hai"},
    "lang1": {"en": "my favorite language is Python", "hi": "मेरा पसंदीदा भाषा Python है", "hinglish": "mera pasandida bhasha Python hai"},
    "lang2": {"en": "Rust is used for systems", "hi": "Rust सिस्टम के लिए उपयोग होता है", "hinglish": "Rust systems ke liye use hota hai"},
}
ML_QUERIES = {
    "color": {"en": "what is my favorite color", "hi": "मेरा पसंदीदा रंग क्या है", "hinglish": "mera pasandida rang kya hai"},
    "languages": {"en": "which languages are used", "hi": "कौन सी भाषाएँ उपयोग होती हैं", "hinglish": "kaun si bhasha use hoti hai"},
    "city": {"en": "what is the city", "hi": "शहर क्या है", "hinglish": "sheher kya hai"},
    "ambiguous": {"en": "kal kya hai", "hi": "कल क्या है", "hinglish": "kal kya hai"},
}
ML_RELEVANT = {"color": {"color"}, "languages": {"lang1", "lang2"}, "city": {"city"}, "ambiguous": set()}


def _reset_preproc():
    with retrieval._PREPROC_LOCK:
        retrieval._PREPROC_SIG = None
        retrieval._PREPROC_CANDS = []


def _set_multilingual(on: bool) -> None:
    retrieval._MULTILINGUAL_ENABLED = on
    _reset_preproc()


def run_multilingual(k: int = 5, min_relevance: float = 0.10) -> int:
    """Matched-threshold multilingual benchmark.

    Baseline and candidate use the SAME relevance threshold, top-K and dataset;
    the only difference is multilingual token mapping (FRIDAY_MEMORY_MULTILINGUAL
    off vs on). Both are the Phase 3.2 hybrid engine, so the comparison isolates
    the Phase 3.3 multilingual normalization.
    """
    matrix = []
    overall = {
        "baseline": {"precision": [], "recall": [], "f1": [], "latency": []},
        "candidate": {"precision": [], "recall": [], "f1": [], "latency": []},
    }

    def _prf(ret, rel_ids):
        ret_set = set(ret)
        rel = ret_set & rel_ids
        prec = len(rel) / len(ret_set) if ret_set else 0.0
        rec = (len(rel) / len(rel_ids)) if rel_ids else None
        f1 = (2 * prec * rec / (prec + rec)) if (rec and (prec + rec) > 0) else 0.0
        return round(prec, 4), (round(rec, 4) if rec is not None else None), round(f1, 4)

    for doc_lang in ML_LANGS:
        local.clear_all_memory()
        records.invalidate()
        _reset_preproc()
        ids: dict[str, int] = {}
        for key, per_lang in ML_FACTS.items():
            ids[key] = local.save_local(per_lang[doc_lang], "ok", json.dumps(embed(per_lang[doc_lang])))
        records.invalidate()

        for query_lang in ML_LANGS:
            row = {"doc_lang": doc_lang, "query_lang": query_lang, "cases": {}}
            for qtype, per_lang in ML_QUERIES.items():
                query = per_lang[query_lang]
                rel_ids = {ids[f] for f in ML_RELEVANT[qtype]}

                _set_multilingual(False)
                t0 = time.perf_counter()
                b_ids = [h.id for h in retrieval.hybrid_retrieve(query, top_k=k, min_relevance=min_relevance)]
                b_ms = (time.perf_counter() - t0) * 1000.0

                _set_multilingual(True)
                t0 = time.perf_counter()
                c_ids = [h.id for h in retrieval.hybrid_retrieve(query, top_k=k, min_relevance=min_relevance)]
                c_ms = (time.perf_counter() - t0) * 1000.0

                bp, br, bf = _prf(b_ids, rel_ids)
                cp, cr, cf = _prf(c_ids, rel_ids)
                overall["baseline"]["precision"].append(bp)
                overall["candidate"]["precision"].append(cp)
                if br is not None:
                    overall["baseline"]["recall"].append(br)
                    overall["baseline"]["f1"].append(bf)
                if cr is not None:
                    overall["candidate"]["recall"].append(cr)
                    overall["candidate"]["f1"].append(cf)
                overall["baseline"]["latency"].append(b_ms)
                overall["candidate"]["latency"].append(c_ms)
                row["cases"][qtype] = {
                    "baseline": {"precision": bp, "recall": br, "f1": bf, "retrieved": b_ids},
                    "candidate": {"precision": cp, "recall": cr, "f1": cf, "retrieved": c_ids},
                }
            matrix.append(row)

    def _avg(xs):
        return round(sum(xs) / len(xs), 4) if xs else 0.0

    out = {
        "phase": "3.3-multilingual",
        "methodology": (
            "Matched-threshold comparison: baseline and candidate use the SAME "
            "relevance threshold, top-K and dataset; only multilingual token "
            "mapping differs (FRIDAY_MEMORY_MULTILINGUAL off vs on). Both are the "
            "Phase 3.2 hybrid engine. Difficult same-topic distractors and multiple "
            "relevant records per query. Synthetic only; isolated temp DB; "
            "fail-closed; offline. Overall = micro-average over all case-level "
            "scores (each of the 9 pairs contributes 4 cases; no-relevant cases are "
            "excluded from recall/F1)."
        ),
        "k": k,
        "min_relevance": min_relevance,
        "baseline": {
            "precision_at_k": _avg(overall["baseline"]["precision"]),
            "recall_at_k": _avg(overall["baseline"]["recall"]),
            "f1_at_k": _avg(overall["baseline"]["f1"]),
            "latency_ms_avg": _avg(overall["baseline"]["latency"]),
        },
        "candidate": {
            "precision_at_k": _avg(overall["candidate"]["precision"]),
            "recall_at_k": _avg(overall["candidate"]["recall"]),
            "f1_at_k": _avg(overall["candidate"]["f1"]),
            "latency_ms_avg": _avg(overall["candidate"]["latency"]),
        },
        "matrix": matrix,
    }
    out_path = os.path.join(os.path.dirname(__file__), "..", "tests", "phase_3_3_benchmark.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)
    print(json.dumps({kk: vv for kk, vv in out.items() if kk != "matrix"}, indent=2))
    print(f"Wrote {out_path}")
    return 0


if __name__ == "__main__":
    if "--hard" in sys.argv:
        raise SystemExit(run_hard())
    if "--multi" in sys.argv:
        raise SystemExit(run_multilingual())
    raise SystemExit(main())