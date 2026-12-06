"""Phase 3.5 — Memory Consolidation & Retrieval Index regression tests.

Synthetic and isolated to a temporary database; no real user memory is touched.
"""

from __future__ import annotations

import json
import threading

import pytest

from friday.memory import local, records, retrieval
from friday.memory.embedder import embed
from friday.memory.memory_manager import (
    clear_memory,
    consolidate_memory,
    delete_memory,
    hybrid_retrieve,
    permanent_forget_all,
    set_memory_enabled,
    set_private_session,
    store_memory,
    verify_memory_counts,
)


@pytest.fixture()
def temp_db(tmp_path, monkeypatch):
    db = tmp_path / "phase35_memory.db"
    monkeypatch.setattr(local, "DB", str(db))
    local.init_db()
    records.invalidate()
    set_memory_enabled(True)
    set_private_session(False)
    clear_memory()
    records.invalidate()
    yield str(db)
    set_private_session(False)
    set_memory_enabled(True)
    records.invalidate()


def _add(text: str) -> int:
    emb = embed(text)
    cid = local.save_local(text, "ok", json.dumps(emb))
    records.record_turn(user=text, bot="ok", source_conversation_id=cid,
                        category=records.Category.FACT, explicit=False,
                        embedding=json.dumps(emb))
    return cid


# ── Consolidation: exact duplicates ───────────────────────────────────────────

def test_consolidates_exact_duplicate_records(temp_db):
    # Same canonical content with trivial punctuation difference -> duplicates.
    _add("the office is on the third floor")
    _add("the office is on the third floor.")
    assert len(records.active_records()) == 2
    res = consolidate_memory()
    assert res["superseded"] >= 1
    # Exactly one active record remains for this fact.
    contents = [r.content for r in records.active_records()]
    assert len([c for c in contents if "third floor" in c]) == 1


def test_does_not_merge_unrelated_similar_facts(temp_db):
    _add("I like cats")
    _add("I like dogs")
    before = len(records.active_records())
    consolidate_memory()
    # Distinct facts are never merged.
    assert len(records.active_records()) == before == 2


def test_contradictory_preference_keeps_newest_explicit(temp_db):
    _add("my favorite color is black")
    _add("my favorite color is green")
    res = consolidate_memory()
    assert res["superseded"] >= 1
    contents = [h.user for h in hybrid_retrieve("favorite color", top_k=5, min_relevance=0.05)]
    assert all("black" not in c.lower() for c in contents)
    assert any("green" in c.lower() for c in contents)


# ── Permanent forget across all stores ────────────────────────────────────────

def test_permanent_forget_all_stores(temp_db):
    store_memory("my name is Anvesh", "hi")
    store_memory("my project is Project Helios", "noted")
    store_memory("my favorite color is black", "noted")
    assert all(v > 0 for v in verify_memory_counts().values() if v is not None)
    res = permanent_forget_all()
    assert res["ok"] is True
    assert all(v == 0 for v in res["remaining"].values())
    assert hybrid_retrieve("anvesh", top_k=5) == []


# ── Retrieval index: correctness + stale protection ───────────────────────────

def test_index_matches_full_scan(temp_db):
    for i in range(200):
        _add(f"synthetic fact {i} about topic{i % 20} keyword{i % 5}")
    records.invalidate()
    q = "topic7 keyword2"
    on = [h.id for h in hybrid_retrieve(q, config=retrieval.RetrievalConfig(index=True), top_k=5, min_relevance=0.05)]
    off = [h.id for h in hybrid_retrieve(q, config=retrieval.RetrievalConfig(index=False), top_k=5, min_relevance=0.05)]
    # Same relevance ordering (ids may tie; compare as sets of the same size).
    assert on == off


def test_index_not_stale_after_delete(temp_db):
    for i in range(100):
        _add(f"synthetic fact {i} about topic{i % 10}")
    records.invalidate()
    _ = hybrid_retrieve("topic3", top_k=5, min_relevance=0.05)  # build index
    delete_memory("topic3")
    records.invalidate()
    contents = [h.user for h in hybrid_retrieve("topic3", top_k=5, min_relevance=0.05)]
    assert all("topic3" not in c for c in contents)


def test_index_not_stale_after_correction(temp_db):
    _add("my project is Project Helios")
    _ = hybrid_retrieve("project", top_k=5, min_relevance=0.05)  # build index
    rec = [r for r in records.active_records() if "helios" in r.content.lower()][0]
    records.correct(rec.uid, "my project is Project Zephyr")
    records.invalidate()
    contents = [h.user for h in hybrid_retrieve("project", top_k=5, min_relevance=0.05)]
    assert all("helios" not in c.lower() for c in contents)


def test_concurrent_index_and_mutations(temp_db):
    _add("my name is Anvesh")
    errors: list[Exception] = []

    def worker(i: int):
        try:
            if i % 2 == 0:
                _add(f"synthetic fact {i} about topic{i % 10}")
            else:
                records.invalidate()
                hybrid_retrieve("topic5", top_k=5, min_relevance=0.05)
        except Exception as e:  # pragma: no cover
            errors.append(e)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(16)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    records.invalidate()
    assert hybrid_retrieve("anvesh", top_k=5, min_relevance=0.05)


# ── Privacy / fail-closed ─────────────────────────────────────────────────────

def test_consolidation_private_fail_closed(temp_db):
    store_memory("my name is Anvesh", "hi")
    set_private_session(True)
    records.invalidate()
    assert consolidate_memory() == {"groups": 0, "superseded": 0, "kept": 0}
    set_private_session(False)


def test_permanent_forget_disabled_fail_closed(temp_db):
    store_memory("my name is Anvesh", "hi")
    set_memory_enabled(False)
    records.invalidate()
    # Fail closed: does not wipe when memory is disabled.
    res = permanent_forget_all()
    assert res["ok"] is False
    set_memory_enabled(True)


# ── Schema compatibility ──────────────────────────────────────────────────────

def test_schema_version_stable(temp_db):
    local.init_db()
    import sqlite3

    v = sqlite3.connect(temp_db).execute("PRAGMA user_version").fetchone()[0]
    assert v == 2
    assert local.schema_supported()


def test_incremental_append_parity(temp_db):
    for i in range(100):
        _add(f"synthetic fact {i} about topic{i % 10}")
    records.invalidate()
    base = [h.id for h in hybrid_retrieve("topic5", config=retrieval.RetrievalConfig(index=True), top_k=5, min_relevance=0.05)]
    # Append one row (write-then-retrieve) -> incremental append path.
    _add("synthetic fact 100 about topic5")
    records.invalidate()
    after = [h.id for h in hybrid_retrieve("topic5", config=retrieval.RetrievalConfig(index=True), top_k=5, min_relevance=0.05)]
    full = [h.id for h in hybrid_retrieve("topic5", config=retrieval.RetrievalConfig(index=False), top_k=5, min_relevance=0.05)]
    # Incremental result matches a full scan exactly.
    assert after == full
    assert isinstance(base, list)
