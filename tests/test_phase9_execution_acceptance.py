"""Exercise developer output boundaries with synthetic subprocesses and reports."""

import subprocess
import sys
from pathlib import Path

import pytest

from friday.security import privacy_guard
from friday.workspace.intelligence import WorkspaceIntelligence
from friday.workspace.terminal_runner import approve_command, execute_approved_command


def test_approved_command_drains_full_stdout_and_stderr(tmp_path, monkeypatch):
    monkeypatch.setattr(privacy_guard, "WORKSPACE_ROOT", tmp_path / "workspace")
    project = privacy_guard.get_workspace_path("projects") / "fixture"
    project.mkdir()
    args = ["-c", "import sys\nprint('A' * 262144)\nprint('B' * 262144, file=sys.stderr)"]
    approval = approve_command("python3", args, project)

    result = execute_approved_command(
        "python3", args, project, approval, timeout_seconds=3, max_output_chars=1024,
    )

    assert result.exit_code == 0
    assert not result.timed_out
    assert result.stdout.startswith("AAAA")
    assert result.stderr.startswith("BBBB")
    assert len(result.stdout) < 1100
    assert len(result.stderr) < 1100


def test_project_report_never_writes_into_a_hardlinked_file(tmp_path, monkeypatch):
    monkeypatch.setattr(privacy_guard, "WORKSPACE_ROOT", tmp_path / "workspace")
    project = privacy_guard.get_workspace_path("projects") / "fixture"
    project.mkdir()
    (project / "main.py").write_text("print('fixture')\n", encoding="utf-8")
    outside = tmp_path / "independent.md"
    outside.write_text("unchanged", encoding="utf-8")
    reports = privacy_guard.get_workspace_path("reports")
    (reports / "architecture.md").hardlink_to(outside)
    workspace = WorkspaceIntelligence()
    workspace.authorize_project(project)
    summary = workspace.analyze_project(project)

    with pytest.raises(PermissionError):
        workspace.save_report(summary, "architecture.md")

    assert outside.read_text(encoding="utf-8") == "unchanged"
    report = workspace.save_report(summary, "safe.md")
    assert report == Path(reports) / "safe.md"
    assert "main.py" in report.read_text(encoding="utf-8")


def test_phase9_cli_exports_and_safely_refuses_linked_output(tmp_path):
    home = tmp_path / "fixture-home"
    project = tmp_path / "fixture"
    main_path = Path(__file__).resolve().parents[1] / "main.py"
    home.mkdir()
    project.mkdir()
    (project / "main.py").write_text("def fixture_symbol():\n    return 42\n", encoding="utf-8")
    env = {
        "HOME": str(home),
        "PATH": "/usr/bin:/bin:/usr/sbin:/sbin",
        "FRIDAY_MODE": "offline",
        "FRIDAY_MEMORY_ENABLED": "false",
        "HF_HUB_OFFLINE": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    args = [sys.executable, str(main_path), "--analyze-project", str(project), "--save-project-report"]
    exported = subprocess.run(args, cwd=tmp_path, env=env, capture_output=True, text=True, timeout=10)
    assert exported.returncode == 0, exported.stderr
    report = home / "Desktop" / "friday workspace" / "reports" / "fixture_architecture.md"
    assert "main.py" in report.read_text(encoding="utf-8")

    independent_path = tmp_path / "independent.md"
    independent_path.hardlink_to(report)
    original = report.read_bytes()
    rejected = subprocess.run(args, cwd=tmp_path, env=env, capture_output=True, text=True, timeout=10)
    assert rejected.returncode == 1
    assert "Workspace access denied" in rejected.stdout
    assert "Traceback" not in rejected.stderr
    assert independent_path.read_bytes() == original


def test_project_git_metadata_excludes_linked_files(tmp_path):
    project = tmp_path / "fixture"
    git_dir = project / ".git"
    git_dir.mkdir(parents=True)
    independent_head = tmp_path / "independent-head"
    independent_head.write_text("ref: refs/heads/fixture-unrelated\n", encoding="utf-8")
    independent_config = tmp_path / "independent-config"
    independent_config.write_text(
        '[remote "origin"]\n url = https://example.invalid/unrelated\n', encoding="utf-8",
    )
    (git_dir / "HEAD").hardlink_to(independent_head)
    (git_dir / "config").hardlink_to(independent_config)

    workspace = WorkspaceIntelligence()
    workspace.authorize_project(project)
    summary = workspace.analyze_project(project)
    assert summary.analysis.git.is_git_repo
    assert summary.analysis.git.branch is None
    assert summary.analysis.git.remote_url is None
    assert "fixture-unrelated" not in summary.markdown_report
    assert "example.invalid" not in summary.markdown_report


def test_protected_root_is_refused_before_project_metadata_calls(tmp_path, monkeypatch):
    from unittest.mock import Mock

    from friday.workspace.scanner import scan_project
    from friday.workspace.security import WorkspaceSecurityError

    fixture = tmp_path / "me and she"
    fixture.mkdir()
    real_lstat = Path.lstat
    real_resolve = Path.resolve
    metadata = Mock(side_effect=AssertionError("protected fixture metadata was requested"))

    def check_lstat(path, *args, **kwargs):
        if path == fixture:
            return metadata()
        return real_lstat(path, *args, **kwargs)

    def check_resolve(path, *args, **kwargs):
        if path == fixture:
            return metadata()
        return real_resolve(path, *args, **kwargs)

    monkeypatch.setattr(Path, "lstat", check_lstat)
    monkeypatch.setattr(Path, "resolve", check_resolve)
    workspace = WorkspaceIntelligence()
    assert not workspace.authorizer.is_authorized(fixture)
    assert not workspace.revoke_project(fixture)
    with pytest.raises(WorkspaceSecurityError):
        workspace.authorize_project(fixture)
    with pytest.raises(WorkspaceSecurityError):
        workspace.analyze_project(fixture)
    with pytest.raises(WorkspaceSecurityError):
        scan_project(fixture)
    metadata.assert_not_called()


def test_cli_plans_workflow_for_selected_project(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    result = subprocess.run(
        [sys.executable, str(Path(__file__).resolve().parents[1] / "main.py"),
         "--analyze-project", str(project), "--plan-workflow", "project_health"],
        cwd=tmp_path, capture_output=True, text=True, timeout=10,
        env={"HOME": str(tmp_path), "PATH": "/usr/bin:/bin", "FRIDAY_MODE": "offline",
             "FRIDAY_MEMORY_ENABLED": "false", "PYTHONDONTWRITEBYTECODE": "1"},
    )
    assert result.returncode == 0, result.stderr
    assert "Workflow: project_health" in result.stdout
    assert "git status --short" in result.stdout
