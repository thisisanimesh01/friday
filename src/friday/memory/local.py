import os
import sqlite3
import tempfile
import threading
from contextlib import closing

from friday.security.privacy_guard import references_protected_location

db_lock = threading.Lock()      # ensure thread safety when accessing the database

# Schema version for the local memory database. Bumped only for additive,
# backward-compatible migrations (Phase 3.1 introduced the structured
# ``memory_records`` foundation at version 1; Phase 3.4 adds the additive
# ``memory_entities`` / ``memory_links`` relationship layer at version 2). Older
# databases at version 0 are upgraded in-place inside the same transaction as
# ``init_db``.
SCHEMA_VERSION = 2

# Set True when the on-disk schema is *newer* than this build understands. In
# that case the structured-record layer fails closed (no reads/writes, treated as
# unavailable) rather than silently downgrading or corrupting a future database.
_schema_unsupported = False

_TRUTHY = {"1", "true", "yes", "on"}

# Production database locations. ``local.py`` lives at
# src/friday/memory/local.py, so two levels up is src/friday and three levels
# up is the repository root. Both repository-root memory databases are treated
# as production storage that tests must never target.
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(os.path.dirname(_PROJECT_ROOT))
_PRODUCTION_DB = os.path.join(_PROJECT_ROOT, "memory.db")
_REPO_MEMORY_DB = os.path.join(_REPO_ROOT, "memory.db")
_PRODUCTION_DBS = (_PRODUCTION_DB, _REPO_MEMORY_DB)


class StorageIsolationError(PermissionError):
    """Raised when the memory database cannot be verified as isolated storage.

    Fail-closed guard: tests and dry runs must run against verified disposable
    (temp) storage and must never touch the owner's production memory database.
    """


def _is_test_mode() -> bool:
    return os.getenv("FRIDAY_TEST_MODE", "").strip().lower() in _TRUTHY


def _default_disposable_db() -> str:
    root = os.getenv("FRIDAY_TEST_STATE_ROOT") or tempfile.gettempdir()
    return os.path.join(root, "friday_disposable_memory.db")


def _has_symlink_escape(path: str) -> bool:
    """Return True if the database path itself is a symbolic link (a swap
    escape), or if its fully resolved target is the production database or a
    protected location. Ordinary temp-directory symlinks (e.g. /tmp -> /private/
    tmp on macOS) are not escapes as long as the resolved target is safe."""
    if os.path.islink(path):
        return True
    try:
        real = os.path.realpath(path)
    except OSError:
        return True
    if any(os.path.normcase(real) == os.path.normcase(db) for db in _PRODUCTION_DBS):
        return True
    return bool(references_protected_location(real))


def _system_temp_roots() -> frozenset[str]:
    roots = set()
    try:
        roots.add(os.path.realpath(tempfile.gettempdir()))
    except OSError:
        pass
    for root in ("/tmp", "/private/tmp", "/var/tmp", "/private/var/tmp"):
        try:
            roots.add(os.path.realpath(root))
        except OSError:
            pass
    return frozenset(roots)


_SYSTEM_TEMP_ROOTS = _system_temp_roots()


def _parent_is_safe(parent: str) -> bool:
    """Return True if the parent directory is owned/writable disposable storage."""
    try:
        info = os.stat(parent)
    except OSError:
        return False
    if not os.access(parent, os.W_OK):
        return False
    if info.st_uid == os.getuid():
        return True
    # World-writable sticky system temp directories are acceptable disposable
    # storage even when root-owned.
    real_parent = os.path.realpath(parent)
    for root in _SYSTEM_TEMP_ROOTS:
        if real_parent == root or real_parent.startswith(root + os.sep):
            return True
    return False


def _verify_creatable(path: str) -> None:
    """Best-effort non-destructive check that the database file can be created."""
    try:
        fd = os.open(path, os.O_CREAT | os.O_WRONLY, 0o600)
        os.close(fd)
    except OSError as exc:
        raise StorageIsolationError(
            f"Test database is not creatable: {exc}"
        ) from exc


def validate_db_path(path: str) -> None:
    """Raise :class:`StorageIsolationError` if ``path`` is not verified
    disposable test storage.

    In test mode the database must never be the production memory database,
    never a symlink escape, never a protected or personal location, and must be
    creatable in owned/writable disposable storage. Outside test mode this is a
    no-op so production storage remains the intended default.
    """
    if not _is_test_mode():
        return
    real = os.path.abspath(os.path.expanduser(path))
    if any(os.path.normcase(real) == os.path.normcase(db) for db in _PRODUCTION_DBS):
        raise StorageIsolationError(
            "Refusing production database path in test mode."
        )
    if _has_symlink_escape(path):
        raise StorageIsolationError(
            "Refusing symlink or protected database path in test mode."
        )
    parent = os.path.dirname(real) or "/"
    check_dir = parent if os.path.isdir(parent) else os.path.dirname(parent)
    if not _parent_is_safe(check_dir):
        raise StorageIsolationError(
            "Test database parent is not owned/writable disposable storage."
        )
    _verify_creatable(real)


def resolve_db_path(raw: str | None) -> str:
    """Resolve and validate the memory database path.

    In test mode the database MUST live in verified disposable (temp) storage:
    never the production memory database, never a symlink escape, never a
    protected or personal location, and always creatable and owned/writable by
    the current user. Fail closed (raise :class:`StorageIsolationError`) when
    storage isolation cannot be verified.

    Outside test mode the default remains the production memory database so the
    stable installation is unaffected.
    """
    candidate = raw or os.getenv("FRIDAY_DB")
    test_mode = _is_test_mode()
    if not candidate:
        candidate = _default_disposable_db() if test_mode else _PRODUCTION_DB
    candidate = os.path.abspath(os.path.expanduser(candidate))
    validate_db_path(candidate)
    return candidate


def require_disposable_storage() -> None:
    """Fail closed unless the configured database is verified disposable storage.

    Called by destructive memory operations so they can never run against the
    production database outside of verified disposable (test) storage.
    """
    if not _is_test_mode():
        return
    validate_db_path(DB)


# DB path anchored to project root (parent of memory/) — works regardless of CWD.
# FRIDAY_DB overrides it for isolated runtime storage (H.5 manual testing); the
# default is unchanged so the stable installation is unaffected. In test mode the
# resolved path is always verified disposable storage, never the real memory.db.
DB = resolve_db_path(None)


def _apply_schema_migrations(c, current_version: int) -> int:
    """Apply additive, backward-compatible migrations to an open cursor.

    Kept as a module-level, monkeypatchable function so the transactional
    rollback behaviour can be exercised in tests. Each step is idempotent and
    must never drop or rewrite existing user data. Returns the new schema
    version.
    """
    version = current_version

    if version < 1:
        # Phase 3.1 — structured memory record foundation. Additive only: the
        # existing ``conversations`` and ``user_preferences`` tables are untouched.
        c.execute(
            """
            CREATE TABLE IF NOT EXISTS memory_records (
                uid TEXT PRIMARY KEY,
                id INTEGER,
                category TEXT,
                kind TEXT,
                provenance TEXT,
                content TEXT,
                confidence REAL,
                status TEXT,
                supersedes_uid TEXT,
                session_scope TEXT,
                source_conversation_id INTEGER,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                embedding TEXT
            )
            """
        )
        c.execute(
            "CREATE INDEX IF NOT EXISTS idx_memory_records_status "
            "ON memory_records (status)"
        )
        c.execute(
            "CREATE INDEX IF NOT EXISTS idx_memory_records_source "
            "ON memory_records (source_conversation_id)"
        )
        version = 1

    if version < 2:
        # Phase 3.4 — additive relationship/context-continuity layer. Entities are
        # explicitly stated people/projects/preferences/goals/activities; links
        # associate them. Both link back to the originating structured record via
        # ``record_uid`` / ``source_record_uid`` so deletion/supersession cascade.
        c.execute(
            """
            CREATE TABLE IF NOT EXISTS memory_entities (
                eid TEXT PRIMARY KEY,
                entity_type TEXT,
                canonical_name TEXT,
                aliases TEXT,
                record_uid TEXT,
                confidence REAL,
                provenance TEXT,
                status TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        c.execute(
            "CREATE INDEX IF NOT EXISTS idx_memory_entities_status "
            "ON memory_entities (status)"
        )
        c.execute(
            "CREATE INDEX IF NOT EXISTS idx_memory_entities_record "
            "ON memory_entities (record_uid)"
        )
        c.execute(
            """
            CREATE TABLE IF NOT EXISTS memory_links (
                link_id TEXT PRIMARY KEY,
                subject_eid TEXT,
                object_eid TEXT,
                relation TEXT,
                confidence REAL,
                provenance TEXT,
                status TEXT,
                source_record_uid TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        c.execute(
            "CREATE INDEX IF NOT EXISTS idx_memory_links_status "
            "ON memory_links (status)"
        )
        c.execute(
            "CREATE INDEX IF NOT EXISTS idx_memory_links_subject "
            "ON memory_links (subject_eid)"
        )
        c.execute(
            "CREATE INDEX IF NOT EXISTS idx_memory_links_object "
            "ON memory_links (object_eid)"
        )
        version = 2

    return version


def init_db():
    global _schema_unsupported
    with db_lock, closing(sqlite3.connect(DB, check_same_thread=False)) as conn:
        conn.execute("BEGIN IMMEDIATE")
        c = conn.cursor()

        c.execute("""
        CREATE TABLE IF NOT EXISTS conversations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user TEXT,
            bot TEXT,
            embedding TEXT,
            synced INTEGER,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """)

        # Add created_at column if legacy database lacks it
        c.execute("PRAGMA table_info(conversations)")
        cols = [row[1] for row in c.fetchall()]
        if "created_at" not in cols:
            c.execute("ALTER TABLE conversations ADD COLUMN created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP")

        c.execute("""
        CREATE TABLE IF NOT EXISTS user_preferences (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            category TEXT UNIQUE,
            value TEXT,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """)

        # Additive, transactional schema migrations (Phase 3.1 foundation).
        _schema_unsupported = False
        current_version = c.execute("PRAGMA user_version").fetchone()[0]
        if current_version > SCHEMA_VERSION:
            # Fail closed: a newer on-disk schema is not understood by this build.
            # Do not downgrade or write; mark the structured layer unsupported.
            _schema_unsupported = True
            conn.commit()
            return
        new_version = _apply_schema_migrations(c, current_version)
        if new_version != current_version:
            c.execute(f"PRAGMA user_version = {int(new_version)}")

        conn.commit()


def schema_supported() -> bool:
    """Return True if the on-disk schema is supported (not a future version)."""
    return not _schema_unsupported


def _connect():
    if not os.path.isfile(DB):
        init_db()
    return sqlite3.connect(DB, check_same_thread=False)


def save_local(user, bot, embedding):
    import json
    import threading

    if not hasattr(save_local, "lock"):
        save_local.lock = threading.Lock()

    with save_local.lock:
        conn = _connect()
        c = conn.cursor()

        if isinstance(bot, dict):
            bot = json.dumps(bot)

        c.execute(
            "INSERT INTO conversations (user, bot, embedding, synced) VALUES (?, ?, ?, 0)",
            (user, str(bot), str(embedding))
        )
        new_id = c.lastrowid
        conn.commit()
        conn.close()
        return new_id


def set_preference(category: str, value: str) -> bool:
    """Upsert a user preference category and value. Returns True on success."""
    conn = _connect()
    c = conn.cursor()
    c.execute(
        """
        INSERT INTO user_preferences (category, value, updated_at)
        VALUES (?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT(category) DO UPDATE SET
            value = excluded.value,
            updated_at = CURRENT_TIMESTAMP
        """,
        (category, value),
    )
    conn.commit()
    conn.close()
    return True


def get_all_preferences() -> dict[str, str]:
    """Return dictionary of category -> value user preferences."""
    conn = _connect()
    c = conn.cursor()
    c.execute("SELECT category, value FROM user_preferences")
    rows = c.fetchall()
    conn.close()
    return {row[0]: row[1] for row in rows}


def delete_preference(category: str) -> bool:
    """Delete a user preference category."""
    conn = _connect()
    c = conn.cursor()
    c.execute("DELETE FROM user_preferences WHERE category = ?", (category,))
    deleted = c.rowcount > 0
    conn.commit()
    conn.close()
    return deleted


def delete_memory_by_id(memory_id: int) -> bool:
    """Delete a memory record by its integer primary key ID.

    Structured memory records linked to this conversation are soft-deleted in the
    same transaction so a deleted memory cannot reappear through the record index.
    Refuses to run outside verified disposable (test) storage.
    """
    require_disposable_storage()
    conn = _connect()
    c = conn.cursor()
    c.execute("DELETE FROM conversations WHERE id = ?", (memory_id,))
    deleted = c.rowcount > 0
    if deleted:
        c.execute(
            "UPDATE memory_records SET status = 'deleted', updated_at = CURRENT_TIMESTAMP "
            "WHERE source_conversation_id = ?",
            (memory_id,),
        )
        _soft_delete_relationships_by_source(c, memory_id)
    conn.commit()
    conn.close()
    return deleted


def delete_memory_by_text(query: str) -> int:
    """Delete memories matching a specific substring in user or bot text.

    Matching structured records are soft-deleted in the same transaction.
    Refuses to run outside verified disposable (test) storage.
    """
    require_disposable_storage()
    conn = _connect()
    c = conn.cursor()
    pattern = f"%{query}%"
    c.execute("DELETE FROM conversations WHERE user LIKE ? OR bot LIKE ?", (pattern, pattern))
    deleted_count = c.rowcount
    if deleted_count:
        c.execute(
            "UPDATE memory_records SET status = 'deleted', updated_at = CURRENT_TIMESTAMP "
            "WHERE content LIKE ?",
            (pattern,),
        )
        _soft_delete_relationships_by_content(c, pattern)
    conn.commit()
    conn.close()
    return deleted_count


def prune_memories_older_than(days: int) -> int:
    """Delete conversation memories created older than N days.

    Refuses to run outside verified disposable (test) storage.
    """
    require_disposable_storage()
    if days <= 0:
        return 0
    conn = _connect()
    c = conn.cursor()
    # SQLite datetime modifier: '-N days'
    modifier = f"-{int(days)} days"
    c.execute(
        "DELETE FROM conversations WHERE created_at < datetime('now', ?)",
        (modifier,),
    )
    deleted_count = c.rowcount
    if deleted_count:
        c.execute(
            "UPDATE memory_records SET status = 'deleted', updated_at = CURRENT_TIMESTAMP "
            "WHERE created_at < datetime('now', ?)",
            (modifier,),
        )
        _soft_delete_relationships_by_created(c, modifier)
    conn.commit()
    conn.close()
    return deleted_count


def clear_all_memory() -> int:
    """Clear all records from local memory database and preferences table.

    Refuses to run outside verified disposable (test) storage so the owner's
    production memory database can never be cleared by a test or dry run.
    """
    require_disposable_storage()
    conn = _connect()
    c = conn.cursor()
    c.execute("DELETE FROM conversations")
    deleted_count = c.rowcount
    c.execute("DELETE FROM user_preferences")
    c.execute("DELETE FROM memory_records")
    c.execute("DELETE FROM memory_entities")
    c.execute("DELETE FROM memory_links")
    conn.commit()
    conn.close()
    return deleted_count

def get_all():
    import json

    conn = _connect()
    c = conn.cursor()
    c.execute("SELECT * FROM conversations")
    rows = c.fetchall()
    conn.close()

    parsed_rows = []
    for row in rows:
        try:
            bot = json.loads(row[2])
        except (json.JSONDecodeError, TypeError):
            bot = row[2]

        parsed_rows.append((row[0], row[1], bot, row[3], row[4]))

    return parsed_rows

def get_unsynced():
    conn = _connect()
    c = conn.cursor()
    c.execute("SELECT * FROM conversations WHERE synced = 0")
    rows = c.fetchall()
    conn.close()
    return rows

def mark_synced(row_id):
    conn = _connect()
    c = conn.cursor()
    c.execute("UPDATE conversations SET synced = 1 WHERE id = ?", (row_id,))
    conn.commit()
    conn.close()


# ── Structured memory record storage (Phase 3.1 foundation) ──────────────────
# Low-level, transactional SQL for the ``memory_records`` table. Domain logic
# (dedup, supersede, epoch cache) lives in ``friday.memory.records``; this module
# remains the single owner of the SQLite schema and connection handling.

_RECORD_COLUMNS = (
    "uid, id, category, kind, provenance, content, confidence, status, "
    "supersedes_uid, session_scope, source_conversation_id, created_at, "
    "updated_at, embedding"
)


def _row_to_record(row) -> dict:
    keys = (
        "uid", "id", "category", "kind", "provenance", "content", "confidence",
        "status", "supersedes_uid", "session_scope", "source_conversation_id",
        "created_at", "updated_at", "embedding",
    )
    return dict(zip(keys, row))


def create_memory_record(
    uid: str,
    category: str,
    kind: str,
    provenance: str,
    content: str,
    confidence: float,
    session_scope: str,
    source_conversation_id,
    embedding,
) -> bool:
    """Insert one structured memory record. Returns True on success."""
    if _schema_unsupported:
        return False
    with db_lock, closing(_connect()) as conn:
        c = conn.cursor()
        c.execute(
            f"INSERT OR REPLACE INTO memory_records ({_RECORD_COLUMNS}) "
            "VALUES (?, NULL, ?, ?, ?, ?, ?, 'active', NULL, ?, ?, "
            "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, ?)",
            (
                uid, category, kind, provenance, content,
                float(confidence) if confidence is not None else None,
                session_scope, source_conversation_id, embedding,
            ),
        )
        conn.commit()
        return True


def get_memory_record(uid: str):
    """Return one record as a dict, or None."""
    if _schema_unsupported:
        return None
    with db_lock, closing(_connect()) as conn:
        c = conn.cursor()
        # The projection is a fixed module constant and uid is a bound value.
        c.execute(
            f"SELECT {_RECORD_COLUMNS} FROM memory_records WHERE uid = ?", (uid,)  # nosec B608
        )
        row = c.fetchone()
        return _row_to_record(row) if row else None


def list_memory_records(status: str | None = None, category: str | None = None):
    """Return records (dicts), optionally filtered by status and category."""
    if _schema_unsupported:
        return []
    query = f"SELECT {_RECORD_COLUMNS} FROM memory_records"
    clauses = []
    params: list = []
    if status is not None:
        clauses.append("status = ?")
        params.append(status)
    if category is not None:
        clauses.append("category = ?")
        params.append(category)
    if clauses:
        query += " WHERE " + " AND ".join(clauses)
    query += " ORDER BY id ASC"
    with db_lock, closing(_connect()) as conn:
        c = conn.cursor()
        c.execute(query, params)
        return [_row_to_record(r) for r in c.fetchall()]


def update_memory_record_status(uid: str, status: str, supersedes_uid: str | None = None) -> bool:
    """Update a record's status (and optional supersedes link). Returns True if found."""
    if _schema_unsupported:
        return False
    with db_lock, closing(_connect()) as conn:
        c = conn.cursor()
        c.execute(
            "UPDATE memory_records SET status = ?, supersedes_uid = ?, "
            "updated_at = CURRENT_TIMESTAMP WHERE uid = ?",
            (status, supersedes_uid, uid),
        )
        found = c.rowcount > 0
        conn.commit()
        return found


def soft_delete_records_by_source(source_conversation_id: int) -> int:
    """Soft-delete all active records linked to a conversation id."""
    if _schema_unsupported:
        return 0
    with db_lock, closing(_connect()) as conn:
        c = conn.cursor()
        c.execute(
            "UPDATE memory_records SET status = 'deleted', updated_at = CURRENT_TIMESTAMP "
            "WHERE source_conversation_id = ? AND status != 'deleted'",
            (source_conversation_id,),
        )
        count = c.rowcount
        conn.commit()
        return count


def soft_delete_records_by_content(query: str) -> int:
    """Soft-delete active records whose content matches a substring."""
    if _schema_unsupported:
        return 0
    pattern = f"%{query}%"
    with db_lock, closing(_connect()) as conn:
        c = conn.cursor()
        c.execute(
            "UPDATE memory_records SET status = 'deleted', updated_at = CURRENT_TIMESTAMP "
            "WHERE content LIKE ? AND status != 'deleted'",
            (pattern,),
        )
        count = c.rowcount
        conn.commit()
        return count


def delete_all_memory_records() -> int:
    """Hard-delete every structured record (used by clear-all)."""
    require_disposable_storage()
    if _schema_unsupported:
        return 0
    with db_lock, closing(_connect()) as conn:
        c = conn.cursor()
        c.execute("DELETE FROM memory_records")
        count = c.rowcount
        conn.commit()
        return count


def count_memory_records(status: str | None = None) -> int:
    """Count records, optionally filtered by status."""
    if _schema_unsupported:
        return 0
    with db_lock, closing(_connect()) as conn:
        c = conn.cursor()
        if status is None:
            c.execute("SELECT COUNT(*) FROM memory_records")
        else:
            c.execute("SELECT COUNT(*) FROM memory_records WHERE status = ?", (status,))
        return int(c.fetchone()[0])


def check_database_healthy() -> bool:
    """Return True if the database responds to a trivial query.

    Used to fail closed on corruption: callers treat a False result as
    "no memory available" rather than risking a partial/incorrect read.
    """
    if _schema_unsupported:
        return False
    try:
        with db_lock, closing(_connect()) as conn:
            conn.execute("SELECT 1").fetchone()
        return True
    except sqlite3.DatabaseError:
        return False
    except Exception:
        return False


# ── Relationship / context-continuity storage (Phase 3.4) ────────────────────
# Low-level, transactional SQL for ``memory_entities`` and ``memory_links``.
# Domain logic (conservative extraction, alias resolution) lives in
# ``friday.memory.relationships``; this module owns the schema and connections.

_ENTITY_COLUMNS = (
    "eid, entity_type, canonical_name, aliases, record_uid, confidence, "
    "provenance, status, created_at, updated_at"
)
_LINK_COLUMNS = (
    "link_id, subject_eid, object_eid, relation, confidence, provenance, "
    "status, source_record_uid, created_at, updated_at"
)


def _row_to_entity(row) -> dict:
    keys = (
        "eid", "entity_type", "canonical_name", "aliases", "record_uid",
        "confidence", "provenance", "status", "created_at", "updated_at",
    )
    return dict(zip(keys, row))


def _row_to_link(row) -> dict:
    keys = (
        "link_id", "subject_eid", "object_eid", "relation", "confidence",
        "provenance", "status", "source_record_uid", "created_at", "updated_at",
    )
    return dict(zip(keys, row))


def _soft_delete_relationships_by_source(c, source_conversation_id: int) -> int:
    """Soft-delete entities/links tied to a conversation (same transaction)."""
    c.execute(
        "UPDATE memory_entities SET status = 'deleted', updated_at = CURRENT_TIMESTAMP "
        "WHERE record_uid IN (SELECT uid FROM memory_records WHERE source_conversation_id = ?)",
        (source_conversation_id,),
    )
    c.execute(
        "UPDATE memory_links SET status = 'deleted', updated_at = CURRENT_TIMESTAMP "
        "WHERE source_record_uid IN "
        "(SELECT uid FROM memory_records WHERE source_conversation_id = ?) "
        "OR subject_eid IN "
        "(SELECT eid FROM memory_entities WHERE record_uid IN "
        " (SELECT uid FROM memory_records WHERE source_conversation_id = ?)) "
        "OR object_eid IN "
        "(SELECT eid FROM memory_entities WHERE record_uid IN "
        " (SELECT uid FROM memory_records WHERE source_conversation_id = ?))",
        (source_conversation_id, source_conversation_id, source_conversation_id),
    )
    return 0


def _soft_delete_relationships_by_content(c, pattern: str) -> int:
    c.execute(
        "UPDATE memory_entities SET status = 'deleted', updated_at = CURRENT_TIMESTAMP "
        "WHERE record_uid IN (SELECT uid FROM memory_records WHERE content LIKE ?)",
        (pattern,),
    )
    c.execute(
        "UPDATE memory_links SET status = 'deleted', updated_at = CURRENT_TIMESTAMP "
        "WHERE source_record_uid IN "
        "(SELECT uid FROM memory_records WHERE content LIKE ?) "
        "OR subject_eid IN "
        "(SELECT eid FROM memory_entities WHERE record_uid IN "
        " (SELECT uid FROM memory_records WHERE content LIKE ?)) "
        "OR object_eid IN "
        "(SELECT eid FROM memory_entities WHERE record_uid IN "
        " (SELECT uid FROM memory_records WHERE content LIKE ?))",
        (pattern, pattern, pattern),
    )
    return 0


def _soft_delete_relationships_by_created(c, modifier: str) -> int:
    c.execute(
        "UPDATE memory_entities SET status = 'deleted', updated_at = CURRENT_TIMESTAMP "
        "WHERE record_uid IN "
        "(SELECT uid FROM memory_records WHERE created_at < datetime('now', ?))",
        (modifier,),
    )
    c.execute(
        "UPDATE memory_links SET status = 'deleted', updated_at = CURRENT_TIMESTAMP "
        "WHERE source_record_uid IN "
        "(SELECT uid FROM memory_records WHERE created_at < datetime('now', ?))",
        (modifier,),
    )
    return 0


def _rel_gate() -> bool:
    """Fail-closed gate for direct entity/link APIs (private/disabled/unhealthy)."""
    if _schema_unsupported:
        return False
    try:
        from friday.memory.memory_manager import is_memory_enabled

        if not is_memory_enabled():
            return False
    except Exception:
        return False
    try:
        if not check_database_healthy():
            return False
    except Exception:
        return False
    return True


def create_entity(eid, entity_type, canonical_name, aliases, record_uid, confidence, provenance) -> bool:
    if not _rel_gate():
        return False
    with db_lock, closing(_connect()) as conn:
        c = conn.cursor()
        c.execute(
            f"INSERT OR REPLACE INTO memory_entities ({_ENTITY_COLUMNS}) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, 'active', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)",
            (eid, entity_type, canonical_name, aliases, record_uid,
             float(confidence) if confidence is not None else None, provenance),
        )
        conn.commit()
        return True


def get_entity(eid):
    if not _rel_gate():
        return None
    with db_lock, closing(_connect()) as conn:
        c = conn.cursor()
        # The projection is a fixed module constant and eid is a bound value.
        c.execute(f"SELECT {_ENTITY_COLUMNS} FROM memory_entities WHERE eid = ?", (eid,))  # nosec B608
        row = c.fetchone()
        return _row_to_entity(row) if row else None


def list_entities(status=None, entity_type=None):
    if not _rel_gate():
        return []
    query = f"SELECT {_ENTITY_COLUMNS} FROM memory_entities"
    clauses, params = [], []
    if status is not None:
        clauses.append("status = ?")
        params.append(status)
    if entity_type is not None:
        clauses.append("entity_type = ?")
        params.append(entity_type)
    if clauses:
        query += " WHERE " + " AND ".join(clauses)
    query += " ORDER BY created_at ASC"
    with db_lock, closing(_connect()) as conn:
        c = conn.cursor()
        c.execute(query, params)
        return [_row_to_entity(r) for r in c.fetchall()]


def update_entity_status(eid, status) -> bool:
    if not _rel_gate():
        return False
    with db_lock, closing(_connect()) as conn:
        c = conn.cursor()
        c.execute(
            "UPDATE memory_entities SET status = ?, updated_at = CURRENT_TIMESTAMP WHERE eid = ?",
            (status, eid),
        )
        found = c.rowcount > 0
        conn.commit()
        return found


def delete_all_entities() -> int:
    if _schema_unsupported:
        return 0
    with db_lock, closing(_connect()) as conn:
        c = conn.cursor()
        c.execute("DELETE FROM memory_entities")
        n = c.rowcount
        conn.commit()
        return n


def create_link(link_id, subject_eid, object_eid, relation, confidence, provenance, source_record_uid) -> bool:
    if not _rel_gate():
        return False
    with db_lock, closing(_connect()) as conn:
        c = conn.cursor()
        c.execute(
            f"INSERT OR REPLACE INTO memory_links ({_LINK_COLUMNS}) "
            "VALUES (?, ?, ?, ?, ?, ?, 'active', ?, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)",
            (link_id, subject_eid, object_eid, relation,
             float(confidence) if confidence is not None else None, provenance, source_record_uid),
        )
        conn.commit()
        return True


def list_links(status=None):
    if not _rel_gate():
        return []
    query = f"SELECT {_LINK_COLUMNS} FROM memory_links"
    params = []
    if status is not None:
        query += " WHERE status = ?"
        params.append(status)
    query += " ORDER BY created_at ASC"
    with db_lock, closing(_connect()) as conn:
        c = conn.cursor()
        c.execute(query, params)
        return [_row_to_link(r) for r in c.fetchall()]


def update_link_status(link_id, status) -> bool:
    if not _rel_gate():
        return False
    with db_lock, closing(_connect()) as conn:
        c = conn.cursor()
        c.execute(
            "UPDATE memory_links SET status = ?, updated_at = CURRENT_TIMESTAMP WHERE link_id = ?",
            (status, link_id),
        )
        found = c.rowcount > 0
        conn.commit()
        return found


def delete_all_links() -> int:
    if _schema_unsupported:
        return 0
    with db_lock, closing(_connect()) as conn:
        c = conn.cursor()
        c.execute("DELETE FROM memory_links")
        n = c.rowcount
        conn.commit()
        return n


def count_conversations() -> int:
    """Count conversation rows (for verification/audit)."""
    try:
        with db_lock, closing(_connect()) as conn:
            return int(conn.execute("SELECT COUNT(*) FROM conversations").fetchone()[0])
    except Exception:
        return 0
