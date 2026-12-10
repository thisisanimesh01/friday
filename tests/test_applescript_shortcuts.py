"""Automation trust boundary tests with simulated native launchers."""

from __future__ import annotations

import subprocess
from threading import Event, Thread
from unittest.mock import Mock

import pytest

from friday.macos import applescript_automation as scripting
from friday.macos.registry import create_default_registry
from friday.macos.router import route_macos_intent
from friday.macos.shortcuts_automation import ShortcutsManager
from friday.security.privacy_guard import PROTECTED_FOLDER_NAME


@pytest.mark.parametrize("source", [
    'tell application "Finder" to sleep',
    'tell application "Finder" to do shell script "whoami"',
    'tell application "System Events" with administrator privileges',
    'return "harmless"',
])
def test_raw_source_has_no_launcher(monkeypatch, source):
    native = Mock()
    monkeypatch.setattr(subprocess, "run", native)
    assert not scripting.run_compiled_applescript(source)[0]
    native.assert_not_called()


def test_allowlist_and_fixed_argv(monkeypatch):
    assert {"echo_text", "get_output_volume", "empty_trash"} <= set(scripting.APPLESCRIPT_TEMPLATES)
    assert not scripting.APPLESCRIPT_TEMPLATES["empty_trash"].enabled
    text = '-e "return something" \\ literal'
    native = Mock(return_value=subprocess.CompletedProcess([], 0, text + "\n", ""))
    monkeypatch.setattr(subprocess, "run", native)
    result = create_default_registry().execute("run_script_template", template_name="echo_text", params={"text": text})
    assert result.success and result.data["verified"] and result.data["output"] == text
    argv = native.call_args.args[0]
    assert argv[:5] == ["/usr/bin/osascript", "-l", "AppleScript", "-e", scripting._ECHO_SCRIPT]
    assert argv[5:] == ["--", text]
    assert native.call_args.kwargs["timeout"] == 3


@pytest.mark.parametrize(("template", "params"), [
    ("custom", {}),
    ("empty_trash", {}),
    ("create_note", {"title": "test"}),
    ("echo_text", {"text": False}),
    ("echo_text", {"text": "text", "source": "custom"}),
    ("echo_text", {"text": "line\nbreak"}),
    ("echo_text", {"text": "a" * 129}),
    ("echo_text", {"text": f"/Users/user/Desktop/{PROTECTED_FOLDER_NAME}/fixture.txt"}),
    ("get_output_volume", {"path": "anything.txt"}),
])
def test_invalid_parameters_and_unsupported_templates_are_blocked(monkeypatch, template, params):
    native = Mock()
    monkeypatch.setattr(subprocess, "run", native)
    registry = create_default_registry()
    for options in ({}, {"confirmed": True}, {"dry_run": True}):
        result = registry.execute("run_script_template", template_name=template, params=params, **options)
        assert not result.success
    native.assert_not_called()


def test_dry_run_produces_no_native_call(monkeypatch):
    native = Mock()
    monkeypatch.setattr(subprocess, "run", native)
    result = create_default_registry().execute(
        "run_script_template", template_name="echo_text", params={"text": "synthetic"}, dry_run=True,
    )
    assert result.success and result.simulated and "No script" in result.data
    native.assert_not_called()


@pytest.mark.parametrize(("failure", "message"), [
    (subprocess.TimeoutExpired(["osascript"], 3), "timed out"),
    (subprocess.CompletedProcess([], 1, "", "private diagnostic -1743"), "permission"),
    (subprocess.CompletedProcess([], 0, "wrong value\n", ""), "expected"),
])
def test_unverified_launcher_results_fail_without_retries(monkeypatch, failure, message):
    native = Mock(side_effect=failure) if isinstance(failure, Exception) else Mock(return_value=failure)
    monkeypatch.setattr(subprocess, "run", native)
    result = create_default_registry().execute(
        "run_script_template", template_name="echo_text", params={"text": "synthetic"},
    )
    assert not result.success and message in result.error
    assert "private diagnostic" not in result.error
    native.assert_called_once()


def test_in_flight_cancellation_does_not_unlock_duplicate_dispatch(monkeypatch):
    started = Event()
    finish = Event()

    def native(*args, **kwargs):
        started.set()
        assert finish.wait(3)
        return subprocess.CompletedProcess([], 0, "synthetic\n", "")

    monkeypatch.setattr(subprocess, "run", native)
    registry = create_default_registry()
    kwargs = {"template_name": "echo_text", "params": {"text": "synthetic"}}
    results = []
    thread = Thread(target=lambda: results.append(registry.execute("run_script_template", **kwargs)))
    thread.start()
    try:
        assert started.wait(3)
        execution_id = next(iter(registry._active_executions.values()))["execution_id"]
        assert not registry.cancel_execution(execution_id)
        assert not registry.execute("run_script_template", **kwargs).success
    finally:
        finish.set()
        thread.join(timeout=3)
    assert results[0].success


def test_discovery_only_exact_resolution_and_legacy_approvals_ignored(tmp_path, monkeypatch):
    approvals = tmp_path / "approvals.json"
    legacy = '{"Study": {"approved": true}}'
    approvals.write_text(legacy)
    launch = Mock(return_value=subprocess.CompletedProcess(
        [], 0, f"Study\nReading\nREADING\n{PROTECTED_FOLDER_NAME}\n", "",
    ))
    monkeypatch.setattr(subprocess, "run", launch)
    manager = ShortcutsManager(approvals)
    assert manager.list_installed_shortcuts() == ["Study", "Reading", "READING"]
    assert manager.get_shortcut_status("Reading")["status"] == "ambiguous"
    assert manager.get_shortcut_status("study")["status"] == "not_found"
    assert manager.get_shortcut_status("Study")["status"] == "definition_unverified"
    assert not manager.get_shortcut_status("Study")["approved"]
    assert manager.list_all_shortcuts(approved_only=True) == []
    assert "error" in manager.approve_shortcut("Study")
    assert "error" in manager.run_shortcut("Study")
    assert "error" in manager.run_shortcut("Study", input_path="synthetic.txt")
    assert "error" in manager.run_shortcut("Study", output_filename="synthetic.txt")
    assert approvals.read_text() == legacy
    assert all(call.args[0] == ["/usr/bin/shortcuts", "list"] for call in launch.call_args_list)


def test_confirmation_and_name_reuse_never_authorize_an_opaque_workflow(monkeypatch):
    launcher = Mock()
    monkeypatch.setattr(subprocess, "run", launcher)
    registry = create_default_registry()
    for name in ("Study", "Changed Study"):
        result = registry.execute("run_shortcut", shortcut_name=name, confirmed=True)
        assert not result.success and result.data["status"] == "unsupported"
    replay = registry.execute("run_shortcut", shortcut_name="Study", confirmed=True)
    assert not replay.success and replay.metadata["duplicate_of"]
    launcher.assert_not_called()


def test_registry_discovery_distinguishes_failure_from_empty_inventory(monkeypatch):
    discovery = Mock(side_effect=subprocess.TimeoutExpired(["shortcuts", "list"], 5))
    monkeypatch.setattr(subprocess, "run", discovery)
    registry = create_default_registry()
    assert not registry.execute("list_shortcuts").success
    assert registry.execute("list_shortcuts", approved_only=True).data == []
    discovery.assert_called_once()


@pytest.mark.parametrize("text", [
    "Friday, list my approved shortcuts.",
    "Friday, approved shortcuts dikhao.",
    "स्वीकृत शॉर्टकट दिखाओ",
])
def test_multilingual_approved_inventory(text):
    matched, result = route_macos_intent(text)
    assert matched and result.success and result.action_name == "list_shortcuts" and result.data == []


@pytest.mark.parametrize("text", [
    "Friday, run my study shortcut.",
    "Friday, mera study shortcut chala do.",
    "Friday, मेरा study शॉर्टकट चलाओ।",
])
def test_multilingual_shortcut_requests_fail_closed(text):
    matched, result = route_macos_intent(text)
    assert matched and result.action_name == "run_shortcut" and not result.success


@pytest.mark.parametrize("text", [
    "Friday, explain how AppleScript works.",
    "Translate run the shortcut into Hindi.",
    "Did you run shortcut Study yesterday?",
    'Repeat "run shortcut Study"',
    "Do not run shortcut Study.",
    "What if I run shortcut Study?",
])
def test_conversation_is_not_authorization(text):
    assert route_macos_intent(text) == (False, None)


def test_private_inventory_stays_local(monkeypatch):
    from friday.cognition.contracts import SessionContext
    from friday.cognition.core import get_core

    monkeypatch.setattr(subprocess, "run", Mock(return_value=subprocess.CompletedProcess([], 0, "Synthetic\n", "")))
    outcome = get_core().process_turn("list shortcuts", SessionContext())
    assert outcome.effects.local_only
    assert "Synthetic" in outcome.response
    assert outcome.model_request is None and not outcome.record



def test_echo_template_is_simulated_by_the_subprocess_boundary():
    result = scripting.execute_template("echo_text", {"text": "synthetic"})
    assert result["verified"] and result["output"] == "synthetic"


def test_cli_dry_run_and_shortcut_approval_do_not_start_native_tools(monkeypatch, capsys):
    from friday.cli import main

    native = Mock()
    monkeypatch.setattr(subprocess, "run", native)
    assert main(["--run-script", "echo_text", "--script-message", "synthetic", "--dry-run"]) == 0
    assert "No script was started" in capsys.readouterr().out
    assert main(["--approve-shortcut", "Study"]) == 1
    assert "requires a verifiable workflow definition" in capsys.readouterr().out
    assert main(["--run-shortcut", "Study", "--yes"]) == 1
    assert "cannot be verified" in capsys.readouterr().out
    native.assert_not_called()
