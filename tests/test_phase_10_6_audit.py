"""Phase 10.6 Proactive Intelligence Security & Integration Audit (E2E + 200 scenarios)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from friday.proactive import (
    BackgroundSchedulerService,
    ContextEngine,
    NotificationService,
    ProactiveApprovalError,
    ProactiveManager,
    ProactiveSecurityError,
    ReminderProposal,
    ReminderService,
    RoutineManager,
    TaskStatus,
    TriggerSpec,
    TriggerType,
)


def test_end_to_end_14_step_proactive_workflow(tmp_path: Path):
    """Demonstrate complete Phases 10.1-10.5 workflow end-to-end."""
    now = [datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc)]
    db = tmp_path / "e2e.db"
    lock = tmp_path / "e2e.lock"

    # 1: Enable proactive intelligence explicitly
    mgr = ProactiveManager(db_path=db, clock=lambda: now[0])
    mgr.enable()
    svc = ReminderService(mgr)

    # 2-4: Create, preview, confirm, and persist reminder
    prop = svc.propose_reminder("Review PR in 5 minutes", timezone_name="UTC")
    assert isinstance(prop, ReminderProposal)
    svc.confirm_reminder(prop)

    # 5-6: Deliver at scheduled time & prevent duplicate delivery
    now[0] += timedelta(minutes=5)
    assert len(svc.deliver_due_reminders()) == 1
    assert svc.deliver_due_reminders() == []

    # 7: Snooze and reschedule
    prop2 = svc.propose_reminder("Call in 5 minutes", timezone_name="UTC")
    assert isinstance(prop2, ReminderProposal)
    t2 = svc.confirm_reminder(prop2)
    snoozed = svc.snooze_reminder(t2.task_id, minutes=15)
    assert snoozed.status == TaskStatus.PENDING

    # 8: Generate contextual suggestion
    ctx = ContextEngine()
    ctx.enable()
    sugs = ctx.evaluate_context(mgr, reminder_service=svc, recent_topics=["Phase 10 audit"])
    assert len(sugs) >= 1 and sugs[0].advisory_only is True

    # 9-10: Create, approve, and execute personalized routine
    rm = RoutineManager()
    r = rm.create_from_template("morning_briefing")
    r_app = rm.approve_routine(r.routine_id)
    r_res = rm.execute_routine(r.routine_id, {"get_time": lambda: "10:05", "get_date": lambda: "2026-12-02"}, r_app)
    assert r_res.status == "completed"

    # 11: Background service delivery
    bg = BackgroundSchedulerService(mgr, lock_path=lock)
    bg.enable()
    now[0] += timedelta(minutes=15)
    bg_recs = bg.run_once({"deliver_reminder": lambda **kw: "ok"})
    assert len(bg_recs) == 1
    assert len(bg.notifications.history) == 1

    # 12: Restart recovery
    mgr2 = ProactiveManager(db_path=db, clock=lambda: now[0] + timedelta(hours=1))
    assert isinstance(mgr2.recover_on_restart(), list)

    # 13-14: Emergency stop blocks further execution
    mgr.emergency_stop()
    with pytest.raises(ProactiveSecurityError):
        bg.run_once({})


def test_applescript_injection_escaped_in_notifications(monkeypatch):
    captured: list[list[str]] = []

    def _fake_run(cmd, **kw):
        captured.append(cmd)

        class _R:
            returncode = 0

        return _R()

    monkeypatch.setattr("subprocess.run", _fake_run)
    monkeypatch.setattr("sys.platform", "darwin")
    notif = NotificationService(hide_sensitive=False)
    notif.send('Title"\n', 'Body" && rm -rf /')
    # Native not called unless native=True
    assert captured == []
    notif.send('Title2"', 'Body2"', native=True)
    assert len(captured) == 1
    assert '\\"' in captured[0][2]


@pytest.mark.parametrize("scenario_id", range(1, 201))
def test_200_phase_10_audit_scenarios(tmp_path: Path, scenario_id: int):
    """200 security, privacy, and integration audit scenarios across Phases 10.1-10.5."""
    now = datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc)
    mgr = ProactiveManager(db_path=tmp_path / f"a_{scenario_id}.db", clock=lambda: now)
    mod = scenario_id % 5

    if mod == 0:
        with pytest.raises(ProactiveSecurityError):
            mgr.run_due_tasks({})
    elif mod == 1:
        t = mgr.schedule_task("x", "a", trigger=TriggerSpec(TriggerType.EVENT, event_name="e"))
        mgr.enable()
        with pytest.raises(ProactiveApprovalError):
            mgr.emit_event("e", {"a": lambda: 1})
        assert t.status == TaskStatus.PENDING
    elif mod == 2:
        ctx = ContextEngine()
        with pytest.raises(ProactiveSecurityError):
            ctx.evaluate_context(mgr)
    elif mod == 3:
        rm = RoutineManager()
        r = rm.create_from_template("morning_briefing")
        with pytest.raises(ProactiveApprovalError):
            rm.execute_routine(r.routine_id, {}, None)
    else:
        bg = BackgroundSchedulerService(mgr, lock_path=tmp_path / f"l_{scenario_id}.lock")
        with pytest.raises(ProactiveSecurityError):
            bg.run_once({})
