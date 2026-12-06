"""Structured memory record foundation (Phase 3.1).

This module adds a thin, model-free *record* layer on top of the existing local
SQLite store (``friday.memory.local``). It does **not** replace or duplicate the
conversation/preference storage: every record links back to the originating
conversation row via ``source_conversation_id`` and the same database file.

A record captures the metadata the later memory milestones (3.2–3.5) need:

* a **stable id** (``uid``) that never changes for the life of the record;
* a **category** (identity, preference, fact, project, profile, other);
* a **kind** — ``explicit`` (the user stated it) vs ``inferred`` (derived);
* **provenance** — where it came from;
* **timestamps** (``created_at`` / ``updated_at``);
* a bounded **confidence** score in ``[0.0, 1.0]``;
* a **status** — ``active`` / ``superseded`` / ``deleted`` — so corrections and
  deletions are first-class and can never silently reappear through a cache.

Design constraints honoured here: local & offline only, no new models / embedding
downloads / paid services / dependencies, and no LLM call. All mutations are
transactional (delegated to ``local``) and invalidate a monotonically increasing
*epoch* so stale in-memory caches are never served after a change.
"""

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, field
from typing import Optional

from friday.logger import get_logger
from friday.memory import local

logger = get_logger("MemoryRecords")


# ── Controlled vocabularies ───────────────────────────────────────────────────
class Category:
    IDENTITY = "identity"
    PREFERENCE = "preference"
    FACT = "fact"
    PROJECT = "project"
    PROFILE = "profile"
    OTHER = "other"


class Kind:
    EXPLICIT = "explicit"
    INFERRED = "inferred"


class Provenance:
    USER_PREFERENCE = "user_preference"
    USER_STATEMENT = "user_statement"
    INFERRED = "inferred"
    IMPORTED = "imported"
    SYSTEM = "system"


class Status:
    ACTIVE = "active"
    SUPERSEDED = "superseded"
    DELETED = "deleted"


class Scope:
    PERSISTENT = "persistent"
    SESSION = "session"


_CONFIDENCE = {
    Kind.EXPLICIT: 0.95,
    Kind.INFERRED: 0.6,
}


# ── Record model ──────────────────────────────────────────────────────────────
@dataclass
class MemoryRecord:
    uid: str
    category: str
    kind: str
    provenance: str
    content: str
    confidence: float
    status: str
    session_scope: str
    source_conversation_id: Optional[int] = None
    supersedes_uid: Optional[str] = None
    created_at: Optional[str] = None
    updated_at: Optional[str] = None
    embedding: Optional[str] = field(default=None)

    @property
    def is_explicit(self) -> bool:
        return self.kind == Kind.EXPLICIT

    @property
    def is_active(self) -> bool:
        return self.status == Status.ACTIVE


def _to_record(row: dict) -> MemoryRecord:
    return MemoryRecord(
        uid=row["uid"],
        category=row["category"] or Category.OTHER,
        kind=row["kind"] or Kind.INFERRED,
        provenance=row["provenance"] or Provenance.INFERRED,
        content=row["content"] or "",
        confidence=float(row["confidence"] if row["confidence"] is not None else 0.0),
        status=row["status"] or Status.ACTIVE,
        session_scope=row["session_scope"] or Scope.PERSISTENT,
        source_conversation_id=row["source_conversation_id"],
        supersedes_uid=row["supersedes_uid"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        embedding=row["embedding"],
    )


# ── Epoch-based cache (stale-cache safety) ────────────────────────────────────
_epoch = 0
_epoch_lock = threading.Lock()
_cache: list[MemoryRecord] = []
_cache_epoch = -1


def epoch() -> int:
    """Return the current mutation epoch (monotonic; bumps on every change)."""
    return _epoch


def bump() -> int:
    """Invalidate caches and advance the epoch. Call after any mutation."""
    global _epoch, _cache, _cache_epoch
    with _epoch_lock:
        _epoch += 1
        _cache = []
        _cache_epoch = -1
        return _epoch


def invalidate() -> None:
    """Clear the cache without advancing the epoch (e.g. external DB change)."""
    global _cache, _cache_epoch
    with _epoch_lock:
        _cache = []
        _cache_epoch = -1


# ── Helpers ───────────────────────────────────────────────────────────────────
def _content_key(content: str) -> str:
    """Normalized key used only for exact/near-exact dedup (never stored)."""
    return " ".join((content or "").casefold().split())


def _new_uid() -> str:
    return "mem_" + uuid.uuid4().hex[:16]


def healthy() -> bool:
    """Fail-closed health probe; False means "treat memory as unavailable"."""
    return local.check_database_healthy()


def _memory_enabled() -> bool:
    """Return True only if persistent memory is currently permitted.

    Enforced here (not only in the manager) so direct record-layer calls honour
    the private-session and memory-disabled restrictions too. Imported lazily to
    avoid a circular import (the manager imports this module).
    """
    try:
        from friday.memory.memory_manager import is_memory_enabled

        return bool(is_memory_enabled())
    except Exception:
        return False


# ── Public API ────────────────────────────────────────────────────────────────
def record_turn(
    user: str,
    bot: str,
    source_conversation_id: Optional[int],
    category: str = Category.OTHER,
    explicit: bool = False,
    confidence: Optional[float] = None,
    session_scope: str = Scope.PERSISTENT,
    embedding: Optional[str] = None,
) -> Optional[str]:
    """Create one structured record for a stored turn.

    Returns the record ``uid``, or ``None`` if the turn is empty or an active
    record with identical normalized content already exists (deduplication).
    """
    content = (user or "").strip()
    if not content:
        return None

    # Enforce privacy/safety at the record layer itself, so direct callers cannot
    # bypass the memory-disabled / private-session gate or persist sensitive data.
    if not _memory_enabled():
        return None
    try:
        from friday.memory.intelligence import contains_sensitive_info

        if contains_sensitive_info(content):
            return None
    except Exception:
        # Fail closed: if the filter cannot be applied, do not persist.
        return None

    if explicit:
        kind = Kind.EXPLICIT
        provenance = Provenance.USER_PREFERENCE if category == Category.PREFERENCE else Provenance.USER_STATEMENT
    else:
        kind = Kind.INFERRED
        provenance = Provenance.INFERRED

    if confidence is None:
        confidence = _CONFIDENCE[kind]
    confidence = max(0.0, min(1.0, float(confidence)))

    # Deduplicate against active records with identical normalized content.
    key = _content_key(content)
    for existing in active_records():
        if existing.content and _content_key(existing.content) == key:
            return existing.uid

    uid = _new_uid()
    written = local.create_memory_record(
        uid=uid,
        category=category,
        kind=kind,
        provenance=provenance,
        content=content,
        confidence=confidence,
        session_scope=session_scope,
        source_conversation_id=source_conversation_id,
        embedding=embedding,
    )
    if not written:
        return None
    bump()
    return uid


def get(uid: str) -> Optional[MemoryRecord]:
    """Return a single record by uid (any status), or None."""
    row = local.get_memory_record(uid)
    return _to_record(row) if row else None


def active_records() -> list[MemoryRecord]:
    """Return all ``active`` records, cached per epoch (stale-cache safe)."""
    global _cache, _cache_epoch
    if not healthy():
        return []
    with _epoch_lock:
        if _cache_epoch == _epoch and _cache:
            return list(_cache)
    rows = local.list_memory_records(status=Status.ACTIVE)
    records = [_to_record(r) for r in rows]
    with _epoch_lock:
        _cache = records
        _cache_epoch = _epoch
    return list(records)


def list_records(status: Optional[str] = None, category: Optional[str] = None) -> list[MemoryRecord]:
    """Return records filtered by status/category (uncached; for admin/audit)."""
    if not healthy():
        return []
    rows = local.list_memory_records(status=status, category=category)
    return [_to_record(r) for r in rows]


def supersede(old_uid: str, new_uid: str) -> bool:
    """Mark ``old_uid`` as superseded by ``new_uid`` (correction/replacement)."""
    if not old_uid or old_uid == new_uid:
        return False
    ok = local.update_memory_record_status(old_uid, Status.SUPERSEDED, supersedes_uid=new_uid)
    if ok:
        bump()
    return ok


def correct(
    uid: str,
    new_content: str,
    category: Optional[str] = None,
    confidence: Optional[float] = None,
) -> Optional[str]:
    """Replace a record's content: supersede the old, create a new active record.

    Returns the new uid, or ``None`` if the old record is missing/empty.
    """
    old = get(uid)
    if old is None or not (new_content or "").strip():
        return None
    new_uid = record_turn(
        user=new_content,
        bot="",
        source_conversation_id=old.source_conversation_id,
        category=category or old.category,
        explicit=old.is_explicit,
        confidence=confidence,
        session_scope=old.session_scope,
        embedding=old.embedding,
    )
    if new_uid is None:
        return None
    if new_uid != uid:
        supersede(uid, new_uid)
    # Phase 3.4: keep explicit entities/links in step with the corrected content
    # (best-effort; the old record is already superseded so no stale link is read).
    try:
        from friday.memory import relationships

        relationships.record_from_text(new_content, new_uid)
    except Exception:
        pass
    return new_uid


def soft_delete(uid: str) -> bool:
    """Mark a single record deleted (recoverable only by explicit restore)."""
    ok = local.update_memory_record_status(uid, Status.DELETED)
    if ok:
        bump()
    return ok


def soft_delete_by_source(source_conversation_id: int) -> int:
    """Soft-delete all active records linked to a conversation id."""
    count = local.soft_delete_records_by_source(source_conversation_id)
    if count:
        bump()
    return count


def soft_delete_by_content(query: str) -> int:
    """Soft-delete active records whose content matches a substring."""
    count = local.soft_delete_records_by_content(query)
    if count:
        bump()
    return count


def clear_all() -> int:
    """Hard-delete every record (used by clear-all / forget-all)."""
    count = local.delete_all_memory_records()
    bump()
    return count


def stats() -> dict:
    """Return deterministic counts for observability/tests."""
    return {
        "active": local.count_memory_records(Status.ACTIVE),
        "superseded": local.count_memory_records(Status.SUPERSEDED),
        "deleted": local.count_memory_records(Status.DELETED),
        "epoch": epoch(),
    }
