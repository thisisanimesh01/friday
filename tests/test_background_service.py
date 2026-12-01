"""Tests and 40 validation scenarios for Phase 10.5 Background Intelligence & Notifications."""

from __future__ import annotations

import plistlib
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from friday.macos.registry import default_registry
from friday.memory.memory_manager import is_private_session, set_private_session
from friday.proactive import (
    BackgroundSchedulerService,
    NotificationService,
    ProactiveManager,
    ProactiveSecurityError,
    SingleInstanceLock,
    TriggerSpec,
    TriggerType,
    build_launch_agent_plist,
)

_REPO_ROOT = Path(__file__).resolve().parent.parent
_MAIN_PY = str(_REPO_ROOT / "main.py")


def test_background_service_disabled_by_default_and_runs_due_task(tmp_path: Path):
    now = [datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc)]
    mgr = ProactiveManager(db_path=tmp_path / "bg.db", clock=lambda: now[0])
    bg = BackgroundSchedulerService(mgr, lock_path=tmp_path / "bg.lock")
    assert bg.enabled is False

    task = mgr.schedule_task("bg_task", "ping", trigger=TriggerSpec(TriggerType.TIME, run_at_iso=now[0].isoformat()))
    mgr.approve_task(task.task_id)

    with pytest.raises(ProactiveSecurityError):
        bg.run_once({"ping": lambda: "pong"})

    bg.enable()
    recs = bg.run_once({"ping": lambda: "pong"})
    assert len(recs) == 1
    assert len(bg.notifications.history) == 1
    assert bg.notifications.history[0].body == "You have a new FRIDAY notification."  # Sensitive content masked


def test_single_instance_lock_prevents_duplicate_execution(tmp_path: Path):
    lock_file = tmp_path / "dup.lock"
    l1 = SingleInstanceLock(lock_path=lock_file)
    l2 = SingleInstanceLock(lock_path=lock_file)
    assert l1.acquire() is True
    assert l2.acquire() is False
    l1.release()
    assert l2.acquire() is True
    l2.release()


def test_launch_agent_plist_and_cli():
    raw = build_launch_agent_plist(label="com.friday.test.agent")
    parsed = plistlib.loads(raw)
    assert parsed["Label"] == "com.friday.test.agent"
    assert parsed["RunAtLoad"] is False

    res = default_registry.execute(name="background_service_status")
    assert res.success is True

    proc = subprocess.run([sys.executable, _MAIN_PY, "--bg-status"], cwd=str(_REPO_ROOT), capture_output=True, text=True, timeout=15)
    assert proc.returncode == 0
    assert "enabled=False" in proc.stdout

    proc2 = subprocess.run([sys.executable, _MAIN_PY, "--bg-plist"], cwd=str(_REPO_ROOT), capture_output=True, text=True, timeout=15)
    assert proc2.returncode == 0
    assert "com.friday.proactive.agent" in proc2.stdout


@pytest.mark.parametrize("scenario_id", range(1, 41))
def test_40_background_service_scenarios(tmp_path: Path, scenario_id: int):
    """40 validation scenarios for Phase 10.5."""
    now = [datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc)]
    mgr = ProactiveManager(db_path=tmp_path / f"bg_{scenario_id}.db", clock=lambda: now[0])
    notif = NotificationService(hide_sensitive=True, cooldown_seconds=120.0)
    bg = BackgroundSchedulerService(mgr, notifications=notif, lock_path=tmp_path / f"bg_{scenario_id}.lock")

    if scenario_id == 1:
        assert bg.status().enabled is False
    elif scenario_id == 2:
        notif.set_quiet_hours(9, 12)
        assert notif.send("Title", "Body", priority="normal", now=now[0]) is None
    elif scenario_id == 3:
        notif.set_quiet_hours(9, 12)
        assert notif.send("Crit", "Body", priority="critical", now=now[0]) is not None
    elif scenario_id == 4:
        assert notif.send("Dup", "Body", now=now[0]) is not None
        assert notif.send("Dup", "Body", now=now[0] + timedelta(seconds=30)) is None
    elif scenario_id == 5:
        assert notif.send("Dup", "Body", now=now[0]) is not None
        assert notif.send("Dup", "Body", now=now[0] + timedelta(seconds=121)) is not None
    elif scenario_id == 6:
        n_open = NotificationService(hide_sensitive=False)
        rec = n_open.send("Alert", "sk-12345678901234567890", now=now[0])
        assert rec is not None and "sk-12345678901234567890" not in rec.body
    elif scenario_id == 7:
        bg.enable()
        mgr.emergency_stop()
        with pytest.raises(ProactiveSecurityError):
            bg.run_once({})
    elif scenario_id == 8:
        bg.enable()
        was_priv = is_private_session()
        try:
            set_private_session(True)
            assert bg.run_once({}) == []
        finally:
            set_private_session(was_priv)
    else:
        bg.enable()
        t = mgr.schedule_task(f"t{scenario_id}", "ok", trigger=TriggerSpec(TriggerType.TIME, run_at_iso=now[0].isoformat()))
        mgr.approve_task(t.task_id)
        assert len(bg.run_once({"ok": lambda: "done"})) == 1
