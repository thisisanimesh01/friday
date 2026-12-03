"""Contextual awareness and advisory-only intelligent suggestions for Phase 10.3."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import timedelta
from zoneinfo import ZoneInfo

from friday.memory.memory_manager import is_memory_enabled, is_private_session
from friday.proactive.manager import ProactiveManager, _parse_iso
from friday.proactive.models import ProactiveSecurityError, TaskStatus
from friday.proactive.reminders import ReminderService, detect_local_timezone
from friday.workspace.security import sanitize_untrusted_content


@dataclass(frozen=True)
class Suggestion:
    """Advisory-only contextual suggestion (never auto-executed)."""

    suggestion_id: str
    category: str
    title: str
    detail: str
    relevance: float
    urgency: float
    confidence: float
    score: float
    expires_at_iso: str
    advisory_only: bool = True


class ContextEngine:
    """Event-driven contextual awareness engine (disabled by default)."""

    def __init__(self, *, cooldown_seconds: float = 300.0, timezone_name: str | None = None) -> None:
        self.enabled: bool = False
        self.cooldown_seconds = cooldown_seconds
        self.quiet_hours: tuple[int, int] | None = None
        self.timezone = ZoneInfo(timezone_name or detect_local_timezone())
        self._dismissed: set[str] = set()
        self._last_emitted: dict[str, float] = {}
        self.feedback_log: dict[str, bool] = {}

    def enable(self) -> None:
        self.enabled = True

    def disable(self) -> None:
        self.enabled = False

    def set_quiet_hours(self, start_hour: int, end_hour: int) -> None:
        self.quiet_hours = (start_hour % 24, end_hour % 24)

    def _in_quiet_hours(self, hour: int) -> bool:
        if self.quiet_hours is None:
            return False
        start, end = self.quiet_hours
        if start <= end:
            return start <= hour < end
        return hour >= start or hour < end

    def dismiss(self, suggestion_id: str) -> None:
        self._dismissed.add(suggestion_id)

    def record_feedback(self, suggestion_id: str, *, useful: bool) -> None:
        self.feedback_log[suggestion_id] = useful
        if not useful:
            self._dismissed.add(suggestion_id)

    def _make_id(self, category: str, title: str) -> str:
        return hashlib.sha256(f"{category}:{title}".encode("utf-8")).hexdigest()[:12]

    def evaluate_context(
        self,
        manager: ProactiveManager,
        *,
        reminder_service: ReminderService | None = None,
        authorized_projects: list[str] | None = None,
        recent_topics: list[str] | None = None,
    ) -> list[Suggestion]:
        """Generate ranked, advisory-only suggestions from authorized context."""
        if not self.enabled:
            raise ProactiveSecurityError("Contextual suggestions are disabled. Enable explicitly first.")
        if is_private_session() or not is_memory_enabled():
            return []

        now = manager._clock()
        if self._in_quiet_hours(now.astimezone(self.timezone).hour):
            return []

        now_ts = now.timestamp()
        expires_iso = (now + timedelta(hours=1)).isoformat()
        candidates: list[Suggestion] = []

        source = reminder_service.manager if reminder_service else manager
        for t in source.store.list_tasks(status=TaskStatus.PENDING):
            if not t.trigger.run_at_iso or _parse_iso(t.trigger.run_at_iso, t.trigger.timezone_name) >= now:
                continue
            name = sanitize_untrusted_content(t.name, 80)
            sid = self._make_id("overdue_task", t.task_id)
            candidates.append(
                Suggestion(
                    suggestion_id=sid,
                    category="overdue_task",
                    title=f"Overdue: {name}",
                    detail=f"Task '{name}' was scheduled for {t.trigger.run_at_iso}.",
                    relevance=0.95,
                    urgency=0.95,
                    confidence=1.0,
                    score=0.96,
                    expires_at_iso=expires_iso,
                )
            )

        # Schedule conflict detection (two pending TIME tasks within 15 minutes)
        pending_time = [
            t
            for t in manager.store.list_tasks(status=TaskStatus.PENDING)
            if t.trigger.run_at_iso
        ]
        parsed_times = sorted(
            ((_parse_iso(t.trigger.run_at_iso or "", t.trigger.timezone_name), t) for t in pending_time),
            key=lambda x: x[0],
        )
        for i in range(len(parsed_times) - 1):
            dt1, t1 = parsed_times[i]
            dt2, t2 = parsed_times[i + 1]
            if abs((dt2 - dt1).total_seconds()) <= 900:
                name1 = sanitize_untrusted_content(t1.name, 80)
                name2 = sanitize_untrusted_content(t2.name, 80)
                title = f"Schedule conflict: {name1} & {name2}"
                sid = self._make_id("schedule_conflict", f"{t1.task_id}:{t2.task_id}")
                candidates.append(
                    Suggestion(
                        suggestion_id=sid,
                        category="schedule_conflict",
                        title=sanitize_untrusted_content(title, 80),
                        detail=f"'{name1}' and '{name2}' are within 15 minutes of each other.",
                        relevance=0.9,
                        urgency=0.9,
                        confidence=0.95,
                        score=0.91,
                        expires_at_iso=expires_iso,
                    )
                )

        # Authorized developer project continuation
        for proj in (authorized_projects or [])[:3]:
            safe_proj = sanitize_untrusted_content(proj, 80)
            sid = self._make_id("project_continuation", safe_proj)
            candidates.append(
                Suggestion(
                    suggestion_id=sid,
                    category="project_continuation",
                    title=f"Continue project: {safe_proj}",
                    detail=f"You have an authorized developer workspace at '{safe_proj}'.",
                    relevance=0.7,
                    urgency=0.4,
                    confidence=0.85,
                    score=0.65,
                    expires_at_iso=expires_iso,
                )
            )

        # Conversation continuation
        for topic in (recent_topics or [])[:3]:
            safe_topic = sanitize_untrusted_content(topic, 80)
            sid = self._make_id("conversation_continuation", safe_topic)
            candidates.append(
                Suggestion(
                    suggestion_id=sid,
                    category="conversation_continuation",
                    title=f"Resume topic: {safe_topic}",
                    detail=f"Would you like to continue discussing '{safe_topic}'?",
                    relevance=0.6,
                    urgency=0.3,
                    confidence=0.8,
                    score=0.55,
                    expires_at_iso=expires_iso,
                )
            )

        # Filter dismissed & cooldown-active duplicates
        filtered: list[Suggestion] = []
        for s in candidates:
            if s.suggestion_id in self._dismissed:
                continue
            last_ts = self._last_emitted.get(s.suggestion_id)
            if last_ts is not None and (now_ts - last_ts) < self.cooldown_seconds:
                continue
            self._last_emitted[s.suggestion_id] = now_ts
            filtered.append(s)

        filtered.sort(key=lambda x: x.score, reverse=True)
        return filtered
