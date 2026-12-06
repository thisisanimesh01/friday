#!/usr/bin/env python3
"""FRIDAY Phase 2.4 — Pre-change baseline conversation audit (synthetic).

Runs a small set of synthetic everyday turns through the **current production**
path (``friday.brain.ask_friday_stream``) to record the *pre-change* behaviour
that Phase 2.4 improves: repetitive honorifics, customer-service phrasing,
forced enthusiasm, unnecessary follow-ups and literal responses to playful
statements. Local model only; no macOS actions; no private data.

Usage:
    PYTHONPATH=src .venv/bin/python scripts/phase_2_4_baseline_audit.py \
        --model qwen2.5:3b --out tests/phase_2_4_baseline.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "src"))
sys.path.insert(0, str(_ROOT / "scripts"))

# Standalone script: enable fail-closed isolation BEFORE importing friday.
from safe_entrypoint import enable_isolation  # noqa: E402

enable_isolation()

from friday.brain import ask_friday_stream  # noqa: E402

# Synthetic everyday turns spanning the behaviours Phase 2.4 targets.
PROBES = [
    "I finally fixed that bug.",
    "My code hates me.",
    "You are being too serious.",
    "Tell me something funny.",
    "Great, another build failure.",
    "Hey.",
    "I'm feeling really sad.",
    "I finally shipped the project!",
    "ok",
    "How do I reverse a list in python?",
    "Stop joking.",
    "What's a good name for my new laptop?",
]

_HON = re.compile(r"\b(sir|boss)\b", re.I)
_CS = re.compile(
    r"(how can i (?:help|assist)|how may i|anything else|is there anything|"
    r"what would you like|how can i make your day|let me know if|"
    r"i'm here to help|feel free to ask)", re.I)
_HYPE = re.compile(r"(awesome sauce|super duper|fantastic wonderful|so excited to|"
                   r"can't wait to help|thrilled to assist)", re.I)
_Q = re.compile(r"\?\s*$")


def _run(prompt, model):
    started = time.perf_counter()
    chunks = []
    try:
        for piece in ask_friday_stream(prompt, model=model):
            if piece:
                chunks.append(piece)
        text = "".join(chunks).strip()
    except Exception as exc:  # noqa: BLE001
        text = f"__error__{type(exc).__name__}"
    return text, (time.perf_counter() - started) * 1000.0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="qwen2.5:3b")
    ap.add_argument("--out", default="tests/phase_2_4_baseline.json")
    args = ap.parse_args()

    rows = []
    for p in PROBES:
        text, ms = _run(p, args.model)
        rows.append({
            "prompt": p,
            "response": text,
            "latency_ms": round(ms, 1),
            "honorific": bool(_HON.search(text)),
            "honorific_count": len(_HON.findall(text)),
            "customer_service": bool(_CS.search(text)),
            "forced_enthusiasm": bool(_HYPE.search(text)),
            "followup_question": bool(_Q.search(text)),
        })

    n = len(rows)
    summary = {
        "model": args.model,
        "turns": n,
        "honorific_rate": round(sum(r["honorific"] for r in rows) / n, 3),
        "customer_service_rate": round(sum(r["customer_service"] for r in rows) / n, 3),
        "forced_enthusiasm_rate": round(sum(r["forced_enthusiasm"] for r in rows) / n, 3),
        "followup_rate": round(sum(r["followup_question"] for r in rows) / n, 3),
        "avg_latency_ms": round(sum(r["latency_ms"] for r in rows) / n, 1),
    }
    out = {"summary": summary, "rows": rows}
    Path(args.out).write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False))
    for r in rows:
        print(f"\n> {r['prompt']}\n  {r['response'][:200]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
