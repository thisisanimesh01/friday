"""Central ProactiveIntelligenceManager for Phase 10.1."""

from __future__ import annotations

import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable
from zoneinfo import ZoneInfo

from friday.proactive.models import (
    ProactiveApprovalError,
    ProactiveSecurityError,
    ProactiveTask,
    TaskApproval,
    TaskExecutionRecord,
    TaskPriority,
    TaskStatus,
    TriggerSpec,
    TriggerType,
)
from friday.proactive.store import ProactiveTaskStore

DEFAULT_MAX_QUEUE_SIZE = 200


def _parse_iso(iso_str: str, tz_name: str = "UTC") -> datetime:
    dt = datetime.fromisoformat(iso_str)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=ZoneInfo(tz_name))
    return dt.astimezone(timezone.utc)


class ProactiveManager:
    """Event-driven, fail-closed proactive task manager (disabled by default)."""

    def __init__(
        self,
        *,
        db_path: Path | None = None,
        max_queue_size: int = DEFAULT_MAX_QUEUE_SIZE,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.store = ProactiveTaskStore(db_path=db_path)
        self.max_queue_size = max_queue_size
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self.enabled: bool = False
        self.paused: bool = False
        self.emergency_stopped: bool = False
        self._approvals: dict[str, TaskApproval] = {}
        self._exec_lock = threading.Lock()

    def enable(self) -> None:
        self.enabled = True
        self.emergency_stopped = False

    def disable(self) -> None:
        self.enabled = False

    def pause(self) -> None:
        self.paused = True

    def resume(self) -> None:
        if not self.emergency_stopped:
            self.paused = False

    def emergency_stop(self) -> int:
        """Immediately halt proactive execution and cancel all pending tasks."""
        self.enabled = False
        self.paused = True
        self.emergency_stopped = True
        cancelled = 0
        now_iso = self._clock().isoformat()
        for task in self.store.list_tasks(status=TaskStatus.PENDING):
            task.status = TaskStatus.CANCELLED
            task.updated_at_iso = now_iso
            self.store.save_task(task)
            cancelled += 1
        return cancelled

    def schedule_task(
        self,
        name: str,
        action_name: str,
        action_args: dict | None = None,
        *,
        trigger: TriggerSpec,
        priority: TaskPriority = TaskPriority.NORMAL,
        max_retries: int = 0,
        expires_at_iso: str | None = None,
    ) -> ProactiveTask:
        """Create and persist a new proactive task (bounded queue)."""
        pending = self.store.list_tasks(status=TaskStatus.PENDING)
        if len(pending) >= self.max_queue_size:
            raise ProactiveSecurityError(f"Proactive task queue limit ({self.max_queue_size}) reached.")

        now_iso = self._clock().isoformat()
        task = ProactiveTask(
            task_id=uuid.uuid4().hex[:12],
            name=name,
            action_name=action_name,
            action_args=dict(action_args or {}),
            trigger=trigger,
            priority=priority,
            status=TaskStatus.PENDING,
            max_retries=max(0, max_retries),
            expires_at_iso=expires_at_iso,
            created_at_iso=now_iso,
            updated_at_iso=now_iso,
        )
        task.definition_hash = task.compute_definition_hash()
        self.store.save_task(task)
        return task

    def approve_task(self, task_id: str, *, expires_at_iso: str | None = None) -> TaskApproval:
        """Issue a single-use, hash-bound approval for an existing task."""
        task = self.store.get_task(task_id)
        if task is None:
            raise ProactiveApprovalError(f"Task '{task_id}' not found.")
        app = TaskApproval(
            approval_id=uuid.uuid4().hex[:12],
            task_id=task.task_id,
            definition_hash=task.definition_hash,
            approved=True,
            expires_at_iso=expires_at_iso,
        )
        self._approvals[task.task_id] = app
        return app

    def cancel_task(self, task_id: str) -> bool:
        task = self.store.get_task(task_id)
        if task is None or task.status != TaskStatus.PENDING:
            return False
        task.status = TaskStatus.CANCELLED
        task.updated_at_iso = self._clock().isoformat()
        self.store.save_task(task)
        self._approvals.pop(task_id, None)
        return True

    def reschedule_task(self, task_id: str, new_run_at_iso: str, timezone_name: str = "UTC") -> ProactiveTask:
        task = self.store.get_task(task_id)
        if task is None:
            raise ValueError(f"Task '{task_id}' not found.")
        task.trigger = TriggerSpec(
            trigger_type=TriggerType.TIME,
            run_at_iso=new_run_at_iso,
            timezone_name=timezone_name,
        )
        task.status = TaskStatus.PENDING
        task.definition_hash = task.compute_definition_hash()
        task.updated_at_iso = self._clock().isoformat()
        self.store.save_task(task)
        # Invalidate old approval when task definition changes
        self._approvals.pop(task_id, None)
        return task

    def recover_on_restart(self) -> list[ProactiveTask]:
        """Mark overdue pending tasks as EXPIRED or MISSED on restart."""
        now = self._clock()
        recovered: list[ProactiveTask] = []
        for task in self.store.list_tasks(status=TaskStatus.PENDING):
            if task.expires_at_iso and now >= _parse_iso(task.expires_at_iso, task.trigger.timezone_name):
                task.status = TaskStatus.EXPIRED
                task.updated_at_iso = now.isoformat()
                self.store.save_task(task)
                recovered.append(task)
            elif task.trigger.trigger_type == TriggerType.TIME and task.trigger.run_at_iso:
                run_dt = _parse_iso(task.trigger.run_at_iso, task.trigger.timezone_name)
                if now > run_dt:
                    task.status = TaskStatus.MISSED
                    task.updated_at_iso = now.isoformat()
                    self.store.save_task(task)
                    recovered.append(task)
        return recovered

    def _execute_single(self, task: ProactiveTask, handler_map: dict[str, Callable]) -> TaskExecutionRecord:
        now = self._clock()
        if task.expires_at_iso and now >= _parse_iso(task.expires_at_iso, task.trigger.timezone_name):
            task.status = TaskStatus.EXPIRED
            task.updated_at_iso = now.isoformat()
            self.store.save_task(task)
            raise ProactiveApprovalError(f"Task '{task.task_id}' has expired.")

        app = self._approvals.get(task.task_id)
        if app is None or not app.approved:
            raise ProactiveApprovalError(f"Missing approval for task '{task.task_id}'.")

        with app._lock:
            if app.used:
                raise ProactiveApprovalError(f"Approval for task '{task.task_id}' already used.")
            if app.definition_hash != task.compute_definition_hash():
                raise ProactiveApprovalError(f"Stale approval for task '{task.task_id}'.")
            if app.expires_at_iso and now >= _parse_iso(app.expires_at_iso):
                raise ProactiveApprovalError(f"Approval for task '{task.task_id}' expired.")
            app.used = True

        handler = handler_map.get(task.action_name)
        if handler is None:
            raise ProactiveSecurityError(f"Action '{task.action_name}' is not registered.")

        started = now.isoformat()
        if not self.store.claim_task(task, started_at_iso=started):
            raise ProactiveApprovalError(f"Task '{task.task_id}' was already claimed or changed.")
        task.status = TaskStatus.RUNNING
        task.updated_at_iso = started

        try:
            result = handler(**task.action_args)
            task.status = TaskStatus.COMPLETED
            msg = str(result)
        except Exception as exc:
            task.retry_count += 1
            if task.retry_count <= task.max_retries:
                task.status = TaskStatus.PENDING
                # Re-issue is not automatic; keep failed record
            else:
                task.status = TaskStatus.FAILED
            msg = f"Error: {exc}"

        finished = self._clock().isoformat()
        task.updated_at_iso = finished
        self.store.save_task(task)
        rec = TaskExecutionRecord(
            record_id=uuid.uuid4().hex[:12],
            task_id=task.task_id,
            status=task.status,
            started_at_iso=started,
            finished_at_iso=finished,
            message=msg,
        )
        self.store.record_execution(rec)
        return rec

    def run_due_tasks(
        self, handler_map: dict[str, Callable], *, action_names: set[str] | None = None,
    ) -> list[TaskExecutionRecord]:
        """Execute all due, approved TIME tasks if enabled and not paused."""
        if not self.enabled or self.paused or self.emergency_stopped:
            raise ProactiveSecurityError("Proactive execution is disabled, paused, or emergency-stopped.")

        now = self._clock()
        records: list[TaskExecutionRecord] = []
        with self._exec_lock:
            for task in self.store.list_tasks(status=TaskStatus.PENDING):
                if action_names is not None and task.action_name not in action_names:
                    continue
                if task.trigger.trigger_type != TriggerType.TIME or not task.trigger.run_at_iso:
                    continue
                run_dt = _parse_iso(task.trigger.run_at_iso, task.trigger.timezone_name)
                if now >= run_dt:
                    records.append(self._execute_single(task, handler_map))
        return records

    def emit_event(self, event_name: str, handler_map: dict[str, Callable]) -> list[TaskExecutionRecord]:
        """Trigger approved EVENT tasks matching event_name."""
        if not self.enabled or self.paused or self.emergency_stopped:
            raise ProactiveSecurityError("Proactive execution is disabled, paused, or emergency-stopped.")

        records: list[TaskExecutionRecord] = []
        with self._exec_lock:
            for task in self.store.list_tasks(status=TaskStatus.PENDING):
                if task.trigger.trigger_type == TriggerType.EVENT and task.trigger.event_name == event_name:
                    records.append(self._execute_single(task, handler_map))
        return records
