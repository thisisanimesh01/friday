"""Batch B acceptance contracts using the production core and registry dispatch."""

from __future__ import annotations

import time
from dataclasses import replace
from threading import Event

import pytest

from friday.cognition.contracts import SessionContext, TurnKind
from friday.cognition.core import CognitiveCore
from friday.macos.registry import ActionDefinition, ActionRegistry, RiskTier
from friday.planning import conversation
from friday.planning import engine as planning
from friday.planning.models import ExecutionState, PlanExecution, PlanValidationError, validate_plan

LIST = "workspace_list"
PREVIEW = "workspace_organize_preview"
HEALTH = "get_system_health"
CREATE = "Make a plan to prepare my development workspace."
APPROVE = "Authorize my plan."
EXECUTE = "Run the approved plan."
VERIFIED = {"status": "success", "verified": True}
UNVERIFIED = {"status": "success", "summary": "A handler return is not evidence."}


@pytest.fixture
def system(monkeypatch):
    calls = []
    registry = ActionRegistry()
    # Keep the normal ActionRegistry validation, confirmation, and dispatch
    # path. Only native handlers and audit writes are simulated.
    monkeypatch.setattr("friday.macos.registry.record_audit_log", lambda *a, **kw: None)

    def register(action, outcome=VERIFIED, **policy):
        def handler():
            calls.append(action)
            return outcome() if callable(outcome) else dict(outcome)

        registry.register(ActionDefinition(
            name=action, description="Simulated local adapter",
            risk=policy.pop("risk", RiskTier.READ_ONLY), handler=handler, **policy,
        ))

    for action in (LIST, PREVIEW, HEALTH):
        register(action)
    planner = planning.PlanningEngine(registry=registry)
    monkeypatch.setattr(conversation, "get_planning_engine", lambda: planner)
    core = CognitiveCore()
    owner = SessionContext(session_key="test-owner", mode="offline", user_initiated=True)
    other = SessionContext(session_key="test-other", mode="offline", user_initiated=True)
    return core, owner, other, planner, calls, register


def turn(core, session, text, **options):
    outcome = core.process_turn(text, session, **options)
    assert outcome.kind is TurnKind.RESPOND
    assert not outcome.record
    return outcome.response


def eventually(planner, owner, expected):
    for _ in range(200):
        result = planner.execution_status(owner.session_key)
        if result.get("state") == expected:
            return result
        time.sleep(0.005)
    pytest.fail(f"Expected {expected}; got {result}")


# Thirty direct conversation contracts. Every listed command enters CognitiveCore.
@pytest.mark.parametrize(("text", "expected"), [
    ("Create a plan for prepare my development workspace", "Plan for prepare"),
    ("Create a plan for this task: prepare my development workspace.", "Plan for prepare"),
    ("Please make a plan to list my workspaces.", "Plan for list"),
    ("Friday, build me a plan to check system health.", "Plan for check"),
    ("Draft a plan for: check system health.", "Plan for check"),
    ("Show my current plan.", "Plan for prepare"),
    ("Display the plan.", "Plan for prepare"),
    ("Review this plan.", "Plan for prepare"),
    ("Explain the second step.", "Step 2 uses workspace organize preview"),
    ("Describe step 1.", "Step 1 uses workspace list"),
    ("Explain the third step.", "does not exist"),
    ("Remove the second step.", "Plan updated"),
    ("Delete step 1.", "must be an earlier step"),
    ("Drop step 2.", "Plan updated"),
    ("Replace the second step with workspace list.", "Plan updated"),
    ("Change step 2 with get system health.", "Plan updated"),
    ("Replace step 2 with capture screen.", "unavailable"),
    ("Replace step 2 with run workflow.", "unavailable"),
    ("Make a plan to open my editor.", "Provide app"),
    ("Make a plan to open my editor | app='Test Editor'", "Unknown action"),
    ("Make a plan to open my editor | app", "Use unique name=value"),
    ("Make a plan to guess my meaning.", "No decomposition rule"),
    ("Approve this plan.", "Plan authorized"),
    ("Authorize my current plan.", "Plan authorized"),
    (EXECUTE, "has not been approved"),
    ("Show execution progress.", "awaiting approval"),
    ("Check execution status.", "awaiting approval"),
    ("Show the execution result.", "awaiting approval"),
    ("Cancel this plan.", "cancelled"),
    ("Abort my current plan.", "cancelled"),
])
def test_conversation_contract(system, text, expected):
    core, owner, _, _, calls, _ = system
    assert "Plan for" in turn(core, owner, CREATE)
    assert expected in turn(core, owner, text)
    assert calls == []


@pytest.mark.parametrize("text", [
    "Don't execute the approved plan.",
    "If I say execute the approved plan, what happens?",
    "What does execute the approved plan mean?",
    "Execute the approved plan?",
    "Execute the approved plan or just show it.",
    "He said execute the approved plan.",
])
def test_non_imperative_never_dispatches(system, text):
    core, owner, _, planner, calls, _ = system
    turn(core, owner, CREATE)
    turn(core, owner, APPROVE)
    core.process_turn(text, owner, dry_run=False)
    assert planner.execution_status(owner.session_key)["state"] == "AUTHORIZED"
    assert calls == []


@pytest.mark.parametrize(("scope", "expected"), [
    ("other", "No current plan"),
    ("missing_identity", "active conversation session"),
    ("untrusted", "direct request"),
    ("private", "unavailable in private sessions"),
    ("dry_run", "preview plans only"),
    ("conversation_test", "preview plans only"),
    ("pending", "Resolve the pending confirmation"),
])
def test_execution_authorization_boundary(system, scope, expected):
    core, owner, other, _, calls, _ = system
    turn(core, owner, CREATE)
    turn(core, owner, APPROVE)
    session = {
        "other": other,
        "missing_identity": replace(owner, session_key=""),
        "untrusted": replace(owner, user_initiated=False),
        "private": replace(owner, mode="private"),
        "pending": replace(owner, pending_action={"type": "action"}),
    }.get(scope, owner)
    options = {scope: True} if scope in {"dry_run", "conversation_test"} else {}
    assert expected in turn(core, session, EXECUTE, **options)
    assert calls == []


def test_voiced_session_can_review_and_execute(system):
    core, owner, other, planner, calls, _ = system
    assert "Plan for" in turn(core, owner, CREATE)
    speech = replace(owner, input_source="voice")
    assert "Plan authorized" in turn(core, speech, APPROVE)
    assert "No current plan" in turn(core, other, EXECUTE)
    assert "running" in turn(core, speech, EXECUTE)
    receipt = eventually(planner, owner, "VERIFIED_SUCCESS")
    assert calls == [LIST, PREVIEW]
    assert receipt["execution_id"]
    assert len({step["step_execution_id"] for step in receipt["step_results"].values()}) == 2
    assert "verified success" in turn(core, owner, "Show the execution result.")
    assert "already used" in turn(core, speech, EXECUTE)
    assert calls == [LIST, PREVIEW]


def test_progress_and_cancel_while_registry_is_in_flight(system):
    core, owner, other, planner, calls, register = system
    entered, release = Event(), Event()

    def hold():
        entered.set()
        assert release.wait(4)
        return VERIFIED

    register(LIST, hold)
    turn(core, owner, CREATE)
    turn(core, owner, APPROVE)
    assert "running" in turn(core, owner, EXECUTE)
    try:
        assert entered.wait(2)
        assert "Concurrent execution" in turn(core, owner, EXECUTE)
        assert "s1 workspace list: running" in turn(core, owner, "Show execution progress.")
        assert "No current plan" in turn(core, other, "Cancel this plan.")
        assert "may still finish" in turn(core, owner, "Cancel this plan.")
        assert planner.execution_status(owner.session_key)["state"] == "CANCEL_REQUESTED"
    finally:
        release.set()
    receipt = eventually(planner, owner, "CANCELLED")
    assert calls == [LIST]
    assert receipt["step_results"]["s1"]["status"] == "VERIFIED_SUCCESS"
    assert "s2" not in receipt["step_results"]


def test_cancel_before_execution_is_terminal(system):
    core, owner, _, planner, calls, _ = system
    turn(core, owner, CREATE)
    token = planner.current_plan(owner.session_key)["token"]
    turn(core, owner, APPROVE)
    assert "cancelled" in turn(core, owner, "Cancel this plan.")
    assert planner.execute_plan(token, confirmed=True, session_key=owner.session_key)["status"] == "ERROR"
    assert planner.execution_status(owner.session_key)["state"] == "CANCELLED"
    assert calls == []


def test_approval_invalidated_by_edit(system):
    core, owner, _, planner, calls, _ = system
    turn(core, owner, CREATE)
    turn(core, owner, APPROVE)
    turn(core, owner, "Remove the second step.")
    assert planner.execution_status(owner.session_key)["state"] == "AWAITING_APPROVAL"
    assert "digest mismatch" in turn(core, owner, EXECUTE)
    assert "already used" in turn(core, owner, APPROVE)
    assert calls == []


@pytest.mark.parametrize("policy", [
    {"requires_confirmation": True},
    {"risk": RiskTier.HIGH},
    {"risk": RiskTier.CRITICAL},
    {"forward_confirmation": True},
    {"requires_network": True},
])
def test_registry_policy_change_cannot_be_bypassed(system, policy):
    core, owner, _, planner, calls, register = system
    turn(core, owner, CREATE)
    turn(core, owner, APPROVE)
    register(LIST, **policy)
    turn(core, owner, EXECUTE)
    result = eventually(planner, owner, "BLOCKED")
    assert [item["status"] for item in result["step_results"].values()] == ["BLOCKED", "BLOCKED"]
    assert calls == []


V, U, F, B = "VERIFIED_SUCCESS", "UNVERIFIED", "FAILED", "BLOCKED"
P = "PARTIAL_SUCCESS"

# Independent graph and outcome contracts. Each tuple prescribes the expected
# terminal state, exact step states, and ordered handler calls.
@pytest.mark.parametrize(("edges", "modes", "terminal", "states", "dispatches"), [
    (("", "1", "2"), "vvv", V, (V,V,V), (LIST,PREVIEW,HEALTH)),
    (("", "1", "2"), "uvv", U, (U,B,B), (LIST,)),
    (("", "1", "2"), "fvv", F, (F,B,B), (LIST,)),
    (("", "1", "2"), "vuv", P, (V,U,B), (LIST,PREVIEW)),
    (("", "1", "2"), "vfv", P, (V,F,B), (LIST,PREVIEW)),
    (("", "1", "2"), "vvu", P, (V,V,U), (LIST,PREVIEW,HEALTH)),
    (("", "1", "2"), "vvf", P, (V,V,F), (LIST,PREVIEW,HEALTH)),
    (("", "1", "1"), "vuv", P, (V,U,V), (LIST,PREVIEW,HEALTH)),
    (("", "1", "1"), "vfv", P, (V,F,V), (LIST,PREVIEW,HEALTH)),
    (("", "1", "1"), "uvv", U, (U,B,B), (LIST,)),
    (("", "", "12"), "vvv", V, (V,V,V), (LIST,PREVIEW,HEALTH)),
    (("", "", "12"), "uvv", P, (U,V,B), (LIST,PREVIEW)),
    (("", "", "12"), "vuv", P, (V,U,B), (LIST,PREVIEW)),
    (("", "", "12"), "fuv", F, (F,U,B), (LIST,PREVIEW)),
    (("", "", "12"), "uuv", U, (U,U,B), (LIST,PREVIEW)),
    (("", "", "1"), "vfv", P, (V,F,V), (LIST,PREVIEW,HEALTH)),
    (("", "", "1"), "uvv", P, (U,V,B), (LIST,PREVIEW)),
    (("", "", "2"), "fvv", P, (F,V,V), (LIST,PREVIEW,HEALTH)),
    (("", "", "2"), "vuv", P, (V,U,B), (LIST,PREVIEW)),
    (("", "", ""), "ffv", P, (F,F,V), (LIST,PREVIEW,HEALTH)),
    (("", "", ""), "uuv", P, (U,U,V), (LIST,PREVIEW,HEALTH)),
    (("", "", ""), "uuu", U, (U,U,U), (LIST,PREVIEW,HEALTH)),
    (("", "", ""), "fff", F, (F,F,F), (LIST,PREVIEW,HEALTH)),
    (("", "1", "12"), "vvv", V, (V,V,V), (LIST,PREVIEW,HEALTH)),
    (("", "1", "12"), "vuv", P, (V,U,B), (LIST,PREVIEW)),
])
def test_graph_execution_contract(system, monkeypatch, edges, modes, terminal, states, dispatches):
    core, owner, _, planner, calls, register = system

    def fail():
        raise RuntimeError("Simulated adapter failure")

    actions = (LIST, PREVIEW, HEALTH)
    outcomes = {"v": VERIFIED, "u": UNVERIFIED, "f": fail}
    for action, mode in zip(actions, modes, strict=True):
        register(action, outcomes[mode], timeout_s=1.0)
    resolved = [(action, {}, [f"s{i}" for i in deps]) for action, deps in zip(actions, edges, strict=True)]
    monkeypatch.setattr(planning, "decompose", lambda *a: (resolved, []))
    turn(core, owner, CREATE)
    turn(core, owner, APPROVE)
    turn(core, owner, EXECUTE)
    result = eventually(planner, owner, terminal)
    assert tuple(item["status"] for item in result["step_results"].values()) == states
    assert tuple(calls) == dispatches


@pytest.mark.parametrize(("initial", "target"), [
    (ExecutionState.PLANNED, ExecutionState.RUNNING),
    (ExecutionState.AWAITING_APPROVAL, ExecutionState.VERIFIED_SUCCESS),
    (ExecutionState.AUTHORIZED, ExecutionState.VERIFIED_SUCCESS),
    (ExecutionState.RUNNING, ExecutionState.AUTHORIZED),
    (ExecutionState.RUNNING, ExecutionState.CANCELLED),
    (ExecutionState.CANCEL_REQUESTED, ExecutionState.VERIFIED_SUCCESS),
    (ExecutionState.CANCELLED, ExecutionState.RUNNING),
    (ExecutionState.VERIFIED_SUCCESS, ExecutionState.RUNNING),
])
def test_invalid_transition_is_rejected(initial, target):
    execution = PlanExecution(initial)
    with pytest.raises(ValueError, match="Invalid transition"):
        execution.transition(target)
    assert execution.state is initial


def test_inconsistent_approved_order_is_invalid(system):
    _, owner, _, planner, _, _ = system
    token = planner.plan("prepare my development workspace", session_key=owner.session_key)["token"]
    goal = planner._plans[token]["goal"]
    with pytest.raises(PlanValidationError, match="prerequisites before"):
        validate_plan(replace(goal, order=["s2", "s1"]), planner.registry)


def test_time_budget_prevents_new_step(system, monkeypatch):
    core, owner, _, planner, calls, _ = system
    turn(core, owner, CREATE)
    turn(core, owner, APPROVE)
    monkeypatch.setattr(planning, "MAX_PLAN_SECONDS", 0)
    turn(core, owner, EXECUTE)
    eventually(planner, owner, "BLOCKED")
    assert calls == []


def test_registry_timeout_is_uncertain(system):
    from subprocess import TimeoutExpired

    core, owner, _, planner, calls, register = system

    def timeout():
        raise TimeoutExpired("simulated native adapter", 1)

    register(LIST, timeout)
    turn(core, owner, CREATE)
    turn(core, owner, APPROVE)
    turn(core, owner, EXECUTE)
    result = eventually(planner, owner, "UNCERTAIN")
    assert calls == [LIST]
    assert [item["status"] for item in result["step_results"].values()] == ["UNCERTAIN", "BLOCKED"]



@pytest.mark.parametrize(("raw", "confidence", "allowed"), [
    (EXECUTE, 0.95, True),
    (EXECUTE, 0.55, False),
    (EXECUTE, None, False),
    ("Don't execute the approved plan.", 0.95, False),
])
def test_speech_pipeline_preserves_authorization_intent(system, raw, confidence, allowed):
    from friday.audio.speech_pipeline import MultilingualSpeechPipeline
    from friday.audio.stt import TranscriptionResult

    core, owner, _, planner, calls, _ = system

    class SimulatedSTT:
        def transcribe_pcm16(self, *args, **kwargs):
            return TranscriptionResult(EXECUTE, "en", 1.0, confidence, raw_text=raw)

    turn(core, owner, CREATE)
    turn(core, owner, APPROVE)
    speech = MultilingualSpeechPipeline(core=core, stt_engine=SimulatedSTT())
    response = speech.process(b"\0\0", session=owner, response_language="en")
    assert response.model_calls == 0
    assert response.audio is None
    assert owner.conversation_history == []
    if allowed:
        assert response.ok
        eventually(planner, owner, "VERIFIED_SUCCESS")
        assert calls == [LIST, PREVIEW]
    else:
        assert not response.ok
        assert planner.execution_status(owner.session_key)["state"] == "AUTHORIZED"
        assert calls == []



def test_approval_rejects_a_stale_review_snapshot(system):
    core, owner, _, planner, calls, _ = system
    turn(core, owner, CREATE)
    review = planner.current_plan(owner.session_key)
    turn(core, owner, "Remove the second step.")
    denied = planner.approve(review["token"], owner.session_key, expected_digest=review["digest"])
    assert denied["status"] == "ERROR"
    assert "changed before approval" in denied["error"]
    assert planner.execution_status(owner.session_key)["state"] == "AWAITING_APPROVAL"
    assert calls == []


def test_progress_snapshot_cannot_forge_completion(system):
    core, owner, _, planner, calls, _ = system
    turn(core, owner, CREATE)
    snapshot = planner.execution_status(owner.session_key)
    snapshot["state"] = "VERIFIED_SUCCESS"
    snapshot["step_results"]["s1"] = {"status": "VERIFIED_SUCCESS"}
    assert planner.execution_status(owner.session_key)["state"] == "AWAITING_APPROVAL"
    assert not planner.execution_status(owner.session_key)["step_results"]
    assert calls == []
