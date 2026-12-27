"""Unit and regression tests for Milestone 6.1 macOS Control Foundation & Permission Framework."""

import subprocess
import time
from unittest.mock import patch

from friday.macos.registry import (
    ActionDefinition,
    ActionRegistry,
    ActionResult,
    RiskTier,
    get_macos_appearance,
    get_running_applications,
    get_system_battery,
    get_system_storage,
    get_system_volume,
    set_system_volume,
)
from friday.macos.router import format_action_result, route_macos_intent


def test_action_registry_registration_and_listing():
    """Verify registry tracks allowlisted actions and their risk tiers."""
    reg = ActionRegistry()
    act = ActionDefinition(
        name="test_action",
        description="Harmless test action",
        risk=RiskTier.READ_ONLY,
        handler=lambda: {"status": "ok"},
    )
    reg.register(act)
    assert reg.get("test_action") == act

    listed = reg.list_actions()
    assert len(listed) == 1
    assert listed[0]["name"] == "test_action"
    assert listed[0]["risk"] == "READ_ONLY"


def test_argument_validation():
    """Verify arguments are type-checked against action schema."""
    reg = ActionRegistry()
    act = ActionDefinition(
        name="set_test",
        description="Set something",
        risk=RiskTier.LOW,
        handler=lambda count: count * 2,
        arg_schema={"count": int},
    )
    reg.register(act)

    # Valid int
    res_valid = reg.execute("set_test", count=5)
    assert res_valid.success is True
    assert res_valid.data == 10

    # Invalid str instead of int
    res_invalid = reg.execute("set_test", count="not_an_int")
    assert res_invalid.success is False
    assert "Argument 'count' must be of type int" in res_invalid.error


def test_risk_confirmation_policy():
    """Verify high risk actions require confirmation flag."""
    reg = ActionRegistry()
    act_high = ActionDefinition(
        name="kill_proc",
        description="Close a process",
        risk=RiskTier.HIGH,
        handler=lambda: "killed",
    )
    reg.register(act_high)

    # Execution without confirmation
    res_unconfirmed = reg.execute("kill_proc", confirmed=False)
    assert res_unconfirmed.success is False
    assert res_unconfirmed.requires_confirmation is True
    assert "Confirmation required" in res_unconfirmed.confirmation_prompt

    # Execution with confirmed=True
    res_confirmed = reg.execute("kill_proc", confirmed=True)
    assert res_confirmed.success is True
    assert res_confirmed.data == "killed"


def test_dry_run_simulation():
    """Verify dry-run mode returns simulation response without calling handler."""
    called = []
    reg = ActionRegistry()
    act = ActionDefinition(
        name="sample_act",
        description="Sample",
        risk=RiskTier.LOW,
        handler=lambda: called.append(True),
    )
    reg.register(act)

    res = reg.execute("sample_act", dry_run=True)
    assert res.success is True
    assert res.dry_run is True
    assert "[DRY-RUN]" in res.data
    assert len(called) == 0


def test_execution_timeout_protection():
    """Verify execution timeouts trigger and report gracefully."""
    import time

    def slow_handler():
        time.sleep(0.5)
        return "done"

    reg = ActionRegistry()
    act = ActionDefinition(
        name="slow_action",
        description="Action that hangs",
        risk=RiskTier.READ_ONLY,
        handler=slow_handler,
        timeout_s=0.1,
    )
    reg.register(act)

    # Mock timeout exception from subprocess
    with patch.object(act, "handler", side_effect=subprocess.TimeoutExpired(cmd="osascript", timeout=0.1)):
        res = reg.execute("slow_action")
        assert res.success is False
        assert "timed out" in res.error


def test_built_in_harmless_handlers_mocked():
    """Verify handlers execute and return structured dictionaries."""
    with patch("subprocess.check_output", return_value="Now drawing from 'Battery Power'\n -InternalBattery-0 (id=123) 85%; discharging;\n"):
        batt = get_system_battery()
        assert batt["percentage"] == 85
        assert batt["is_charging"] is False

    with patch("friday.macos.system_settings._settings_command", return_value="65,false"):
        vol = get_system_volume()
        assert vol == {"volume": 65, "muted": False}

    with patch("friday.macos.system_settings._settings_command", side_effect=["65,false", "", "50,false"]):
        set_vol = set_system_volume(50)
        assert set_vol["volume"] == 50 and set_vol["changed"]

    with patch("subprocess.check_output", return_value="Finder, Terminal, Safari\n"):
        apps = get_running_applications()
        assert "Finder" in apps
        assert "Terminal" in apps

    with patch("subprocess.check_output", return_value="true\n"):
        appr = get_macos_appearance()
        assert appr["dark_mode"] is True
        assert appr["appearance"] == "Dark"

    storage = get_system_storage()
    assert "free_gb" in storage
    assert "total_gb" in storage


def test_macos_intent_routing():
    """Verify natural-language queries map to registered macOS actions."""
    matched, res = route_macos_intent("what is the current battery level?")
    assert matched is True
    assert res.action_name == "get_battery"

    matched, res = route_macos_intent("what is the current volume?")
    assert matched is True
    assert res.action_name == "get_volume"

    matched, res = route_macos_intent("set volume to 45", dry_run=True)
    assert matched is True
    assert res.action_name == "set_volume"
    assert res.dry_run is True

    matched, res = route_macos_intent("what apps are running right now?")
    assert matched is True
    assert res.action_name == "list_apps"

    matched, res = route_macos_intent("is macOS in dark mode?")
    assert matched is True
    assert res.action_name == "get_appearance"

    matched, res = route_macos_intent("check my free disk space")
    assert matched is True
    assert res.action_name == "get_storage"

    # Unmatched ordinary prompt
    matched, res = route_macos_intent("how do I write a web server?")
    assert matched is False
    assert res is None


def test_format_action_result():
    """Verify result formatter produces clean conversational text."""
    res_batt = ActionResult(success=True, action_name="get_battery", data={"percentage": 88, "is_charging": True})
    formatted = format_action_result(res_batt)
    assert "Battery status: 88% (Charging)." in formatted

    res_vol = ActionResult(success=True, action_name="get_volume", data={"volume": 50})
    assert "Current output volume is 50%." in format_action_result(res_vol)

    res_apps = ActionResult(success=True, action_name="list_apps", data=["Terminal", "Finder"])
    assert "Running visible applications: Terminal, Finder." in format_action_result(res_apps)


def test_graceful_quit_response_is_natural_and_requires_verified_success():
    verified = ActionResult(
        success=True,
        action_name="quit_app_graceful",
        data={"status": "quit", "verified": True, "application": "Calculator"},
    )
    assert format_action_result(verified) == "Calculator closed successfully."

    unverified = ActionResult(
        success=True,
        action_name="quit_app_graceful",
        data={"status": "quit", "verified": False, "application": "Calculator"},
    )
    response = format_action_result(unverified)
    assert "couldn’t verify" in response
    assert "closed successfully" not in response


def test_unverified_launch_has_truthful_production_response():
    unverified = ActionResult(
        success=True,
        action_name="launch_app",
        data={
            "status": "unverified",
            "verified": False,
            "application": "Calculator",
            "error": "The launch command completed, but the application was not running after verification.",
        },
    )

    response = format_action_result(unverified)

    assert "Calculator" in response
    assert "couldn’t confirm" in response
    assert "running" in response
    assert "couldn’t verify that operation" not in response
    assert "successfully" not in response


def test_launch_failure_response_never_invents_permission_denial():
    failed = ActionResult(
        success=True,
        action_name="launch_app",
        data={
            "status": "enumeration_failed",
            "verified": False,
            "application": "Calculator",
            "error": "Native process lookup failed (-1719).",
        },
    )

    response = format_action_result(failed)

    assert "process inspection failed" in response
    assert "permission" not in response.casefold()


def test_cli_macos_action_commands():
    """Verify CLI flags --list-actions and --mac-action."""
    from friday.cli import main

    ret_list = main(["--list-actions"])
    assert ret_list == 0

    ret_act = main(["--mac-action", "get_storage", "--dry-run"])
    assert ret_act == 0


# ── Milestone 6.1 Foundation Enhancements ─────────────────────────────────────


def test_action_definition_enhanced_metadata():
    """Verify ActionDefinition supports all new metadata fields."""
    act = ActionDefinition(
        name="test_enhanced",
        description="Enhanced action",
        risk=RiskTier.LOW,
        handler=lambda x: {"result": x},
        required_args=frozenset({"x"}),
        arg_schema={"x": int, "y": str},
        arg_constraints={"x": lambda v: (v > 0, "x must be positive")},
        platform_requirements=frozenset({"macos"}),
        simulation_supported=True,
        required_permissions=frozenset({"test_permission"}),
        result_schema={"result": int},
    )

    assert act.required_args == frozenset({"x"})
    assert act.arg_schema == {"x": int, "y": str}
    assert "x" in act.arg_constraints
    assert act.platform_requirements == frozenset({"macos"})
    assert act.simulation_supported is True
    assert act.required_permissions == frozenset({"test_permission"})
    assert act.result_schema == {"result": int}


def test_argument_validation_required_args():
    """Verify required arguments are enforced."""
    reg = ActionRegistry()
    act = ActionDefinition(
        name="req_test",
        description="Requires x and y",
        risk=RiskTier.LOW,
        handler=lambda x, y: x + y,
        required_args=frozenset({"x", "y"}),
        arg_schema={"x": int, "y": int},
    )
    reg.register(act)

    # Missing required arg
    res = reg.execute("req_test", x=1)
    assert res.success is False
    assert "Required argument 'y' is missing" in res.error


def test_argument_validation_unexpected_args():
    """Verify unexpected arguments are rejected."""
    reg = ActionRegistry()
    act = ActionDefinition(
        name="strict_test",
        description="Strict args",
        risk=RiskTier.LOW,
        handler=lambda x: x,
        required_args=frozenset({"x"}),
        arg_schema={"x": int},
    )
    reg.register(act)

    res = reg.execute("strict_test", x=1, unexpected="value")
    assert res.success is False
    assert "Unexpected arguments" in res.error
    assert "unexpected" in res.error


def test_argument_validation_constraints():
    """Verify argument value constraints are enforced."""
    reg = ActionRegistry()
    act = ActionDefinition(
        name="constrained_test",
        description="Constrained arg",
        risk=RiskTier.LOW,
        handler=lambda level: level,
        required_args=frozenset({"level"}),
        arg_schema={"level": int},
        arg_constraints={"level": lambda v: (0 <= v <= 100, "Level must be 0-100")},
    )
    reg.register(act)

    res_valid = reg.execute("constrained_test", level=50)
    assert res_valid.success is True

    res_invalid = reg.execute("constrained_test", level=150)
    assert res_invalid.success is False
    assert "Level must be 0-100" in res_invalid.error


def test_duplicate_execution_prevention():
    """Verify duplicate execution with same args is detected and blocked."""
    call_count = 0

    def counting_handler(**kwargs):
        nonlocal call_count
        call_count += 1
        return {"call": call_count}

    reg = ActionRegistry()
    act = ActionDefinition(
        name="dup_test",
        description="Test duplicate prevention",
        risk=RiskTier.LOW,
        handler=counting_handler,
        required_args=frozenset({"value"}),
        arg_schema={"value": int},
    )
    reg.register(act)

    # First execution
    res1 = reg.execute("dup_test", value=42)
    assert res1.success is True
    assert res1.data["call"] == 1

    # Second execution with same args within 30s should be blocked
    res2 = reg.execute("dup_test", value=42)
    assert res2.success is False
    assert "Duplicate execution detected" in res2.error
    assert "duplicate_of" in res2.metadata


def test_cancellation_support():
    """Verify execution can be cancelled by execution ID."""
    def slow_handler():
        time.sleep(0.2)
        return "done"

    reg = ActionRegistry()
    act = ActionDefinition(
        name="cancel_test",
        description="Cancellable action",
        risk=RiskTier.LOW,
        handler=slow_handler,
    )
    reg.register(act)

    # Start execution in background thread
    import threading
    result_container = {}

    def run_action():
        result_container["res"] = reg.execute("cancel_test")

    thread = threading.Thread(target=run_action)
    thread.start()
    time.sleep(0.05)  # Let it start

    # Get the execution ID from active executions
    with reg._execution_lock:
        active_keys = list(reg._active_executions.keys())
    assert len(active_keys) == 1
    exec_id = reg._active_executions[active_keys[0]]["execution_id"]

    # Cancel it
    cancelled = reg.cancel_execution(exec_id)
    assert cancelled is True

    thread.join(timeout=1.0)
    # The execution should have been removed from active
    with reg._execution_lock:
        assert len(reg._active_executions) == 0


def test_dry_run_respects_simulation_supported():
    """Verify dry-run is rejected for actions that don't support simulation."""
    reg = ActionRegistry()
    act = ActionDefinition(
        name="no_sim_test",
        description="No simulation",
        risk=RiskTier.LOW,
        handler=lambda: "real",
        simulation_supported=False,
    )
    reg.register(act)

    res = reg.execute("no_sim_test", dry_run=True)
    assert res.success is False
    assert "does not support simulation mode" in res.error


def test_action_result_includes_execution_metadata():
    """Verify ActionResult includes execution_id and metadata."""
    reg = ActionRegistry()
    act = ActionDefinition(
        name="meta_test",
        description="Metadata test",
        risk=RiskTier.LOW,
        handler=lambda x: {"output": x},
        required_args=frozenset({"x"}),
        arg_schema={"x": int},
    )
    reg.register(act)

    res = reg.execute("meta_test", x=42)
    assert res.success is True
    assert res.execution_id != ""
    assert len(res.execution_id) == 8  # uuid prefix
    assert "confirmed" in res.metadata


def test_registry_list_actions_includes_new_fields():
    """Verify list_actions includes all new metadata fields."""
    reg = ActionRegistry()
    act = ActionDefinition(
        name="list_test",
        description="List fields test",
        risk=RiskTier.LOW,
        handler=lambda: "ok",
        platform_requirements=frozenset({"macos", "linux"}),
        simulation_supported=False,
        required_permissions=frozenset({"perm1", "perm2"}),
    )
    reg.register(act)

    listed = reg.list_actions()
    assert len(listed) == 1
    entry = listed[0]
    assert "platform_requirements" in entry
    assert set(entry["platform_requirements"]) == {"macos", "linux"}
    assert "simulation_supported" in entry
    assert entry["simulation_supported"] is False
    assert "required_permissions" in entry
    assert set(entry["required_permissions"]) == {"perm1", "perm2"}


def test_router_blocks_educational_queries():
    """Verify educational/non-executable queries are not routed as actions."""
    # Explanation query
    matched, res = route_macos_intent("explain how to set volume on macOS")
    assert matched is False
    assert res is None

    # Translation query
    matched, res = route_macos_intent("translate 'set volume to 50' to Hindi")
    assert matched is False
    assert res is None

    # Hypothetical query
    matched, res = route_macos_intent("what would happen if I set volume to 100?")
    assert matched is False
    assert res is None

    # Negated query
    matched, res = route_macos_intent("don't set volume to 50")
    assert matched is False
    assert res is None

    # Past question
    matched, res = route_macos_intent("did you set the volume to 50?")
    assert matched is False
    assert res is None


def test_router_allows_executable_requests():
    """Verify clear executable requests are still routed."""
    matched, res = route_macos_intent("set volume to 50")
    assert matched is True
    assert res.action_name == "set_volume"

    matched, res = route_macos_intent("please set volume to 30")
    assert matched is True
    assert res.action_name == "set_volume"


def test_confirmation_cannot_be_bypassed_via_dry_run():
    """Verify confirmation requirement is not bypassed by dry_run=False without confirmed."""
    reg = ActionRegistry()
    act = ActionDefinition(
        name="confirm_test",
        description="Requires confirmation",
        risk=RiskTier.HIGH,
        handler=lambda: "done",
    )
    reg.register(act)

    # dry_run=True should work (simulation)
    res_dry = reg.execute("confirm_test", dry_run=True)
    assert res_dry.success is True
    assert res_dry.dry_run is True

    # dry_run=False without confirmed should require confirmation
    res_no_confirm = reg.execute("confirm_test", dry_run=False, confirmed=False)
    assert res_no_confirm.success is False
    assert res_no_confirm.requires_confirmation is True

    # dry_run=False with confirmed should work
    res_confirmed = reg.execute("confirm_test", dry_run=False, confirmed=True)
    assert res_confirmed.success is True


def test_router_hindi_hinglish_routing():
    """Verify Hindi and Hinglish executable requests are routed."""
    # Hindi
    matched, res = route_macos_intent("volume pachas kar do")
    assert matched is True
    assert res.action_name == "set_volume"

    # Hinglish
    matched, res = route_macos_intent("volume fifty percent kar do")
    assert matched is True
    assert res.action_name == "set_volume"

    # Hindi explanation (should not route)
    matched, res = route_macos_intent("volume kaise badhate hain")
    assert matched is False
    assert res is None


def test_unregistered_action_fails_closed():
    """Verify unregistered/unknown actions fail closed with clear error."""
    reg = ActionRegistry()
    res = reg.execute("nonexistent_action")
    assert res.success is False
    assert "Unrecognized or disallowed" in res.error


def test_result_schema_validation_warning():
    """Verify result schema mismatch produces warning but doesn't fail."""
    reg = ActionRegistry()
    act = ActionDefinition(
        name="schema_test",
        description="Schema validation test",
        risk=RiskTier.LOW,
        handler=lambda: {"count": "not_an_int"},  # Wrong type
        required_args=frozenset(),
        arg_schema={},
        result_schema={"count": int},
    )
    reg.register(act)

    # Capture log output
    with patch("friday.macos.registry.logger.warning") as mock_warn:
        res = reg.execute("schema_test")
        assert res.success is True
        mock_warn.assert_called_once()
        assert "type mismatch" in mock_warn.call_args[0][0]


def test_network_action_blocked_in_offline_mode():
    """Verify network-requiring actions are blocked when network unavailable."""
    from friday.runtime_mode import set_mode

    original_mode = set_mode("offline")
    try:
        reg = ActionRegistry()
        act = ActionDefinition(
            name="net_test",
            description="Network action",
            risk=RiskTier.READ_ONLY,
            handler=lambda: "online",
            requires_network=True,
        )
        reg.register(act)

        res = reg.execute("net_test", dry_run=False)
        assert res.success is False
        assert "unavailable in the current network state" in res.error
    finally:
        set_mode(original_mode)


if __name__ == "__main__":
    import pytest
    pytest.main([__file__, "-v"])
