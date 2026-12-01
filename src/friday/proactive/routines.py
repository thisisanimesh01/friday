"""Personalized routines and approval-bound multi-step workflows for Phase 10.4."""

from __future__ import annotations

import hashlib
import json
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Callable

from friday.memory.memory_manager import is_private_session
from friday.proactive.models import ProactiveApprovalError, ProactiveSecurityError


@dataclass(frozen=True)
class RoutineStep:
    """Single typed step in a personalized routine."""

    step_id: str
    action_name: str
    action_args: dict = field(default_factory=dict)
    depends_on: tuple[str, ...] = ()
    condition_key: str | None = None
    max_retries: int = 0


@dataclass
class RoutineDefinition:
    """Personalized routine definition (disabled by default)."""

    routine_id: str
    name: str
    description: str
    steps: list[RoutineStep]
    schedule_text: str | None = None
    enabled: bool = False
    definition_hash: str = ""

    def compute_hash(self) -> str:
        payload = json.dumps(
            {
                "routine_id": self.routine_id,
                "name": self.name,
                "schedule_text": self.schedule_text,
                "steps": [
                    {
                        "step_id": s.step_id,
                        "action_name": s.action_name,
                        "action_args": s.action_args,
                        "depends_on": list(s.depends_on),
                        "condition_key": s.condition_key,
                    }
                    for s in self.steps
                ],
            },
            sort_keys=True,
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@dataclass
class RoutineApproval:
    """Single-use, hash-bound, thread-safe approval for a routine execution."""

    approval_id: str
    routine_id: str
    definition_hash: str
    approved: bool = True
    used: bool = False
    approved_at: float = field(default_factory=time.time)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False, compare=False)


@dataclass(frozen=True)
class RoutineStepResult:
    step_id: str
    status: str  # completed, skipped, failed
    output: str


@dataclass
class RoutineExecutionResult:
    routine_id: str
    status: str  # completed, failed
    step_results: list[RoutineStepResult]
    duration_ms: float


BUILTIN_ROUTINE_TEMPLATES: dict[str, tuple[str, list[RoutineStep]]] = {
    "morning_briefing": (
        "Morning time, date, and pending task summary",
        [
            RoutineStep("s1", "get_time"),
            RoutineStep("s2", "get_date", depends_on=("s1",)),
        ],
    ),
    "developer_routine": (
        "Inspect developer workspace status",
        [
            RoutineStep("s1", "list_workspaces"),
        ],
    ),
    "study_routine": (
        "Prepare focused study session",
        [
            RoutineStep("s1", "get_time"),
        ],
    ),
    "focus_routine": (
        "Check focus mode status",
        [
            RoutineStep("s1", "get_time"),
        ],
    ),
    "night_routine": (
        "Evening wrap-up and time check",
        [
            RoutineStep("s1", "get_time"),
        ],
    ),
    "daily_progress_review": (
        "Review daily progress and date",
        [
            RoutineStep("s1", "get_date"),
        ],
    ),
    "system_health_check": (
        "Check system hardware metrics",
        [
            RoutineStep("s1", "proactive_status"),
        ],
    ),
}


class RoutineManager:
    """Manages personalized routines with explicit, hash-bound approvals."""

    def __init__(self) -> None:
        self._routines: dict[str, RoutineDefinition] = {}
        self.paused: bool = False
        self.emergency_stopped: bool = False
        self.history: list[RoutineExecutionResult] = []

    def pause(self) -> None:
        self.paused = True

    def resume(self) -> None:
        if not self.emergency_stopped:
            self.paused = False

    def emergency_stop(self) -> None:
        self.paused = True
        self.emergency_stopped = True
        for r in self._routines.values():
            r.enabled = False

    def create_routine(
        self,
        name: str,
        description: str,
        steps: list[RoutineStep],
        *,
        schedule_text: str | None = None,
    ) -> RoutineDefinition:
        if is_private_session():
            raise ProactiveSecurityError("Cannot create persistent routines during a private session.")
        r = RoutineDefinition(
            routine_id=uuid.uuid4().hex[:12],
            name=name,
            description=description,
            steps=list(steps),
            schedule_text=schedule_text,
            enabled=False,
        )
        r.definition_hash = r.compute_hash()
        self._routines[r.routine_id] = r
        return r

    def create_from_template(self, template_name: str) -> RoutineDefinition:
        if template_name not in BUILTIN_ROUTINE_TEMPLATES:
            raise ValueError(f"Unknown routine template: {template_name}")
        desc, steps = BUILTIN_ROUTINE_TEMPLATES[template_name]
        return self.create_routine(template_name, desc, steps)

    def edit_routine(self, routine_id: str, *, steps: list[RoutineStep] | None = None, name: str | None = None) -> RoutineDefinition:
        r = self._routines.get(routine_id)
        if r is None:
            raise ValueError(f"Routine '{routine_id}' not found.")
        if steps is not None:
            r.steps = list(steps)
        if name is not None:
            r.name = name
        r.definition_hash = r.compute_hash()
        return r

    def delete_routine(self, routine_id: str) -> bool:
        return self._routines.pop(routine_id, None) is not None

    def list_routines(self) -> list[RoutineDefinition]:
        return list(self._routines.values())

    def approve_routine(self, routine_id: str) -> RoutineApproval:
        r = self._routines.get(routine_id)
        if r is None:
            raise ProactiveApprovalError(f"Routine '{routine_id}' not found.")
        return RoutineApproval(
            approval_id=uuid.uuid4().hex[:12],
            routine_id=r.routine_id,
            definition_hash=r.compute_hash(),
            approved=True,
        )

    def execute_routine(
        self,
        routine_id: str,
        handler_map: dict[str, Callable],
        approval: RoutineApproval | None,
        *,
        context: dict[str, bool] | None = None,
    ) -> RoutineExecutionResult:
        if self.paused or self.emergency_stopped:
            raise ProactiveSecurityError("Routine execution is paused or emergency-stopped.")
        r = self._routines.get(routine_id)
        if r is None:
            raise ValueError(f"Routine '{routine_id}' not found.")
        if approval is None or not approval.approved:
            raise ProactiveApprovalError("Missing or unapproved RoutineApproval.")

        with approval._lock:
            if approval.used:
                raise ProactiveApprovalError(f"RoutineApproval {approval.approval_id} already used.")
            if approval.routine_id != r.routine_id or approval.definition_hash != r.compute_hash():
                raise ProactiveApprovalError("Stale or mismatched RoutineApproval.")
            approval.used = True

        t0 = time.perf_counter()
        step_results: list[RoutineStepResult] = []
        completed_ids: set[str] = set()
        overall_status = "completed"
        ctx = context or {}

        for step in r.steps:
            if any(dep not in completed_ids for dep in step.depends_on):
                step_results.append(RoutineStepResult(step.step_id, "failed", "Unmet dependency"))
                overall_status = "failed"
                break
            if step.condition_key and not ctx.get(step.condition_key, False):
                step_results.append(RoutineStepResult(step.step_id, "skipped", f"Condition '{step.condition_key}' false"))
                completed_ids.add(step.step_id)
                continue

            handler = handler_map.get(step.action_name)
            if handler is None:
                step_results.append(RoutineStepResult(step.step_id, "failed", f"Unregistered action '{step.action_name}'"))
                overall_status = "failed"
                break

            attempts = 0
            succeeded = False
            last_err = ""
            while attempts <= step.max_retries:
                try:
                    out = handler(**step.action_args)
                    step_results.append(RoutineStepResult(step.step_id, "completed", str(out)))
                    completed_ids.add(step.step_id)
                    succeeded = True
                    break
                except Exception as exc:
                    last_err = str(exc)
                    attempts += 1
            if not succeeded:
                step_results.append(RoutineStepResult(step.step_id, "failed", last_err))
                overall_status = "failed"
                break

        res = RoutineExecutionResult(
            routine_id=r.routine_id,
            status=overall_status,
            step_results=step_results,
            duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        )
        self.history.append(res)
        return res
