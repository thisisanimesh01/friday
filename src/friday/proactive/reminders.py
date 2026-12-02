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
        if not 1 <= hr <= 12 or not 0 <= mn <= 59:
            return None
        return hr % 12 + (12 if m.group(3) == "pm" else 0), mn
    if m := re.search(r"\b(\d{1,2}):(\d{2})\b", lower):
        hr, mn = int(m.group(1)), int(m.group(2))
        if 0 <= hr <= 23 and 0 <= mn <= 59:
            return hr, mn
    # Hindi/Hinglish "9 baje", "subah 8 baje", "shaam 6 baje", "raat 10 baje"
    if m := re.search(r"\b(?:(subah|shaam|raat|सुबह|शाम|रात)\s+)?(\d{1,2})\s*(?:baje|बजे)(?!\w)", lower):
        hr = int(m.group(2))
        period = m.group(1)
        if period in ("shaam", "raat", "शाम", "रात") and hr < 12:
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

    def ambiguous(prompt: str) -> ScheduleParseResult:
        return ScheduleParseResult(cleaned, None, tz_name, recurrence, True, prompt)

    # 1. Explicit ISO date-time: YYYY-MM-DD HH:MM
    if m := re.search(r"\b(\d{4}-\d{2}-\d{2})[T\s](\d{2}:\d{2})\b", cleaned):
        try:
            dt = datetime.fromisoformat(f"{m.group(1)}T{m.group(2)}:00").replace(tzinfo=tz)
        except ValueError:
            return ambiguous("That date or time is invalid. Please provide a valid date and time.")
        if dt <= ref:
            return ambiguous("That date and time have passed. Please provide a future date and time.")
        return ScheduleParseResult(
            message=cleaned,
            run_at_iso=dt.isoformat(),
            timezone_name=tz_name,
            recurrence=recurrence,
        )

    # 2. Relative: "in N minutes/hours/days" or "N minute/ghante/din baad"
    if m := re.search(r"\bin\s+(\d{1,6})\s*(minutes?|mins?|hours?|hrs?|days?)\b", lower):
        val = int(m.group(1))
        if val == 0:
            return ambiguous("Please provide a delay greater than zero.")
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

    if m := re.search(r"\b(\d{1,6})\s*(minute|min|मिनट|ghante|ghanta|घंटे|घंटा|din|दिन)\s+(?:baad|बाद)(?!\w)", lower):
        val = int(m.group(1))
        if val == 0:
            return ambiguous("Please provide a delay greater than zero.")
        unit = m.group(2)
        delta = (
            timedelta(minutes=val)
            if unit.startswith("min") or unit == "मिनट"
            else timedelta(hours=val)
            if unit.startswith("ghant") or unit in {"घंटे", "घंटा"}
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
    if re.search(r"\b(?:tomorrow|kal|कल)\b", lower):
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

    if re.search(r"\b(?:today|aaj|आज)\b", lower) and tod is not None:
        target = ref.replace(hour=tod[0], minute=tod[1], second=0, microsecond=0)
        if target <= ref:
            return ambiguous("That time has passed today. What future time should I use?")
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
        timezone_name=tz_name,
        recurrence=recurrence,
        ambiguous=True,
        clarification_prompt="Could you specify an exact date or time (e.g., 'in 15 minutes' or 'tomorrow at 9am')?",
    )


def _next_occurrence(
    current_iso: str, recurrence: Recurrence, tz_name: str,
    *, after: datetime, month_day: int | None = None,
) -> str | None:
    if recurrence == Recurrence.NONE:
        return None
    tz = ZoneInfo(tz_name)
    dt = _parse_iso(current_iso, tz_name).astimezone(tz)
    local_now = after.astimezone(tz)
    if recurrence in (Recurrence.DAILY, Recurrence.WEEKLY):
        step = 1 if recurrence == Recurrence.DAILY else 7
        elapsed_days = (local_now.date() - dt.date()).days
        candidate = dt + timedelta(days=step * max(1, elapsed_days // step))
        if candidate <= local_now:
            candidate += timedelta(days=step)
        return candidate.isoformat()
    if recurrence == Recurrence.MONTHLY:
        start_month = dt.year * 12 + dt.month - 1
        current_month = local_now.year * 12 + local_now.month - 1
        month_index = max(start_month + 1, current_month)
        year, month_zero = divmod(month_index, 12)
        month = month_zero + 1
        anchor = month_day or dt.day
        candidate = dt.replace(year=year, month=month, day=min(anchor, calendar.monthrange(year, month)[1]))
        if candidate <= local_now:
            year, month_zero = divmod(month_index + 1, 12)
            month = month_zero + 1
            candidate = dt.replace(year=year, month=month, day=min(anchor, calendar.monthrange(year, month)[1]))
        return candidate.isoformat()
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
        month_day = None
        if proposal.recurrence == Recurrence.MONTHLY:
            month_day = _parse_iso(proposal.run_at_iso, proposal.timezone_name).astimezone(
                ZoneInfo(proposal.timezone_name)
            ).day
        task = self.manager.schedule_task(
            name=proposal.message[:80],
            action_name="deliver_reminder",
            action_args={
                "message": proposal.message,
                "recurrence": proposal.recurrence.value,
                "category": proposal.category,
                "month_day": month_day,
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
        if minutes <= 0:
            raise ValueError("Snooze duration must be greater than zero.")
        existing = self.manager.store.get_task(task_id)
        if existing is None or existing.action_name != "deliver_reminder" or existing.status != TaskStatus.PENDING:
            raise ValueError("Only a pending reminder can be snoozed.")
        new_dt = self.manager._clock() + timedelta(minutes=minutes)
        task = self.manager.reschedule_task(task_id, new_dt.isoformat(), timezone_name=existing.trigger.timezone_name)
        self.manager.approve_task(task.task_id)
        return task

    def complete_reminder(self, task_id: str) -> bool:
        task = self.manager.store.get_task(task_id)
        if task is None or task.action_name != "deliver_reminder" or task.status != TaskStatus.PENDING:
            return False
        task.status = TaskStatus.COMPLETED
        task.updated_at_iso = self.manager._clock().isoformat()
        self.manager.store.save_task(task)
        return True

    def list_summary(self, scope: str = "upcoming") -> list[ProactiveTask]:
        now = self.manager._clock()
        tasks = [task for task in self.manager.store.list_tasks(status=TaskStatus.PENDING)
                 if task.action_name == "deliver_reminder"]
        if scope == "overdue":
            return [
                t
                for t in tasks
                if t.trigger.run_at_iso and _parse_iso(t.trigger.run_at_iso, t.trigger.timezone_name) < now
            ]
        if scope in ("today", "tomorrow"):
            matching = []
            day_offset = timedelta(days=scope == "tomorrow")
            for task in tasks:
                if task.trigger.run_at_iso:
                    tz = ZoneInfo(task.trigger.timezone_name)
                    due = _parse_iso(task.trigger.run_at_iso, task.trigger.timezone_name).astimezone(tz)
                    if due.date() == now.astimezone(tz).date() + day_offset:
                        matching.append(task)
            return matching
        return tasks

    def deliver_due_reminders(self, *, speak: bool = False) -> list[str]:
        delivered: list[str] = []

        def _deliver(
            message: str, recurrence: str = "none", category: str = "general", month_day: int | None = None,
        ) -> str:
            delivered.append(f"[{category}] {message}")
            if speak:
                try:
                    from friday.audio.tts import TTSEngine

                    TTSEngine().speak(f"Reminder: {message}")
                except Exception:
                    pass
            return f"Delivered: {message}"

        records = self.manager.run_due_tasks({"deliver_reminder": _deliver}, action_names={"deliver_reminder"})
        for rec in records:
            task = self.manager.store.get_task(rec.task_id)
            if task and rec.status == TaskStatus.COMPLETED:
                rec_val = Recurrence(task.action_args.get("recurrence", "none"))
                if rec_val != Recurrence.NONE and task.trigger.run_at_iso:
                    nxt = _next_occurrence(
                        task.trigger.run_at_iso, rec_val, task.trigger.timezone_name,
                        after=self.manager._clock(), month_day=task.action_args.get("month_day"),
                    )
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
