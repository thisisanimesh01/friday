"""Tests and 40 validation scenarios for Phase 9.6 Safe Terminal & Development Workflows."""

from __future__ import annotations

import subprocess
import sys
import threading
from pathlib import Path

import pytest

from friday.macos.registry import default_registry
from friday.security.privacy_guard import PROTECTED_FOLDER_PATH
from friday.workspace.terminal_runner import (
    DEV_WORKFLOWS,
    CommandApprovalError,
    CommandSecurityError,
    approve_command,
    build_sanitized_env,
    execute_approved_command,
    plan_dev_workflow,
    validate_command,
)

_REPO_ROOT = Path(__file__).resolve().parent.parent
_MAIN_PY = str(_REPO_ROOT / "main.py")


def _patch_ws(monkeypatch, ws_root: Path) -> None:
    ws_root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("friday.workspace.code_editor.get_workspace_path", lambda sub=None: ws_root)


def test_execute_approved_command_and_failure_diagnosis(tmp_path: Path, monkeypatch):
    ws = tmp_path / "ws"
    _patch_ws(monkeypatch, ws)

    app = approve_command("python3", ["-c", "print('hello')"], ws)
    res = execute_approved_command("python3", ["-c", "print('hello')"], ws, app)
    assert res.exit_code == 0
    assert "hello" in res.stdout

    # Single-use approval cannot be reused
    with pytest.raises(CommandApprovalError):
        execute_approved_command("python3", ["-c", "print('hello')"], ws, app)

    # Failing command triggers Phase 9.3 debug_report
    app_fail = approve_command("python3", ["-c", "raise ValueError('boom')"], ws)
    res_fail = execute_approved_command("python3", ["-c", "raise ValueError('boom')"], ws, app_fail)
    assert res_fail.exit_code != 0
    assert res_fail.debug_report is not None
    assert res_fail.debug_report.exception_type == "ValueError"


def test_timeout_and_cancellation_cleanup(tmp_path: Path, monkeypatch):
    ws = tmp_path / "ws"
    _patch_ws(monkeypatch, ws)

    app_to = approve_command("python3", ["-c", "import time\ntime.sleep(5)"], ws)
    res_to = execute_approved_command("python3", ["-c", "import time\ntime.sleep(5)"], ws, app_to, timeout_seconds=0.15)
    assert res_to.timed_out is True

    ev = threading.Event()
    ev.set()
    app_c = approve_command("python3", ["-c", "import time\ntime.sleep(5)"], ws)
    res_c = execute_approved_command("python3", ["-c", "import time\ntime.sleep(5)"], ws, app_c, cancel_event=ev)
    assert res_c.cancelled is True


def test_cli_plan_workflow_and_registry():
    res = default_registry.execute(name="plan_dev_workflow", workflow_name="regression_tests", path=str(_REPO_ROOT))
    assert res.success is True
    assert res.data["mode"] == "read_only_manual_suggestion"

    proc = subprocess.run(
        [sys.executable, _MAIN_PY, "--plan-workflow", "lint_syntax"],
        cwd=str(_REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert proc.returncode == 0
    assert "lint_syntax" in proc.stdout


@pytest.mark.parametrize("scenario_id", range(1, 41))
def test_40_terminal_workflow_scenarios(tmp_path: Path, monkeypatch, scenario_id: int):
    """40 validation scenarios for Phase 9.6 Safe Terminal & Development Workflows."""
    ws = tmp_path / f"ws_{scenario_id}"
    _patch_ws(monkeypatch, ws)

    blocked_exes = ["sudo", "rm", "bash", "zsh", "curl", "wget", "ssh", "osascript", "kill", "chmod"]
    forbidden_tokens = [";", "&&", "||", "|", "`", "$(", ">", "<"]

    if scenario_id <= 10:
        exe = blocked_exes[scenario_id - 1]
        with pytest.raises(CommandSecurityError):
            validate_command(exe, [], ws)
    elif scenario_id <= 18:
        tok = forbidden_tokens[scenario_id - 11]
        with pytest.raises(CommandSecurityError):
            validate_command("echo", [f"hi{tok}id"], ws)
    elif scenario_id == 19:
        with pytest.raises(CommandSecurityError):
            validate_command("ls", [], PROTECTED_FOLDER_PATH)
    elif scenario_id == 20:
        with pytest.raises(CommandSecurityError):
            validate_command("ls", [str(PROTECTED_FOLDER_PATH)], ws)
    elif scenario_id == 21:
        ext = tmp_path / "ext"
        ext.mkdir()
        app = approve_command("python3", ["--version"], ext)
        with pytest.raises(CommandSecurityError):
            execute_approved_command("python3", ["--version"], ext, app)
    elif scenario_id == 22:
        with pytest.raises(CommandApprovalError):
            execute_approved_command("python3", ["--version"], ws, None)
    elif scenario_id == 23:
        app = approve_command("python3", ["--version"], ws)
        with pytest.raises(CommandApprovalError):
            execute_approved_command("python3", ["-c", "print(1)"], ws, app)
    elif scenario_id == 24:
        monkeypatch.setenv("GROQ_API", "sk-secret-test-value")
        env = build_sanitized_env()
        assert "GROQ_API" not in env
    elif scenario_id == 25:
        env = build_sanitized_env({"MY_SECRET_TOKEN": "abc"})
        assert "MY_SECRET_TOKEN" not in env
    elif scenario_id <= 31:
        wf_name = sorted(DEV_WORKFLOWS.keys())[scenario_id - 26]
        plan = plan_dev_workflow(wf_name, ws)
        assert plan["writable_workspace"] is True
    elif scenario_id == 32:
        with pytest.raises(ValueError):
            plan_dev_workflow("nonexistent_wf", ws)
    elif scenario_id == 33:
        app = approve_command("python3", ["-c", "print('A' * 500)"], ws)
        res = execute_approved_command("python3", ["-c", "print('A' * 500)"], ws, app, max_output_chars=50)
        assert len(res.stdout) <= 80
    else:
        app = approve_command("python3", ["--version"], ws)
        res = execute_approved_command("python3", ["--version"], ws, app)
        assert res.exit_code == 0
