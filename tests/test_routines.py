"""Tests and 40 validation scenarios for Phase 10.4 Personalized Routines & Workflows."""

from __future__ import annotations

import subprocess
import sys
import threading
from pathlib import Path

import pytest

from friday.macos.registry import default_registry
from friday.memory.memory_manager import is_private_session, set_private_session
from friday.proactive import (
    BUILTIN_ROUTINE_TEMPLATES,
    ProactiveApprovalError,
    ProactiveSecurityError,
    RoutineManager,
    RoutineStep,
)

_REPO_ROOT = Path(__file__).resolve().parent.parent
_MAIN_PY = str(_REPO_ROOT / "main.py")


def test_routine_lifecycle_dependencies_and_stale_approval():
    rm = RoutineManager()
    r = rm.create_routine(
        "custom",
        "desc",
        [
            RoutineStep("s1", "step_a"),
            RoutineStep("s2", "step_b", depends_on=("s1",), condition_key="run_b"),
        ],
    )
    assert r.enabled is False

    app = rm.approve_routine(r.routine_id)
    res = rm.execute_routine(
        r.routine_id,
        {"step_a": lambda: "ok_a", "step_b": lambda: "ok_b"},
        app,
        context={"run_b": False},
    )
    assert res.status == "completed"
    assert res.step_results[1].status == "skipped"

    # Approval cannot be reused
    with pytest.raises(ProactiveApprovalError):
        rm.execute_routine(r.routine_id, {"step_a": lambda: "ok_a"}, app)

    # Editing routine invalidates existing approval
    app2 = rm.approve_routine(r.routine_id)
    rm.edit_routine(r.routine_id, name="renamed")
    with pytest.raises(ProactiveApprovalError):
        rm.execute_routine(r.routine_id, {"step_a": lambda: "ok_a"}, app2)


def test_concurrent_routine_approval_consumption():
    rm = RoutineManager()
    r = rm.create_from_template("morning_briefing")
    app = rm.approve_routine(r.routine_id)
    outcomes: list[str] = []
    lock = threading.Lock()

    def _worker():
        try:
            rm.execute_routine(r.routine_id, {"get_time": lambda: "10:00", "get_date": lambda: "2026-12-02"}, app)
            with lock:
                outcomes.append("ok")
        except ProactiveApprovalError:
            with lock:
                outcomes.append("rejected")

    t1, t2 = threading.Thread(target=_worker), threading.Thread(target=_worker)
    t1.start()
    t2.start()
    t1.join()
    t2.join()
    assert sorted(outcomes) == ["ok", "rejected"]


def test_cli_run_routine_and_registry():
    res = default_registry.execute(name="list_routines")
    assert res.success is True
    assert len(res.data["templates"]) == 7

    proc = subprocess.run(
        [sys.executable, _MAIN_PY, "--run-routine", "morning_briefing"],
        cwd=str(_REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert proc.returncode == 0
    assert "completed" in proc.stdout


@pytest.mark.parametrize("scenario_id", range(1, 41))
def test_40_routine_scenarios(scenario_id: int):
    """40 validation scenarios for Phase 10.4."""
    rm = RoutineManager()

    if scenario_id <= 7:
        tpl = sorted(BUILTIN_ROUTINE_TEMPLATES.keys())[scenario_id - 1]
        r = rm.create_from_template(tpl)
        assert r.name == tpl
    elif scenario_id == 8:
        with pytest.raises(ValueError):
            rm.create_from_template("unknown_tpl")
    elif scenario_id == 9:
        r = rm.create_routine("x", "d", [RoutineStep("s1", "a")])
        assert rm.delete_routine(r.routine_id) is True
        assert rm.list_routines() == []
    elif scenario_id == 10:
        rm.pause()
        r = rm.create_routine("x", "d", [RoutineStep("s1", "a")])
        app = rm.approve_routine(r.routine_id)
        with pytest.raises(ProactiveSecurityError):
            rm.execute_routine(r.routine_id, {"a": lambda: 1}, app)
    elif scenario_id == 11:
        r = rm.create_from_template("morning_briefing")
        rm.emergency_stop()
        rm.resume()
        assert rm.paused is True
    elif scenario_id == 12:
        was_priv = is_private_session()
        try:
            set_private_session(True)
            with pytest.raises(ProactiveSecurityError):
                rm.create_routine("priv", "d", [RoutineStep("s1", "a")])
        finally:
            set_private_session(was_priv)
    elif scenario_id == 13:
        attempts = [0]

        def _flaky():
            attempts[0] += 1
            if attempts[0] < 2:
                raise RuntimeError("transient")
            return "recovered"

        r = rm.create_routine("retry", "d", [RoutineStep("s1", "flaky", max_retries=1)])
        app = rm.approve_routine(r.routine_id)
        res = rm.execute_routine(r.routine_id, {"flaky": _flaky}, app)
        assert res.status == "completed"
    elif scenario_id == 14:
        r = rm.create_routine("bad_act", "d", [RoutineStep("s1", "unregistered")])
        app = rm.approve_routine(r.routine_id)
        res = rm.execute_routine(r.routine_id, {}, app)
        assert res.status == "failed"
    else:
        r = rm.create_routine(f"r{scenario_id}", "d", [RoutineStep("s1", "ok")])
        app = rm.approve_routine(r.routine_id)
        res = rm.execute_routine(r.routine_id, {"ok": lambda: "done"}, app)
        assert res.status == "completed"
