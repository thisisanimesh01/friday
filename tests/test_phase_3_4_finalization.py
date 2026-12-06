"""Phase 3.4 finalization verification — migration, privacy, boost, forget, concurrency.

Synthetic and isolated to a temporary database; no real user memory is touched.
"""

from __future__ import annotations

import sqlite3
import threading

import pytest

from friday.memory import local, records, relationships, retrieval
from friday.memory.memory_manager import (
    clear_memory,
    delete_memory,
    hybrid_retrieve,
    set_memory_enabled,
    set_private_session,
    store_memory,
)


@pytest.fixture()
def temp_db(tmp_path, monkeypatch):
    db = tmp_path / "phase34_final.db"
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
    local._schema_unsupported = False
    records.invalidate()


@pytest.fixture()
def v1_db(tmp_path, monkeypatch):
    """A fresh v1 database (no v2 tables) with the legacy schema + one record."""
    db = tmp_path / "phase34_v1.db"
    monkeypatch.setattr(local, "DB", str(db))
    conn = sqlite3.connect(db)
    conn.execute("PRAGMA user_version = 1")
    conn.execute("CREATE TABLE conversations (id INTEGER PRIMARY KEY AUTOINCREMENT, user TEXT, bot TEXT, embedding TEXT, synced INTEGER, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)")
    conn.execute("CREATE TABLE user_preferences (id INTEGER PRIMARY KEY AUTOINCREMENT, category TEXT UNIQUE, value TEXT, updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)")
    conn.execute("CREATE TABLE memory_records (uid TEXT PRIMARY KEY, id INTEGER, category TEXT, kind TEXT, provenance TEXT, content TEXT, confidence REAL, status TEXT, supersedes_uid TEXT, session_scope TEXT, source_conversation_id INTEGER, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, embedding TEXT)")
    conn.execute("INSERT INTO memory_records (uid, content, status) VALUES ('mem_legacy', 'legacy content', 'active')")
    conn.commit()
    conn.close()
    local._schema_unsupported = False
    yield str(db)
    local._schema_unsupported = False


# ── Schema v1 → v2 migration, rollback, legacy, future rejection ──────────────

def test_migration_v1_to_v2_preserves_legacy(v1_db, monkeypatch):
    local.init_db()
    assert local.schema_supported()
    assert sqlite3.connect(v1_db).execute("PRAGMA user_version").fetchone()[0] == 2
    rows = local.list_memory_records()
    assert any(r["uid"] == "mem_legacy" for r in rows)
    assert local.list_entities() == []


def test_migration_rollback_on_failure(v1_db, monkeypatch):
    def _boom(c, v):
        raise RuntimeError("migration failed")

    monkeypatch.setattr(local, "_apply_schema_migrations", _boom)
    with pytest.raises(RuntimeError):
        local.init_db()
    assert sqlite3.connect(v1_db).execute("PRAGMA user_version").fetchone()[0] == 1
    names = {r[0] for r in sqlite3.connect(v1_db).execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "memory_entities" not in names
    local._schema_unsupported = False


def test_unsupported_future_version_rejected(temp_db):
    conn = sqlite3.connect(temp_db)
    conn.execute("PRAGMA user_version = 99")
    conn.commit()
    conn.close()
    local.init_db()
    assert local.schema_supported() is False
    # Structured layer fails closed.
    assert local.create_memory_record("u", "fact", "explicit", "user_statement", "x", 0.9, "persistent", None, None) is False
    assert local.list_memory_records() == []
    local._schema_unsupported = False


# ── Direct entity/link APIs fail closed (private / disabled) ──────────────────

def test_direct_entity_link_apis_private(temp_db):
    set_private_session(True)
    records.invalidate()
    assert local.create_entity("e1", "person", "anvesh", "[]", "mem_x", 0.9, "user_statement") is False
    assert local.get_entity("e1") is None
    assert local.list_entities() == []
    assert local.create_link("l1", "e1", "e2", "has", 0.9, "user_statement", "mem_x") is False
    assert local.list_links() == []
    set_private_session(False)


def test_direct_entity_link_apis_disabled(temp_db):
    set_memory_enabled(False)
    records.invalidate()
    assert local.create_entity("e1", "person", "anvesh", "[]", "mem_x", 0.9, "user_statement") is False
    assert local.list_entities() == []
    set_memory_enabled(True)


# ── Boost cannot bypass relevance threshold / add unrelated memories ──────────

def test_boost_does_not_bypass_threshold(temp_db):
    store_memory("my name is Anvesh", "hi")
    cfg = retrieval.RetrievalConfig(relationships=True)
    assert hybrid_retrieve("xylophone nebula", config=cfg) == []


def test_boost_does_not_add_unrelated(temp_db):
    store_memory("my name is Anvesh", "hi")
    store_memory("my project is Project Helios", "noted")
    cfg = retrieval.RetrievalConfig(relationships=True)
    hits = hybrid_retrieve("project helios", config=cfg)
    assert all("anvesh" not in h.user.lower() or "helios" in h.user.lower() for h in hits)


# ── Explicit-only creation + provenance/confidence ────────────────────────────

def test_explicit_only_with_provenance(temp_db):
    store_memory("my name is Anvesh", "hi")
    ents = local.list_entities(status="active")
    assert ents
    e = ents[0]
    assert e["provenance"] == "user_statement"
    assert float(e["confidence"]) >= 0.9


def test_no_entity_from_neutral_text(temp_db):
    store_memory("the sky is blue today", "ok")
    assert local.list_entities(status="active") == []


# ── Permanent forget removes entities/aliases/links; no indirect recall ───────

def test_permanent_forget_removes_associated(temp_db):
    store_memory("my name is Anvesh", "hi")
    store_memory("my favorite color is black", "noted")
    store_memory("my project is Project Helios", "noted")
    color = relationships._eid("preference", "color")
    assert relationships.related_record_uids(color)
    delete_memory("black")
    records.invalidate()
    assert relationships.resolve_query_entity("favorite color").ok is False
    assert relationships.related_record_uids(color) == set()
    assert hybrid_retrieve("favorite color", top_k=5, min_relevance=0.05) == []


# ── Corrections / shared-entity deletion / orphan-link cleanup ────────────────

def test_correction_relinks_without_stale(temp_db):
    store_memory("my project is Project Helios", "noted")
    rec = [r for r in records.active_records() if "helios" in r.content.lower()][0]
    records.correct(rec.uid, "my project is Project Zephyr")
    records.invalidate()
    contents = [h.user for h in hybrid_retrieve("my project", top_k=5, min_relevance=0.05)]
    assert all("helios" not in c.lower() for c in contents)


def test_shared_entity_deletion_keeps_person(temp_db):
    store_memory("my name is Anvesh", "hi")
    store_memory("my project is Project Helios", "noted")
    delete_memory("Helios")
    records.invalidate()
    # Person entity survives; project entity is gone.
    assert relationships.resolve_query_entity("anvesh").ok
    assert relationships.resolve_query_entity("project helios").ok is False


def test_orphan_links_cleaned(temp_db):
    store_memory("my name is Anvesh", "hi")
    store_memory("my project is Project Helios", "noted")
    helios = relationships._eid("project", "project helios")
    delete_memory("Helios")
    records.invalidate()
    active = local.list_links(status="active")
    assert all(ln["subject_eid"] != helios and ln["object_eid"] != helios for ln in active)


# ── Concurrent cache invalidation ─────────────────────────────────────────────

def test_concurrent_mutations_consistent(temp_db):
    store_memory("my name is Anvesh", "hi")
    errors: list[Exception] = []

    def worker(i: int):
        try:
            if i % 2 == 0:
                store_memory(f"my project is Project P{i}", "ok")
            else:
                records.invalidate()
                relationships.resolve_query_entity("anvesh")
        except Exception as e:  # pragma: no cover
            errors.append(e)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(16)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    records.invalidate()
    # The stable person entity is never lost by concurrent project writes.
    assert relationships.resolve_query_entity("anvesh").ok
