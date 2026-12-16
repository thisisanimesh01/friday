"""Persistent daily reservations for NewsData.io free tier (200 credits/day)."""

import os
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from stat import S_IMODE

LIMIT = 180  # Conservative limit below the 200 daily credits


class QuotaUnavailable(Exception):
    pass


class QuotaExhausted(Exception):
    pass


def ledger_path():
    if os.getenv("FRIDAY_TEST_MODE") == "1":
        raise QuotaUnavailable
    return Path.home() / "Library" / "Application Support" / "Friday" / "newsdata" / "credits.sqlite3"


def initialize(path):
    """Create the ledger during supervised setup. Preserve existing reservations."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        return
    os.close(fd)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE credits (id INTEGER PRIMARY KEY CHECK(id=1), day INTEGER, used INTEGER)")
        db.execute("INSERT INTO credits VALUES (1, ?, 0)", (_day(),))


def _day():
    now = datetime.now(timezone.utc)
    return now.year * 10000 + now.month * 100 + now.day


def reserve(path=None):
    """Commit a reservation before egress, including calls with uncertain billing."""
    try:
        path = path if path is not None else ledger_path()
        info = path.lstat()
        if path.is_symlink() or not path.is_file() or info.st_uid != os.getuid() or S_IMODE(info.st_mode) != 0o600:
            raise QuotaUnavailable
        with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=0.2)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            rows = db.execute("SELECT id, day, used FROM credits LIMIT 2").fetchall()
            if len(rows) != 1:
                raise QuotaUnavailable
            row_id, day, used = rows[0]
            current = _day()
            if (row_id != 1 or type(day) is not int or type(used) is not int
                    or not (20000101 <= day <= current and 0 <= used <= LIMIT)):
                raise QuotaUnavailable
            if day < current:
                used = 0
            if used >= LIMIT:
                raise QuotaExhausted
            db.execute("UPDATE credits SET day=?, used=? WHERE id=1", (current, used + 1))
    except (OSError, sqlite3.Error, ValueError):
        raise QuotaUnavailable from None
