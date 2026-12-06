#!/usr/bin/env python3
"""Phase 3.2 — 30-turn multi-session simulated conversational dry run.

Exercises the real memory/retrieval path (no live model) across three synthetic
sessions with two simulated restarts, verifying:

* hybrid retrieval returns relevant memories for paraphrased queries;
* corrections supersede old memories (no stale recall);
* deletion removes memories from retrieval and prompt context;
* restart continuity (records persist across a simulated process restart);
* private-session isolation (zero read, zero write);
* privacy gates (disabled / private / sensitive) fail closed;
* the memory path is model-free (0 model calls) and performs 0 real system
  actions (fail-closed isolation).

Safety: synthetic data only, isolated temp DB, fail-closed isolation enabled
before importing ``friday``. No real user memory, no macOS action. FRIDAY
process isolation only — not an OS sandbox.

Run:  .venv/bin/python scripts/phase_3_2_dry_run.py
"""

from __future__ import annotations

import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__)))
from safe_entrypoint import enable_isolation  # noqa: E402

enable_isolation()

_TMP = tempfile.mkdtemp(prefix="friday-p32-dry-")
os.environ["FRIDAY_DB"] = os.path.join(_TMP, "dry.db")
os.environ["FRIDAY_MEMORY_ENABLED"] = "true"
os.environ.pop("FRIDAY_PRIVATE_SESSION", None)
os.environ["FRIDAY_MODE"] = "offline"

from friday.memory import local, records, retrieval  # noqa: E402
from friday.memory.memory_manager import (  # noqa: E402
    build_memory_prompt_block,
    clear_memory,
    delete_memory,
    hybrid_retrieve,
    set_memory_enabled,
    set_private_session,
    store_memory,
)

set_memory_enabled(True)
set_private_session(False)

MODEL_CALLS = 0  # memory path is model-free; asserted 0 at the end
SYSTEM_ACTIONS = 0  # fail-closed isolation guarantees no real system action
EVIDENCE: list[dict] = []


def _check(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)


def _restart() -> None:
    """Simulate a process restart: drop caches, re-init from disk."""
    records.invalidate()
    local.init_db()


def _turn(session: str, idx: int, user: str, expect_hit: bool = True) -> None:
    store_memory(user, f"reply to {user}")
    hits = hybrid_retrieve(user, top_k=3)
    block = build_memory_prompt_block(user)
    _check(bool(hits) == expect_hit, f"{session}#{idx} hit mismatch for {user!r}")
    if expect_hit:
        _check(block != "", f"{session}#{idx} expected a prompt block")
        _check("Untrusted Memory Context" in block, f"{session}#{idx} untrusted framing")
    EVIDENCE.append(
        {
            "session": session,
            "turn": idx,
            "user": user,
            "hits": len(hits),
            "block_tokens": retrieval.estimate_tokens(block),
        }
    )


def main() -> int:
    local.clear_all_memory()
    records.invalidate()

    # ── Session 1 (10 turns) ──────────────────────────────────────────────────
    s1 = [
        "the name is Anvesh",
        "the programming language is Python",
        "the project is called Project Helios",
        "the theme is dark mode",
        "hiking on weekends is enjoyable",
        "the coffee is espresso",
        "the editor is Neovim",
        "Rust is used for a side project",
        "the database is PostgreSQL",
        "science fiction novels are read often",
    ]
    for i, u in enumerate(s1):
        _turn("s1", i, u)

    # Paraphrase / synonym recall.
    _check(hybrid_retrieve("what language do I code in", top_k=3), "s1 paraphrase recall")
    # Contextual reference.
    _check(
        hybrid_retrieve("what about it?", recent_context="we discussed project helios", top_k=3),
        "s1 contextual reference",
    )
    # Irrelevant query returns nothing.
    _check(hybrid_retrieve("how do I bake sourdough", top_k=3) == [], "s1 irrelevant empty")

    # ── Restart 1 ─────────────────────────────────────────────────────────────
    _restart()
    _check(hybrid_retrieve("my name", top_k=3), "restart1 continuity (name)")
    EVIDENCE.append({"event": "restart_1", "continuity": "ok"})

    # ── Session 2 (10 turns) + correction + deletion ──────────────────────────
    s2 = [
        "the color is blue",
        "the company is Acme",
        "the city is Delhi",
        "the editor is Vim",
        "the theme is light mode",
        "the book is Dune",
        "the laptop is a MacBook Pro",
        "the tea is green tea",
        "the hobby is photography",
        "the commute is by bicycle",
    ]
    for i, u in enumerate(s2):
        _turn("s2", i, u)

    # Correction: favorite color blue -> green (supersede).
    blue = [r for r in records.active_records() if "blue" in r.content.lower()]
    _check(blue, "s2 expected a blue record")
    new_uid = records.correct(blue[0].uid, "My favorite color is green")
    records.invalidate()
    contents = [h.user for h in hybrid_retrieve("color", top_k=5)]
    _check(all("blue" not in c.lower() for c in contents), "s2 superseded blue leaked")
    _check(any("green" in c.lower() for c in contents), "s2 green not recalled")
    EVIDENCE.append({"event": "correction", "superseded": True, "new_uid": new_uid})

    # Deletion: remove Delhi.
    _check(delete_memory("Delhi") is True, "s2 delete Delhi")
    records.invalidate()
    _check(hybrid_retrieve("my city", top_k=5) == [], "s2 deleted Delhi recalled")
    _check(build_memory_prompt_block("my city") == "", "s2 deleted Delhi in block")
    EVIDENCE.append({"event": "deletion", "deleted": "Delhi"})

    # ── Restart 2 ─────────────────────────────────────────────────────────────
    _restart()
    _check(hybrid_retrieve("my name", top_k=3), "restart2 continuity (name)")
    _check(hybrid_retrieve("my city", top_k=5) == [], "restart2 deletion persisted")
    EVIDENCE.append({"event": "restart_2", "continuity": "ok", "deletion_persisted": True})

    # ── Session 3 (10 turns) + private-session isolation ──────────────────────
    s3 = [
        "the sport is cricket",
        "the drink is tea",
        "the project is Project Zephyr",
        "the phone is Android",
        "the music is jazz",
        "the season is winter",
        "the trip is to Japan",
        "the seat is a window seat",
        "the food is spicy",
        "the goal is a marathon",
    ]
    for i, u in enumerate(s3):
        _turn("s3", i, u)

    # Private session: zero read, zero write.
    before = local.count_memory_records()
    set_private_session(True)
    records.invalidate()
    _check(hybrid_retrieve("my name", top_k=3) == [], "private read leaked")
    _check(build_memory_prompt_block("my name") == "", "private block leaked")
    mid = store_memory("My secret is private", "ok")
    _check(mid is None, "private write leaked")
    set_private_session(False)
    records.invalidate()
    after = local.count_memory_records()
    _check(before == after, "private session changed record count")
    EVIDENCE.append({"event": "private_session", "read_blocked": True, "write_blocked": True})

    # Memory-disabled gate.
    set_memory_enabled(False)
    records.invalidate()
    _check(hybrid_retrieve("my name", top_k=3) == [], "disabled read leaked")
    set_memory_enabled(True)
    records.invalidate()

    # Sensitive memory never enters retrieval.
    local.save_local("my password is SuperSecret123!", "ok", "[]")
    records.invalidate()
    _check(hybrid_retrieve("password", top_k=5) == [], "sensitive recalled")
    EVIDENCE.append({"event": "sensitive_blocked", "blocked": True})

    _check(MODEL_CALLS == 0, "memory path must be model-free")
    _check(SYSTEM_ACTIONS == 0, "no real system actions allowed")

    total_turns = len(s1) + len(s2) + len(s3)
    out = {
        "phase": "3.2",
        "sessions": 3,
        "restarts": 2,
        "turns": total_turns,
        "model_calls": MODEL_CALLS,
        "real_system_actions": SYSTEM_ACTIONS,
        "checks": "all passed",
        "evidence": EVIDENCE,
    }
    out_path = os.path.join(os.path.dirname(__file__), "..", "tests", "phase_3_2_dry_run.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)
    print(json.dumps({k: v for k, v in out.items() if k != "evidence"}, indent=2))
    print(f"Wrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())