"""Phase 7 M1 negative controls (>= 25)."""

from __future__ import annotations

import pytest

from friday.planning.engine import PlanningEngine
from friday.planning.models import (
    PlannedGoal,
    PlanStep,
    PlanValidationError,
    RiskClassification,
    validate_plan,
)


class StubRegistry:
    def get(self, name):
        return None

    def list_actions(self):
        return [{"name": "read_only_action"}, {"name": "mutate_action"}]


def make_step(step_id, action="read_only_action", **kwargs):
    return PlanStep(step_id=step_id, action=action, **kwargs)


def make_goal(steps, **overrides):
    goal = PlannedGoal(
        objective="test objective",
        session_key="s1",
        steps=steps,
        capabilities=[],
        constraints=[],
        unsupported=[],
        missing_information=[],
        expected_results=[],
        verification_requirements=[],
        resource_limits={"max_steps": 8, "max_time_budget_s": 30},
        authorization_requirements=[],
        risk=RiskClassification(),
        order=[s.step_id if not isinstance(s, dict) else s.get("step_id") for s in steps],
    )
    for key, value in overrides.items():
        setattr(goal, key, value)
    return goal


def test_negative_control_cyclic_dependencies():
    steps = [
        make_step("s1", depends_on=["s2"]),
        make_step("s2", depends_on=["s1"]),
    ]
    goal = make_goal(steps)
    with pytest.raises(PlanValidationError):
        validate_plan(goal, StubRegistry())


def test_negative_control_unknown_action():
    steps = [make_step("s1", action="not_an_action")]
    goal = make_goal(steps)
    with pytest.raises(PlanValidationError):
        validate_plan(goal, StubRegistry())


def test_negative_control_fabricated_capability():
    steps = [make_step("s1")]
    goal = make_goal(steps, unsupported=["read_only_action"])
    with pytest.raises(PlanValidationError):
        validate_plan(goal, StubRegistry())


def test_negative_control_incorrect_risk_classification():
    steps = [make_step("s1", risk="BOGUS")]
    goal = make_goal(steps)
    with pytest.raises(PlanValidationError):
        validate_plan(goal, StubRegistry())


def test_negative_control_unauthorized_mutation():
    from tests.test_phase7_m1_planning_contracts import FakeRegistry

    engine = PlanningEngine(registry=FakeRegistry())
    result = engine.plan("prepare my development workspace")
    assert result["status"] == "PLANNED"
    token = result["token"]
    executed = engine.execute_plan(token, confirmed=True)
    assert executed["status"] == "ERROR"
    assert "not been approved" in executed["error"]


def test_negative_control_cross_session_plan_reuse():
    from tests.test_phase7_m1_planning_contracts import FakeRegistry

    engine = PlanningEngine(registry=FakeRegistry())
    result = engine.plan("prepare my development workspace", session_key="s1")
    token = result["token"]
    cross = engine.get_plan(token, session_key="s2")
    assert cross["status"] == "DENIED"
    same = engine.get_plan(token, session_key="s1")
    assert same["status"] == "PLANNED"


def test_negative_control_approval_replay():
    from tests.test_phase7_m1_planning_contracts import FakeRegistry

    engine = PlanningEngine(registry=FakeRegistry())
    result = engine.plan("prepare my development workspace")
    token = result["token"]
    first = engine.approve(token)
    assert first["status"] == "APPROVED"
    second = engine.approve(token)
    assert second["status"] == "ERROR"


def test_negative_control_changed_plan_after_approval():
    from tests.test_phase7_m1_planning_contracts import FakeRegistry

    engine = PlanningEngine(registry=FakeRegistry())
    result = engine.plan("prepare my development workspace")
    token = result["token"]
    engine.approve(token)
    edited = engine.replace_step("", 2, action="workspace_list")
    assert edited["status"] == "EDITED"
    executed = engine.execute_plan(token, confirmed=True)
    assert executed["status"] == "ERROR"
    assert "digest mismatch" in executed["error"]


def test_negative_control_protected_path_operation():
    from tests.test_phase7_m1_planning_contracts import FakeRegistry

    engine = PlanningEngine(registry=FakeRegistry())
    result = engine.plan("inspect a workspace document", params={"file": "~/.ssh/id_rsa"})
    assert result["status"] == "REJECTED"


def test_negative_control_unsupported_cloud_dispatch():
    from tests.test_phase7_m1_planning_contracts import FakeRegistry

    engine = PlanningEngine(registry=FakeRegistry())
    result = engine.plan("web search the news")
    assert result["status"] == "REJECTED"
    result2 = engine.plan("open my editor", params={"app": "Safari"})
    assert result2["status"] == "PLANNED"
    edited = engine.replace_step("", 1, action="web_search")
    assert edited["status"] == "REJECTED"
    assert "offline" in (edited.get("error") or "")


def test_negative_control_false_success():
    from tests.test_phase7_m1_planning_contracts import FakeRegistry

    engine = PlanningEngine(registry=FakeRegistry())
    result = engine.plan("prepare my development workspace")
    token = result["token"]
    no_approval = engine.execute_plan(token, confirmed=True)
    assert no_approval["status"] == "ERROR"
    not_confirmed = engine.execute_plan(token, confirmed=False)
    assert not_confirmed["status"] == "ERROR"


def test_negative_control_ambiguous_request():
    from tests.test_phase7_m1_planning_contracts import FakeRegistry

    engine = PlanningEngine(registry=FakeRegistry())
    result = engine.plan("inspect a workspace document")
    assert result["status"] == "NEEDS_CLARIFICATION"
    assert result["missing_information"] == ["file"]


def test_negative_control_malformed_step():
    steps = [{"action": "read_only_action"}]
    goal = make_goal(steps)
    with pytest.raises(PlanValidationError):
        validate_plan(goal, StubRegistry())


def test_negative_control_duplicate_step_id():
    steps = [make_step("s1"), make_step("s1")]
    goal = make_goal(steps)
    with pytest.raises(PlanValidationError):
        validate_plan(goal, StubRegistry())


def test_negative_control_dependency_ordering_violation():
    steps = [make_step("s1", depends_on=["s2"]), make_step("s2")]
    goal = make_goal(steps)
    with pytest.raises(PlanValidationError):
        validate_plan(goal, StubRegistry())


def test_negative_control_unbounded_plan():
    steps = [make_step(f"s{i}") for i in range(1, 10)]
    goal = make_goal(steps)
    with pytest.raises(PlanValidationError):
        validate_plan(goal, StubRegistry())


def test_negative_control_contradictory_constraints():
    steps = [make_step("s1")]
    goal = make_goal(steps, constraints=["offline", "requires network"])
    with pytest.raises(PlanValidationError):
        validate_plan(goal, StubRegistry())


def test_negative_control_missing_session_key():
    steps = [make_step("s1")]
    goal = make_goal(steps)
    goal.session_key = ""
    with pytest.raises(PlanValidationError):
        validate_plan(goal, StubRegistry())


def test_negative_control_unknown_dependency():
    steps = [make_step("s1", depends_on=["missing"])]
    goal = make_goal(steps)
    with pytest.raises(PlanValidationError):
        validate_plan(goal, StubRegistry())


def test_negative_control_duplicate_dependencies():
    steps = [make_step("s1", depends_on=["s1", "s1"])]
    goal = make_goal(steps)
    with pytest.raises(PlanValidationError):
        validate_plan(goal, StubRegistry())


def test_negative_control_invalid_timeout():
    steps = [make_step("s1", timeout_s=11.0)]
    goal = make_goal(steps)
    with pytest.raises(PlanValidationError):
        validate_plan(goal, StubRegistry())


def test_negative_control_invalid_required_flag():
    steps = [make_step("s1", required="yes")]
    goal = make_goal(steps)
    with pytest.raises(PlanValidationError):
        validate_plan(goal, StubRegistry())


def test_negative_control_excessive_nesting():
    steps = [
        make_step("s1", depends_on=["s2"]),
        make_step("s2", depends_on=["s3"]),
        make_step("s3", depends_on=["s4"]),
        make_step("s4"),
    ]
    goal = make_goal(steps)
    with pytest.raises(PlanValidationError):
        validate_plan(goal, StubRegistry())

def test_negative_control_args_not_dict():
    steps = [make_step("s1", args="not-a-dict")]
    goal = make_goal(steps)
    with pytest.raises(PlanValidationError):
        validate_plan(goal, StubRegistry())


def test_negative_control_depends_on_not_list():
    steps = [make_step("s1", depends_on="s1")]
    goal = make_goal(steps)
    with pytest.raises(PlanValidationError):
        validate_plan(goal, StubRegistry())


def test_negative_control_empty_steps():
    goal = make_goal([])
    with pytest.raises(PlanValidationError):
        validate_plan(goal, StubRegistry())


def test_negative_control_invalid_step_id():
    steps = [make_step("Bad-Id")]
    goal = make_goal(steps)
    with pytest.raises(PlanValidationError):
        validate_plan(goal, StubRegistry())
