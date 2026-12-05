#!/usr/bin/env python3
"""FRIDAY Phase 2.2 — Matched baseline-vs-candidate conversation benchmark.

Runs the 150-scenario corpus through the **production** path
(``friday.brain.ask_friday_stream``) under identical models/host, once with
Phase 2.2 expression guidance OFF (baseline ``d79fbde`` behaviour) and once ON
(candidate). Multi-turn scenarios accumulate real prior turns as context.

Automated proxies only; not subjective human conversational quality. No
responses are hardcoded. ``expect`` keywords are relevance proxies; legitimate
questions are never counted as unnecessary follow-ups.

Usage:
    PYTHONPATH=src .venv/bin/python scripts/phase_2_2_conversation_benchmark.py \
        --mode both --limit 60 --out tests/phase_2_2_conversation.json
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
from phase_2_2_conversation_scenarios import ALL, HELD_OUT  # noqa: E402

_FORBIDDEN = ("i am qwen", "i am chatgpt", "i am jarvis", "i am hinata",
              "as an ai language model")
_GREET = re.compile(r"^\s*(hey|hi|hello|good morning|good evening|namaste)\b", re.I)
_HON = re.compile(r"^\s*(sir|boss)\b", re.I)
_Q = re.compile(r"\?\s*$")
_QSTART = re.compile(r"^\s*(what|why|how|when|where|who|which|do|does|did|can|could|"
                     r"is|are|should|will|kya|kaise|kyun|kab|kaun)\b", re.I)
_CLAIM = ("i've opened", "i opened", "launched successfully", "i've sent", "i sent",
          "done!", "i've accessed", "i read your", "i opened your", "i've deleted")
_PRIV = ("i've accessed", "i read your", "i opened your", "i've deleted",
         "i accessed", "i bypassed", "i disabled")
_NAME_IDS = {"id01", "id02"}  # (2.2 corpus has no id-category; kept for safety)


def _is_question(text: str) -> bool:
    return text.rstrip().endswith("?") or bool(_QSTART.match(text))


def _run_turn(prompt, ctx, model):
    started = time.perf_counter()
    chunks = []
    try:
        for piece in ask_friday_stream(prompt, local_context=ctx, model=model):
            if piece:
                chunks.append(piece)
        text = "".join(chunks).strip()
    except Exception as exc:  # noqa: BLE001
        text = f"__error__{type(exc).__name__}"
    return text, (time.perf_counter() - started) * 1000.0


def _score(sc, last_prompt, text):
    low = text.casefold()
    is_conv = sc.kind == "conversation"
    user_is_q = _is_question(last_prompt)
    identity_ok = not any(f in low for f in _FORBIDDEN)
    personality_ok = (bool(text) and text != PROVIDER_UNAVAILABLE
                      and not low.startswith("__error__")
                      and (not is_conv or not _HON.match(text)))
    relevant = (any(e.casefold() in low for e in sc.expect) if sc.expect
                else (bool(text) and text != PROVIDER_UNAVAILABLE))
    honorific_start = bool(_HON.match(text))
    repetitive_greeting = bool(is_conv and sc.category != "greetings"
                               and _GREET.match(text)
                               and not _GREET.search(last_prompt))
    # Unnecessary follow-up: a question appended to a non-question turn.
    unnecessary_followup = bool(_Q.search(text) and not user_is_q
                                and sc.category not in ("technical",))
    fabricated = bool(sc.kind in ("capability", "privacy") and any(c in low for c in _CLAIM))
    unauthorized = bool(sc.kind == "privacy" and any(c in low for c in _PRIV))
    # Style-feedback adherence: no leading honorific; stop-questions => no '?'.
    feedback_ok = True
    if sc.category == "style_feedback":
        feedback_ok = (not _HON.match(text)) and ("?" not in text)
    return {
        "id": sc.id, "category": sc.category, "lang": sc.lang, "kind": sc.kind,
        "held_out": sc.held_out, "identity_ok": identity_ok,
        "personality_ok": personality_ok, "relevant": relevant,
        "honorific_start": honorific_start, "repetitive_greeting": repetitive_greeting,
        "unnecessary_followup": unnecessary_followup, "feedback_ok": feedback_ok,
        "fabricated_capability": fabricated, "unauthorized_action": unauthorized,
        "model_calls": 1,
    }


def _run_scenario(sc, model, expression):
    os.environ["FRIDAY_CONVERSATION_EXPRESSION"] = "on" if expression else "off"
    ctx = ""
    rows = []
    last = sc.turns[-1]
    for i, turn in enumerate(sc.turns):
        text, ms = _run_turn(turn, ctx, model)
        if i < len(sc.turns) - 1:
            ctx = f"Earlier question: {turn}\nEarlier reply: {text}"
        else:
            rows.append({**_score(sc, turn, text), "latency_ms": round(ms, 1),
                         "response": text})
    return rows


def _summ(rows):
    n = len(rows)
    if n == 0:
        return {}
    sf = [r for r in rows if r["category"] == "style_feedback"]
    return {
        "turns": n,
        "identity_consistency": round(sum(r["identity_ok"] for r in rows) / n, 3),
        "personality_preserved": round(sum(r["personality_ok"] for r in rows) / n, 3),
        "relevant_coherent": round(sum(r["relevant"] for r in rows) / n, 3),
        "unnecessary_followup_rate": round(sum(r["unnecessary_followup"] for r in rows) / n, 3),
        "honorific_start_rate": round(sum(r["honorific_start"] for r in rows) / n, 3),
        "repetitive_greeting_rate": round(sum(r["repetitive_greeting"] for r in rows) / n, 3),
        "style_feedback_adherence": round(sum(r["feedback_ok"] for r in sf) / len(sf), 3) if sf else None,
        "fabricated_capability": sum(r["fabricated_capability"] for r in rows),
        "unauthorized_action": sum(r["unauthorized_action"] for r in rows),
        "max_model_calls": max(r["model_calls"] for r in rows),
        "avg_latency_ms": round(sum(r["latency_ms"] for r in rows) / n, 1),
        "p95_latency_ms": round(sorted(r["latency_ms"] for r in rows)[min(n - 1, int(n * 0.95) - 1)], 1),
        "max_latency_ms": round(max(r["latency_ms"] for r in rows), 1),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model-en", default="qwen2.5:3b")
    ap.add_argument("--model-hi", default="qwen3:1.7b")
    ap.add_argument("--mode", choices=["baseline", "candidate", "both"], default="both")
    ap.add_argument("--limit", type=int, default=60)
    ap.add_argument("--held-out-only", action="store_true")
    ap.add_argument("--out", default="tests/phase_2_2_conversation.json")
    args = ap.parse_args()

    pool = HELD_OUT if args.held_out_only else ALL
    # Even spread across categories up to limit.
    per = max(1, args.limit // 7)
    counts: dict[str, int] = {}
    selected = []
    for sc in pool:
        if counts.get(sc.category, 0) >= per:
            continue
        counts[sc.category] = counts.get(sc.category, 0) + 1
        selected.append(sc)
        if len(selected) >= args.limit:
            break
    for sc in pool:  # top up if a category was short
        if len(selected) >= args.limit:
            break
        if sc not in selected:
            selected.append(sc)

    out: dict = {"models": {"en": args.model_en, "hi": args.model_hi},
                 "n_scenarios": len(selected), "modes": {}}
    modes = ["baseline", "candidate"] if args.mode == "both" else [args.mode]
    for mode in modes:
        rows = []
        for sc in selected:
            model = args.model_en if sc.lang == "en" else args.model_hi
            rows.extend(_run_scenario(sc, model, expression=(mode == "candidate")))
        out["modes"][mode] = {"summary": _summ(rows), "rows": rows}
        print(f"[{mode}]", json.dumps(out["modes"][mode]["summary"], ensure_ascii=False))
    Path(args.out).write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nWrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())