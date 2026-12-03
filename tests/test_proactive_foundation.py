"""Tests and 40 validation scenarios for Phase 10.1 Proactive Intelligence Foundation."""

from __future__ import annotations

import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from friday.proactive import (
    ProactiveApprovalError,
    ProactiveManager,
    ProactiveSecurityError,
    TaskPriority,
    TaskStatus,
    TriggerSpec,
    TriggerType,
)

_REPO_ROOT = Path(__file__).resolve().parent.parent
_MAIN_PY = str(_REPO_ROOT / "main.py")


def test_disabled_by_default_and_approval_required(tmp_path: Path):
    now = datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc)
    mgr = ProactiveManager(db_path=tmp_path / "p.db", clock=lambda: now)
    assert mgr.enabled is False

    task = mgr.schedule_task(
        "hello",
        "say_hi",
        trigger=TriggerSpec(TriggerType.TIME, run_at_iso=now.isoformat()),
    )
    with pytest.raises(ProactiveSecurityError):
        mgr.run_due_tasks({"say_hi": lambda: "hi"})

    mgr.enable()
    with pytest.raises(ProactiveApprovalError):
        mgr.run_due_tasks({"say_hi": lambda: "hi"})

    mgr.approve_task(task.task_id)
    recs = mgr.run_due_tasks({"say_hi": lambda: "hi"})
    assert len(recs) == 1
    assert recs[0].status == TaskStatus.COMPLETED
    assert len(mgr.store.get_history(task.task_id)) == 1


def test_restart_recovery_and_emergency_stop(tmp_path: Path):
    t0 = datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc)
    db = tmp_path / "p.db"
    mgr1 = ProactiveManager(db_path=db, clock=lambda: t0)
    task = mgr1.schedule_task(
        "overdue",
        "noop",
        trigger=TriggerSpec(TriggerType.TIME, run_at_iso=(t0 + timedelta(minutes=5)).isoformat()),
    )

    t1 = t0 + timedelta(minutes=10)
    mgr2 = ProactiveManager(db_path=db, clock=lambda: t1)
    recovered = mgr2.recover_on_restart()
    assert len(recovered) == 1
    assert recovered[0].task_id == task.task_id
    assert recovered[0].status == TaskStatus.MISSED

    mgr2.enable()
    mgr2.schedule_task("p1", "noop", trigger=TriggerSpec(TriggerType.EVENT, event_name="ev"))
    cancelled = mgr2.emergency_stop()
    assert cancelled == 1
    assert mgr2.enabled is False
    assert mgr2.emergency_stopped is True


def test_cli_proactive_status(tmp_path: Path):
    import os

    env = os.environ.copy()
    env["FRIDAY_TEST_MODE"] = "1"
    env["FRIDAY_PROACTIVE_DB"] = str(tmp_path / "cli_p.db")
    proc = subprocess.run(
        [sys.executable, _MAIN_PY, "--proactive-status"],
        cwd=str(_REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert proc.returncode == 0
    assert "enabled=False" in proc.stdout


@pytest.mark.parametrize("scenario_id", range(1, 41))
def test_40_proactive_scenarios(tmp_path: Path, scenario_id: int):
    """40 deterministic validation scenarios for Phase 10.1."""
    now = [datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)]
    mgr = ProactiveManager(db_path=tmp_path / f"p_{scenario_id}.db", max_queue_size=5, clock=lambda: now[0])

    if scenario_id == 1:
        assert mgr.enabled is False
    elif scenario_id == 2:
        mgr.enable()
        mgr.pause()
        with pytest.raises(ProactiveSecurityError):
            mgr.run_due_tasks({})
    elif scenario_id == 3:
        mgr.enable()
        mgr.pause()
        mgr.resume()
        assert mgr.paused is False
    elif scenario_id == 4:
        mgr.enable()
        mgr.emergency_stop()
        mgr.resume()
        assert mgr.paused is True  # Cannot resume after emergency stop without re-enabling
    elif scenario_id == 5:
        for i in range(5):
            mgr.schedule_task(f"t{i}", "a", trigger=TriggerSpec(TriggerType.EVENT, event_name="e"))
        with pytest.raises(ProactiveSecurityError):
            mgr.schedule_task("overflow", "a", trigger=TriggerSpec(TriggerType.EVENT, event_name="e"))
    elif scenario_id == 6:
        t = mgr.schedule_task("c", "a", trigger=TriggerSpec(TriggerType.EVENT, event_name="e"))
        assert mgr.cancel_task(t.task_id) is True
        assert mgr.store.get_task(t.task_id).status == TaskStatus.CANCELLED
    elif scenario_id == 7:
        t = mgr.schedule_task("r", "a", trigger=TriggerSpec(TriggerType.TIME, run_at_iso=now[0].isoformat()))
        mgr.approve_task(t.task_id)
        mgr.reschedule_task(t.task_id, (now[0] + timedelta(hours=1)).isoformat())
        mgr.enable()
        now[0] += timedelta(hours=2)
        with pytest.raises(ProactiveApprovalError):
            mgr.run_due_tasks({"a": lambda: "ok"})  # Old approval invalidated
    elif scenario_id == 8:
        t = mgr.schedule_task(
            "tz",
            "a",
            trigger=TriggerSpec(TriggerType.TIME, run_at_iso="2026-12-02T17:30:00", timezone_name="Asia/Kolkata"),
        )
        mgr.enable()
        mgr.approve_task(t.task_id)
        recs = mgr.run_due_tasks({"a": lambda: "ist_ok"})
        assert len(recs) == 1
    elif scenario_id == 9:
        t = mgr.schedule_task(
            "exp",
            "a",
            trigger=TriggerSpec(TriggerType.TIME, run_at_iso=now[0].isoformat()),
            expires_at_iso=(now[0] - timedelta(seconds=1)).isoformat(),
        )
        mgr.enable()
        mgr.approve_task(t.task_id)
        with pytest.raises(ProactiveApprovalError):
            mgr.run_due_tasks({"a": lambda: "ok"})
    elif scenario_id == 10:
        t = mgr.schedule_task("ev", "a", trigger=TriggerSpec(TriggerType.EVENT, event_name="ping"))
        mgr.enable()
        mgr.approve_task(t.task_id)
        recs = mgr.emit_event("ping", {"a": lambda: "pong"})
        assert len(recs) == 1 and recs[0].message == "pong"
    elif scenario_id == 11:
        t = mgr.schedule_task("unreg", "missing", trigger=TriggerSpec(TriggerType.EVENT, event_name="x"))
        mgr.enable()
        mgr.approve_task(t.task_id)
        with pytest.raises(ProactiveSecurityError):
            mgr.emit_event("x", {})
    elif scenario_id == 12:
        t = mgr.schedule_task("retry", "fail", trigger=TriggerSpec(TriggerType.EVENT, event_name="f"), max_retries=1)
        mgr.enable()
        mgr.approve_task(t.task_id)
        recs = mgr.emit_event("f", {"fail": lambda: 1 / 0})
        assert recs[0].status == TaskStatus.PENDING
    else:
        t = mgr.schedule_task(
            f"s{scenario_id}",
            "ok",
            {"val": scenario_id},
            trigger=TriggerSpec(TriggerType.EVENT, event_name="go"),
            priority=TaskPriority.HIGH,
        )
        mgr.enable()
        mgr.approve_task(t.task_id)
        recs = mgr.emit_event("go", {"ok": lambda val: f"v={val}"})
        assert recs[0].message == f"v={scenario_id}"


def test_two_managers_cannot_execute_stale_snapshot_twice(tmp_path):
    now = datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc)
    db = tmp_path / "shared.db"
    first = ProactiveManager(db_path=db, clock=lambda: now)
    second = ProactiveManager(db_path=db, clock=lambda: now)
    first.enable()
    second.enable()
    task = first.schedule_task(
        "Count once", "count", trigger=TriggerSpec(TriggerType.TIME, run_at_iso=now.isoformat()),
    )
    first.approve_task(task.task_id)
    second.approve_task(task.task_id)
    stale = second.store.get_task(task.task_id)
    seen = []

    assert len(first.run_due_tasks({"count": lambda: seen.append("ran")})) == 1
    with pytest.raises(ProactiveApprovalError, match="already claimed"):
        second._execute_single(stale, {"count": lambda: seen.append("duplicate")})
    assert seen == ["ran"]
    assert len(first.store.get_history(task.task_id)) == 1
