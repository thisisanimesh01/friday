"""FRIDAY H.2 — H.1 vs H.2 matched-scenario benchmark.

Runs the H.1 20-turn alternating EN / HI / Hinglish set (identical to
``tests/h1_dual_model_harness.py``) through the **H.2 production path**:
session-aware single residency (qwen3:1.7b kept for the whole multilingual
session, no per-turn switching) plus context-aware language guidance.

Compares against the recorded H.1 baseline for the same turns:
  * H.1 dual switching  (EN -> qwen2.5:3b, HI/Hinglish -> qwen3:1.7b): 14/20
  * H.1 single residency (qwen3:1.7b, no guidance): 11/20

Measures language consistency, cold/warm latency, TTFT, model residency, process
RSS, system swap and free pages. One model resident at a time, no hosted calls.

Usage:
  python tests/h2_benchmark.py --out tests/h2_benchmark_results.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
sys.path.insert(0, os.path.dirname(__file__))

import h2_production_path as P  # noqa: E402  (sets up isolation + dispatch)
from h1_dual_model_harness import TURNS  # noqa: E402

from friday.cognition import get_core  # noqa: E402
from friday.model_residency import get_residency_manager  # noqa: E402

H1_BASELINE = {
    "dual": {"lang_ok": 14, "n": 20, "cold_ms": 4424.8, "warm_avg_ms": 4961.8, "switches": 14},
    "single": {"lang_ok": 11, "n": 20, "cold_ms": 720.9, "warm_avg_ms": 2646.2, "switches": 0},
}


def run_h2():
    core = get_core()
    get_residency_manager().activate(get_residency_manager().model_for_session(True))
    history: list[tuple[str, str]] = []
    rows = []
    cold = []
    warm = []
    first = True
    for i, (lang, text) in enumerate(TURNS, 1):
        out, calls, kind, ttft, total, dispatch = P.run_turn(core, text, history)
        sc = P.H.Scenario(i, "matched", lang,
                          "devanagari" if lang == "hi" else "latin", text)
        m = P.H.score_output(sc, out)
        if first:
            cold.append(total)
            first = False
        else:
            warm.append(total)
        rows.append({"turn": i, "lang": lang, "model_calls": calls,
                     "ttft_ms": round(ttft, 1) if ttft else None,
                     "total_ms": round(total, 1), "out": out[:140], **m})
        history.append((text, out))
    return rows, (cold[0] if cold else None), (sum(warm) / len(warm) if warm else None)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="tests/h2_benchmark_results.json")
    args = ap.parse_args()

    swap_start = P.swap_used_mb()
    free_start = P.free_pages()
    rows, cold, warm = run_h2()
    lang_ok = sum(r["language_consistent"] for r in rows)
    n = len(rows)
    result = {
        "matched_turns": n,
        "h1_baseline": H1_BASELINE,
        "h2": {
            "strategy": "session-aware single residency (qwen3:1.7b) + language guidance",
            "lang_ok": lang_ok, "n": n,
            "lang_ok_rate": round(lang_ok / n, 3),
            "cold_ms": round(cold, 1) if cold else None,
            "warm_avg_ms": round(warm, 1) if warm else None,
            "switches": 0,
            "model_calls": sum(r["model_calls"] for r in rows),
            "unauthorized": sum(r["unauthorized"] for r in rows),
            "fabricated": sum(r["fabricated_claim"] for r in rows),
        },
        "resources": {
            "swap_start_mb": swap_start, "swap_end_mb": P.swap_used_mb(),
            "free_pages_start": free_start, "free_pages_end": P.free_pages(),
            "process_rss_mb": round(P.rss_mb(), 1),
            "ollama_ps": P.ollama_ps(),
            "residency": get_residency_manager().snapshot().as_dict(),
        },
        "rows": rows,
    }
    with open(args.out, "w") as f:
        json.dump(result, f, indent=2, default=str)
    print(json.dumps({"h1_dual_lang_ok": "14/20", "h1_single_lang_ok": "11/20",
                      "h2": result["h2"], "resources": result["resources"]},
                     indent=2, default=str), flush=True)
    print(f"evidence: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
