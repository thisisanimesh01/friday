"""Proactive intelligence foundation package (Phase 10.1)."""

from friday.proactive.context_engine import ContextEngine, Suggestion
from friday.proactive.manager import ProactiveManager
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
from friday.proactive.reminders import (
    Recurrence,
    ReminderProposal,
    ReminderService,
    ScheduleParseResult,
    detect_local_timezone,
    parse_schedule_text,
)
from friday.proactive.routines import (
    BUILTIN_ROUTINE_TEMPLATES,
    RoutineApproval,
    RoutineDefinition,
    RoutineExecutionResult,
    RoutineManager,
    RoutineStep,
    RoutineStepResult,
)
from friday.proactive.store import ProactiveTaskStore

__all__ = [
    "BUILTIN_ROUTINE_TEMPLATES",
    "ContextEngine",
    "ProactiveApprovalError",
    "ProactiveManager",
    "ProactiveSecurityError",
    "ProactiveTask",
    "ProactiveTaskStore",
    "Recurrence",
    "ReminderProposal",
    "ReminderService",
    "RoutineApproval",
    "RoutineDefinition",
    "RoutineExecutionResult",
    "RoutineManager",
    "RoutineStep",
    "RoutineStepResult",
    "ScheduleParseResult",
    "Suggestion",
    "TaskApproval",
    "TaskExecutionRecord",
    "TaskPriority",
    "TaskStatus",
    "TriggerSpec",
    "TriggerType",
    "detect_local_timezone",
    "parse_schedule_text",
]
