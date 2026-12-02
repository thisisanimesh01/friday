"""Persistent SQLite storage for proactive tasks and execution history."""

from __future__ import annotations

import json
import os
import sqlite3
import threading
from contextlib import closing
from pathlib import Path

from friday.memory.memory_manager import is_memory_enabled
from friday.proactive.models import (
    ProactiveSecurityError,
    ProactiveTask,
    TaskExecutionRecord,
    TaskPriority,
    TaskStatus,
    TriggerSpec,
    TriggerType,
)
from friday.security.privacy_guard import (
    PrivacyViolationError,
    get_workspace_path,
    is_path_permanently_protected,
    validate_workspace_path,
)


class ProactiveTaskStore:
    """Thread-safe SQLite store confined to the FRIDAY workspace."""

    def __init__(self, db_path: Path | None = None) -> None:
        self._check_persistence()
        self._workspace_db = db_path is None and os.getenv("FRIDAY_TEST_MODE") != "1"
        if db_path is None:
            env_db = os.getenv("FRIDAY_PROACTIVE_DB")
            if env_db and not self._workspace_db:
                db_path = Path(env_db)
            else:
                ws_dir = get_workspace_path("proactive")
                candidate = Path(env_db).expanduser() if env_db else ws_dir / "proactive_tasks.db"
                try:
                    db_path = validate_workspace_path(candidate)
                except PrivacyViolationError as error:
                    raise ProactiveSecurityError("Proactive DB must reside inside the Friday workspace.") from error
                if not db_path.is_relative_to(ws_dir):
                    raise ProactiveSecurityError("Proactive DB must reside inside the proactive directory.")
        if is_path_permanently_protected(db_path):
            raise ProactiveSecurityError("Proactive DB cannot reside in a permanently protected folder.")
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_db()

    @staticmethod
    def _check_persistence() -> None:
        if not is_memory_enabled():
            raise ProactiveSecurityError("Proactive storage is unavailable while memory is disabled or private.")

    def _connect(self) -> sqlite3.Connection:
        self._check_persistence()
        if is_path_permanently_protected(self.db_path):
            raise ProactiveSecurityError("Proactive DB cannot access a permanently protected location.")
        if self._workspace_db:
            try:
                candidate = validate_workspace_path(self.db_path)
            except PrivacyViolationError as error:
                raise ProactiveSecurityError("Proactive DB escaped the Friday workspace.") from error
            if not candidate.is_relative_to(get_workspace_path("proactive")):
                raise ProactiveSecurityError("Proactive DB escaped the proactive directory.")
            return sqlite3.connect(str(candidate))
        return sqlite3.connect(str(self.db_path))

    def _init_db(self) -> None:
        with self._lock, closing(self._connect()) as conn, conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS proactive_tasks (
                    task_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    action_name TEXT NOT NULL,
                    action_args TEXT NOT NULL,
                    trigger_type TEXT NOT NULL,
                    run_at_iso TEXT,
                    event_name TEXT,
                    timezone_name TEXT NOT NULL,
                    priority INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    max_retries INTEGER NOT NULL,
                    retry_count INTEGER NOT NULL,
                    expires_at_iso TEXT,
                    definition_hash TEXT NOT NULL,
                    created_at_iso TEXT NOT NULL,
                    updated_at_iso TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS task_history (
                    record_id TEXT PRIMARY KEY,
                    task_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    started_at_iso TEXT NOT NULL,
                    finished_at_iso TEXT NOT NULL,
                    message TEXT NOT NULL
                )
                """
            )

    def save_task(self, task: ProactiveTask) -> None:
        with self._lock, closing(self._connect()) as conn, conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO proactive_tasks (
                    task_id, name, action_name, action_args, trigger_type,
                    run_at_iso, event_name, timezone_name, priority, status,
                    max_retries, retry_count, expires_at_iso, definition_hash,
                    created_at_iso, updated_at_iso
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    task.task_id,
                    task.name,
                    task.action_name,
                    json.dumps(task.action_args),
                    task.trigger.trigger_type.value,
                    task.trigger.run_at_iso,
                    task.trigger.event_name,
                    task.trigger.timezone_name,
                    int(task.priority.value),
                    task.status.value,
                    task.max_retries,
                    task.retry_count,
                    task.expires_at_iso,
                    task.definition_hash,
                    task.created_at_iso,
                    task.updated_at_iso,
                ),
            )

    def claim_task(self, task: ProactiveTask, *, started_at_iso: str) -> bool:
        """Atomically claim this pending definition before executing side effects."""
        with self._lock, closing(self._connect()) as conn, conn:
            result = conn.execute(
                """
                UPDATE proactive_tasks SET status = ?, updated_at_iso = ?
                WHERE task_id = ? AND status = ? AND definition_hash = ?
                """,
                (TaskStatus.RUNNING.value, started_at_iso, task.task_id,
                 TaskStatus.PENDING.value, task.definition_hash),
            )
            return result.rowcount == 1

    def _row_to_task(self, row: tuple) -> ProactiveTask:
        return ProactiveTask(
            task_id=row[0],
            name=row[1],
            action_name=row[2],
            action_args=json.loads(row[3]),
            trigger=TriggerSpec(
                trigger_type=TriggerType(row[4]),
                run_at_iso=row[5],
                event_name=row[6],
                timezone_name=row[7],
            ),
            priority=TaskPriority(row[8]),
            status=TaskStatus(row[9]),
            max_retries=row[10],
            retry_count=row[11],
            expires_at_iso=row[12],
            definition_hash=row[13],
            created_at_iso=row[14],
            updated_at_iso=row[15],
        )

    def get_task(self, task_id: str) -> ProactiveTask | None:
        with self._lock, closing(self._connect()) as conn, conn:
            row = conn.execute("SELECT * FROM proactive_tasks WHERE task_id = ?", (task_id,)).fetchone()
            return self._row_to_task(row) if row else None

    def list_tasks(self, status: TaskStatus | None = None) -> list[ProactiveTask]:
        with self._lock, closing(self._connect()) as conn, conn:
            if status is not None:
                rows = conn.execute(
                    "SELECT * FROM proactive_tasks WHERE status = ? ORDER BY priority ASC, created_at_iso ASC",
                    (status.value,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM proactive_tasks ORDER BY priority ASC, created_at_iso ASC"
                ).fetchall()
            return [self._row_to_task(r) for r in rows]

    def record_execution(self, rec: TaskExecutionRecord) -> None:
        with self._lock, closing(self._connect()) as conn, conn:
            conn.execute(
                """
                INSERT INTO task_history (record_id, task_id, status, started_at_iso, finished_at_iso, message)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (rec.record_id, rec.task_id, rec.status.value, rec.started_at_iso, rec.finished_at_iso, rec.message),
            )

    def get_history(self, task_id: str | None = None, limit: int = 50) -> list[TaskExecutionRecord]:
        with self._lock, closing(self._connect()) as conn, conn:
            if task_id is not None:
                rows = conn.execute(
                    "SELECT * FROM task_history WHERE task_id = ? ORDER BY started_at_iso DESC LIMIT ?",
                    (task_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM task_history ORDER BY started_at_iso DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            return [
                TaskExecutionRecord(
                    record_id=r[0],
                    task_id=r[1],
                    status=TaskStatus(r[2]),
                    started_at_iso=r[3],
                    finished_at_iso=r[4],
                    message=r[5],
                )
                for r in rows
            ]
