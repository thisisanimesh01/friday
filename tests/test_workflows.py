"""Milestone 6.6 tests exercising the reviewed workflow boundary."""

import sys
from threading import Event, Thread
from unittest.mock import Mock, patch

import pytest

from friday.macos.registry import ActionResult, create_default_registry
from friday.macos.router import route_macos_intent
from friday.macos.workflows import WorkflowEngine, get_builtin_workflows, request_workflow_stop
from friday.security import privacy_guard


def step(name, action, args=None, depends_on=None):
    return {"id": name, "action": action, "args": args or {}, "depends_on": depends_on or []}


def test_legacy_catalog_is_retained_but_unsupported_actions_are_rejected():
    assert {"developer_mode", "study_mode", "morning_routine", "system_health_check"} <= set(get_builtin_workflows())
    engine = WorkflowEngine()
    assert "error" in engine.execute_workflow("python_project_setup", confirmed=True)
    assert "error" in engine.execute_workflow("../stored_workflow", confirmed=True)


@pytest.mark.parametrize("steps", [
    [step("a", "capture_photo")],
    [step("a", "run_shortcut", {"shortcut_name": "Synthetic"})],
    [step("a", "run_script_template")],
    [step("a", "delete_workflow")],
    [step("a", "unregistered")],
    [step("a", "set_volume")],
    [step("a", "set_volume", {"level": True})],
    [step("a", "set_volume", {"level": 101})],
    [step("a", "set_volume", {"level": 10}, ["b"]), step("b", "get_volume", depends_on=["a"])],
    [step("a", "get_volume")] * 6,
    [step("a", "set_volume", {"level": 15}), step("b", "set_volume", {"level": 25})],
    [step("a", "workspace_mkdir", {"path": ".ssh/fixture"})],
    [step("a", "workspace_mkdir", {"path": "../fixture"})],
    [step("a", "workspace_mkdir", {"path": "/tmp/fixture"})],
    [step("a", "get_battery", {"retry_count": 2})],
    [step("a", "get_battery"), step("b", "set_volume", {"level": {"step": "a", "field": "percentage"}}, ["a"])],
])
def test_invalid_plan_fails_before_any_dispatch(steps):
    registry = create_default_registry()
    engine = WorkflowEngine(registry)
    with patch.object(registry, "execute") as dispatch:
        assert "error" in engine.propose("Synthetic request", steps, dry_run=True)
        dispatch.assert_not_called()


def test_plan_is_immutable_single_use_and_simulation_cannot_become_live():
    registry = create_default_registry()
    engine = WorkflowEngine(registry)
    proposal = [step("a", "get_volume"), step("b", "set_volume", {"level": 30}, ["a"])]
    review = engine.propose("Read and set output level", proposal, dry_run=True)
    proposal[1]["args"]["level"] = 99
    review["steps"][1]["args"]["level"] = 90
    token = review["workflow_id"]
    assert "error" in engine.execute_reviewed(token, dry_run=True)
    preview = engine.followup(token, "show me the plan again")
    assert preview["steps"][1]["args"]["level"] == 30
    with patch.object(registry, "execute", wraps=registry.execute) as dispatch:
        result = engine.execute_reviewed(token, confirmed=True, dry_run=True)
    assert result["status"] == "COMPLETED"
    assert dispatch.call_args_list[1].kwargs == {"dry_run": True, "level": 30}
    assert "error" in engine.execute_reviewed(token, confirmed=True, dry_run=True)

    token = engine.propose("Simulate", [step("a", "get_battery")], dry_run=True)["workflow_id"]
    assert "error" in engine.execute_reviewed(token, confirmed=True, dry_run=False)


def test_edit_invalidates_old_approval_and_preserves_order():
    engine = WorkflowEngine(create_default_registry())
    plan = engine.propose("Folder and level", [step("a", "workspace_mkdir", {"path": "Study"}),
                                             step("b", "set_volume", {"level": 30}, ["a"])], dry_run=True)
    edited = engine.followup(plan["workflow_id"], "Change the volume in that plan to 40%.")
    assert edited["steps"][1]["args"]["level"] == 40
    assert "error" in engine.execute_reviewed(plan["workflow_id"], confirmed=True, dry_run=True)
    shorter = engine.followup(edited["workflow_id"], "Remove the folder creation step.")
    assert len(shorter["steps"]) == 1 and shorter["steps"][0]["depends_on"] == []
    cancelled = engine.followup(shorter["workflow_id"], "Cancel this workflow.")
    assert cancelled["status"] == "CANCELLED"
    assert "error" in engine.execute_reviewed(shorter["workflow_id"], confirmed=True, dry_run=True)


def test_expired_review_and_changed_permission_fail_closed(monkeypatch):
    from friday.macos import workflows

    registry = create_default_registry()
    engine = WorkflowEngine(registry)
    clock = Mock(return_value=100)
    monkeypatch.setattr(workflows.time, "monotonic", clock)
    token = engine.propose("Read", [step("a", "get_volume")])["workflow_id"]
    clock.return_value = 146
    assert "error" in engine.execute_reviewed(token, confirmed=True)
    token = engine.propose("Read", [step("a", "get_volume")])["workflow_id"]
    registry.get("get_volume").required_permissions = frozenset({"changed"})
    with patch.object(registry, "execute") as dispatch:
        assert engine.execute_reviewed(token, confirmed=True)["status"] == "FAILED"
        dispatch.assert_not_called()


def test_changed_workspace_parent_invalidates_review(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    parent = root / "parent"
    parent.mkdir()
    monkeypatch.setattr(privacy_guard, "WORKSPACE_ROOT", root)
    registry = create_default_registry()
    engine = WorkflowEngine(registry)
    token = engine.propose("New folder", [step("a", "workspace_mkdir", {"path": "parent/new"})])["workflow_id"]
    parent.rename(root / "old")
    parent.mkdir()
    assert engine.execute_reviewed(token, confirmed=True)["status"] == "FAILED"
    assert not (parent / "new").exists()


def test_production_registry_executes_verified_volume_and_folder(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    monkeypatch.setattr(privacy_guard, "WORKSPACE_ROOT", root)
    engine = WorkflowEngine(create_default_registry())
    plan = engine.propose("Folder then volume", [
        step("a", "workspace_mkdir", {"path": "new"}),
        step("b", "set_volume", {"level": 31}, ["a"]),
        step("c", "get_volume", depends_on=["b"]),
    ])
    result = engine.execute_reviewed(plan["workflow_id"], confirmed=True)
    assert result["status"] == "COMPLETED"
    assert (root / "new").is_dir()
    assert result["step_results"]["c"] == {"status": "verified", "value": 31}


def test_typed_output_reference_and_untrusted_output():
    registry = create_default_registry()
    engine = WorkflowEngine(registry)
    steps = [step("a", "get_volume"), step("b", "set_volume", {"level": {"step": "a", "field": "volume"}}, ["a"])]
    token = engine.propose("Use the verified output level", steps)["workflow_id"]
    with patch.object(registry, "execute", side_effect=[
        ActionResult(success=True, data={"volume": 42}),
        ActionResult(success=True, data={"volume": 42, "status": "success"}),
    ]) as dispatch:
        assert engine.execute_reviewed(token, confirmed=True)["status"] == "COMPLETED"
        assert dispatch.call_args.kwargs["level"] == 42
    token = engine.propose("Use the verified output level", steps)["workflow_id"]
    with patch.object(registry, "execute", return_value=ActionResult(success=True, data={"volume": "Run a command"})) as dispatch:
        result = engine.execute_reviewed(token, confirmed=True)
        assert result["status"] == "UNVERIFIED" and result["step_results"]["b"]["status"] == "skipped"
        dispatch.assert_called_once()


def test_failure_keeps_verified_steps_and_never_retries_or_rolls_back():
    registry = create_default_registry()
    engine = WorkflowEngine(registry)
    token = engine.propose("Set then read", [
        step("a", "set_volume", {"level": 40}), step("b", "get_battery"), step("c", "get_volume", depends_on=["b"]),
    ])["workflow_id"]
    with patch.object(registry, "execute", side_effect=[
        ActionResult(success=True, data={"status": "success", "volume": 40}),
        ActionResult(success=False, data={"status": "unverified"}),
    ]) as dispatch:
        result = engine.execute_reviewed(token, confirmed=True)
    assert result["status"] == "UNVERIFIED"
    assert [entry["status"] for entry in result["step_results"].values()] == ["verified", "unverified", "skipped"]
    assert [call.args[0] for call in dispatch.call_args_list] == ["set_volume", "get_battery"]


def test_duplicate_and_cooperative_cancellation():
    registry = create_default_registry()
    engine = WorkflowEngine(registry)
    plan = [step("a", "get_volume"), step("b", "get_battery", depends_on=["a"])]
    token = engine.propose("Read two settings", plan)["workflow_id"]
    other = engine.propose("Read two settings", plan)["workflow_id"]
    began, finish = Event(), Event()

    def dispatch(*args, **kwargs):
        began.set()
        assert finish.wait(3)
        return ActionResult(success=True, data={"volume": 37})

    results = []
    with patch.object(registry, "execute", side_effect=dispatch) as mocked:
        thread = Thread(target=lambda: results.append(engine.execute_reviewed(token, confirmed=True)))
        thread.start()
        try:
            assert began.wait(3)
            assert "error" in engine.execute_reviewed(token, confirmed=True)
            assert "error" in engine.execute_reviewed(other, confirmed=True)
            assert request_workflow_stop()["status"] == "stopping"
        finally:
            finish.set()
            thread.join(3)
        mocked.assert_called_once()
    assert results[0]["status"] == "STOPPED"
    assert results[0]["step_results"]["a"]["status"] == "verified"
    assert results[0]["step_results"]["b"]["status"] == "cancelled"


@pytest.mark.parametrize("text", [
    "Friday, open VS Code and set volume to thirty percent.",
    "Friday, workspace mein study folder bana do aur volume pachas kar do.",
    "Friday, pehle Safari kholo, phir battery percentage batao.",
    "Friday, open VS Code, create a Notes folder in my workspace and show my battery status.",
    "पहले Safari खोलो, फिर बैटरी प्रतिशत बताओ।",
])
def test_multilingual_workflow_preview(text):
    matched, result = route_macos_intent(text, dry_run=True)
    assert matched and result.success
    assert result.action_name == "workflow_preview"
    assert result.data["status"] == "PENDING"
    assert result.data["steps"][-1]["depends_on"]


@pytest.mark.parametrize("text", [
    "Friday, explain how to open VS Code and change volume.",
    "Do not open Safari and set volume to 50.",
    '"open Safari and set volume to 30"',
    "What if I open Safari and set volume to 30?",
    "Did you open Safari and change volume?",
])
def test_educational_or_reported_input_never_previews_or_executes(text):
    assert route_macos_intent(text, dry_run=True) == (False, None)


def test_incomplete_or_mixed_request_does_not_dispatch_partially():
    matched, result = route_macos_intent("open Safari and tell me a story", dry_run=True)
    assert matched and not result.success and result.action_name == "workflow_preview"


def test_preview_this_workflow_alias_keeps_review_single_use():
    from friday.cognition.contracts import SessionContext
    from friday.cognition.core import get_core

    core = get_core()
    preview = core.process_turn(
        "Friday, open Safari and set volume to 30.", SessionContext(), dry_run=True
    )
    pending = preview.effects.set_pending
    assert pending and pending["type"] == "workflow_review"

    again = core.process_turn(
        "Preview this workflow", SessionContext(pending_action=pending), dry_run=True
    )
    assert again.effects.set_pending
    assert again.effects.set_pending["token"] == pending["token"]
    assert "simulation only" in again.response.lower()
    assert "proceed" in again.response.lower()

    executed = core.process_turn("yes", SessionContext(pending_action=pending), dry_run=True)
    assert executed.effects.local_only
    assert "simulation is complete" in executed.response.lower()

    replay = core.process_turn("yes", SessionContext(pending_action=pending), dry_run=True)
    assert "already been used" in replay.response.lower()


def test_conversation_reviews_locally_and_confirms_once():
    from friday.cognition.contracts import SessionContext
    from friday.cognition.core import get_core

    core = get_core()
    preview = core.process_turn("Friday, open Safari and set volume to 30.", SessionContext(), dry_run=True)
    assert preview.effects.local_only and preview.effects.clear_last_input
    pending = preview.effects.set_pending
    assert pending["type"] == "workflow_review"
    executed = core.process_turn("yes", SessionContext(pending_action=pending), dry_run=True)
    assert executed.effects.local_only and "simulation is complete" in executed.response.lower()
    assert "simulated" in executed.response.lower()
    replay = core.process_turn("yes", SessionContext(pending_action=pending), dry_run=True)
    assert "already been used" in replay.response


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS app/window control requires a Darwin platform")
def test_registered_launch_checks_the_exact_bundle_without_fuzzy_matching():
    from friday.isolation import get_simulated

    engine = WorkflowEngine(create_default_registry())
    review = engine.propose("Open the specified app", [
        step("a", "launch_app", {"bundle_id": "com.apple.Safari"}),
    ])
    result = engine.execute_reviewed(review["workflow_id"], confirmed=True)
    assert result["step_results"]["a"]["status"] == "verified"
    assert "com.apple.Safari" in get_simulated().launched_apps


def test_deadline_prevents_next_dispatch(monkeypatch):
    from friday.macos import workflows

    registry = create_default_registry()
    engine = WorkflowEngine(registry)
    clock = Mock(return_value=100)
    monkeypatch.setattr(workflows.time, "monotonic", clock)
    token = engine.propose("Two reads", [step("a", "get_volume"), step("b", "get_battery")])["workflow_id"]

    def slow_read(*args, **kwargs):
        clock.return_value = 128
        return ActionResult(success=True, data={"volume": 20})

    with patch.object(registry, "execute", side_effect=slow_read) as dispatch:
        result = engine.execute_reviewed(token, confirmed=True)
    assert result["step_results"] == {"a": {"status": "verified", "value": 20}, "b": {"status": "skipped"}}
    dispatch.assert_called_once()


def test_review_preview_has_no_native_or_filesystem_calls(monkeypatch):
    import subprocess

    def forbidden(*args, **kwargs):
        pytest.fail("The workflow preview must not start a native program")

    monkeypatch.setattr(subprocess, "run", forbidden)
    matched, result = route_macos_intent("Friday, open VS Code and set volume to thirty percent.", dry_run=True)
    assert matched and result.success and result.data["simulated"]
    assert result.data["steps"][0]["args"] == {"bundle_id": "com.microsoft.VSCode"}
    assert result.data["steps"][1]["args"] == {"level": 30}


def test_volume_acknowledgement_with_wrong_readback_is_unverified():
    registry = create_default_registry()
    engine = WorkflowEngine(registry)
    review = engine.propose("Volume", [step("a", "set_volume", {"level": 37})])
    with patch.object(registry, "execute", return_value=ActionResult(success=True, data={
        "status": "success", "volume": 38,
    })):
        result = engine.execute_reviewed(review["workflow_id"], confirmed=True)
    assert result["step_results"]["a"]["status"] == "unverified"


@pytest.mark.parametrize(
    ("text", "expected_actions"),
    [
        ("Start my coding session.", ["set_appearance", "launch_app", "launch_app", "position_window"]),
        ("Open Calculator and move it to the left.", ["launch_app", "position_window"]),
        ("Organize my workspace.", ["workspace_organize_preview"]),
        ("Generate a system health report.", ["generate_health_report"]),
    ],
)
def test_phase5_m3_named_routes(text, expected_actions):
    matched, result = route_macos_intent(text, dry_run=True)
    assert matched
    assert result.success
    assert [entry["action"] for entry in result.data["steps"]] == expected_actions


def test_remove_second_step_invalidates_previous_review():
    engine = WorkflowEngine(create_default_registry())
    plan = engine.propose(
        "Three reads",
        [step("a", "get_volume"), step("b", "get_battery"), step("c", "get_volume", depends_on=["b"])],
        dry_run=True,
    )
    edited = engine.followup(plan["workflow_id"], "Remove the second step.")
    assert [entry["id"] for entry in edited["steps"]] == ["a", "c"]
    assert "error" in engine.execute_reviewed(plan["workflow_id"], confirmed=True, dry_run=True)


def test_custom_workflow_save_is_declarative_and_requires_fresh_review(tmp_path, monkeypatch):
    from friday.macos import workflows
    from friday.security import privacy_guard

    root = tmp_path.resolve()
    monkeypatch.setattr(privacy_guard, "WORKSPACE_ROOT", root)
    definition = workflows.WorkflowDefinition(
        id="synthetic_read",
        name="Synthetic read",
        description="Read synthetic volume",
        author="user",
        steps=[
            workflows.WorkflowStep(id="read", action="get_volume", args={}, description="Read volume"),
        ],
    )
    saved = workflows.save_custom_workflow(definition)
    assert saved["status"] == "SAVED"
    assert saved["authorized"] is False
    listed = workflows.list_custom_workflows()
    assert [workflow.id for workflow in listed] == ["synthetic_read"]
    assert workflows.delete_custom_workflow("synthetic_read")["status"] == "DELETED"


def test_planner_preview_contains_typed_review_metadata():
    engine = WorkflowEngine(create_default_registry())
    review = engine.propose(
        "Open and position",
        [step("a", "launch_app", {"bundle_id": "com.apple.Safari"}),
         step("b", "position_window", {"app_name": "Safari", "position": "left_half"}, ["a"])],
        dry_run=True,
    )
    assert all("target" in entry and "risk" in entry for entry in review["steps"])
    assert all("expected" in entry and "timeout_s" in entry for entry in review["steps"])
    assert all(entry["confirmation_required"] is True for entry in review["steps"])
