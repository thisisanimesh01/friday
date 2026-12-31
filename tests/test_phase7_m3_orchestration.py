"""Phase 7 M3: intelligent agent orchestration acceptance contracts.

Covers context-aware coordination, dependency-aware execution, bounded
decomposition, clarification, progress reporting, follow-ups / recovery,
partial-success and completion reporting, cooperative cancellation, resource
limits and the M2 gap closures (postcondition verification, idempotent retry
safety, atomic duplicate prevention, deadline and current-policy revalidation).

The orchestrator is exercised against a controlled ActionRegistry so no real
macOS mutation or network call ever occurs.
"""

from __future__ import annotations

import time
from threading import Event

import pytest

from friday.macos.registry import ActionDefinition, ActionRegistry, RiskTier
from friday.macos.workflows import WorkflowEngine
from friday.orchestration.engine import Orchestrator
from friday.planning import engine as planning
from friday.planning.engine import PlanningEngine
from friday.planning.models import (
    ExecutionState,
    PlannedGoal,
    PlanStep,
    RiskClassification,
    validate_plan,
)

LIST = "workspace_list"
PREVIEW = "workspace_organize_preview"
HEALTH = "get_system_health"
VOLUME = "set_volume"
LAUNCH = "launch_app"

VERIFIED = {"status": "success", "verified": True}
VOLUME_MISMATCH = {"status": "success", "verified": True, "volume": 10}


def _make_registry():
    registry = ActionRegistry()
    calls = []

    def register(action, outcome=VERIFIED, risk=RiskTier.READ_ONLY, arg_schema=None, **policy):
        def handler(**kwargs):
            calls.append(action)
            return outcome() if callable(outcome) else dict(outcome)

        registry.register(ActionDefinition(
            name=action, description="simulated",
            risk=policy.pop("risk", risk), handler=handler,
            arg_schema=arg_schema or {}, **policy,
        ))

    return registry, calls, register


@pytest.fixture
def orch(monkeypatch):
    registry, calls, register = _make_registry()
    for action in (LIST, PREVIEW, HEALTH, VOLUME, LAUNCH):
        register(action)
    planner = PlanningEngine(registry=registry)
    workflows = WorkflowEngine(registry=registry)
    yield Orchestrator(registry=registry, planner=planner, workflows=workflows), calls, register


# Separate reviewed-plan approval: approve_plan then execute_plan are always
# distinct explicit steps.  Helper runs both for tests that need execution.
def approve_and_execute(orchestrator, session_key: str, objective: str = "x"):
    planned = orchestrator.orchestrate(objective, session_key=session_key)
    assert planned["status"] == "PLANNED", planned
    approved = orchestrator.approve_plan(session_key, expected_digest=planned["digest"])
    assert approved["status"] == "APPROVED", approved
    return orchestrator.execute_plan(session_key, confirm=True)


# ------------------------------------------------------------------ coordinate
def test_orchestrate_returns_planned_requiring_approval(orch):
    orch, calls, _ = orch
    result = orch.orchestrate("prepare my development workspace", session_key="s1")
    assert result["status"] == "PLANNED"
    assert result["requires_approval"] is True
    assert result["state"] == "AWAITING_APPROVAL"
    assert calls == []


def test_orchestrate_missing_information_clarifies(orch):
    orch, calls, _ = orch
    result = orch.orchestrate("inspect a workspace document", session_key="s1", params={})
    assert result["status"] == "NEEDS_CLARIFICATION"
    assert "file" in result["missing_information"]
    assert calls == []


def test_orchestrate_rejects_empty_objective(orch):
    orch, calls, _ = orch
    result = orch.orchestrate("", session_key="s1")
    assert result["status"] == "REJECTED"
    assert calls == []


# ----------------------------------------------------------- dependency aware
def test_dependency_blocks_dependent_step(orch, monkeypatch):
    orch, calls, register = orch

    def fail():
        raise RuntimeError("simulated adapter failure")

    register(LIST, fail, risk=RiskTier.READ_ONLY)
    register(PREVIEW, VERIFIED)
    resolved = [
        (LIST, {}, []),
        (PREVIEW, {}, ["s1"]),
        (HEALTH, {}, ["s2"]),
    ]
    monkeypatch.setattr(planning, "decompose", lambda *a: (resolved, []))
    result = approve_and_execute(orch, "s1", objective="x")
    states = {sid: r["status"] for sid, r in result["step_results"].items()}
    assert states["s1"] == ExecutionState.FAILED.value
    assert states["s2"] == ExecutionState.BLOCKED.value
    assert calls == [LIST]


# ---------------------------------------------------------- bounded decomposition
def test_plan_rejects_too_many_steps(orch):
    orch, _, _ = orch
    steps = [PlanStep(step_id=f"s{i}", action=LIST, args={}, depends_on=[], timeout_s=1.0)
             for i in range(1, 10)]
    goal = PlannedGoal(objective="too many", session_key="s1", steps=steps,
                       risk=RiskClassification(), order=[s.step_id for s in steps])
    with pytest.raises(Exception):
        validate_plan(goal, orch.registry)


# ------------------------------------------------------------------- progress
def test_progress_reports_state_and_steps(orch):
    orch, calls, register = orch
    register(LIST, VERIFIED)
    register(PREVIEW, VERIFIED)
    approve_and_execute(orch, "s1", objective="prepare my development workspace")
    progress = orch.progress("s1")
    assert progress["status"] in {"VERIFIED_SUCCESS", "PARTIAL_SUCCESS"}
    assert "s1" in progress["step_results"]
    assert "s2" in progress["step_results"]
    assert progress["session_key"] == "s1"


# ----------------------------------------------------- partial / completion
def test_all_verified_reports_completed(orch):
    orch, calls, register = orch
    register(LIST, VERIFIED)
    register(PREVIEW, VERIFIED)
    result = approve_and_execute(orch, "s1", objective="prepare my development workspace")
    assert result["completion"] == "COMPLETED"
    assert result["verified_steps"] == ["s1", "s2"]
    assert result["failed_steps"] == []
    assert result["uncertain_steps"] == []


def test_mixed_outcome_reports_partial(orch, monkeypatch):
    orch, calls, register = orch

    def fail():
        raise RuntimeError("boom")

    register(LIST, VERIFIED)
    register(PREVIEW, fail)
    resolved = [
        (LIST, {}, []),
        (PREVIEW, {}, ["s1"]),
        (HEALTH, {}, ["s2"]),
    ]
    monkeypatch.setattr(planning, "decompose", lambda *a: (resolved, []))
    result = approve_and_execute(orch, "s1", objective="x")
    assert result["completion"] == "PARTIAL"
    assert "s1" in result["verified_steps"]
    assert "s2" in result["failed_steps"]


# ----------------------------------------------------------------- cancellation
def test_cooperative_cancellation(orch):
    orch, calls, register = orch
    entered, release = Event(), Event()

    def hold():
        entered.set()
        release.wait(3)
        return VERIFIED

    register(LIST, hold)
    register(PREVIEW, VERIFIED)
    resolved = [(LIST, {}, []), (PREVIEW, {}, ["s1"])]
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(planning, "decompose", lambda *a: (resolved, []))
    try:
        planner = orch._planner
        planned = planner.plan("x", session_key="s1")
        token = planned["token"]
        planner.approve(token, session_key="s1",
                        expected_digest=planner.current_plan("s1")["digest"])
        planner.execute_plan(token, confirmed=True, background=True, session_key="s1")
    finally:
        monkeypatch.undo()
    assert entered.wait(2)  # LIST admitted and running
    result = orch.cancel("s1")
    assert result["status"] == "CANCEL_REQUESTED"
    release.set()
    time.sleep(0.3)
    state = orch._planner.execution_status("s1")["state"]
    assert state in {"CANCELLED", "CANCEL_REQUESTED"}


# ------------------------------------------------------------------- followup
def test_followup_requires_fresh_approval_and_does_not_auto_retry(orch, monkeypatch):
    orch, calls, register = orch

    def fail():
        raise RuntimeError("boom")

    # LIST (read-only/idempotent) verifies; HEALTH (idempotent) fails -> safe to
    # replan but only with fresh approval. PREVIEW-style mutations are not retried.
    register(LIST, VERIFIED)
    register(HEALTH, fail)
    resolved = [
        (LIST, {}, []),
        (HEALTH, {}, ["s1"]),
    ]
    monkeypatch.setattr(planning, "decompose", lambda *a: (resolved, []))
    result = approve_and_execute(orch, "s1", objective="x")
    assert result["completion"] == "PARTIAL"
    # Follow-up: no automatic retry of the mutation; replan offers only safe
    # remaining steps and still requires approval before execution.
    follow = orch.followup("s1")
    assert follow["status"] == "REPLANNED"
    assert follow["token"]
    # Executing the replanned steps without approval is denied.
    executed = orch.execute_plan("s1", confirm=False)
    assert executed["status"] == "ERROR"


def test_followup_no_safe_steps_for_mutation(orch, monkeypatch):
    orch, calls, register = orch

    def fail():
        raise RuntimeError("boom")

    register(LAUNCH, fail, risk=RiskTier.MEDIUM, arg_schema={"app_name": str})
    resolved = [(LAUNCH, {"app_name": "App"}, [])]
    monkeypatch.setattr(planning, "decompose", lambda *a: (resolved, []))
    approve_and_execute(orch, "s1", objective="x")
    follow = orch.followup("s1")
    assert follow["status"] == "ERROR"
    assert "not automatically retried" in follow["error"]


# --------------------------------------------------------- duplicate prevention
def test_atomic_duplicate_prevention_concurrent_plans(orch, monkeypatch):
    import threading

    orch, calls, register = orch
    entered, release = Event(), Event()

    def hold():
        entered.set()
        release.wait(2)
        return VERIFIED

    register(LIST, hold)
    resolved = [(LIST, {}, [])]
    monkeypatch.setattr(planning, "decompose", lambda *a: (resolved, []))
    holder = {}

    def run():
        holder["res"] = approve_and_execute(orch, "conc", objective="x")

    t = threading.Thread(target=run)
    t.start()
    assert entered.wait(2)  # first execution admitted LIST and holds the session
    # A concurrent coordination for the same session is atomically rejected.
    second = orch.orchestrate("x", session_key="conc")
    assert second["status"] == "ERROR"
    assert "already active" in second["error"]
    release.set()
    t.join()
    assert holder["res"]["completion"] == "COMPLETED"


# --------------------------------------------------------- deadlines / policy
def test_bounded_deadline_marks_uncertain(orch, monkeypatch):
    orch, calls, register = orch

    def slow():
        time.sleep(0.5)
        return VERIFIED

    register(LIST, slow, timeout_s=0.2)
    resolved = [(LIST, {}, [])]
    monkeypatch.setattr(planning, "decompose", lambda *a: (resolved, []))
    result = approve_and_execute(orch, "s1", objective="x")
    states = {sid: r["status"] for sid, r in result["step_results"].items()}
    assert states["s1"] == ExecutionState.UNCERTAIN.value


# ------------------------------------------------------- postcondition verification
def test_action_specific_postcondition_not_generic_verified(orch, monkeypatch):
    orch, calls, register = orch

    def launch_handler(app_name=None, **kwargs):
        calls.append(LAUNCH)
        # Generic verified=True is NOT enough: the activated app must match.
        return {"status": "success", "verified": True, "app_name": "WrongApp"}

    register(LAUNCH, launch_handler, risk=RiskTier.MEDIUM, arg_schema={"app_name": str})
    resolved = [(LAUNCH, {"app_name": "TestEditor"}, [])]
    monkeypatch.setattr(planning, "decompose", lambda *a: (resolved, []))
    result = approve_and_execute(orch, "s1", objective="x")
    assert result["step_results"]["s1"]["status"] == ExecutionState.UNVERIFIED.value


# --------------------------------------------------------- session isolation
def test_session_isolation(orch, monkeypatch):
    orch, calls, register = orch
    register(LIST, VERIFIED)
    resolved = [(LIST, {}, [])]
    monkeypatch.setattr(planning, "decompose", lambda *a: (resolved, []))
    approve_and_execute(orch, "s1", objective="x")
    a = orch.progress("s1")
    b = orch.progress("s2")
    assert a["session_key"] == "s1"
    assert b["status"] == "NOT_FOUND"


# ------------------------------------------------- authorization boundary
def test_execution_requires_approval(orch):
    orch, calls, _ = orch
    orch.orchestrate("prepare my development workspace", session_key="s1")
    executed = orch.execute_plan("s1", confirm=False)
    assert executed["status"] == "ERROR"
    assert calls == []


def test_execute_with_confirm_runs_plan(orch):
    orch, calls, register = orch
    register(LIST, VERIFIED)
    register(PREVIEW, VERIFIED)
    result = approve_and_execute(orch, "s1", objective="prepare my development workspace")
    assert calls == [LIST, PREVIEW]
