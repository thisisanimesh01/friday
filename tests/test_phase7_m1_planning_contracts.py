"""Phase 7 M1 planning acceptance contracts (150 scenarios)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from friday.planning.engine import PlanningEngine


def _reject_non_json_constant(token):
    raise ValueError(f"Non-standard JSON constant: {token}")


def _load_inventory() -> list[dict]:
    text = Path(__file__).with_name("phase7_m1_planning_cases.json").read_text(encoding="utf-8")
    data = json.loads(text, parse_constant=_reject_non_json_constant)
    if not isinstance(data, dict) or not isinstance(data.get("scenarios"), list):
        raise ValueError("Unexpected acceptance inventory structure")
    return data["scenarios"]


INVENTORY = _load_inventory()


class FakeRegistry:
    """Registry view over the production registry that never dispatches."""

    def __init__(self):
        from friday.macos.registry import default_registry

        self._real = default_registry
        self.dispatches: list[tuple[str, dict]] = []

    def get(self, name):
        return self._real.get(name)

    def list_actions(self):
        return self._real.list_actions()

    def execute(self, name, **kwargs):
        self.dispatches.append((name, kwargs))
        raise AssertionError("Planning must not dispatch actions; execution requires approval.")


def _snapshot(result: dict) -> dict:
    status = result.get("status")
    if status in {"PLANNED", "EDITED"}:
        if "goal" in result:
            goal = result["goal"]
            steps = goal["steps"]
            risk = goal["risk"]
        else:
            steps = result["steps"]
            risk = result.get("risk")
            if not isinstance(risk, dict):
                from friday.planning.models import RISK_RANK
                risks = [step.get("risk", "READ_ONLY") for step in steps]
                highest = max(risks, key=lambda n: RISK_RANK.get(n, -1)) if risks else "READ_ONLY"
                risk = {
                    "highest_risk": highest,
                    "requires_confirmation": bool(result.get("requires_confirmation", False)),
                }
        return {
            "status": status,
            "actions": [step["action"] for step in steps],
            "dependencies": {step["step_id"]: list(step.get("depends_on", [])) for step in steps},
            "risk": risk.get("highest_risk", "READ_ONLY"),
            "requires_confirmation": bool(risk.get("requires_confirmation", False)),
        }
    snap = {"status": status}
    if status == "NEEDS_CLARIFICATION" and "missing_information" in result:
        snap["missing"] = result["missing_information"]
    if "error" in result:
        snap["error"] = result["error"]
    return snap


def _run_op(engine, op, session):
    kind = op["op"]
    if kind == "plan":
        return engine.plan(op["request"], params=op.get("params"), session_key=session)
    if kind == "explain":
        return engine.explain_step(session, op["index"])
    if kind == "remove":
        return engine.remove_step(session, op["index"])
    if kind == "replace":
        return engine.replace_step(session, op["index"], action=op["action"], args=op.get("args", {}))
    if kind == "why":
        return engine.current_plan(session)
    if kind == "show":
        return engine.current_plan(session)
    if kind in {"get", "approve", "execute"}:
        token = op["token"]
        if token in (None, "x"):
            current = engine.current_plan(session)
            if current.get("status") == "PLANNED":
                token = current["token"]
        if kind == "get":
            return engine.get_plan(token, session_key=op.get("session", session))
        if kind == "approve":
            return engine.approve(token, session_key=op.get("session", session))
        return engine.execute_plan(token, confirmed=op.get("confirmed", False), session_key=op.get("session", session))
    if kind == "approve":
        return engine.approve(op["token"], session_key=op.get("session", session))
    if kind == "execute":
        return engine.execute_plan(op["token"], confirmed=op.get("confirmed", False), session_key=op.get("session", session))
    if kind == "command":
        return engine.handle_command(op["text"], session_key=session)
    if kind == "cancel":
        return engine.cancel_plan(session)
    raise AssertionError(f"Unknown op {kind}")


@pytest.mark.parametrize("scenario", INVENTORY, ids=lambda s: s["id"])
def test_planning_contract(scenario):
    engine = PlanningEngine(registry=FakeRegistry())
    session = scenario["id"]
    last = None
    for op in scenario["ops"]:
        last = _run_op(engine, op, session)
    actual = _snapshot(last) if last is not None else {}
    expected = scenario["expected"]
    if expected is None:
        return
    assert actual.get("status") == expected["status"], (scenario["id"], actual, expected)
    for key in ("actions", "dependencies", "risk", "requires_confirmation", "missing", "error"):
        if key in expected:
            if key == "error":
                assert expected[key] in (actual.get("error") or ""), (scenario["id"], key, actual.get("error"), expected[key])
            else:
                assert actual.get(key) == expected[key], (scenario["id"], key, actual.get(key), expected[key])


def test_inventory_counts():
    groups = {}
    for scenario in INVENTORY:
        groups[scenario["group"]] = groups.get(scenario["group"], 0) + 1
    assert len(INVENTORY) >= 150
    assert groups.get("goal_decomposition") == 30
    assert groups.get("dependency_validation") == 25
    assert groups.get("plan_safety_and_risk_classification") >= 30
    assert groups.get("session_and_approval_integrity") == 25
    assert groups.get("conversational_editing_and_clarification") == 20
    assert groups.get("offline_provider_privacy_restrictions") == 20
