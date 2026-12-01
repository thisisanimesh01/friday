"""Natural-language reminders, recurrence, and task management for Phase 10.2."""

from __future__ import annotations

import calendar
import enum
import os
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from friday.memory.memory_manager import is_private_session
from friday.proactive.manager import ProactiveManager, _parse_iso
from friday.proactive.models import (
    ProactiveSecurityError,
    ProactiveTask,
    TaskPriority,
    TaskStatus,
    TriggerSpec,
    TriggerType,
)


class Recurrence(str, enum.Enum):
    NONE = "none"
    DAILY = "daily"
    WEEKLY = "weekly"
    MONTHLY = "monthly"


@dataclass(frozen=True)
class ScheduleParseResult:
    """Result of deterministic EN/HI/Hinglish date/time & recurrence parsing."""

    message: str
    run_at_iso: str | None
    timezone_name: str
    recurrence: Recurrence
    ambiguous: bool = False
    clarification_prompt: str | None = None


@dataclass(frozen=True)
class ReminderProposal:
    """Previewable reminder proposal requiring explicit user confirmation."""

    message: str
    run_at_iso: str
    timezone_name: str
    recurrence: Recurrence
    priority: TaskPriority
    category: str


def _detect_recurrence(lower: str) -> Recurrence:
    if any(k in lower for k in ("every day", "daily", "roz", "har din", "रोज")):
        return Recurrence.DAILY
    if any(k in lower for k in ("every week", "weekly", "har hafte", "हर हफ्ते")):
        return Recurrence.WEEKLY
    if any(k in lower for k in ("every month", "monthly", "har mahine", "हर महीने")):
        return Recurrence.MONTHLY
    return Recurrence.NONE


def _extract_time_of_day(lower: str) -> tuple[int, int] | None:
    # 24h or 12h with am/pm: "9:30 pm", "18:30", "9am"
    if m := re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b", lower):
        hr = int(m.group(1))
        mn = int(m.group(2) or 0)
        if m.group(3) == "pm" and hr < 12:
            hr += 12
        elif m.group(3) == "am" and hr == 12:
            hr = 0
        if 0 <= hr <= 23 and 0 <= mn <= 59:
            return hr, mn
    if m := re.search(r"\b(\d{1,2}):(\d{2})\b", lower):
        hr, mn = int(m.group(1)), int(m.group(2))
        if 0 <= hr <= 23 and 0 <= mn <= 59:
            return hr, mn
    # Hindi/Hinglish "9 baje", "subah 8 baje", "shaam 6 baje", "raat 10 baje"
    if m := re.search(r"\b(?:(subah|shaam|raat)\s+)?(\d{1,2})\s*baje\b", lower):
        hr = int(m.group(2))
        period = m.group(1)
        if period in ("shaam", "raat") and hr < 12:
            hr += 12
        if 0 <= hr <= 23:
            return hr, 0
    return None


def detect_local_timezone() -> str:
    """Detect the system's local IANA timezone (e.g., 'Asia/Kolkata'), falling back to 'UTC'."""
    env_tz = os.getenv("TZ")
    if env_tz:
        try:
            ZoneInfo(env_tz)
            return env_tz
        except Exception:
            pass
    localtime = Path("/etc/localtime")
    if localtime.is_symlink():
        try:
            target = str(localtime.resolve())
            if "zoneinfo/" in target:
                candidate = target.split("zoneinfo/", 1)[1]
                ZoneInfo(candidate)
                return candidate
        except Exception:
            pass
    return "UTC"


def parse_schedule_text(
    text: str,
    *,
    now: datetime | None = None,
    timezone_name: str | None = None,
) -> ScheduleParseResult:
    """Deterministically parse EN/HI/Hinglish reminder text; flag ambiguous schedules."""
    tz_name = timezone_name or detect_local_timezone()
    tz = ZoneInfo(tz_name)
    ref = (now or datetime.now(timezone.utc)).astimezone(tz)
    cleaned = text.strip()
    lower = cleaned.lower()
    recurrence = _detect_recurrence(lower)

    # 1. Explicit ISO date-time: YYYY-MM-DD HH:MM
    if m := re.search(r"\b(\d{4}-\d{2}-\d{2})[T\s](\d{2}:\d{2})\b", cleaned):
        dt = datetime.fromisoformat(f"{m.group(1)}T{m.group(2)}:00").replace(tzinfo=tz)
        return ScheduleParseResult(
            message=cleaned,
            run_at_iso=dt.isoformat(),
            timezone_name=tz_name,
            recurrence=recurrence,
        )

    # 2. Relative: "in N minutes/hours/days" or "N minute/ghante/din baad"
    if m := re.search(r"\bin\s+(\d+)\s*(minute|min|minutes|hour|hr|hours|day|days)\b", lower):
        val = int(m.group(1))
        unit = m.group(2)
        delta = (
            timedelta(minutes=val)
            if unit.startswith("min")
            else timedelta(hours=val)
            if unit.startswith("h")
            else timedelta(days=val)
        )
        return ScheduleParseResult(
            message=cleaned,
            run_at_iso=(ref + delta).isoformat(),
            timezone_name=tz_name,
            recurrence=recurrence,
        )

    if m := re.search(r"\b(\d+)\s*(minute|min|ghante|ghanta|din)\s+baad\b", lower):
        val = int(m.group(1))
        unit = m.group(2)
        delta = (
            timedelta(minutes=val)
            if unit.startswith("min")
            else timedelta(hours=val)
            if unit.startswith("ghant")
            else timedelta(days=val)
        )
        return ScheduleParseResult(
            message=cleaned,
            run_at_iso=(ref + delta).isoformat(),
            timezone_name=tz_name,
            recurrence=recurrence,
        )

    # 3. Day keywords ("tomorrow"/"kal", "today"/"aaj") + explicit time
    tod = _extract_time_of_day(lower)
    if any(w in lower for w in ("tomorrow", "kal", "कल")):
        if tod is None:
            return ScheduleParseResult(
                message=cleaned,
                run_at_iso=None,
                timezone_name=tz_name,
                recurrence=recurrence,
                ambiguous=True,
                clarification_prompt="What time tomorrow would you like this reminder?",
            )
        target = (ref + timedelta(days=1)).replace(hour=tod[0], minute=tod[1], second=0, microsecond=0)
        return ScheduleParseResult(
            message=cleaned,
            run_at_iso=target.isoformat(),
            timezone_name=tz_name,
            recurrence=recurrence,
        )

    if any(w in lower for w in ("today", "aaj", "आज")) and tod is not None:
        target = ref.replace(hour=tod[0], minute=tod[1], second=0, microsecond=0)
        return ScheduleParseResult(
            message=cleaned,
            run_at_iso=target.isoformat(),
            timezone_name=tz_name,
            recurrence=recurrence,
        )

    if tod is not None:
        target = ref.replace(hour=tod[0], minute=tod[1], second=0, microsecond=0)
        if target <= ref:
            target += timedelta(days=1)
        return ScheduleParseResult(
            message=cleaned,
            run_at_iso=target.isoformat(),
            timezone_name=tz_name,
            recurrence=recurrence,
        )

    return ScheduleParseResult(
        message=cleaned,
        run_at_iso=None,
        timezone_name=timezone_name,
        recurrence=recurrence,
        ambiguous=True,
        clarification_prompt="Could you specify an exact date or time (e.g., 'in 15 minutes' or 'tomorrow at 9am')?",
    )


def _next_occurrence(current_iso: str, recurrence: Recurrence, tz_name: str) -> str | None:
    if recurrence == Recurrence.NONE:
        return None
    dt = _parse_iso(current_iso, tz_name).astimezone(ZoneInfo(tz_name))
    if recurrence == Recurrence.DAILY:
        return (dt + timedelta(days=1)).isoformat()
    if recurrence == Recurrence.WEEKLY:
        return (dt + timedelta(weeks=1)).isoformat()
    if recurrence == Recurrence.MONTHLY:
        month = dt.month + 1
        year = dt.year + (1 if month > 12 else 0)
        month = 1 if month > 12 else month
        day = min(dt.day, calendar.monthrange(year, month)[1])
        return dt.replace(year=year, month=month, day=day).isoformat()
    return None


class ReminderService:
    """High-level reminder & task management service built on ProactiveManager."""

    def __init__(self, manager: ProactiveManager) -> None:
        self.manager = manager

    def propose_reminder(
        self,
        text: str,
        *,
        timezone_name: str | None = None,
        priority: TaskPriority = TaskPriority.NORMAL,
        category: str = "general",
    ) -> ReminderProposal | ScheduleParseResult:
        if is_private_session():
            raise ProactiveSecurityError("Cannot persist reminders during an active private session.")
        parsed = parse_schedule_text(text, now=self.manager._clock(), timezone_name=timezone_name)
        if parsed.ambiguous or parsed.run_at_iso is None:
            return parsed
        return ReminderProposal(
            message=parsed.message,
            run_at_iso=parsed.run_at_iso,
            timezone_name=parsed.timezone_name,
            recurrence=parsed.recurrence,
            priority=priority,
            category=category,
        )

    def confirm_reminder(self, proposal: ReminderProposal) -> ProactiveTask:
        if is_private_session():
            raise ProactiveSecurityError("Cannot persist reminders during an active private session.")
        task = self.manager.schedule_task(
            name=proposal.message[:80],
            action_name="deliver_reminder",
            action_args={
                "message": proposal.message,
                "recurrence": proposal.recurrence.value,
                "category": proposal.category,
            },
            trigger=TriggerSpec(
                trigger_type=TriggerType.TIME,
                run_at_iso=proposal.run_at_iso,
                timezone_name=proposal.timezone_name,
            ),
            priority=proposal.priority,
        )
        self.manager.approve_task(task.task_id)
        return task

    def snooze_reminder(self, task_id: str, minutes: int = 10) -> ProactiveTask:
        new_dt = self.manager._clock() + timedelta(minutes=minutes)
        task = self.manager.reschedule_task(task_id, new_dt.isoformat(), timezone_name="UTC")
        self.manager.approve_task(task.task_id)
        return task

    def complete_reminder(self, task_id: str) -> bool:
        task = self.manager.store.get_task(task_id)
        if task is None:
            return False
        task.status = TaskStatus.COMPLETED
        task.updated_at_iso = self.manager._clock().isoformat()
        self.manager.store.save_task(task)
        return True

    def list_summary(self, scope: str = "upcoming") -> list[ProactiveTask]:
        now = self.manager._clock()
        tasks = self.manager.store.list_tasks(status=TaskStatus.PENDING)
        if scope == "overdue":
            return [
                t
                for t in tasks
                if t.trigger.run_at_iso and _parse_iso(t.trigger.run_at_iso, t.trigger.timezone_name) < now
            ]
        if scope == "today":
            return [
                t
                for t in tasks
                if t.trigger.run_at_iso and _parse_iso(t.trigger.run_at_iso, t.trigger.timezone_name).date() == now.date()
            ]
        if scope == "tomorrow":
            tmrw = (now + timedelta(days=1)).date()
            return [
                t
                for t in tasks
                if t.trigger.run_at_iso and _parse_iso(t.trigger.run_at_iso, t.trigger.timezone_name).date() == tmrw
            ]
        return tasks

    def deliver_due_reminders(self, *, speak: bool = False) -> list[str]:
        delivered: list[str] = []

        def _deliver(message: str, recurrence: str = "none", category: str = "general") -> str:
            delivered.append(f"[{category}] {message}")
            if speak:
                try:
                    from friday.audio.tts import TTSEngine

                    TTSEngine().speak(f"Reminder: {message}")
                except Exception:
                    pass
            return f"Delivered: {message}"

        records = self.manager.run_due_tasks({"deliver_reminder": _deliver})
        for rec in records:
            task = self.manager.store.get_task(rec.task_id)
            if task and rec.status == TaskStatus.COMPLETED:
                rec_val = Recurrence(task.action_args.get("recurrence", "none"))
                if rec_val != Recurrence.NONE and task.trigger.run_at_iso:
                    nxt = _next_occurrence(task.trigger.run_at_iso, rec_val, task.trigger.timezone_name)
                    if nxt:
                        new_t = self.manager.schedule_task(
                            name=task.name,
                            action_name="deliver_reminder",
                            action_args=task.action_args,
                            trigger=TriggerSpec(
                                trigger_type=TriggerType.TIME,
                                run_at_iso=nxt,
                                timezone_name=task.trigger.timezone_name,
                            ),
                            priority=task.priority,
                        )
                        self.manager.approve_task(new_t.task_id)
        return delivered
