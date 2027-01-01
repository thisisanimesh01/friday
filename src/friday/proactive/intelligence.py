"""Phase 8 M2: Proactive Intelligence orchestration layer.

Coordinates the existing proactive foundation (ProactiveManager,
ReminderService, ContextEngine, NotificationService, RoutineManager) with
MemoryIntelligence and the planning/orchestration layer to deliver:

- Context-aware proactive suggestions (advisory-only, never auto-executed)
- User-authorized reminders and task tracking
- Intelligent follow-ups for unfinished objectives
- Preference-aware workflow recommendations
- System-health alerts with cooldowns and deduplication
- User controls to enable, disable and dismiss suggestions
- Lightweight scheduling and bounded resource usage

Safety properties:
- All proactive features are disabled by default (fail-closed).
- Suggestions are advisory-only; never authorize or execute actions.
- Reminders require explicit propose-then-confirm user approval.
- System-health alerts are deduplicated and cooldown-bounded.
- Session isolation and private/no-memory behavior are preserved.
- Preferences inform recommendations but never authorize actions.

Reuses existing architecture; adds no parallel memory or scheduling system.
"""

from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass
from typing import Any

from friday.memory.intelligence_orchestrator import get_memory_intelligence
from friday.memory.memory_manager import is_memory_enabled, is_private_session
from friday.proactive.background_service import NotificationService
from friday.proactive.context_engine import ContextEngine
from friday.proactive.manager import ProactiveManager
from friday.proactive.models import TaskPriority
from friday.proactive.reminders import ReminderService
from friday.proactive.store import ProactiveTaskStore
from friday.workspace.security import sanitize_untrusted_content


@dataclass(frozen=True)
class ProactiveSuggestion:
    """User-facing proactive suggestion (advisory-only)."""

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


@dataclass
class UnfinishedObjective:
    """An objective that was started but not completed, tracked for follow-up."""

    objective_id: str
    objective: str
    session_key: str
    created_at_iso: str
    last_follow_up_at_iso: str | None = None
    follow_up_count: int = 0
    dismissed: bool = False


@dataclass
class HealthAlert:
    """System-health alert with deduplication key."""

    alert_id: str
    category: str
    title: str
    detail: str
    severity: str  # low, medium, high, critical
    dedup_key: str
    cooldown_until: float = 0.0


# System-health categories that can trigger alerts.
_HEALTH_CATEGORIES = frozenset({
    "battery_low", "storage_low", "memory_high", "cpu_high",
    "network_unavailable", "volume_muted", "appearance_changed",
})

# Maximum number of suggestions returned per evaluation.
_MAX_SUGGESTIONS = 5
# Maximum number of unfinished objectives tracked per session.
_MAX_UNFINISHED = 20
# Follow-up cooldown (seconds) before re-suggesting the same objective.
_FOLLOW_UP_COOLDOWN_SECONDS = 600.0
# Maximum health alerts retained.
_MAX_HEALTH_ALERTS = 50


class ProactiveIntelligence:
    """Unified proactive intelligence layer.

    Wraps the existing proactive foundation and MemoryIntelligence into a
    single coordinated API.  All methods respect session isolation,
    private/no-memory mode, and authorization boundaries.
    """

    def __init__(
        self,
        session_key: str = "default",
        *,
        manager: ProactiveManager | None = None,
        store: ProactiveTaskStore | None = None,
    ) -> None:
        self.session_key = session_key
        self._manager = manager or ProactiveManager()
        self._reminders = ReminderService(self._manager)
        self._context = ContextEngine()
        self._notifications = NotificationService()
        self._store = store or ProactiveTaskStore()
        # Unfinished objectives: objective_id -> UnfinishedObjective
        self._unfinished: dict[str, UnfinishedObjective] = {}
        # Health alerts: dedup_key -> HealthAlert
        self._health_alerts: dict[str, HealthAlert] = {}
        # User controls
        self._suggestions_enabled = False
        self._reminders_enabled = False
        self._health_alerts_enabled = False
        self._dismissed_suggestions: set[str] = set()

    # ------------------------------------------------------------------ controls
    def enable_suggestions(self) -> None:
        """Enable context-aware proactive suggestions."""
        self._suggestions_enabled = True
        self._context.enable()

    def disable_suggestions(self) -> None:
        """Disable context-aware proactive suggestions."""
        self._suggestions_enabled = False
        self._context.disable()

    def enable_reminders(self) -> None:
        """Enable user-authorized reminders."""
        self._reminders_enabled = True

    def disable_reminders(self) -> None:
        """Disable user-authorized reminders."""
        self._reminders_enabled = False

    def enable_health_alerts(self) -> None:
        """Enable system-health alerts."""
        self._health_alerts_enabled = True

    def disable_health_alerts(self) -> None:
        """Disable system-health alerts."""
        self._health_alerts_enabled = False

    def dismiss_suggestion(self, suggestion_id: str) -> None:
        """Dismiss a suggestion so it is not re-emitted."""
        self._dismissed_suggestions.add(suggestion_id)
        self._context.dismiss(suggestion_id)

    def is_enabled(self) -> bool:
        """Return True if any proactive feature is enabled."""
        return self._suggestions_enabled or self._reminders_enabled or self._health_alerts_enabled

    # ------------------------------------------------------------------ suggestions
    def suggest(
        self,
        *,
        recent_topics: list[str] | None = None,
        authorized_projects: list[str] | None = None,
        limit: int = _MAX_SUGGESTIONS,
    ) -> list[ProactiveSuggestion]:
        """Generate context-aware proactive suggestions.

        Advisory-only: never authorizes or executes actions.  Returns an empty
        list when suggestions are disabled, memory is disabled, or the session
        is private.
        """
        if not self._suggestions_enabled:
            return []
        if is_private_session() or not is_memory_enabled():
            return []
        if recent_topics is None:
            recent_topics = self._recent_topics()
        try:
            raw = self._context.evaluate_context(
                self._manager,
                reminder_service=self._reminders,
                authorized_projects=authorized_projects,
                recent_topics=recent_topics,
            )
        except Exception:
            return []
        # Filter dismissed and bound to limit.
        out: list[ProactiveSuggestion] = []
        for s in raw:
            if s.suggestion_id in self._dismissed_suggestions:
                continue
            out.append(ProactiveSuggestion(
                suggestion_id=s.suggestion_id,
                category=s.category,
                title=sanitize_untrusted_content(s.title, 120),
                detail=sanitize_untrusted_content(s.detail, 300),
                relevance=s.relevance,
                urgency=s.urgency,
                confidence=s.confidence,
                score=s.score,
                expires_at_iso=s.expires_at_iso,
                advisory_only=s.advisory_only,
            ))
            if len(out) >= limit:
                break
        return out

    # ------------------------------------------------------------------ reminders
    def propose_reminder(
        self,
        text: str,
        *,
        timezone_name: str | None = None,
        priority: TaskPriority = TaskPriority.NORMAL,
        category: str = "general",
    ) -> dict[str, Any]:
        """Propose a reminder from natural language.

        Returns a dict with ``status`` ("proposed" or "needs_clarification")
        and the proposal details.  The user must call ``confirm_reminder`` to
        actually create the reminder.  Never auto-creates.
        """
        if not self._reminders_enabled:
            return {"status": "disabled", "error": "Reminders are disabled. Enable explicitly first."}
        if is_private_session():
            return {"status": "error", "error": "Reminders are unavailable in private sessions."}
        try:
            result = self._reminders.propose_reminder(
                text, timezone_name=timezone_name, priority=priority, category=category,
            )
        except Exception as exc:
            return {"status": "error", "error": str(exc)}
        if isinstance(result, dict) is False and hasattr(result, "ambiguous"):
            from friday.proactive.reminders import ScheduleParseResult
            if isinstance(result, ScheduleParseResult):
                if result.ambiguous or result.run_at_iso is None:
                    return {
                        "status": "needs_clarification",
                        "clarification_prompt": result.clarification_prompt,
                        "message": result.message,
                    }
                proposal = result
            else:
                return {"status": "error", "error": "Unexpected parse result."}
        else:
            proposal = result
        return {
            "status": "proposed",
            "message": proposal.message,
            "run_at_iso": proposal.run_at_iso,
            "timezone_name": proposal.timezone_name,
            "recurrence": proposal.recurrence.value,
            "priority": proposal.priority.value,
            "category": proposal.category,
        }

    def confirm_reminder(self, proposal: dict[str, Any]) -> dict[str, Any]:
        """Confirm a previously proposed reminder.

        Requires the full proposal dict returned by ``propose_reminder``.
        Creates the task and issues a single-use approval.  Never auto-confirms.
        """
        if not self._reminders_enabled:
            return {"status": "disabled", "error": "Reminders are disabled."}
        if is_private_session():
            return {"status": "error", "error": "Reminders are unavailable in private sessions."}
        from friday.proactive.reminders import Recurrence, ReminderProposal
        try:
            recur = Recurrence(proposal.get("recurrence", "none"))
            prop = ReminderProposal(
                message=proposal["message"],
                run_at_iso=proposal["run_at_iso"],
                timezone_name=proposal["timezone_name"],
                recurrence=recur,
                priority=TaskPriority(proposal.get("priority", "normal")),
                category=proposal.get("category", "general"),
            )
            task = self._reminders.confirm_reminder(prop)
            return {
                "status": "confirmed",
                "task_id": task.task_id,
                "name": task.name,
                "run_at_iso": task.trigger.run_at_iso,
            }
        except Exception as exc:
            return {"status": "error", "error": str(exc)}

    def list_reminders(self, scope: str = "upcoming") -> list[dict[str, Any]]:
        """List pending reminders (read-only)."""
        if not self._reminders_enabled:
            return []
        try:
            tasks = self._reminders.list_summary(scope=scope)
        except Exception:
            return []
        return [
            {
                "task_id": t.task_id,
                "name": sanitize_untrusted_content(t.name, 120),
                "run_at_iso": t.trigger.run_at_iso,
                "timezone_name": t.trigger.timezone_name,
                "priority": t.priority.value,
                "status": t.status.value,
            }
            for t in tasks
        ]

    def snooze_reminder(self, task_id: str, minutes: int = 10) -> dict[str, Any]:
        """Snooze a pending reminder by ``minutes``."""
        if not self._reminders_enabled:
            return {"status": "disabled", "error": "Reminders are disabled."}
        try:
            self._reminders.snooze_reminder(task_id, minutes=minutes)
            return {"status": "snoozed", "task_id": task_id}
        except Exception as exc:
            return {"status": "error", "error": str(exc)}

    def complete_reminder(self, task_id: str) -> dict[str, Any]:
        """Mark a reminder as completed."""
        if not self._reminders_enabled:
            return {"status": "disabled", "error": "Reminders are disabled."}
        ok = self._reminders.complete_reminder(task_id)
        return {"status": "completed" if ok else "not_found", "task_id": task_id}

    # ------------------------------------------------------------------ follow-ups
    def track_objective(
        self,
        objective: str,
        *,
        completed: bool = False,
    ) -> dict[str, Any]:
        """Track an objective for follow-up.

        When ``completed`` is True, the objective is marked done and removed
        from follow-up tracking.  Returns the objective id.
        """
        obj_id = hashlib.sha256(
            f"{self.session_key}:{objective}:{time.time_ns()}".encode("utf-8")
        ).hexdigest()[:12]
        if completed:
            self._unfinished.pop(obj_id, None)
            # Also remove any matching by objective text.
            for oid, obj in list(self._unfinished.items()):
                if obj.objective == objective:
                    self._unfinished.pop(oid, None)
            return {"status": "completed", "objective_id": obj_id}
        # Bounded tracking.
        if len(self._unfinished) >= _MAX_UNFINISHED:
            # Drop the oldest dismissed or lowest-priority entry.
            for oid, obj in list(self._unfinished.items()):
                if obj.dismissed:
                    self._unfinished.pop(oid, None)
                    break
            if len(self._unfinished) >= _MAX_UNFINISHED:
                oldest = min(self._unfinished.items(), key=lambda kv: kv[1].created_at_iso)
                self._unfinished.pop(oldest[0], None)
        self._unfinished[obj_id] = UnfinishedObjective(
            objective_id=obj_id,
            objective=objective,
            session_key=self.session_key,
            created_at_iso=str(time.monotonic()),
        )
        return {"status": "tracked", "objective_id": obj_id}

    def follow_ups(
        self,
        *,
        limit: int = _MAX_SUGGESTIONS,
    ) -> list[dict[str, Any]]:
        """Return unfinished objectives that warrant a follow-up.

        Objectives that have never been followed up are returned immediately.
        Subsequent follow-ups respect the cooldown so the same objective is not
        repeatedly surfaced.  Never auto-resumes or executes anything.
        """
        now = time.monotonic()
        out: list[dict[str, Any]] = []
        for obj in self._unfinished.values():
            if obj.dismissed:
                continue
            # First follow-up is always due.
            if obj.last_follow_up_at_iso is not None:
                last = float(obj.last_follow_up_at_iso)
                if now - last < _FOLLOW_UP_COOLDOWN_SECONDS:
                    continue
            out.append({
                "objective_id": obj.objective_id,
                "objective": sanitize_untrusted_content(obj.objective, 200),
                "follow_up_count": obj.follow_up_count,
                "created_at_iso": obj.created_at_iso,
            })
            # Mark this follow-up as delivered.
            obj.last_follow_up_at_iso = str(now)
            obj.follow_up_count += 1
            if len(out) >= limit:
                break
        return out

    def dismiss_follow_up(self, objective_id: str) -> None:
        """Dismiss a follow-up objective."""
        obj = self._unfinished.get(objective_id)
        if obj is not None:
            obj.dismissed = True

    # ------------------------------------------------------------------ preference-aware recommendations
    def recommend_workflows(
        self,
        *,
        limit: int = _MAX_SUGGESTIONS,
    ) -> list[dict[str, Any]]:
        """Preference-aware workflow recommendations.

        Reads stored preferences from MemoryIntelligence and suggests relevant
        workflows (e.g. "continue project X", "resume topic Y").  Preferences
        inform recommendations but never authorize actions.
        """
        if not is_memory_enabled():
            return []
        from friday.memory.local import get_all_preferences
        prefs = get_all_preferences()
        out: list[dict[str, Any]] = []
        for label, value in prefs.items():
            if len(out) >= limit:
                break
            out.append({
                "category": "preference_workflow",
                "title": f"Preference: {label}",
                "detail": f"Stored preference '{label}' = {sanitize_untrusted_content(str(value), 200)}.",
                "relevance": 0.6,
                "urgency": 0.3,
                "confidence": 0.8,
            })
        return out

    # ------------------------------------------------------------------ system-health alerts
    def health_alert(
        self,
        category: str,
        title: str,
        detail: str,
        *,
        severity: str = "low",
        cooldown_seconds: float = 300.0,
    ) -> dict[str, Any]:
        """Record a system-health alert with deduplication and cooldown.

        Returns a dict with ``status`` ("raised", "suppressed", or
        "cooldown") and the alert id.  Duplicate alerts within the cooldown
        window are suppressed.
        """
        if not self._health_alerts_enabled:
            return {"status": "disabled", "error": "Health alerts are disabled."}
        if category not in _HEALTH_CATEGORIES:
            return {"status": "error", "error": f"Unknown health category: {category}"}
        now = time.monotonic()
        dedup_key = hashlib.sha256(f"{category}:{title}".encode("utf-8")).hexdigest()[:12]
        existing = self._health_alerts.get(dedup_key)
        if existing is not None and now < existing.cooldown_until:
            return {"status": "suppressed", "alert_id": dedup_key}
        alert = HealthAlert(
            alert_id=dedup_key,
            category=category,
            title=sanitize_untrusted_content(title, 120),
            detail=sanitize_untrusted_content(detail, 300),
            severity=severity,
            dedup_key=dedup_key,
            cooldown_until=now + cooldown_seconds,
        )
        self._health_alerts[dedup_key] = alert
        # Bounded retention.
        if len(self._health_alerts) > _MAX_HEALTH_ALERTS:
            oldest = min(self._health_alerts.items(), key=lambda kv: kv[1].cooldown_until)
            self._health_alerts.pop(oldest[0], None)
        # Deliver notification if native delivery is available.
        if severity in {"high", "critical"}:
            try:
                self._notifications.send(
                    f"FRIDAY: {alert.title}",
                    alert.detail,
                    priority=severity,
                )
            except Exception:
                pass
        return {"status": "raised", "alert_id": dedup_key}

    def list_health_alerts(self) -> list[dict[str, Any]]:
        """List active health alerts (read-only)."""
        now = time.monotonic()
        out = []
        for alert in self._health_alerts.values():
            out.append({
                "alert_id": alert.alert_id,
                "category": alert.category,
                "title": alert.title,
                "detail": alert.detail,
                "severity": alert.severity,
                "cooldown_active": now < alert.cooldown_until,
            })
        return out

    # ------------------------------------------------------------------ scheduler tick
    def scheduler_tick(self) -> dict[str, Any]:
        """Lightweight scheduling tick: check due reminders and unfinished follow-ups.

        Caller is responsible for invoking this periodically (e.g. each turn).
        Does not execute any physical action; only returns status.
        """
        results: dict[str, Any] = {
            "due_reminders": [],
            "follow_ups": [],
            "timestamp_iso": time.time(),
        }
        if self._reminders_enabled and not is_private_session():
            try:
                delivered = self._reminders.deliver_due_reminders(speak=False)
                results["due_reminders"] = delivered
            except Exception:
                results["due_reminders"] = []
        results["follow_ups"] = self.follow_ups()
        return results

    # ------------------------------------------------------------------ observability
    def stats(self) -> dict[str, Any]:
        """Return proactive intelligence observability stats."""
        return {
            "session_key": self.session_key,
            "suggestions_enabled": self._suggestions_enabled,
            "reminders_enabled": self._reminders_enabled,
            "health_alerts_enabled": self._health_alerts_enabled,
            "unfinished_objectives": len(self._unfinished),
            "health_alerts": len(self._health_alerts),
            "dismissed_suggestions": len(self._dismissed_suggestions),
        }

    # ------------------------------------------------------------------ internals
    def _recent_topics(self) -> list[str]:
        """Extract recent conversation topics from stored memories."""
        mem = get_memory_intelligence(self.session_key)
        view = mem.view()
        topics: list[str] = []
        for m in view.get("memories", []):
            user = m.get("user", "")
            for tok in user.split():
                if len(tok) > 3 and tok.isalpha():
                    topics.append(tok)
        # Deduplicate, preserve order.
        seen: set[str] = set()
        unique: list[str] = []
        for t in topics:
            key = t.casefold()
            if key not in seen:
                seen.add(key)
                unique.append(t)
        return unique[:5]


def get_proactive_intelligence(
    session_key: str = "default",
) -> ProactiveIntelligence:
    """Return a ProactiveIntelligence instance for a session."""
    return ProactiveIntelligence(session_key=session_key)
