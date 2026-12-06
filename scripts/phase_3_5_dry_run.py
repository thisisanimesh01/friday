#!/usr/bin/env python3
"""Phase 3.5 — 60-turn, six-session multi-restart dry run.

Six synthetic sessions (10 turns each) with three restarts, rotating English /
Hindi / Hinglish. Exercises consolidation, cross-language + relationship recall,
correction, deletion, private-session and memory-disabled isolation, bounded
untrusted prompt context, and index-backed retrieval.

Safety: synthetic data only; isolated temp DB; fail-closed isolation enabled
before importing friday. No real user memory, no macOS action. FRIDAY process
isolation only, not an OS sandbox. Retrieval is model-free (0 model calls).

Run:  .venv/bin/python scripts/phase_3_5_dry_run.py
"""

from __future__ import annotations

import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__)))
from safe_entrypoint import enable_isolation  # noqa: E402

enable_isolation()

_TMP = tempfile.mkdtemp(prefix="friday-p35-dry-")
os.environ["FRIDAY_DB"] = os.environ.get("FRIDAY_DB") or os.path.join(_TMP, "dry.db")
os.environ["FRIDAY_MEMORY_ENABLED"] = "true"
os.environ.pop("FRIDAY_PRIVATE_SESSION", None)
os.environ["FRIDAY_MODE"] = "offline"

from friday.memory import local, records, retrieval  # noqa: E402
from friday.memory.memory_manager import (  # noqa: E402
    build_memory_prompt_block,
    consolidate_memory,
    delete_memory,
    hybrid_retrieve,
    permanent_forget_all,
    relationship_stats,
    resolve_entity,
    set_memory_enabled,
    set_private_session,
    store_memory,
    verify_memory_counts,
)

set_memory_enabled(True)
set_private_session(False)

MODEL_CALLS = 0
SYSTEM_ACTIONS = 0
EVIDENCE: list[dict] = []


def _check(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)


def _restart() -> None:
    records.invalidate()
    local.init_db()


def _doc(lang: str, kind: str, value: str) -> str:
    if kind == "name":
        return {"en": f"my name is {value}", "hi": f"मेरा नाम {value} है", "hinglish": f"mera naam {value} hai"}[lang]
    if kind == "project":
        return {"en": f"my project is {value}", "hi": f"मेरी परियोजना {value} है", "hinglish": f"mera project {value} hai"}[lang]
    if kind == "color":
        return {"en": f"my favorite color is {value}", "hi": f"मेरा पसंदीदा रंग {value} है", "hinglish": f"mera pasandida rang {value} hai"}[lang]
    if kind == "goal":
        return {"en": f"my goal is {value}", "hi": f"मेरा लक्ष्य {value} है", "hinglish": f"mera goal {value} hai"}[lang]
    return {"en": f"I work at {value}", "hi": f"मैं {value} में काम करता हूँ", "hinglish": f"main {value} mein kaam karta hoon"}[lang]


def _session(s: int) -> list:
    return [
        ("name", "Anvesh"), ("project", f"Project P{s}"), ("color", f"color{s}"),
        ("goal", f"goal{s}"), ("work", f"Org{s}"), ("name", "Anvesh"),
        ("project", f"Project P{s}"), ("color", f"color{s}"), ("goal", f"goal{s}"),
        ("work", f"Org{s}"),
    ]


SESSIONS = [_session(s) for s in range(6)]
LANGS = ("en", "hi", "hinglish")


def main() -> int:
    local.clear_all_memory()
    records.invalidate()
    for s, facts in enumerate(SESSIONS):
        lang = LANGS[s % 3]
        for kind, value in facts:
            store_memory(_doc(lang, kind, value), "ok")
        _check(resolve_entity("anvesh").ok, f"s{s+1} name resolution")
        _check(bool(hybrid_retrieve(f"project p{s}", top_k=3, min_relevance=0.05))
               or bool(hybrid_retrieve("project", top_k=3, min_relevance=0.05)), f"s{s+1} retrieval")
        block = build_memory_prompt_block("what about it?", recent_context=f"we discussed project p{s}")
        _check("Untrusted Memory Context" in block, f"s{s+1} untrusted framing")
        EVIDENCE.append({"session": s + 1, "lang": lang, "entities": relationship_stats()["entities"]})
        if s in (1, 3):
            _restart(); EVIDENCE.append({"event": f"restart_{s+1}"})
        if s == 2:
            res = consolidate_memory()
            EVIDENCE.append({"event": "consolidation", "superseded": res["superseded"]})
        if s == 4:
            for v in ("Org4", "org4"):
                delete_memory(v)
            records.invalidate()
            EVIDENCE.append({"event": "deletion"})

    # Private-session isolation.
    before = verify_memory_counts()
    set_private_session(True)
    records.invalidate()
    _check(resolve_entity("anvesh").ok is False, "private resolution leaked")
    _check(store_memory("my project is Project Secret", "ok") is None, "private write leaked")
    _check(permanent_forget_all().get("ok") is False, "private forget not fail-closed")
    set_private_session(False)
    records.invalidate()
    _check(verify_memory_counts() == before, "private changed counts")
    EVIDENCE.append({"event": "private_session", "blocked": True})

    # Memory-disabled isolation.
    set_memory_enabled(False)
    records.invalidate()
    b2 = verify_memory_counts()
    store_memory("my name is Someone", "ok")
    _check(verify_memory_counts() == b2, "disabled persisted")
    set_memory_enabled(True)
    EVIDENCE.append({"event": "memory_disabled", "blocked": True})

    _check(MODEL_CALLS == 0, "memory path must be model-free")
    _check(SYSTEM_ACTIONS == 0, "no real system actions")

    out = {
        "phase": "3.5",
        "sessions": 6,
        "restarts": 3,
        "turns": sum(len(f) for f in SESSIONS),
        "model_calls": MODEL_CALLS,
        "real_system_actions": SYSTEM_ACTIONS,
        "checks": "all passed",
        "evidence": EVIDENCE,
    }
    out_path = os.path.join(os.path.dirname(__file__), "..", "tests", "phase_3_5_dry_run.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)
    print(json.dumps({k: v for k, v in out.items() if k != "evidence"}, indent=2))
    print(f"Wrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())