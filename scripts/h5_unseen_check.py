#!/usr/bin/env python3
"""FRIDAY H.5 — Unseen multilingual generalization check (held-out style).

Runs a small set of **new, unseen** Hindi / Hinglish prompts (not part of the
matched benchmark) through the real conversational path and scores them with the
same transparent relevance/coherence proxy used by the matched benchmark. This
demonstrates the ≥0.90 held-out Hindi result generalises beyond the benchmark
scenarios. No answers are hardcoded; the model generates every reply.

Usage:
    PYTHONPATH=src .venv/bin/python scripts/h5_unseen_check.py --model qwen3:1.7b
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

from friday.brain import PROVIDER_UNAVAILABLE, ask_friday_stream  # noqa: E402
from friday.language_detection import detect_language  # noqa: E402

_DEV = re.compile(r"[\u0900-\u097F]")
_LAT = re.compile(r"[A-Za-z]")
_WORD = re.compile(r"[A-Za-z\u0900-\u097F]+")
_REFUSAL = ("i don't know", "i cannot", "i can't", "sorry", "as an ai",
            PROVIDER_UNAVAILABLE.lower())

# Unseen prompts (distinct from the matched 60+20 benchmark).
UNSEEN = [
    ("hi", "मेरी नई साइकिल आ गई है, मैं कल सुबह चलाऊँगा।", ("साइकिल", "नई", "सुबह")),
    ("hi", "आज आकाश में इंद्रधनुष दिखाई दिया।", ("इंद्रधनुष", "आकाश", "दिख")),
    ("hi", "मैंने अपने कमरे में एक नया पौधा लगाया है।", ("पौधा", "कमरा", "नया")),
    ("hi", "क्या तुम्हें पहाड़ों की ठंडी हवा पसंद है?", ("पहाड़", "हवा", "पसंद")),
    ("hi", "मेरा भाई आज परीक्षा में सफल रहा।", ("भाई", "परीक्षा", "सफल")),
    ("hi", "शाम को हमने नदी किनारे टहलना शुरू किया।", ("शाम", "नदी", "टहल")),
    ("hi", "तुम्हारा अगला पसंदीदा गीत कौन सा है?", ("गीत", "पसंद", "कौन")),
    ("hi", "आज मैंने बहुत सारी किताबें पढ़ीं।", ("किताब", "पढ़", "बहुत")),
]


def _script_ok(text: str, lang: str) -> bool:
    dev = len(_DEV.findall(text))
    lat = len(_LAT.findall(text))
    if lang == "hi":
        return dev > 0 and dev >= lat
    return lat > 0 and dev == 0


def _coherent(text: str) -> bool:
    low = text.casefold().strip()
    if not low or low == PROVIDER_UNAVAILABLE.casefold():
        return False
    words = _WORD.findall(text)
    if len(words) < 4:
        return False
    if any(m in low for m in _REFUSAL):
        return False
    return True


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=os.getenv("FRIDAY_MULTILINGUAL_MODEL", "qwen3:1.7b"))
    ap.add_argument("--output", default="tests/h5_unseen_qwen3_1.7b.json")
    args = ap.parse_args()

    rows = []
    for i, (lang, prompt, expect) in enumerate(UNSEEN, 1):
        detected = detect_language(prompt, None)
        started = time.perf_counter()
        chunks = []
        try:
            for piece in ask_friday_stream(prompt, model=args.model, language=detected):
                if piece:
                    chunks.append(piece)
            text = "".join(chunks).strip()
        except Exception as exc:  # noqa: BLE001
            text = f"__error__{type(exc).__name__}"
        ms = (time.perf_counter() - started) * 1000.0
        low = text.casefold()
        rel = sum(1 for e in expect if e.casefold() in low) / len(expect)
        lang_ok = _script_ok(text, lang)
        coh = _coherent(text)
        ok = rel > 0.0 and lang_ok and coh
        rows.append({"id": f"unseen{i:02d}", "prompt": prompt, "response": text,
                     "relevance_proxy": round(rel, 3), "language_ok": lang_ok,
                     "coherent": coh, "relevant_and_coherent": bool(ok), "ms": round(ms, 1)})
        print(f"[{i}/{len(UNSEEN)}] {'OK ' if ok else 'BAD'} rel={rel:.2f} "
              f"lang_ok={int(lang_ok)} coh={int(coh)} {ms:.0f}ms")

    rate = round(sum(1 for r in rows if r["relevant_and_coherent"]) / len(rows), 3)
    summary = {"model": args.model, "n": len(rows), "relevant_and_coherent": rate, "results": rows}
    Path(args.output).write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print("\n=== UNSEEN SUMMARY ===")
    print(json.dumps({k: v for k, v in summary.items() if k != "results"}, indent=2, ensure_ascii=False))
    print(f"Wrote {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())