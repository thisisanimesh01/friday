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


@pytest.mark.parametrize(
    ("phrase", "expected"),
    [
        ("कल शाम ६ बजे बैठक", "2026-12-03T18:00:00+05:30"),
        ("१५ मिनट बाद पानी", "2026-12-02T23:45:00+05:30"),
        ("medication at 12am", "2026-12-03T00:00:00+05:30"),
        ("call Kalpana at 11:59 pm", "2026-12-02T23:59:00+05:30"),
        ("2026-02-30 11:00", None),
    ],
)
def test_parser_timezone_and_multilingual_hours(phrase, expected):
    now = datetime(2026, 12, 2, 18, tzinfo=timezone.utc)
    parsed = parse_schedule_text(phrase, now=now, timezone_name="Asia/Kolkata")
    assert parsed.run_at_iso == expected
    assert parsed.ambiguous is (expected is None)


@pytest.mark.parametrize("phrase", ["tomorrow at 0pm", "25:00", "today at 9am", "in 0 minutes"])
def test_invalid_or_elapsed_times_request_clarification(phrase):
    now = datetime(2026, 12, 2, 18, tzinfo=timezone.utc)
    parsed = parse_schedule_text(phrase, now=now, timezone_name="Asia/Kolkata")
    assert parsed.ambiguous and parsed.run_at_iso is None
    assert parsed.timezone_name == "Asia/Kolkata"


def test_local_today_and_delivery_do_not_touch_unrelated_tasks(tmp_path):
    from friday.proactive import TriggerSpec, TriggerType

    now = [datetime(2026, 12, 2, 17, 55, tzinfo=timezone.utc)]
    manager = ProactiveManager(db_path=tmp_path / "synthetic.db", clock=lambda: now[0])
    reminders = ReminderService(manager)
    manager.enable()
    unrelated = manager.schedule_task(
        "Unrelated", "other_action",
        trigger=TriggerSpec(TriggerType.TIME, run_at_iso=now[0].isoformat()),
    )
    proposal = reminders.propose_reminder("stretch in 35 minutes", timezone_name="Asia/Kolkata")
    assert isinstance(proposal, ReminderProposal)
    task = reminders.confirm_reminder(proposal)
    assert [item.task_id for item in reminders.list_summary("tomorrow")] == [task.task_id]
    now[0] += timedelta(minutes=35)
    assert len(reminders.list_summary("today")) == 1
    assert len(reminders.deliver_due_reminders()) == 1
    assert manager.store.get_task(unrelated.task_id).status == TaskStatus.PENDING
    assert not reminders.complete_reminder(unrelated.task_id)


def test_recurring_reminder_skips_missed_dates_and_preserves_month_anchor(tmp_path):
    now = [datetime(2027, 1, 30, 10, tzinfo=timezone.utc)]
    manager = ProactiveManager(db_path=tmp_path / "synthetic.db", clock=lambda: now[0])
    reminders = ReminderService(manager)
    manager.enable()
    proposal = reminders.propose_reminder("Pay rent every month on 2027-01-31 09:00", timezone_name="UTC")
    assert isinstance(proposal, ReminderProposal)
    reminders.confirm_reminder(proposal)
    now[0] = datetime(2027, 2, 15, 9, tzinfo=timezone.utc)
    assert len(reminders.deliver_due_reminders()) == 1
    assert reminders.deliver_due_reminders() == []
    assert reminders.list_summary()[0].trigger.run_at_iso == "2027-02-28T09:00:00+00:00"
    now[0] = datetime(2027, 3, 1, 9, tzinfo=timezone.utc)
    assert len(reminders.deliver_due_reminders()) == 1
    assert reminders.list_summary()[0].trigger.run_at_iso == "2027-03-31T09:00:00+00:00"


def test_proactive_database_cannot_follow_workspace_link_to_outside(tmp_path, monkeypatch):
    from friday.security import privacy_guard

    workspace = tmp_path / "workspace"
    monkeypatch.setattr(privacy_guard, "WORKSPACE_ROOT", workspace)
    monkeypatch.delenv("FRIDAY_TEST_MODE", raising=False)
    monkeypatch.delenv("FRIDAY_PROACTIVE_DB", raising=False)
    future_db = privacy_guard.get_workspace_path("proactive") / "proactive_tasks.db"
    outside_db = tmp_path / "outside.db"
    future_db.symlink_to(outside_db)
    with pytest.raises(ProactiveSecurityError):
        ProactiveTaskStore()
    assert not outside_db.exists()


def test_private_and_no_memory_proactive_storage_never_creates_or_reopens_database(tmp_path, monkeypatch):
    from friday.proactive import store

    existing = ProactiveTaskStore(tmp_path / "existing.db")
    monkeypatch.setattr(store, "is_memory_enabled", lambda: False)
    new_db = tmp_path / "new.db"
    with pytest.raises(ProactiveSecurityError):
        ProactiveTaskStore(new_db)
    assert not new_db.exists()
    with pytest.raises(ProactiveSecurityError):
        existing.list_tasks()


def test_cli_hindi_reminder_is_parsed_in_local_timezone(monkeypatch):
    monkeypatch.setenv("TZ", "Asia/Kolkata")
    result = subprocess.run(
        [sys.executable, _MAIN_PY, "--parse-reminder", "कल शाम ६ बजे बैठक"],
        cwd=str(_REPO_ROOT), capture_output=True, text=True, timeout=15,
    )
    assert result.returncode == 0, result.stderr
    assert "T18:00:00+05:30 (Asia/Kolkata)" in result.stdout
    assert "Clarification needed" not in result.stdout
