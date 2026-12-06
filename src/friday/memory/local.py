import os
import sqlite3
import threading
from contextlib import closing

db_lock = threading.Lock()      # ensure thread safety when accessing the database

# Schema version for the local memory database. Bumped only for additive,
# backward-compatible migrations (Phase 3.1 introduced the structured
# ``memory_records`` foundation at version 1). Older databases at version 0 are
# upgraded in-place inside the same transaction as ``init_db``.
SCHEMA_VERSION = 1

# Set True when the on-disk schema is *newer* than this build understands. In
# that case the structured-record layer fails closed (no reads/writes, treated as
# unavailable) rather than silently downgrading or corrupting a future database.
_schema_unsupported = False

# DB path anchored to project root (parent of memory/) — works regardless of CWD.
# FRIDAY_DB overrides it for isolated runtime storage (H.5 manual testing); the
# default is unchanged so the stable installation is unaffected.
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB = os.getenv("FRIDAY_DB") or os.path.join(_PROJECT_ROOT, "memory.db")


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
    """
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
    conn.commit()
    conn.close()
    return deleted


def delete_memory_by_text(query: str) -> int:
    """Delete memories matching a specific substring in user or bot text.

    Matching structured records are soft-deleted in the same transaction.
    """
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
    conn.commit()
    conn.close()
    return deleted_count


def prune_memories_older_than(days: int) -> int:
    """Delete conversation memories created older than N days."""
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
    conn.commit()
    conn.close()
    return deleted_count


def clear_all_memory() -> int:
    """Clear all records from local memory database and preferences table."""
    conn = _connect()
    c = conn.cursor()
    c.execute("DELETE FROM conversations")
    deleted_count = c.rowcount
    c.execute("DELETE FROM user_preferences")
    c.execute("DELETE FROM memory_records")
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
        c.execute(
            f"SELECT {_RECORD_COLUMNS} FROM memory_records WHERE uid = ?", (uid,)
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
