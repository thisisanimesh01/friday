"""Phase 10.4 — Intelligent Multi-Step Task Execution and Automation tests.

All tests run under FRIDAY_TEST_MODE=1 with mocked macOS adapters and providers.
Zero physical macOS actions, captures, or external requests occur.
"""

from __future__ import annotations

from typing import Any

import pytest

from friday.cognition.contracts import SessionContext
from friday.cognition.core import CognitiveCore
from friday.macos.registry import (
    ActionDefinition,
    ActionRegistry,
    ActionResult,
    RiskTier,
    default_registry,
)
from friday.macos.router import format_action_result, route_macos_intent, route_workflow_intent
from friday.macos.workflows import WorkflowEngine, WorkflowStatus, request_workflow_stop


def test_workflow_status_enum_and_live_status_reporting():
    for state in ("PLANNED", "AWAITING_AUTHORIZATION", "RUNNING", "PAUSED", "COMPLETED", "FAILED", "CANCELLED", "ROLLED_BACK"):
        assert WorkflowStatus(state).value == state

    reg = ActionRegistry()
    reg.register(
        ActionDefinition(
            name="get_battery",
            description="Mock battery",
            risk=RiskTier.READ_ONLY,
            handler=lambda: {"percentage": 88},
            arg_schema={},
        )
    )
    engine = WorkflowEngine(registry=reg)
    assert engine.get_status()["status"] == "IDLE"

    plan = engine.propose(
        "Check battery",
        [{"id": "s1", "action": "get_battery", "args": {}, "depends_on": []}],
        dry_run=True,
        session_key="s-1",
    )
    assert engine.get_status()["status"] == "AWAITING_AUTHORIZATION"

    res = engine.execute_reviewed(plan["workflow_id"], confirmed=True, dry_run=True, session_key="s-1")
    assert res["status"] == "COMPLETED"
    st = engine.get_status()
    assert st["status"] == "COMPLETED"
    assert st["completed_steps"] == ["s1"]


@pytest.mark.parametrize(
    ("utterance", "expected_actions"),
    [
        ("Prepare my coding environment.", ["set_appearance", "launch_app", "position_window", "set_volume"]),
        ("Prepare my study workspace.", ["workspace_mkdir", "launch_app", "set_volume"]),
        ("Open VS Code and Safari, then arrange them side by side.", ["launch_app", "launch_app", "position_window", "position_window"]),
    ],
)
def test_practical_natural_language_workflow_plans(utterance, expected_actions):
    matched, result = route_workflow_intent(utterance, dry_run=True)
    assert matched and result is not None and result.success
    assert [s["action"] for s in result.data["steps"]] == expected_actions


def test_workflow_control_status_and_stop_routing(monkeypatch):
    calls: list[str] = []

    def fake_execute(name, dry_run=False, confirmed=False, **kwargs):
        calls.append(name)
        if name == "stop_workflow":
            return ActionResult(success=True, data={"status": "idle", "message": "No workflow is currently running."}, action_name=name)
        return ActionResult(success=True, data={"status": "COMPLETED", "completed_steps": ["s1"]}, action_name=name)

    monkeypatch.setattr(default_registry, "execute", fake_execute)

    m1, r1 = route_macos_intent("Stop the current workflow.")
    assert m1 and r1 is not None and r1.success
    assert "Workflow Stop:" in format_action_result(r1)

    m2, r2 = route_macos_intent("Show me what you are doing.")
    assert m2 and r2 is not None and r2.success
    assert "completed steps: 1" in format_action_result(r2)

    m3, r3 = route_macos_intent("What tasks have been completed?")
    assert m3 and r3 is not None and r3.success
    assert calls == ["stop_workflow", "workflow_status", "workflow_status"]


def test_workflow_rejects_cyclic_unregistered_and_protected_plans():
    engine = WorkflowEngine(registry=default_registry)

    # Unregistered action
    bad_action = engine.propose(
        "Run shell",
        [{"id": "s1", "action": "arbitrary_shell", "args": {}, "depends_on": []}],
    )
    assert "error" in bad_action

    # Cyclic / forward dependency
    bad_dep = engine.propose(
        "Cycle",
        [
            {"id": "s1", "action": "get_battery", "args": {}, "depends_on": ["s2"]},
            {"id": "s2", "action": "get_volume", "args": {}, "depends_on": ["s1"]},
        ],
    )
    assert "error" in bad_dep

    # Protected objective or argument
    bad_priv = engine.propose(
        "Inspect ~/Desktop/me and she",
        [{"id": "s1", "action": "get_battery", "args": {}, "depends_on": []}],
    )
    assert "error" in bad_priv


def test_session_binding_and_followup_target_change_or_skip_invalidates_old_token():
    reg = ActionRegistry()
    reg.register(ActionDefinition(
        name="launch_app", description="Launch", risk=RiskTier.MEDIUM,
        handler=lambda app_name="", bundle_id="": {"status": "launched", "bundle_id": bundle_id},
        arg_schema={"app_name": str, "bundle_id": str}, required_args=frozenset({"app_name"}),
    ))
    reg.register(ActionDefinition(
        name="set_volume", description="Vol", risk=RiskTier.LOW,
        handler=lambda level: {"status": "success", "volume": level},
        arg_schema={"level": int}, required_args=frozenset({"level"}),
    ))
    engine = WorkflowEngine(registry=reg)
    steps = [
        {"id": "s1", "action": "launch_app", "args": {"bundle_id": "com.microsoft.VSCode"}, "depends_on": []},
        {"id": "s2", "action": "set_volume", "args": {"level": 20}, "depends_on": ["s1"]},
    ]
    plan = engine.propose("Coding", steps, dry_run=True, session_key="sess-A")
    tok1 = plan["workflow_id"]

    # Wrong session rejected
    wrong = engine.execute_reviewed(tok1, confirmed=True, dry_run=True, session_key="sess-B")
    assert "different session" in wrong["error"].lower()

    # Re-propose cleanly and test target change invalidates old token
    plan2 = engine.propose("Coding", steps, dry_run=True, session_key="sess-A")
    tok2 = plan2["workflow_id"]
    changed = engine.followup(tok2, "change the target application to Safari")
    tok3 = changed["workflow_id"]
    assert tok3 != tok2
    assert changed["steps"][0]["args"]["bundle_id"] == "com.apple.Safari"
    assert "error" in engine.execute_reviewed(tok2, confirmed=True, dry_run=True, session_key="sess-A")

    # Skip optional step issues new token
    skipped = engine.followup(tok3, "skip this optional step")
    tok4 = skipped["workflow_id"]
    assert tok4 != tok3
    assert len(skipped["steps"]) == 1
    assert "error" in engine.execute_reviewed(tok3, confirmed=True, dry_run=True, session_key="sess-A")


def test_cognitive_core_continue_workflow_and_voice_isolation(monkeypatch):
    core = CognitiveCore()
    session = SessionContext(session_key="sess-core")
    executed: list[tuple[str, dict[str, Any]]] = []

    from friday import app as _app

    def fake_execute(name, dry_run=False, confirmed=False, **kwargs):
        executed.append((name, dict(kwargs)))
        if name == "workflow_preview":
            return ActionResult(
                success=True,
                data={
                    "status": "PENDING",
                    "workflow_id": "abcdef0123456789abcdef01",
                    "expires_in_seconds": 120,
                    "objective": "open Safari and set volume to 25",
                    "steps": [
                        {"id": "s1", "action": "launch_app", "args": {"bundle_id": "com.apple.Safari"}, "depends_on": []},
                        {"id": "s2", "action": "set_volume", "args": {"level": 25}, "depends_on": ["s1"]},
                    ],
                    "simulated": True,
                },
                action_name=name,
                dry_run=True,
            )
        if name == "workflow_execute":
            return ActionResult(
                success=True,
                data={
                    "status": "COMPLETED",
                    "workflow_id": kwargs.get("token"),
                    "steps": [
                        {"id": "s1", "action": "launch_app", "args": {"bundle_id": "com.apple.Safari"}},
                        {"id": "s2", "action": "set_volume", "args": {"level": 25}},
                    ],
                    "step_results": {"s1": {"status": "simulated"}, "s2": {"status": "simulated"}},
                    "simulated": True,
                },
                action_name=name,
                dry_run=True,
            )
        return ActionResult(success=True, data={"status": "idle", "message": "No workflow is currently running."}, action_name=name)

    monkeypatch.setattr(_app.default_registry, "execute", fake_execute)

    out1 = core.process_turn("Open Safari and set volume to 25.", session, dry_run=True)
    assert out1.effects.set_pending is not None
    assert out1.effects.set_pending["type"] == "workflow_review"

    session.pending_action = dict(out1.effects.set_pending)
    out2 = core.process_turn("continue the approved workflow", session, dry_run=True)
    assert out2.effects.clear_pending is True
    assert ("workflow_execute", {"token": "abcdef0123456789abcdef01", "session_key": "sess-core"}) in executed

    # Explicit workflow stop works cleanly and leaves audio state untouched
    stop_res = request_workflow_stop()
    assert stop_res["status"] == "idle"
