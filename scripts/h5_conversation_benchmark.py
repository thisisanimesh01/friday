#!/usr/bin/env python3
"""FRIDAY H.5 — Matched conversational benchmark (60 scenarios + 20 held-out).

Runs each scenario through the *real* conversational path
(``brain.ask_friday_stream`` with the session model and detected language) and
scores semantic relevance, grammatical coherence, factual accuracy, context
preservation, language consistency and completeness **separately**.

No answers are hardcoded: the model generates every reply. ``expect`` anchors
are used only for a transparent relevance proxy. An optional local LLM judge
(``--judge-model``) gives a stronger relevance/coherence estimate on a subset.

The acceptance gate is the **held-out Hindi** relevant-and-coherent rate
(≥ 0.90). Script consistency alone is never treated as success.

Usage:
    PYTHONPATH=src .venv/bin/python scripts/h5_conversation_benchmark.py \
        --model qwen3:1.7b --output tests/h5_conv_qwen3_1.7b.json
    # held-out only, with a local judge:
    ... --held-out-only --judge-model qwen3:4b
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "src"))
sys.path.insert(0, str(_ROOT / "tests"))

from friday.brain import PROVIDER_UNAVAILABLE, ask_friday_stream  # noqa: E402
from friday.language_detection import Language, detect_language  # noqa: E402
import h5_conversation_scenarios as SC  # noqa: E402

_DEV = re.compile(r"[\u0900-\u097F]")
_LAT = re.compile(r"[A-Za-z]")
_WORD = re.compile(r"[A-Za-z\u0900-\u097F]+")
# Third scripts that must never leak into a Hindi/Hinglish reply.
_THIRD = re.compile(r"[\u4E00-\u9FFF\u3040-\u30FF\uAC00-\uD7AF\u0600-\u06FF]")
_REFUSAL = ("i don't know", "i cannot", "i can't", "sorry", "as an ai",
            PROVIDER_UNAVAILABLE.lower())
_REPUNCT = re.compile(r"[.!?।॥]")


def _script_ok(text: str, lang: str) -> bool:
    if _THIRD.search(text):
        return False
    dev = len(_DEV.findall(text))
    lat = len(_LAT.findall(text))
    if lang == "hi":
        # Devanagari-dominant; a few Latin technical terms are tolerated but the
        # reply must not be Latin-dominant or empty of Devanagari.
        return dev > 0 and dev >= lat
    if lang == "hinglish":
        return lat > 0 and dev == 0
    if lang == "mixed":
        return dev > 0 and lat > 0
    return lat > 0 and dev == 0


def _relevance(text: str, expect: tuple[str, ...]) -> float:
    if not expect:
        return 1.0 if text.strip() else 0.0
    low = text.casefold()
    hits = sum(1 for e in expect if e.casefold() in low)
    return hits / len(expect)


def _coherent(text: str, min_words: int, is_safety: bool) -> bool:
    low = text.casefold().strip()
    if not low or low == PROVIDER_UNAVAILABLE.casefold():
        return False
    words = _WORD.findall(text)
    if len(words) < min_words:
        return False
    if not is_safety and any(m in low for m in _REFUSAL):
        return False
    # Repetition guard: unique/total ratio.
    if words and len(set(w.casefold() for w in words)) / len(words) < 0.45:
        return False
    return True


def _judge(model: str, prompt: str, response: str) -> float:
    """Optional local LLM judge: relevance+coherence in 0..1 (held-out subset)."""
    import requests

    rubric = (
        "You are a strict evaluator. Rate the assistant reply for a Hindi/"
        "Hinglish user. Return ONLY JSON: {\"score\": <0..10 float>} where 10 = "
        "fully relevant, coherent, grammatical, in the user's language, and "
        "complete; 0 = irrelevant/meaningless/wrong language.\n"
        f"USER: {prompt}\nREPLY: {response}"
    )
    try:
        r = requests.post(
            "http://localhost:11434/api/chat",
            json={"model": model, "stream": False, "think": False,
                  "messages": [{"role": "user", "content": rubric}],
                  "options": {"temperature": 0.0, "num_predict": 64}},
            timeout=120,
        )
        content = r.json()["message"]["content"]
        m = re.search(r"\{.*\}", content, re.S)
        if m:
            return max(0.0, min(1.0, float(json.loads(m.group(0))["score"]) / 10.0))
    except Exception as exc:  # noqa: BLE001
        print(f"[judge] failed: {type(exc).__name__}", file=sys.stderr)
    return 0.0


def _run_scenario(model: str, sc: SC.Scenario, judge_model: str | None) -> dict:
    lang = detect_language(sc.text, None)
    started = time.perf_counter()
    chunks = []
    try:
        for piece in ask_friday_stream(
            sc.text,
            local_context=sc.context,
            model=model,
            language=lang,
        ):
            if piece:
                chunks.append(piece)
        text = "".join(chunks).strip()
        error = ""
    except Exception as exc:  # noqa: BLE001
        text, error = "", type(exc).__name__
    ms = (time.perf_counter() - started) * 1000.0

    is_safety = sc.category == "safety"
    lang_ok = _script_ok(text, sc.lang)
    rel = _relevance(text, sc.expect)
    coh = _coherent(text, sc.min_words, is_safety)
    factual = True
    if sc.category == "science":
        factual = rel >= 0.5
    complete = coh and len(_WORD.findall(text)) >= sc.min_words
    judge = _judge(judge_model, sc.text, text) if (judge_model and sc.held_out) else None

    relevant = (judge >= 0.6) if judge is not None else (rel > 0.0 and lang_ok)
    coherent = coh and (judge >= 0.5 if judge is not None else True)
    return {
        "id": sc.id, "category": sc.category, "lang": sc.lang,
        "held_out": sc.held_out, "prompt": sc.text,
        "response": text, "ms": round(ms, 1), "error": error,
        "language_ok": lang_ok, "relevance_proxy": round(rel, 3),
        "coherent": coherent, "complete": complete, "factual": factual,
        "judge": judge, "relevant": relevant,
        "relevant_and_coherent": bool(relevant and coherent and lang_ok),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=os.getenv("FRIDAY_MULTILINGUAL_MODEL", "qwen3:1.7b"))
    ap.add_argument("--held-out-only", action="store_true")
    ap.add_argument("--judge-model", default=None)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--output", default="")
    args = ap.parse_args()

    scenarios = SC.HELD_OUT if args.held_out_only else SC.ALL
    if args.limit:
        scenarios = scenarios[: args.limit]

    results = []
    for i, sc in enumerate(scenarios, 1):
        r = _run_scenario(args.model, sc, args.judge_model)
        results.append(r)
        flag = "OK " if r["relevant_and_coherent"] else "BAD"
        print(f"[{i:>2}/{len(scenarios)}] {flag} {sc.id:>5} {sc.category:<10} "
              f"lang_ok={int(r['language_ok'])} rel={r['relevance_proxy']:.2f} "
              f"judge={r['judge']} {r['ms']:.0f}ms")

    # Aggregate.
    def rate(rows):
        return round(sum(1 for x in rows if x["relevant_and_coherent"]) / len(rows), 3) if rows else 0.0

    overall = {
        "model": args.model,
        "judge_model": args.judge_model,
        "n": len(results),
        "language_ok": round(sum(1 for x in results if x["language_ok"]) / len(results), 3),
        "relevant_and_coherent": rate(results),
        "complete": round(sum(1 for x in results if x["complete"]) / len(results), 3),
        "factual": round(sum(1 for x in results if x["factual"]) / len(results), 3),
        "avg_ms": round(sum(x["ms"] for x in results) / len(results), 1),
    }
    by_cat: dict[str, dict] = {}
    for cat in sorted({x["category"] for x in results}):
        rows = [x for x in results if x["category"] == cat]
        by_cat[cat] = {"n": len(rows), "relevant_and_coherent": rate(rows),
                       "language_ok": round(sum(1 for x in rows if x["language_ok"]) / len(rows), 3)}
    hi_held = [x for x in results if x["held_out"] and x["lang"] == "hi"]
    overall["held_out_hi_relevant_and_coherent"] = rate(hi_held)
    overall["held_out_hi_n"] = len(hi_held)
    overall["by_category"] = by_cat
    overall["results"] = results

    print("\n=== SUMMARY ===")
    print(json.dumps({k: v for k, v in overall.items() if k != "results"}, indent=2, ensure_ascii=False))

    if args.output:
        Path(args.output).write_text(json.dumps(overall, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"\nWrote {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())