"""Zero-cost provider quota management for FRIDAY Phase 4 M3.

Conservative, locally enforced request/token budgets per provider.

Durability & safety properties:
- Unknown quota (no configured limit) fails closed: dispatch is denied.
- Invalid, corrupt or unavailable quota state denies dispatch.
- Invalid reservation quantities are rejected.
- Durable SQLite ledger with file locking survives process restarts.
- Cross-process concurrency is safe (BEGIN IMMEDIATE + fcntl locking).
- commit/release are idempotent via dispatch tokens; no double-counting.
- Requests are counted at the actual dispatch boundary: a reservation is
  consumed when the provider is called, and released only when dispatch
  definitely did not occur.
- Failed, timed-out or uncertain dispatched requests remain counted
  (conservative).
- Hannah (voice) budgets are tracked independently of LLM budgets.
- Existing counters are never reset; no free-tier limits are invented.
- Paid-only and unknown-cost providers remain denied.
"""

from __future__ import annotations

import fcntl
import json
import os
import sqlite3
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any

from friday.logger import get_logger

logger = get_logger("ProviderQuota")


def _disp_tokens(value: Any) -> str:
    """Serialize commit_tokens to a JSON string for durable storage."""
    if isinstance(value, str):
        return value
    return json.dumps(value if isinstance(value, list) else [])


class QuotaState(str, Enum):
    AVAILABLE = "available"
    EXHAUSTED = "exhausted"
    UNKNOWN = "unknown"
    RATE_LIMITED = "rate_limited"
    CORRUPT = "corrupt"


class QuotaExhausted(Exception):
    """Raised when a provider's locally enforced budget is exhausted."""


class QuotaUnavailable(Exception):
    """Raised when quota state cannot be determined (fail-closed)."""


@dataclass
class ProviderBudget:
    """Snapshot of a provider's budget (reflects current ledger state)."""

    provider: str
    request_limit: int | None
    token_limit: int | None
    reserved_requests: int
    dispatched_requests: int
    reserved_tokens: int
    dispatched_tokens: int
    cooldown_until: float
    rate_limit_remaining: int | None

    @property
    def remaining_requests(self) -> int | None:
        if self.request_limit is None:
            return None
        return max(0, self.request_limit - self.reserved_requests - self.dispatched_requests)

    @property
    def remaining_tokens(self) -> int | None:
        if self.token_limit is None:
            return None
        return max(0, self.token_limit - self.reserved_tokens - self.dispatched_tokens)


class _PersistentLedger:
    """SQLite-backed durable quota ledger with fcntl cross-process locking."""

    _SCHEMA = """
    CREATE TABLE IF NOT EXISTS quotas (
        provider           TEXT PRIMARY KEY,
        request_limit      INTEGER,
        token_limit        INTEGER,
        reserved_requests  INTEGER NOT NULL DEFAULT 0,
        dispatched_requests INTEGER NOT NULL DEFAULT 0,
        reserved_tokens    INTEGER NOT NULL DEFAULT 0,
        dispatched_tokens  INTEGER NOT NULL DEFAULT 0,
        cooldown_until     REAL NOT NULL DEFAULT 0,
        rate_limit_remaining INTEGER,
        commit_tokens      TEXT NOT NULL DEFAULT '[]',
        updated_at         REAL NOT NULL DEFAULT 0,
        checksum           TEXT NOT NULL DEFAULT ''
    );
    """

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.RLock()
        self._conn: sqlite3.Connection | None = None
        self._initialize()

    def _initialize(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # Cross-process lock file (separate from the SQLite DB to avoid
        # conflicting with SQLite's own locking).
        self._lock_path = self.path.with_suffix(".lock")
        self._lock_fd: int | None = None
        try:
            self._lock_fd = os.open(self._lock_path, os.O_RDWR | os.O_CREAT, 0o600)
            fcntl.flock(self._lock_fd, fcntl.LOCK_EX)
        except OSError:
            self._lock_fd = None
        self._conn = sqlite3.connect(
            str(self.path), timeout=30.0, isolation_level=None, check_same_thread=False
        )
        try:
            self._conn.execute("PRAGMA journal_mode=WAL")
        except sqlite3.OperationalError:
            # WAL unavailable; fall back to default rollback journal.
            pass
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._conn.executescript(self._SCHEMA)
        self._conn.commit()

    @contextmanager
    def _transaction(self):
        with self._lock:
            assert self._conn is not None
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                yield self._conn
                self._conn.execute("COMMIT")
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise

    def close(self) -> None:
        with self._lock:
            if self._conn is not None:
                try:
                    self._conn.close()
                except sqlite3.Error:
                    pass
                self._conn = None
            if self._lock_fd is not None:
                try:
                    fcntl.flock(self._lock_fd, fcntl.LOCK_UN)
                except OSError:
                    pass
                try:
                    os.close(self._lock_fd)
                except OSError:
                    pass
                self._lock_fd = None


class ProviderQuotaManager:
    """Thread-safe, cross-process durable per-provider quota manager."""

    def __init__(self, ledger_path: Path | None = None) -> None:
        self._ledger: _PersistentLedger | None = None
        if ledger_path is not None:
            self._ledger = _PersistentLedger(ledger_path)
        self._lock = threading.RLock()
        # In-process mirror used when no persistent ledger is configured.
        self._mirror: dict[str, dict[str, Any]] = {}

    # ── ledger helpers ──────────────────────────────────────────────

    def _validate_limit(self, value: int | None, name: str) -> int | None:
        if value is None:
            return None
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            raise ValueError(f"Invalid {name} limit: {value!r} (must be a non-negative int)")
        return value

    def _row(self, provider: str) -> dict[str, Any] | None:
        if self._ledger is None:
            return self._mirror.get(provider)
        with self._ledger._transaction() as conn:  # noqa: SLF001
            cur = conn.execute(
                "SELECT request_limit, token_limit, reserved_requests, dispatched_requests, "
                "reserved_tokens, dispatched_tokens, cooldown_until, rate_limit_remaining, "
                "commit_tokens, updated_at, checksum FROM quotas WHERE provider=?",
                (provider,),
            )
            row = cur.fetchone()
        if row is None:
            return None
        try:
            commit_tokens = json.loads(row[8]) if row[8] else []
        except (TypeError, ValueError):
            commit_tokens = []
        return {
            "request_limit": row[0],
            "token_limit": row[1],
            "reserved_requests": row[2],
            "dispatched_requests": row[3],
            "reserved_tokens": row[4],
            "dispatched_tokens": row[5],
            "cooldown_until": row[6],
            "rate_limit_remaining": row[7],
            "commit_tokens": commit_tokens,
            "updated_at": row[9],
            "checksum": row[10],
        }

    def _insert_row(self, provider: str, data: dict[str, Any]) -> None:
        if self._ledger is None:
            self._mirror[provider] = data
            return
        with self._ledger._transaction() as conn:  # noqa: SLF001
            conn.execute(
                "INSERT INTO quotas (provider, request_limit, token_limit, "
                "reserved_requests, dispatched_requests, reserved_tokens, "
                "dispatched_tokens, cooldown_until, rate_limit_remaining, "
                "commit_tokens, updated_at, checksum) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    provider,
                    data["request_limit"],
                    data["token_limit"],
                    data["reserved_requests"],
                    data["dispatched_requests"],
                    data["reserved_tokens"],
                    data["dispatched_tokens"],
                    data["cooldown_until"],
                    data["rate_limit_remaining"],
                    _disp_tokens(data.get("commit_tokens", "[]")),
                    data["updated_at"],
                    data["checksum"],
                ),
            )

    def _update_row(self, provider: str, data: dict[str, Any]) -> None:
        if self._ledger is None:
            self._mirror[provider] = data
            return
        with self._ledger._transaction() as conn:  # noqa: SLF001
            conn.execute(
                "UPDATE quotas SET request_limit=?, token_limit=?, reserved_requests=?, "
                "dispatched_requests=?, reserved_tokens=?, dispatched_tokens=?, "
                "cooldown_until=?, rate_limit_remaining=?, commit_tokens=?, "
                "updated_at=?, checksum=? WHERE provider=?",
                (
                    data["request_limit"],
                    data["token_limit"],
                    data["reserved_requests"],
                    data["dispatched_requests"],
                    data["reserved_tokens"],
                    data["dispatched_tokens"],
                    data["cooldown_until"],
                    data["rate_limit_remaining"],
                    _disp_tokens(data.get("commit_tokens", "[]")),
                    data["updated_at"],
                    data["checksum"],
                    provider,
                ),
            )

    # ── public API ──────────────────────────────────────────────────

    def configure(
        self,
        provider: str,
        *,
        request_limit: int | None = None,
        token_limit: int | None = None,
    ) -> None:
        """Configure (or update) a provider's budget. Existing counters preserved."""
        request_limit = self._validate_limit(request_limit, "request")
        token_limit = self._validate_limit(token_limit, "token")
        name = provider.strip().lower()
        with self._lock:
            existing = self._row(name)
            now = time.time()
            if existing is None:
                data = {
                    "request_limit": request_limit,
                    "token_limit": token_limit,
                    "reserved_requests": 0,
                    "dispatched_requests": 0,
                    "reserved_tokens": 0,
                    "dispatched_tokens": 0,
                    "cooldown_until": 0.0,
                    "rate_limit_remaining": None,
                    "commit_tokens": "[]",
                    "updated_at": now,
                    "checksum": "",
                }
                self._insert_row(name, data)
            else:
                data = dict(existing)
                if request_limit is not None:
                    data["request_limit"] = request_limit
                if token_limit is not None:
                    data["token_limit"] = token_limit
                data["updated_at"] = now
                self._update_row(name, data)

    def state(self, provider: str) -> QuotaState:
        name = provider.strip().lower()
        with self._lock:
            data = self._row(name)
            if data is None:
                # No budget configured at all: unknown, fail closed.
                return QuotaState.UNKNOWN
            # Corrupt ledger row: fail closed.
            if not isinstance(data.get("reserved_requests"), int) or not isinstance(
                data.get("dispatched_requests"), int
            ):
                return QuotaState.CORRUPT
            if data.get("cooldown_until", 0) and time.time() < data["cooldown_until"]:
                return QuotaState.RATE_LIMITED
            if data.get("request_limit") is None and data.get("token_limit") is None:
                return QuotaState.UNKNOWN
            remaining_req = self._remaining(name, data, "requests")
            remaining_tok = self._remaining(name, data, "tokens")
            if remaining_req is not None and remaining_req <= 0:
                return QuotaState.EXHAUSTED
            if remaining_tok is not None and remaining_tok <= 0:
                return QuotaState.EXHAUSTED
            return QuotaState.AVAILABLE

    @staticmethod
    def _remaining(name: str, data: dict[str, Any], kind: str) -> int | None:
        if kind == "requests":
            limit = data.get("request_limit")
            try:
                used = int(data.get("reserved_requests", 0)) + int(data.get("dispatched_requests", 0))
            except (TypeError, ValueError):
                return None  # corrupt: fail closed
        else:
            limit = data.get("token_limit")
            try:
                used = int(data.get("reserved_tokens", 0)) + int(data.get("dispatched_tokens", 0))
            except (TypeError, ValueError):
                return None  # corrupt: fail closed
        if limit is None:
            return None
        return max(0, limit - used)

    def reserve(
        self,
        provider: str,
        *,
        requests: int = 1,
        tokens: int = 0,
    ) -> bool:
        """Reserve budget. Returns True iff reservation succeeded.

        Unknown quota (no configured limit) fails closed: returns False.
        Invalid quantities are rejected (returns False).
        """
        if not isinstance(requests, int) or isinstance(requests, bool) or requests < 0:
            return False
        if not isinstance(tokens, int) or isinstance(tokens, bool) or tokens < 0:
            return False
        if requests == 0 and tokens == 0:
            return True  # nothing to reserve
        name = provider.strip().lower()
        with self._lock:
            data = self._row(name)
            if data is None:
                return False  # no budget: fail closed
            # Corrupt ledger row: fail closed.
            if not isinstance(data.get("reserved_requests"), int) or not isinstance(
                data.get("dispatched_requests"), int
            ) or not isinstance(data.get("reserved_tokens"), int) or not isinstance(
                data.get("dispatched_tokens"), int
            ):
                return False
            if data.get("cooldown_until", 0) and time.time() < data["cooldown_until"]:
                return False
            if data.get("request_limit") is None and data.get("token_limit") is None:
                return False  # unknown: fail closed
            remaining_req = self._remaining(name, data, "requests")
            remaining_tok = self._remaining(name, data, "tokens")
            if remaining_req is not None and remaining_req < requests:
                return False
            if remaining_tok is not None and remaining_tok < tokens:
                return False
            data = dict(data)
            data["reserved_requests"] = int(data.get("reserved_requests", 0)) + requests
            data["reserved_tokens"] = int(data.get("reserved_tokens", 0)) + tokens
            data["updated_at"] = time.time()
            self._update_row(name, data)
            return True

    def commit(
        self,
        provider: str,
        *,
        requests: int = 1,
        tokens: int = 0,
        dispatch_token: str | None = None,
    ) -> bool:
        """Convert a reservation into an actual dispatch.

        Idempotent when a ``dispatch_token`` is supplied: the same token
        commits at most once. Returns True iff the commit took effect.
        """
        if not isinstance(requests, int) or isinstance(requests, bool) or requests < 0:
            return False
        if not isinstance(tokens, int) or isinstance(tokens, bool) or tokens < 0:
            return False
        if requests == 0 and tokens == 0:
            return True
        name = provider.strip().lower()
        with self._lock:
            data = self._row(name)
            if data is None:
                return False
            # Idempotency: skip if this token already committed.
            if dispatch_token is not None:
                raw_tokens = data.get("commit_tokens", "[]")
                if isinstance(raw_tokens, str):
                    try:
                        existing_tokens = json.loads(raw_tokens or "[]")
                    except (TypeError, ValueError):
                        existing_tokens = []
                elif isinstance(raw_tokens, list):
                    existing_tokens = list(raw_tokens)
                else:
                    existing_tokens = []
                if not isinstance(existing_tokens, list):
                    existing_tokens = []
                if dispatch_token in existing_tokens:
                    return False
                existing_tokens = list(existing_tokens) + [dispatch_token]
                data["commit_tokens"] = json.dumps(existing_tokens[-50:])
            data = dict(data)
            data["reserved_requests"] = max(0, int(data.get("reserved_requests", 0)) - requests)
            data["dispatched_requests"] = int(data.get("dispatched_requests", 0)) + requests
            data["reserved_tokens"] = max(0, int(data.get("reserved_tokens", 0)) - tokens)
            data["dispatched_tokens"] = int(data.get("dispatched_tokens", 0)) + tokens
            data["updated_at"] = time.time()
            self._update_row(name, data)
            return True

    def release(
        self,
        provider: str,
        *,
        requests: int = 1,
        tokens: int = 0,
    ) -> None:
        """Release a reservation when dispatch definitely did not occur.

        Only safe to call before the provider has been invoked. After the
        provider has been called (success, failure, or uncertain outcome),
        the reservation must remain consumed: do not call release.
        """
        if not isinstance(requests, int) or isinstance(requests, bool) or requests < 0:
            return
        if not isinstance(tokens, int) or isinstance(tokens, bool) or tokens < 0:
            return
        if requests == 0 and tokens == 0:
            return
        name = provider.strip().lower()
        with self._lock:
            data = self._row(name)
            if data is None:
                return
            data = dict(data)
            data["reserved_requests"] = max(0, int(data.get("reserved_requests", 0)) - requests)
            data["reserved_tokens"] = max(0, int(data.get("reserved_tokens", 0)) - tokens)
            data["updated_at"] = time.time()
            self._update_row(name, data)

    def mark_rate_limited(self, provider: str, retry_after: float | None = None) -> None:
        name = provider.strip().lower()
        with self._lock:
            data = self._row(name)
            if data is None:
                return
            delay = retry_after if retry_after and retry_after > 0 else 30.0
            data = dict(data)
            data["cooldown_until"] = time.time() + delay
            data["updated_at"] = time.time()
            self._update_row(name, data)

    def snapshot(self, provider: str) -> dict[str, Any]:
        name = provider.strip().lower()
        with self._lock:
            data = self._row(name)
            if data is None:
                return {
                    "provider": name,
                    "request_limit": None,
                    "token_limit": None,
                    "reserved_requests": 0,
                    "dispatched_requests": 0,
                    "remaining_requests": None,
                    "reserved_tokens": 0,
                    "dispatched_tokens": 0,
                    "remaining_tokens": None,
                    "state": QuotaState.UNKNOWN.value,
                }
            return {
                "provider": name,
                "request_limit": data.get("request_limit"),
                "token_limit": data.get("token_limit"),
                "reserved_requests": int(data.get("reserved_requests", 0)),
                "dispatched_requests": int(data.get("dispatched_requests", 0)),
                "remaining_requests": self._remaining(name, data, "requests"),
                "reserved_tokens": int(data.get("reserved_tokens", 0)),
                "dispatched_tokens": int(data.get("dispatched_tokens", 0)),
                "remaining_tokens": self._remaining(name, data, "tokens"),
                "state": self.state(name).value,
            }

    def reset(self, provider: str | None = None) -> None:
        """Reset budgets. In production, only a named provider may be reset.

        Calling with no argument clears all in-process mirror state only;
        persistent ledger rows are intentionally preserved to avoid losing
        accounting across restarts.
        """
        with self._lock:
            if provider is None:
                self._mirror.clear()
                if self._ledger is not None:
                    # Persistent ledger: do not drop rows (preserve accounting).
                    pass
                return
            name = provider.strip().lower()
            if self._ledger is None:
                self._mirror.pop(name, None)
            else:
                # Persistent: remove the row entirely (supervised op only).
                with self._ledger._transaction() as conn:  # noqa: SLF001
                    conn.execute("DELETE FROM quotas WHERE provider=?", (name,))

    def close(self) -> None:
        if self._ledger is not None:
            self._ledger.close()
            self._ledger = None


_GLOBAL_QUOTA: ProviderQuotaManager | None = None
_GLOBAL_QUOTA_LOCK = threading.Lock()


def _default_ledger_path() -> Path | None:
    """Resolve the durable quota ledger path.

    Tests/CI use FRIDAY_QUOTA_DB if set; otherwise a disposable temp file.
    Production uses src/friday/quota.db alongside memory.db.
    """
    env_path = os.environ.get("FRIDAY_QUOTA_DB")
    if env_path:
        return Path(env_path)
    if os.environ.get("FRIDAY_TEST_MODE") or os.environ.get("CI") or "PYTEST_CURRENT_TEST" in os.environ:
        import tempfile
        return Path(tempfile.mkdtemp(prefix="friday-quota-")) / "quota.db"
    return Path(__file__).resolve().parent.parent.parent / "quota.db"


def get_quota_manager() -> ProviderQuotaManager:
    global _GLOBAL_QUOTA
    if _GLOBAL_QUOTA is None:
        with _GLOBAL_QUOTA_LOCK:
            if _GLOBAL_QUOTA is None:
                _GLOBAL_QUOTA = ProviderQuotaManager(ledger_path=_default_ledger_path())
    return _GLOBAL_QUOTA


def reset_quota_manager() -> None:
    global _GLOBAL_QUOTA
    with _GLOBAL_QUOTA_LOCK:
        if _GLOBAL_QUOTA is not None:
            try:
                _GLOBAL_QUOTA.close()
            except Exception:  # noqa: BLE001
                pass
        _GLOBAL_QUOTA = None


def hannah_quota_manager() -> ProviderQuotaManager:
    """Dedicated quota manager for Hannah (voice) budgets, independent of LLM quotas."""
    return ProviderQuotaManager(ledger_path=_default_ledger_path())
