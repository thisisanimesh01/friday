import os
import sqlite3
import threading
from contextlib import closing

db_lock = threading.Lock()      # ensure thread safety when accessing the database

# DB path anchored to project root (parent of memory/) — works regardless of CWD.
# FRIDAY_DB overrides it for isolated runtime storage (H.5 manual testing); the
# default is unchanged so the stable installation is unaffected.
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB = os.getenv("FRIDAY_DB") or os.path.join(_PROJECT_ROOT, "memory.db")

def init_db():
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

        conn.commit()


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
    """Delete a memory record by its integer primary key ID."""
    conn = _connect()
    c = conn.cursor()
    c.execute("DELETE FROM conversations WHERE id = ?", (memory_id,))
    deleted = c.rowcount > 0
    conn.commit()
    conn.close()
    return deleted


def delete_memory_by_text(query: str) -> int:
    """Delete memories matching a specific substring in user or bot text."""
    conn = _connect()
    c = conn.cursor()
    pattern = f"%{query}%"
    c.execute("DELETE FROM conversations WHERE user LIKE ? OR bot LIKE ?", (pattern, pattern))
    deleted_count = c.rowcount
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
