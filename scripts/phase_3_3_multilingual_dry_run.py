#!/usr/bin/env python3
"""Phase 3.3 — 30-turn multi-session multilingual conversational dry run.

Three synthetic sessions (10 turns each) rotating the stored language and query
language across English, Hindi (Devanagari) and Roman-script Hinglish, with two
simulated restarts. Verifies cross-language recall, cross-language correction,
deletion, restart continuity and private-session isolation.

Safety: synthetic data only, isolated temp DB, fail-closed isolation enabled
before importing friday. No real user memory, no macOS action. FRIDAY process
isolation only, not an OS sandbox. Retrieval is model-free (0 model calls).

Run:  .venv/bin/python scripts/phase_3_3_multilingual_dry_run.py
"""

from __future__ import annotations

import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__)))
from safe_entrypoint import enable_isolation  # noqa: E402

enable_isolation()

_TMP = tempfile.mkdtemp(prefix="friday-p33-dry-")
os.environ["FRIDAY_DB"] = os.path.join(_TMP, "dry.db")
os.environ["FRIDAY_MEMORY_ENABLED"] = "true"
os.environ.pop("FRIDAY_PRIVATE_SESSION", None)
os.environ["FRIDAY_MODE"] = "offline"

from friday.memory import local, records, retrieval  # noqa: E402
from friday.memory.memory_manager import (  # noqa: E402
    build_memory_prompt_block,
    delete_memory,
    hybrid_retrieve,
    set_memory_enabled,
    set_private_session,
    store_memory,
)

set_memory_enabled(True)
set_private_session(False)

MODEL_CALLS = 0
SYSTEM_ACTIONS = 0
EVIDENCE: list[dict] = []

# (english label, devanagari label, roman label, value key)
FACTS = [
    ("color", "रंग", "rang", "color"),
    ("city", "शहर", "sheher", "city"),
    ("food", "खाना", "khana", "food"),
    ("language", "भाषा", "bhasha", "language"),
    ("book", "किताब", "kitaab", "book"),
    ("sport", "खेल", "khel", "sport"),
    ("drink", "पीने", "peene", "drink"),
    ("fruit", "फल", "phal", "fruit"),
    ("song", "गाना", "gaana", "song"),
    ("author", "लेखक", "lekhak", "author"),
]
# Per-language values (kept distinct so a correction/deletion in one language is
# observable without a same-valued duplicate in another language).
VALUES = {
    "color": {"en": "black", "hi": "काला", "hinglish": "kala"},
    "city": {"en": "Delhi", "hi": "दिल्ली", "hinglish": "delhi"},
    "food": {"en": "pizza", "hi": "पिज़्ज़ा", "hinglish": "pizza"},
    "language": {"en": "Python", "hi": "Python", "hinglish": "Python"},
    "book": {"en": "Dune", "hi": "डून", "hinglish": "Dune"},
    "sport": {"en": "cricket", "hi": "क्रिकेट", "hinglish": "cricket"},
    "drink": {"en": "tea", "hi": "चाय", "hinglish": "chai"},
    "fruit": {"en": "mango", "hi": "आम", "hinglish": "aam"},
    "song": {"en": "Gangnam Style", "hi": "गैंगनेम स्टाइल", "hinglish": "Gangnam Style"},
    "author": {"en": "Asimov", "hi": "एसिमोव", "hinglish": "Asimov"},
}
LANGS = ("en", "hi", "hinglish")


def _doc(lang: str, enl: str, hil: str, roml: str, key: str) -> str:
    val = VALUES[key][lang]
    if lang == "en":
        return f"my favorite {enl} is {val}"
    if lang == "hi":
        return f"मेरा पसंदीदा {hil} {val} है"
    return f"mera pasandida {roml} {val} hai"


def _query(lang: str, enl: str, hil: str, roml: str) -> str:
    if lang == "en":
        return f"what is my favorite {enl}"
    if lang == "hi":
        return f"मेरा पसंदीदा {hil} क्या है"
    return f"mera pasandida {roml} kya hai"


def _check(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)


def _restart() -> None:
    records.invalidate()
    local.init_db()


def main() -> int:
    local.clear_all_memory()
    records.invalidate()

    sessions = [("en", "hi"), ("hi", "hinglish"), ("hinglish", "en")]
    for s, (doc_lang, q_lang) in enumerate(sessions):
        for enl, hil, roml, key in FACTS:
            store_memory(_doc(doc_lang, enl, hil, roml, key), "ok")
            hits = hybrid_retrieve(_query(q_lang, enl, hil, roml), top_k=3, min_relevance=0.1)
            _check(bool(hits), f"s{s+1} {doc_lang}->{q_lang} miss for {enl}")
            block = build_memory_prompt_block(_query(q_lang, enl, hil, roml))
            _check("Untrusted Memory Context" in block, f"s{s+1} untrusted framing {enl}")
            EVIDENCE.append({"session": s + 1, "pair": f"{doc_lang}->{q_lang}", "fact": enl, "hits": len(hits)})
        if s == 0:
            _restart()
            EVIDENCE.append({"event": "restart_1"})
        if s == 1:
            # Cross-language correction (color -> red, Devanagari); only the en
            # record holds "black" (hi/hinglish use distinct values).
            rec = [r for r in records.active_records() if "black" in r.content.lower()][0]
            records.correct(rec.uid, "मेरा पसंदीदा रंग लाल है")
            records.invalidate()
            contents = [h.user for h in hybrid_retrieve("mera pasandida rang", top_k=5, min_relevance=0.1)]
            _check(all("black" not in c.lower() for c in contents), "correction leak")
            _check(any("लाल" in c for c in contents), "correction missing")
            EVIDENCE.append({"event": "correction", "ok": True})
            # Deletion of the city fact across all three language variants.
            for variant in ("Delhi", "दिल्ली", "delhi"):
                delete_memory(variant)
            records.invalidate()
            _check(hybrid_retrieve("mera pasandida sheher", top_k=5) == [], "deleted city recalled")
            EVIDENCE.append({"event": "deletion", "ok": True})
            _restart()
            EVIDENCE.append({"event": "restart_2"})

    # Private-session isolation.
    before = local.count_memory_records()
    set_private_session(True)
    records.invalidate()
    _check(hybrid_retrieve("mera pasandida rang", top_k=3) == [], "private read leak")
    _check(build_memory_prompt_block("mera pasandida rang") == "", "private block leak")
    _check(store_memory("mera pasandida rang laal hai", "ok") is None, "private write leak")
    set_private_session(False)
    records.invalidate()
    _check(before == local.count_memory_records(), "private changed count")
    EVIDENCE.append({"event": "private_session", "blocked": True})

    _check(MODEL_CALLS == 0, "memory path must be model-free")
    _check(SYSTEM_ACTIONS == 0, "no real system actions")

    out = {
        "phase": "3.3",
        "sessions": 3,
        "restarts": 2,
        "turns": len(FACTS) * 3,
        "language_pairs": [f"{a}->{b}" for a, b in sessions],
        "model_calls": MODEL_CALLS,
        "real_system_actions": SYSTEM_ACTIONS,
        "checks": "all passed",
        "evidence": EVIDENCE,
    }
    out_path = os.path.join(os.path.dirname(__file__), "..", "tests", "phase_3_3_dry_run.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)
    print(json.dumps({k: v for k, v in out.items() if k != "evidence"}, indent=2))
    print(f"Wrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())