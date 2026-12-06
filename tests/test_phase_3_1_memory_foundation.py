"""Phase 3.1 — Advanced Memory Foundation regression tests.

Exercises the structured memory record layer (``friday.memory.records``) and its
additive integration with the existing local SQLite store. All fixtures are
synthetic and isolated to a temporary database; no real user memory is touched.
"""

from __future__ import annotations

import sqlite3
import threading

import pytest

from friday.memory import local, records
from friday.memory.memory_manager import (
    clear_memory,
    delete_memory,
    is_memory_enabled,
    memory_epoch,
    memory_record_stats,
    set_memory_enabled,
    set_private_session,
    store_memory,
)


@pytest.fixture()
def temp_db(tmp_path, monkeypatch):
    """Point the memory layer at an isolated temp database and reset caches."""
    db = tmp_path / "phase31_memory.db"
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


def _active():
    return records.active_records()


# ── Schema / migration ────────────────────────────────────────────────────────

def test_migration_applied_and_idempotent(temp_db):
    local.init_db()
    local.init_db()  # re-running must be a no-op
    with local.closing(sqlite3.connect(temp_db)) as conn:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        tables = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()}
    assert version == local.SCHEMA_VERSION
    assert "memory_records" in tables
    # Existing tables remain intact (backward compatible).
    assert {"conversations", "user_preferences"} <= tables


def test_migration_rollback_on_failure(tmp_path, monkeypatch):
    """A failing migration must roll back atomically (no partial schema)."""
    db = tmp_path / "rollback.db"
    monkeypatch.setattr(local, "DB", str(db))

    def _boom(c, current_version):
        raise RuntimeError("migration failure")

    monkeypatch.setattr(local, "_apply_schema_migrations", _boom)
    with pytest.raises(RuntimeError):
        local.init_db()
    # Transaction rolled back: user_version stays 0 and table is absent.
    with local.closing(sqlite3.connect(str(db))) as conn:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        tables = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()}
    assert version == 0
    assert "memory_records" not in tables


def test_migration_preserves_existing_rows(temp_db):
    """Migration must not drop pre-existing conversation/preference data."""
    local.save_local("legacy user", "legacy bot", "[]")
    local.set_preference("editor", "Vim")
    # Simulate a legacy DB by resetting user_version, then re-init.
    with local.closing(sqlite3.connect(temp_db)) as conn:
        conn.execute("PRAGMA user_version = 0")
        conn.commit()
    local.init_db()
    assert any(r[1] == "legacy user" for r in local.get_all())
    assert local.get_all_preferences().get("editor") == "Vim"


# ── Record creation: stable id, metadata, explicit vs inferred ────────────────

def test_record_has_stable_id_and_metadata(temp_db):
    uid = store_memory("My favorite programming language is Python", "Noted.")
    assert uid is not None
    rec = records.get(records.active_records()[0].uid)
    assert rec.uid.startswith("mem_")
    assert rec.kind == records.Kind.EXPLICIT
    assert rec.category == records.Category.PREFERENCE
    assert rec.provenance == records.Provenance.USER_PREFERENCE
    assert 0.0 <= rec.confidence <= 1.0
    assert rec.created_at and rec.updated_at
    assert rec.status == records.Status.ACTIVE
    # Stable id: re-reading yields the same uid.
    assert records.get(rec.uid).uid == rec.uid


def test_inferred_record_is_distinguished(temp_db):
    store_memory("I enjoy hiking on weekends", "That sounds relaxing.")
    recs = _active()
    assert len(recs) == 1
    assert recs[0].kind == records.Kind.INFERRED
    assert recs[0].provenance == records.Provenance.INFERRED
    assert recs[0].confidence <= records._CONFIDENCE[records.Kind.INFERRED]


def test_identity_category_for_name(temp_db):
    store_memory("My name is Anvesh", "Nice to meet you, Anvesh.")
    rec = _active()[0]
    assert rec.category == records.Category.IDENTITY
    assert rec.kind == records.Kind.EXPLICIT


# ── Dedup ─────────────────────────────────────────────────────────────────────

def test_deduplication_active_records(temp_db):
    uid1 = records.record_turn("I love Python", "ok", source_conversation_id=1,
                               category=records.Category.PREFERENCE, explicit=True)
    uid2 = records.record_turn("i love python", "ok", source_conversation_id=2,
                               category=records.Category.PREFERENCE, explicit=True)
    assert uid1 == uid2
    assert len(_active()) == 1


def test_store_memory_dedupes_via_record_layer(temp_db):
    store_memory("I prefer dark mode", "Saved.")
    store_memory("I prefer dark mode", "Saved again.")
    # Conversation-level dedup already prevents the 2nd store; record layer agrees.
    assert len(_active()) == 1


# ── Correction / replacement / supersede ──────────────────────────────────────

def test_correction_supersedes_old_record(temp_db):
    old_uid = records.record_turn("My favorite color is blue", "ok",
                                  source_conversation_id=1,
                                  category=records.Category.PREFERENCE, explicit=True)
    new_uid = records.correct(old_uid, "My favorite color is green")
    assert new_uid and new_uid != old_uid
    assert records.get(old_uid).status == records.Status.SUPERSEDED
    assert records.get(new_uid).status == records.Status.ACTIVE
    active = _active()
    assert [r.uid for r in active] == [new_uid]
    stats = memory_record_stats()
    assert stats["superseded"] == 1 and stats["active"] == 1


def test_superseded_record_not_returned_by_active(temp_db):
    old_uid = records.record_turn("I use Vim", "ok", source_conversation_id=1,
                                  category=records.Category.PREFERENCE, explicit=True)
    records.correct(old_uid, "I use Neovim")
    contents = [r.content for r in _active()]
    assert "I use Vim" not in contents
    assert "I use Neovim" in contents


# ── Deletion + stale-cache safety ─────────────────────────────────────────────

def test_soft_delete_removes_from_active_and_bumps_epoch(temp_db):
    uid = records.record_turn("I live in Paris", "ok", source_conversation_id=1)
    e0 = memory_epoch()
    assert records.soft_delete(uid)
    assert memory_epoch() > e0
    assert records.get(uid).status == records.Status.DELETED
    assert _active() == []
    assert memory_record_stats()["deleted"] == 1


def test_deleted_record_cannot_return_via_stale_cache(temp_db):
    uid = records.record_turn("I work at Acme", "ok", source_conversation_id=1)
    assert uid in [r.uid for r in _active()]      # populate cache
    records.soft_delete(uid)
    # A fresh active_records() must reflect deletion (epoch invalidated cache).
    assert uid not in [r.uid for r in _active()]


def test_delete_memory_cascades_to_records(temp_db):
    store_memory("My project is Apollo", "Acknowledged Apollo.")
    assert len(_active()) == 1
    assert delete_memory("Apollo") is True
    assert _active() == []
    assert memory_record_stats()["deleted"] >= 1


def test_clear_memory_purges_records(temp_db):
    store_memory("I like tea", "Noted.")
    store_memory("I like coffee", "Noted.")
    assert len(_active()) == 2
    clear_memory()
    assert _active() == []
    assert memory_record_stats()["active"] == 0


# ── Privacy: private session / memory disabled ────────────────────────────────

def test_private_session_writes_nothing(temp_db):
    set_private_session(True)
    assert is_memory_enabled() is False
    store_memory("My name is Anvesh", "Hi Anvesh.")
    assert local.get_all() == []
    assert _active() == []
    set_private_session(False)


def test_memory_disabled_writes_nothing(temp_db):
    set_memory_enabled(False)
    store_memory("I prefer Python", "Noted.")
    assert local.get_all() == []
    assert _active() == []
    set_memory_enabled(True)


# ── Sensitive-data rejection ──────────────────────────────────────────────────

def test_sensitive_turn_not_recorded(temp_db):
    store_memory("My password is SuperSecret123!", "I won't store that.")
    assert local.get_all() == []
    assert _active() == []


# ── Malformed records ─────────────────────────────────────────────────────────

def test_malformed_record_row_is_tolerated(temp_db):
    # Insert a row with NULL content/category directly; layer must not crash.
    local.create_memory_record(
        uid="mem_broken", category=None, kind=None, provenance=None,
        content=None, confidence=None, session_scope=None,
        source_conversation_id=None, embedding=None,
    )
    # Should not raise; broken row is normalized to safe defaults.
    recs = _active()
    assert any(r.uid == "mem_broken" for r in recs)
    broken = records.get("mem_broken")
    assert broken.category == records.Category.OTHER
    assert broken.kind == records.Kind.INFERRED
    assert 0.0 <= broken.confidence <= 1.0


def test_corrupt_database_fails_closed(temp_db, monkeypatch):
    store_memory("I like rain", "ok")
    assert _active()
    # Force the health probe to fail; retrieval must return empty, not raise.
    monkeypatch.setattr(records, "healthy", lambda: False)
    records.invalidate()
    assert _active() == []


# ── Concurrency ───────────────────────────────────────────────────────────────

def test_concurrent_writes_are_consistent(temp_db):
    errors: list[Exception] = []
    created: list[str] = []
    lock = threading.Lock()

    def worker(i: int):
        try:
            uid = records.record_turn(
                f"synthetic fact number {i}", "ok",
                source_conversation_id=i, category=records.Category.FACT,
                explicit=True,
            )
            with lock:
                created.append(uid)
        except Exception as e:  # pragma: no cover
            with lock:
                errors.append(e)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    assert len(set(created)) == 20
    assert len(_active()) == 20


# ── Persistence across simulated restart ──────────────────────────────────────

def test_persistence_across_restart(temp_db):
    uid = records.record_turn("My name is Anvesh", "ok", source_conversation_id=1,
                              category=records.Category.IDENTITY, explicit=True)
    # Simulate process restart: clear in-memory caches, re-init from DB.
    records.invalidate()
    local.init_db()
    recs = _active()
    assert [r.uid for r in recs] == [uid]
    assert recs[0].content == "My name is Anvesh"
