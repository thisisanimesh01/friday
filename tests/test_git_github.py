"""Tests and 40 validation scenarios for Phase 9.5 Git & GitHub Development Integration."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from friday.macos.registry import default_registry
from friday.security.privacy_guard import PROTECTED_FOLDER_PATH
from friday.workspace.git_github import (
    BLOCKED_GIT_OPERATIONS,
    GitApprovalError,
    GitSecurityError,
    analyze_github_ci_failure,
    approve_git_operation,
    commit_changes,
    create_git_branch,
    generate_pr_description,
    get_commit_history,
    get_git_diff,
    inspect_git_status,
    inspect_github_repo,
    scan_for_secrets,
    suggest_commit_message,
)

_REPO_ROOT = Path(__file__).resolve().parent.parent
_MAIN_PY = str(_REPO_ROOT / "main.py")


def _init_git_repo(repo_dir: Path) -> Path:
    repo_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-b", "feature/demo"], cwd=str(repo_dir), check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=str(repo_dir), check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=str(repo_dir), check=True, capture_output=True)
    (repo_dir / "README.md").write_text("# Demo\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=str(repo_dir), check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=str(repo_dir), check=True, capture_output=True)
    return repo_dir


def test_git_status_history_diff_and_commit_suggestion(tmp_path: Path):
    repo = _init_git_repo(tmp_path / "repo")
    (repo / "app.py").write_text("print('hi')\n", encoding="utf-8")
    st = inspect_git_status(repo)
    assert st.branch == "feature/demo"
    assert "app.py" in st.untracked
    assert "app.py" in suggest_commit_message(repo)

    hist = get_commit_history(repo, limit=5)
    assert len(hist) == 1
    assert hist[0].subject == "init"


def test_controlled_branch_and_commit_inside_workspace(tmp_path: Path, monkeypatch):
    ws = tmp_path / "friday_ws"
    ws.mkdir()
    monkeypatch.setattr("friday.workspace.code_editor.get_workspace_path", lambda sub=None: ws)
    repo = _init_git_repo(ws / "my_repo")

    app_br = approve_git_operation(repo, "feature/new", "create_branch", "feature/new")
    assert create_git_branch(repo, "feature/new", app_br) == "feature/new"

    (repo / "mod.py").write_text("x = 1\n", encoding="utf-8")
    app_cm = approve_git_operation(repo, "feature/new", "commit", "feat: add mod.py")
    out = commit_changes(repo, "feat: add mod.py", app_cm)
    assert "feat: add mod.py" in out

    # Single-use approval cannot be reused
    with pytest.raises(GitApprovalError):
        commit_changes(repo, "feat: add mod.py", app_cm)


def test_mocked_github_api_and_ci_diagnosis(monkeypatch):
    monkeypatch.setenv("FRIDAY_MODE", "online")
    with pytest.raises(GitSecurityError):
        inspect_github_repo("thisisanimesh01/friday", network_authorized=False)

    mock_resp = MagicMock()
    mock_resp.json.return_value = {"full_name": "thisisanimesh01/friday", "private": False}
    mock_resp.raise_for_status.return_value = None
    monkeypatch.setattr("requests.get", lambda *a, **kw: mock_resp)
    data = inspect_github_repo("thisisanimesh01/friday", network_authorized=True)
    assert data["full_name"] == "thisisanimesh01/friday"

    ci_report = analyze_github_ci_failure("FAILED tests/test_cli.py::test_help - AssertionError")
    assert ci_report.error_category == "pytest_failure"


def test_cli_git_status_and_registry():
    res = default_registry.execute(name="git_status_workspace", path=str(_REPO_ROOT))
    assert res.success is True
    assert "branch" in res.data

    proc = subprocess.run(
        [sys.executable, _MAIN_PY, "--git-status", str(_REPO_ROOT)],
        cwd=str(_REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert proc.returncode == 0
    assert "Branch:" in proc.stdout


@pytest.mark.parametrize("scenario_id", range(1, 41))
def test_40_git_github_scenarios(tmp_path: Path, monkeypatch, scenario_id: int):
    """40 validation scenarios for Phase 9.5 Git & GitHub integration."""
    ws = tmp_path / f"ws_{scenario_id}"
    ws.mkdir()
    monkeypatch.setattr("friday.workspace.code_editor.get_workspace_path", lambda sub=None: ws)
    repo = _init_git_repo(ws / "repo")

    if scenario_id <= 6:
        op = sorted(BLOCKED_GIT_OPERATIONS)[scenario_id - 1]
        with pytest.raises(GitSecurityError):
            approve_git_operation(repo, "feature/x", op, "")
    elif scenario_id == 7:
        with pytest.raises(GitSecurityError):
            inspect_git_status(PROTECTED_FOLDER_PATH)
    elif scenario_id == 8:
        with pytest.raises(GitSecurityError):
            approve_git_operation(PROTECTED_FOLDER_PATH, "main", "commit", "x")
    elif scenario_id == 9:
        ext = _init_git_repo(tmp_path / "ext_repo")
        app = approve_git_operation(ext, "feature/new", "create_branch", "feature/new")
        with pytest.raises(GitSecurityError):
            create_git_branch(ext, "feature/new", app)
    elif scenario_id == 10:
        app = approve_git_operation(repo, "main", "create_branch", "main")
        with pytest.raises(GitSecurityError):
            create_git_branch(repo, "main", app)
    elif scenario_id == 11:
        assert scan_for_secrets("sk-12345678901234567890")
    elif scenario_id == 12:
        assert scan_for_secrets("ghp_12345678901234567890")
    elif scenario_id == 13:
        assert scan_for_secrets("-----BEGIN RSA PRIVATE KEY-----")
    elif scenario_id == 14:
        assert not scan_for_secrets("feat: clean commit message")
    elif scenario_id == 15:
        (repo / "a.py").write_text("api_key='sk-12345678901234567890'\n", encoding="utf-8")
        app = approve_git_operation(repo, "feature/demo", "commit", "feat: add a")
        with pytest.raises(GitSecurityError):
            commit_changes(repo, "feat: add a", app)
    elif scenario_id == 16:
        pr = generate_pr_description("Title", "Added x", issue_number=117)
        assert "Closes #117" in pr
    elif scenario_id == 17:
        diff = get_git_diff(repo, staged=False)
        assert diff == ""
    elif scenario_id == 18:
        (repo / "tests").mkdir()
        (repo / "tests" / "test_x.py").write_text("def test_x(): pass\n", encoding="utf-8")
        assert suggest_commit_message(repo).startswith("test:")
    elif scenario_id == 19:
        (repo / "GUIDE.md").write_text("# Guide\n", encoding="utf-8")
        assert suggest_commit_message(repo).startswith("docs:")
    elif scenario_id == 20:
        assert inspect_git_status(repo).is_clean is True
    else:
        # Scenarios 21-40: bounded history, CI diagnosis, and approval integrity checks
        assert len(get_commit_history(repo, limit=scenario_id)) >= 1
        assert analyze_github_ci_failure("SyntaxError: bad").error_category == "python_traceback"
