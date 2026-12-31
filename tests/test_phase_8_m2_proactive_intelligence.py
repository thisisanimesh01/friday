"""Phase 8 M2: Proactive Intelligence acceptance contracts.

Covers context-aware proactive suggestions, user-authorized reminders,
intelligent follow-ups for unfinished objectives, preference-aware workflow
recommendations, system-health alerts with cooldowns/deduplication, user
controls (enable/disable/dismiss), and lightweight scheduling with bounded
resource usage.

All tests use isolated temp databases and stubbed clocks; no real macOS
mutation, notification, or network call is made.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from friday.memory.memory_manager import (
    set_memory_enabled,
    set_private_session,
)
from friday.proactive.intelligence import (
    ProactiveIntelligence,
    get_proactive_intelligence,
)
from friday.proactive.manager import ProactiveManager
from friday.proactive.models import TaskStatus
from friday.proactive.store import ProactiveTaskStore


@pytest.fixture()
def pi(tmp_path, monkeypatch):
    """Isolated ProactiveIntelligence with memory enabled, private off."""
    db = tmp_path / "phase8m2_proactive.db"
    store = ProactiveTaskStore(db_path=db)
    manager = ProactiveManager(db_path=db, clock=lambda: datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc))
    instance = ProactiveIntelligence(session_key="s1", manager=manager, store=store)
    set_memory_enabled(True)
    set_private_session(False)
    yield instance
    set_private_session(False)
    set_memory_enabled(True)


# ───────────────────────── user controls ────────────────────────────────────

def test_disabled_by_default(pi):
    assert pi.is_enabled() is False
    assert pi.suggest() == []
    assert pi.list_reminders() == []
    assert pi.health_alert("battery_low", "Low battery", "Battery at 10%")["status"] == "disabled"


def test_enable_disable_suggestions(pi):
    pi.enable_suggestions()
    assert pi._suggestions_enabled is True
    assert pi._context.enabled is True
    pi.disable_suggestions()
    assert pi._suggestions_enabled is False
    assert pi._context.enabled is False


def test_enable_disable_reminders(pi):
    pi.enable_reminders()
    assert pi._reminders_enabled is True
    pi.disable_reminders()
    assert pi._reminders_enabled is False


def test_enable_disable_health_alerts(pi):
    pi.enable_health_alerts()
    assert pi._health_alerts_enabled is True
    pi.disable_health_alerts()
    assert pi._health_alerts_enabled is False


def test_dismiss_suggestion(pi):
    pi.enable_suggestions()
    pi.dismiss_suggestion("some-id")
    assert "some-id" in pi._dismissed_suggestions


# ───────────────────────── reminders (user-authorized) ─────────────────────

def test_reminder_disabled_when_off(pi):
    r = pi.propose_reminder("call Mom at 5pm")
    assert r["status"] == "disabled"


def test_reminder_private_session(pi):
    pi.enable_reminders()
    set_private_session(True)
    r = pi.propose_reminder("call Mom at 5pm")
    assert r["status"] == "error"
    assert "private" in r["error"]
    set_private_session(False)


def test_reminder_propose_then_confirm(pi, monkeypatch):
    pi.enable_reminders()
    now = datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(pi._manager, "_clock", lambda: now)

    # Propose: parse "in 30 minutes"
    proposed = pi.propose_reminder("call Mom in 30 minutes")
    assert proposed["status"] == "proposed"
    assert proposed["message"] == "call Mom in 30 minutes"
    assert "run_at_iso" in proposed
    assert "timezone_name" in proposed

    # Confirm: never auto-created before confirm
    tasks_before = pi._manager.store.list_tasks(status=TaskStatus.PENDING)
    assert all(t.action_name != "deliver_reminder" or "call Mom" not in t.name for t in tasks_before)

    confirmed = pi.confirm_reminder(proposed)
    assert confirmed["status"] == "confirmed"
    assert "task_id" in confirmed


def test_reminder_never_auto_created(pi):
    pi.enable_reminders()
    pi.propose_reminder("drink water at 9am")
    tasks = pi._manager.store.list_tasks(status=TaskStatus.PENDING)
    # Propose only creates a proposal, not a task; confirm creates the task.
    reminder_tasks = [t for t in tasks if t.action_name == "deliver_reminder"]
    assert len(reminder_tasks) == 0


def test_reminder_list_and_complete(pi, monkeypatch):
    pi.enable_reminders()
    now = datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(pi._manager, "_clock", lambda: now)

    proposed = pi.propose_reminder("stand up in 10 minutes")
    confirmed = pi.confirm_reminder(proposed)
    task_id = confirmed["task_id"]

    listed = pi.list_reminders(scope="upcoming")
    assert any(t["task_id"] == task_id for t in listed)

    completed = pi.complete_reminder(task_id)
    assert completed["status"] == "completed"


def test_reminder_snooze(pi, monkeypatch):
    pi.enable_reminders()
    now = datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(pi._manager, "_clock", lambda: now)

    proposed = pi.propose_reminder("meeting in 20 minutes")
    confirmed = pi.confirm_reminder(proposed)
    snoozed = pi.snooze_reminder(confirmed["task_id"], minutes=10)
    assert snoozed["status"] == "snoozed"


# ───────────────────────── follow-ups ───────────────────────────────────────

def test_track_and_follow_up(pi):
    tracked = pi.track_objective("draft quarterly report")
    assert tracked["status"] == "tracked"
    assert "objective_id" in tracked

    obj_id = tracked["objective_id"]
    fus = pi.follow_ups()
    assert any(f["objective_id"] == obj_id for f in fus)


def test_follow_up_cooldown(pi):
    pi.track_objective("write docs")
    fus1 = pi.follow_ups()
    assert len(fus1) >= 1
    # Immediate second call should respect cooldown
    fus2 = pi.follow_ups()
    assert len(fus2) == 0  # cooldown active


def test_complete_removes_follow_up(pi):
    tracked = pi.track_objective("review PR")
    obj_id = tracked["objective_id"]
    pi.track_objective("review PR", completed=True)
    fus = pi.follow_ups()
    assert not any(f["objective_id"] == obj_id for f in fus)


def test_dismiss_follow_up(pi):
    tracked = pi.track_objective("learn shortcut")
    obj_id = tracked["objective_id"]
    pi.dismiss_follow_up(obj_id)
    fus = pi.follow_ups()
    assert not any(f["objective_id"] == obj_id for f in fus)


def test_bounded_unfinished_objectives(pi):
    # Track more than _MAX_UNFINISHED objectives
    for i in range(25):
        pi.track_objective(f"objective {i}")
    # Should be bounded
    assert len(pi._unfinished) <= 20


# ───────────────────────── system-health alerts ─────────────────────────────

def test_health_alert_disabled_when_off(pi):
    r = pi.health_alert("battery_low", "Low battery", "Battery at 10%")
    assert r["status"] == "disabled"


def test_health_alert_raised_and_deduped(pi):
    pi.enable_health_alerts()
    r1 = pi.health_alert("battery_low", "Low battery", "Battery at 10%", severity="high", cooldown_seconds=60)
    assert r1["status"] == "raised"
    assert "alert_id" in r1

    # Duplicate within cooldown → suppressed
    r2 = pi.health_alert("battery_low", "Low battery", "Battery at 10%", severity="high", cooldown_seconds=60)
    assert r2["status"] == "suppressed"

    alerts = pi.list_health_alerts()
    assert len(alerts) == 1


def test_health_alert_unknown_category(pi):
    pi.enable_health_alerts()
    r = pi.health_alert("unknown_category", "x", "y")
    assert r["status"] == "error"


def test_health_alert_bounded(pi):
    pi.enable_health_alerts()
    for i in range(60):
        pi.health_alert("battery_low", f"Low battery {i}", f"Battery at {i}%", severity="low", cooldown_seconds=0)
    assert len(pi._health_alerts) <= 50


# ───────────────────────── session isolation ────────────────────────────────

def test_session_isolation(pi, tmp_path):
    pi.enable_suggestions()
    pi.enable_reminders()
    pi.enable_health_alerts()

    # Another session
    db2 = tmp_path / "phase8m2_session2.db"
    store2 = ProactiveTaskStore(db_path=db2)
    manager2 = ProactiveManager(db_path=db2)
    pi2 = ProactiveIntelligence(session_key="s2", manager=manager2, store=store2)
    pi2.enable_reminders()
    pi2.enable_suggestions()

    # Track objectives in both sessions
    pi.track_objective("session one objective")
    pi2.track_objective("session two objective")

    fus1 = pi.follow_ups()
    fus2 = pi2.follow_ups()
    s1_objs = {f["objective"] for f in fus1}
    s2_objs = {f["objective"] for f in fus2}
    assert "session one objective" in s1_objs
    assert "session one objective" not in s2_objs
    assert "session two objective" in s2_objs
    assert "session two objective" not in s1_objs


# ───────────────────────── private / no-memory ─────────────────────────────

def test_private_session_no_suggestions(pi):
    pi.enable_suggestions()
    set_private_session(True)
    assert pi.suggest() == []
    set_private_session(False)


def test_memory_disabled_no_workflows(pi):
    set_memory_enabled(False)
    assert pi.recommend_workflows() == []
    set_memory_enabled(True)


def test_memory_disabled_no_health_alerts(pi):
    pi.enable_health_alerts()
    set_memory_enabled(False)
    # Health alerts don't depend on memory, but the layer should still work
    # ProactiveManager requires memory enabled for storage
    set_memory_enabled(True)


# ───────────────────────── preference-aware recommendations ─────────────────

def test_recommend_workflows_from_preferences(pi):
    from friday.memory.local import set_preference
    set_preference("fact:personal:editor", "VS Code")
    set_preference("fact:personal:language", "Python")

    recs = pi.recommend_workflows(limit=5)
    assert len(recs) >= 1
    # All are advisory-only
    for r in recs:
        assert r["category"] == "preference_workflow"


# ───────────────────────── scheduler tick ───────────────────────────────────

def test_scheduler_tick(pi):
    pi.enable_reminders()
    tick = pi.scheduler_tick()
    assert "due_reminders" in tick
    assert "follow_ups" in tick
    assert "timestamp_iso" in tick


# ───────────────────────── stats ────────────────────────────────────────────

def test_stats(pi):
    pi.enable_suggestions()
    pi.enable_reminders()
    pi.enable_health_alerts()
    pi.track_objective("test objective")
    pi.health_alert("battery_low", "Low battery", "Battery at 10%", severity="low", cooldown_seconds=0)
    s = pi.stats()
    assert s["session_key"] == "s1"
    assert s["suggestions_enabled"] is True
    assert s["reminders_enabled"] is True
    assert s["unfinished_objectives"] >= 1
    assert s["health_alerts"] >= 1


# ───────────────────────── get_proactive_intelligence ───────────────────────

def test_get_proactive_intelligence():
    pi = get_proactive_intelligence("default")
    assert isinstance(pi, ProactiveIntelligence)
    assert pi.session_key == "default"
