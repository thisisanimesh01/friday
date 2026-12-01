"""Typed models for Phase 10.1 Proactive Intelligence Foundation."""

from __future__ import annotations

import enum
import hashlib
import json
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone


class ProactiveSecurityError(PermissionError):
    """Raised when proactive execution lacks authorization or violates safety."""


class ProactiveApprovalError(PermissionError):
    """Raised when a proactive task lacks a valid, unused, hash-bound approval."""


class TaskStatus(str, enum.Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    EXPIRED = "expired"
    MISSED = "missed"


class TriggerType(str, enum.Enum):
    TIME = "time"
    EVENT = "event"


class TaskPriority(int, enum.Enum):
    CRITICAL = 0
    HIGH = 1
    NORMAL = 2
    LOW = 3


@dataclass(frozen=True)
class TriggerSpec:
    """Time-based or event-based trigger definition."""

    trigger_type: TriggerType
    run_at_iso: str | None = None
    event_name: str | None = None
    timezone_name: str = "UTC"


@dataclass
class ProactiveTask:
    """Persistent proactive task definition."""

    task_id: str
    name: str
    action_name: str
    action_args: dict
    trigger: TriggerSpec
    priority: TaskPriority = TaskPriority.NORMAL
    status: TaskStatus = TaskStatus.PENDING
    max_retries: int = 0
    retry_count: int = 0
    expires_at_iso: str | None = None
    definition_hash: str = ""
    created_at_iso: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_at_iso: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def compute_definition_hash(self) -> str:
        payload = json.dumps(
            {
                "task_id": self.task_id,
                "name": self.name,
                "action_name": self.action_name,
                "action_args": self.action_args,
                "trigger_type": self.trigger.trigger_type.value,
                "run_at_iso": self.trigger.run_at_iso,
                "event_name": self.trigger.event_name,
                "timezone_name": self.trigger.timezone_name,
            },
            sort_keys=True,
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@dataclass
class TaskApproval:
    """Single-use, hash-bound approval for a proactive task."""

    approval_id: str
    task_id: str
    definition_hash: str
    approved: bool = True
    used: bool = False
    expires_at_iso: str | None = None
    approved_at: float = field(default_factory=time.time)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False, compare=False)


@dataclass(frozen=True)
class TaskExecutionRecord:
    """Execution history entry for a proactive task."""

    record_id: str
    task_id: str
    status: TaskStatus
    started_at_iso: str
    finished_at_iso: str
    message: str
