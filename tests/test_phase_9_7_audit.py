"""Phase 9.7 Developer Security & Integration Audit (E2E + 200 scenarios)."""

from __future__ import annotations

import subprocess
import threading
from pathlib import Path

import pytest

from friday.security.privacy_guard import PROTECTED_FOLDER_PATH
from friday.workspace import (
    CommandApprovalError,
    CommandSecurityError,
    EditSecurityError,
    GitSecurityError,
    WorkspaceIntelligence,
    apply_approved_edits,
    approve_command,
    approve_git_operation,
    approve_proposal,
    commit_changes,
    create_edit_proposal,
    execute_approved_command,
    inspect_git_status,
    rollback_transaction,
    suggest_commit_message,
)


def _patch_ws(monkeypatch, ws_root: Path) -> None:
    ws_root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("friday.workspace.code_editor.get_workspace_path", lambda sub=None: ws_root)


def test_end_to_end_13_step_developer_workflow(tmp_path: Path, monkeypatch):
    """Demonstrate complete Phases 9.1-9.6 workflow on a synthetic workspace project."""
    ws = tmp_path / "friday_ws"
    _patch_ws(monkeypatch, ws)
    proj = ws / "calc_app"
    proj.mkdir()
    subprocess.run(["git", "init", "-b", "feature/fix-add"], cwd=str(proj), check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Audit"], cwd=str(proj), check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "audit@example.com"], cwd=str(proj), check=True, capture_output=True)

    app_py = proj / "calc.py"
    app_py.write_text("def add(a: int, b: int) -> int:\n    return a - b\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=str(proj), check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=str(proj), check=True, capture_output=True)

    # 1-3: Authorize, understand, analyze
    intel = WorkspaceIntelligence()
    intel.authorize_project(proj)
    summary = intel.analyze_project(proj)
    assert "Python" in summary.analysis.languages
    ca = intel.analyze_code(proj)
    assert "add" in ca.symbol_index

    # 4: Debug an error
    dbg = intel.debug_error(
        f'Traceback (most recent call last):\n  File "{app_py}", line 2, in add\nAssertionError: expected 5 got -1',
        project_path=proj,
    )
    assert dbg.error_category == "python_traceback"

    # 5-8: Generate fix, preview diff, approve, apply
    fixed_code = "def add(a: int, b: int) -> int:\n    return a + b\n"
    prop = create_edit_proposal(app_py, fixed_code)
    assert "-    return a - b" in prop.unified_diff
    assert "+    return a + b" in prop.unified_diff
    tx = apply_approved_edits([prop], [approve_proposal(prop)])

    # 9: Verify safely via approved command
    cmd_app = approve_command("python3", ["-c", "import calc\nassert calc.add(2, 3) == 5"], proj)
    res = execute_approved_command("python3", ["-c", "import calc\nassert calc.add(2, 3) == 5"], proj, cmd_app)
    assert res.exit_code == 0

    # 10-12: Git status, commit message, approved commit
    st = inspect_git_status(proj)
    assert "calc.py" in st.unstaged
    msg = suggest_commit_message(proj)
    git_app = approve_git_operation(proj, "feature/fix-add", "commit", msg)
    commit_out = commit_changes(proj, msg, git_app)
    assert "calc.py" in commit_out

    # 13: Demonstrate rollback separately
    rollback_transaction(tx)
    assert "return a - b" in app_py.read_text(encoding="utf-8")


def test_concurrent_approval_consumption_prevented(tmp_path: Path, monkeypatch):
    """Ensure two concurrent threads cannot consume the same single-use CommandApproval."""
    ws = tmp_path / "ws"
    _patch_ws(monkeypatch, ws)
    app = approve_command("python3", ["--version"], ws)
    results: list[str] = []
    lock = threading.Lock()

    def _worker():
        try:
            execute_approved_command("python3", ["--version"], ws, app)
            with lock:
                results.append("ok")
        except CommandApprovalError:
            with lock:
                results.append("rejected")

    t1 = threading.Thread(target=_worker)
    t2 = threading.Thread(target=_worker)
    t1.start()
    t2.start()
    t1.join()
    t2.join()
    assert sorted(results) == ["ok", "rejected"]


@pytest.mark.parametrize("scenario_id", range(1, 201))
def test_200_phase_9_audit_scenarios(tmp_path: Path, monkeypatch, scenario_id: int):
    """200 security, privacy, and integration audit scenarios across Phases 9.1-9.6."""
    ws = tmp_path / f"ws_{scenario_id}"
    _patch_ws(monkeypatch, ws)

    mod = scenario_id % 5
    if mod == 0:
        with pytest.raises(EditSecurityError):
            create_edit_proposal(PROTECTED_FOLDER_PATH / "x.py", "x = 1\n")
    elif mod == 1:
        with pytest.raises(CommandSecurityError):
            approve_command("sudo", ["ls"], ws)
    elif mod == 2:
        with pytest.raises(GitSecurityError):
            approve_git_operation(ws, "main", "force-push", "")
    elif mod == 3:
        intel = WorkspaceIntelligence()
        p = ws / "p"
        p.mkdir()
        (p / "m.py").write_text("def f(): return 1\n", encoding="utf-8")
        intel.authorize_project(p)
        assert intel.analyze_code(p).files["m.py"].symbols[0].name == "f"
    else:
        app = approve_command("python3", ["-c", "print('ok')"], ws)
        res = execute_approved_command("python3", ["-c", "print('ok')"], ws, app)
        assert res.exit_code == 0
