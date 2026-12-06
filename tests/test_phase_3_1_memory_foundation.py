"""Phase 3.1 — Advanced Memory Foundation regression tests.

Exercises the structured memory record layer (``friday.memory.records``) and its
additive integration with the existing local SQLite store. All fixtures are
synthetic and isolated to a temporary database; no real user memory is touched.
"""

from __future__ import annotations

import sqlite3
import threading

import pytest

from friday.memory import local, memory_manager, records
from friday.memory.memory_manager import (
    clear_memory,
    delete_memory,
    forget_memory,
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


# ── Final verification: direct record-layer write-path enforcement ────────────

def test_direct_record_call_rejects_sensitive(temp_db):
    """Direct record-layer writes must apply sensitive-data filtering."""
    uid = records.record_turn("My password is SuperSecret123!", "ok",
                              source_conversation_id=1)
    assert uid is None
    assert _active() == []
    assert local.count_memory_records() == 0


def test_direct_record_call_respects_memory_disabled(temp_db):
    """Direct record-layer writes must honour the memory-disabled gate."""
    set_memory_enabled(False)
    uid = records.record_turn("I like Python", "ok", source_conversation_id=1)
    assert uid is None
    assert local.count_memory_records() == 0
    set_memory_enabled(True)


def test_direct_record_call_respects_private_session(temp_db):
    """Direct record-layer writes must honour private-session isolation."""
    set_private_session(True)
    uid = records.record_turn("My name is Anvesh", "ok", source_conversation_id=1)
    assert uid is None
    assert local.count_memory_records() == 0
    set_private_session(False)


def test_direct_correct_respects_disabled(temp_db):
    """records.correct must not write when memory is disabled."""
    uid = records.record_turn("I use Vim", "ok", source_conversation_id=1,
                              category=records.Category.PREFERENCE, explicit=True)
    set_memory_enabled(False)
    assert records.correct(uid, "I use Neovim") is None
    set_memory_enabled(True)
    # Original still active and unchanged.
    assert records.get(uid).content == "I use Vim"


# ── Atomic consistency between legacy tables and records ──────────────────────

def test_delete_cascade_is_atomic(temp_db):
    """Conversation delete and record soft-delete commit together (DB level)."""
    store_memory("My project is Apollo", "Acknowledged.")
    assert len(local.get_all()) == 1
    conv_id = local.get_all()[0][0]
    assert local.delete_memory_by_id(conv_id) is True
    # Both legacy row and structured record reflect the deletion in the DB.
    assert local.get_all() == []
    assert local.list_memory_records(status=records.Status.ACTIVE) == []
    assert local.count_memory_records(records.Status.DELETED) >= 1


def test_record_write_failure_keeps_legacy(temp_db, monkeypatch):
    """If record creation fails, the legacy conversation write still stands."""
    def _boom(*a, **k):
        raise RuntimeError("record layer down")

    monkeypatch.setattr(records, "record_turn", _boom)
    mid = store_memory("I enjoy hiking", "Nice.")
    assert mid is not None  # legacy write succeeded
    assert len(local.get_all()) == 1


def test_clear_all_is_atomic(temp_db):
    store_memory("I like tea", "ok")
    store_memory("I like coffee", "ok")
    clear_memory()
    assert local.get_all() == []
    assert local.get_all_preferences() == {}
    assert local.count_memory_records() == 0


# ── Soft-deletion / permanent forget plaintext semantics ──────────────────────

def test_soft_delete_excludes_from_active_and_cache(temp_db):
    uid = records.record_turn("I work at Acme", "ok", source_conversation_id=1)
    assert uid in [r.uid for r in _active()]  # populate cache
    records.soft_delete(uid)
    assert uid not in [r.uid for r in _active()]
    assert all(r.content != "I work at Acme" for r in _active())


def test_forget_query_leaves_no_active_or_cached_plaintext(temp_db):
    store_memory("My city is Delhi", "Noted.")
    ok, _ = forget_memory("forget_query", "Delhi")
    assert ok is True
    # Not in active records, not in the in-memory conversation cache, not in
    # the session full_history.
    assert all("delhi" not in r.content.lower() for r in _active())
    assert all("delhi" not in str(row[1]).lower() for row in memory_manager.memory_store)
    fh = memory_manager.load_personality().get("full_history", [])
    assert all("delhi" not in (t.get("user", "") + t.get("bot", "")).lower() for t in fh)


def test_clear_all_removes_record_plaintext_rows(temp_db):
    store_memory("I like rain", "ok")
    store_memory("I like snow", "ok")
    clear_memory()
    # Clear-all hard-deletes record rows (no recoverable plaintext rows remain).
    assert local.count_memory_records() == 0
    assert local.list_memory_records() == []


def test_soft_deleted_rows_are_not_active_but_remain_residual(temp_db):
    """Documents (does not claim erasure of) residual soft-deleted plaintext."""
    uid = records.record_turn("I like pizza", "ok", source_conversation_id=1)
    records.soft_delete(uid)
    # Active view excludes it ...
    assert _active() == []
    # ... but the row physically remains (residual data) — no forensic erasure
    # is claimed. This test pins that documented behaviour.
    assert local.count_memory_records() == 1
    assert local.count_memory_records(records.Status.DELETED) == 1


# ── Stale-cache prevention across restarts / concurrent connections ───────────

def test_cache_reloads_after_restart(temp_db):
    uid = records.record_turn("I like green", "ok", source_conversation_id=1)
    assert uid in [r.uid for r in _active()]
    # Restart: new process would reimport; simulate by clearing caches + re-init.
    records.invalidate()
    local.init_db()
    assert uid in [r.uid for r in _active()]


def test_concurrent_connections_see_committed_writes(temp_db):
    """A write on one connection is visible to a fresh connection/epoch."""
    uid = records.record_turn("I like blue", "ok", source_conversation_id=1)
    # Fresh read path (new epoch view) must see the committed record.
    records.invalidate()
    assert uid in [r.uid for r in _active()]


# ── Confidence / provenance accuracy ──────────────────────────────────────────

def test_provenance_and_confidence_explicit_vs_inferred(temp_db):
    exp = records.record_turn("My favorite color is blue", "ok",
                              source_conversation_id=1,
                              category=records.Category.PREFERENCE, explicit=True)
    inf = records.record_turn("I like long walks", "ok",
                              source_conversation_id=2, explicit=False)
    e = records.get(exp)
    i = records.get(inf)
    assert e.kind == records.Kind.EXPLICIT
    assert e.provenance == records.Provenance.USER_PREFERENCE
    assert i.kind == records.Kind.INFERRED
    assert i.provenance == records.Provenance.INFERRED
    assert e.confidence > i.confidence


def test_correction_preserves_explicit_kind(temp_db):
    uid = records.record_turn("I use Vim", "ok", source_conversation_id=1,
                              category=records.Category.PREFERENCE, explicit=True)
    new_uid = records.correct(uid, "I use Neovim")
    new = records.get(new_uid)
    assert new.kind == records.Kind.EXPLICIT
    assert new.provenance == records.Provenance.USER_PREFERENCE


# ── Unsupported future schema fails closed (no silent downgrade) ──────────────

def test_future_schema_version_fails_closed(temp_db):
    # Simulate a database written by a newer build.
    with local.closing(sqlite3.connect(temp_db)) as conn:
        conn.execute("PRAGMA user_version = 99")
        conn.commit()
    local.init_db()  # must not downgrade or write
    assert local.schema_supported() is False
    assert local.check_database_healthy() is False
    # Record layer is inert (fail closed).
    assert records.record_turn("I like cake", "ok", source_conversation_id=1) is None
    assert _active() == []
    # Version was not silently downgraded.
    with local.closing(sqlite3.connect(temp_db)) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 99
