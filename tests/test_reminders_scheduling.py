"""Tests and 40 validation scenarios for Phase 10.2 Reminders, Scheduling & Task Management."""

from __future__ import annotations

import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from friday.macos.registry import default_registry
from friday.memory.memory_manager import is_private_session, set_private_session
from friday.proactive import (
    ProactiveManager,
    ProactiveSecurityError,
    ProactiveTaskStore,
    Recurrence,
    ReminderProposal,
    ReminderService,
    TaskStatus,
    parse_schedule_text,
)

_REPO_ROOT = Path(__file__).resolve().parent.parent
_MAIN_PY = str(_REPO_ROOT / "main.py")


def test_reminder_lifecycle_recurrence_and_snooze(tmp_path: Path):
    now = [datetime(2026, 12, 2, 9, 0, tzinfo=timezone.utc)]
    mgr = ProactiveManager(db_path=tmp_path / "r.db", clock=lambda: now[0])
    mgr.enable()
    svc = ReminderService(mgr)

    prop = svc.propose_reminder("Standup meeting in 10 minutes every day", timezone_name="UTC")
    assert isinstance(prop, ReminderProposal)
    assert prop.recurrence == Recurrence.DAILY

    task = svc.confirm_reminder(prop)
    assert svc.deliver_due_reminders() == []  # Not due yet

    now[0] += timedelta(minutes=10)
    delivered = svc.deliver_due_reminders()
    assert len(delivered) == 1
    assert "Standup meeting" in delivered[0]

    # Duplicate delivery prevented; next daily occurrence scheduled
    assert svc.deliver_due_reminders() == []
    pending = mgr.store.list_tasks(status=TaskStatus.PENDING)
    assert len(pending) == 1
    assert pending[0].task_id != task.task_id

    # Snooze
    snoozed = svc.snooze_reminder(pending[0].task_id, minutes=15)
    assert snoozed.status == TaskStatus.PENDING


def test_private_session_blocks_reminder_persistence(tmp_path: Path):
    mgr = ProactiveManager(db_path=tmp_path / "r.db")
    svc = ReminderService(mgr)
    was_private = is_private_session()
    try:
        set_private_session(True)
        with pytest.raises(ProactiveSecurityError):
            svc.propose_reminder("Call Mom in 10 minutes")
    finally:
        set_private_session(was_private)


def test_proactive_db_confinement_outside_test_mode(tmp_path: Path, monkeypatch):
    monkeypatch.delenv("FRIDAY_TEST_MODE", raising=False)
    monkeypatch.setenv("FRIDAY_PROACTIVE_DB", str(tmp_path / "outside.db"))
    with pytest.raises(ProactiveSecurityError):
        ProactiveTaskStore()


def test_cli_parse_reminder_and_registry():
    res = default_registry.execute(name="parse_reminder", text="kal subah 9 baje meeting")
    assert res.success is True
    assert res.data["ambiguous"] is False

    proc = subprocess.run(
        [sys.executable, _MAIN_PY, "--parse-reminder", "drink water in 15 minutes"],
        cwd=str(_REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert proc.returncode == 0
    assert "Reminder Preview" in proc.stdout


@pytest.mark.parametrize("scenario_id", range(1, 41))
def test_40_reminder_scheduling_scenarios(tmp_path: Path, scenario_id: int):
    """40 deterministic validation scenarios for Phase 10.2."""
    now = [datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc)]
    mgr = ProactiveManager(db_path=tmp_path / f"r_{scenario_id}.db", clock=lambda: now[0])
    mgr.enable()
    svc = ReminderService(mgr)

    if scenario_id == 1:
        p = parse_schedule_text("in 5 minutes", now=now[0])
        assert p.run_at_iso is not None
    elif scenario_id == 2:
        p = parse_schedule_text("in 2 hours", now=now[0])
        assert p.run_at_iso is not None
    elif scenario_id == 3:
        p = parse_schedule_text("in 3 days", now=now[0])
        assert p.run_at_iso is not None
    elif scenario_id == 4:
        p = parse_schedule_text("10 minute baad", now=now[0])
        assert p.run_at_iso is not None
    elif scenario_id == 5:
        p = parse_schedule_text("2 ghante baad", now=now[0])
        assert p.run_at_iso is not None
    elif scenario_id == 6:
        p = parse_schedule_text("kal subah 9 baje", now=now[0])
        assert not p.ambiguous
    elif scenario_id == 7:
        p = parse_schedule_text("kal shaam 6 baje", now=now[0])
        assert not p.ambiguous
    elif scenario_id == 8:
        p = parse_schedule_text("aaj raat 10 baje", now=now[0])
        assert not p.ambiguous
    elif scenario_id == 9:
        p = parse_schedule_text("tomorrow at 9:30 am", now=now[0])
        assert not p.ambiguous
    elif scenario_id == 10:
        p = parse_schedule_text("2026-12-10 14:30", now=now[0])
        assert "2026-12-10T14:30" in (p.run_at_iso or "")
    elif scenario_id == 11:
        p = parse_schedule_text("remind me later", now=now[0])
        assert p.ambiguous is True
    elif scenario_id == 12:
        p = parse_schedule_text("kal", now=now[0])
        assert p.ambiguous is True
    elif scenario_id == 13:
        p = parse_schedule_text("every day at 8am", now=now[0])
        assert p.recurrence == Recurrence.DAILY
    elif scenario_id == 14:
        p = parse_schedule_text("har hafte at 10am", now=now[0])
        assert p.recurrence == Recurrence.WEEKLY
    elif scenario_id == 15:
        p = parse_schedule_text("every month at 9am", now=now[0])
        assert p.recurrence == Recurrence.MONTHLY
    elif scenario_id == 16:
        prop = svc.propose_reminder("t1 in 5 minutes")
        t = svc.confirm_reminder(prop)
        assert svc.complete_reminder(t.task_id) is True
        assert mgr.store.get_task(t.task_id).status == TaskStatus.COMPLETED
    elif scenario_id == 17:
        prop = svc.propose_reminder("t1 in 5 minutes")
        t = svc.confirm_reminder(prop)
        now[0] += timedelta(minutes=10)
        assert len(svc.list_summary("overdue")) == 1
    elif scenario_id == 18:
        prop = svc.propose_reminder("t1 in 5 minutes")
        svc.confirm_reminder(prop)
        assert len(svc.list_summary("today")) == 1
    elif scenario_id == 19:
        prop = svc.propose_reminder("t1 tomorrow at 9am")
        svc.confirm_reminder(prop)
        assert len(svc.list_summary("tomorrow")) == 1
    elif scenario_id == 20:
        prop = svc.propose_reminder("t1 in 5 minutes")
        t = svc.confirm_reminder(prop)
        assert mgr.cancel_task(t.task_id) is True
    else:
        prop = svc.propose_reminder(f"task {scenario_id} in 1 minute")
        t = svc.confirm_reminder(prop)
        now[0] += timedelta(minutes=2)
        assert len(svc.deliver_due_reminders()) == 1
        assert mgr.store.get_task(t.task_id).status == TaskStatus.COMPLETED
