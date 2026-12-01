"""Tests and 40 validation scenarios for Phase 9.1 Developer Workspace & Project Understanding."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from friday.macos.registry import default_registry
from friday.macos.router import route_macos_intent
from friday.security.privacy_guard import PROTECTED_FOLDER_PATH
from friday.workspace import (
    WorkspaceAuthError,
    WorkspaceIntelligence,
    WorkspaceSecurityError,
    is_safe_project_path,
    refresh_index,
    sanitize_untrusted_content,
    scan_project,
)

_REPO_ROOT = Path(__file__).resolve().parent.parent
_MAIN_PY = str(_REPO_ROOT / "main.py")


def _make_python_django_project(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "manage.py").write_text("print('django')\n", encoding="utf-8")
    (root / "requirements.txt").write_text("django>=5.0\npytest\n", encoding="utf-8")
    (root / "app").mkdir()
    (root / "app" / "views.py").write_text("def index(): pass\n", encoding="utf-8")
    (root / "README.md").write_text("# My Django App\nA sample web app.\n", encoding="utf-8")
    return root


def _make_react_ts_project(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    pkg = {
        "name": "my-react-app",
        "main": "src/index.tsx",
        "dependencies": {"react": "^18.0.0", "vite": "^5.0.0"},
        "devDependencies": {"typescript": "^5.0.0", "tailwindcss": "^3.4.0"},
    }
    (root / "package.json").write_text(json.dumps(pkg), encoding="utf-8")
    (root / "src").mkdir()
    (root / "src" / "App.tsx").write_text("export function App() { return <div/>; }\n", encoding="utf-8")
    (root / "src" / "styles.css").write_text("body { margin: 0; }\n", encoding="utf-8")
    (root / "index.html").write_text("<html></html>\n", encoding="utf-8")
    return root


def _make_cpp_project(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "CMakeLists.txt").write_text("cmake_minimum_required(VERSION 3.20)\nproject(demo)\n", encoding="utf-8")
    (root / "main.cpp").write_text("int main() { return 0; }\n", encoding="utf-8")
    (root / "helper.h").write_text("#pragma once\n", encoding="utf-8")
    return root


def test_unauthorized_project_fails_closed(tmp_path: Path):
    proj = _make_python_django_project(tmp_path / "proj")
    intel = WorkspaceIntelligence()
    with pytest.raises(WorkspaceAuthError):
        intel.analyze_project(proj)


def test_authorize_and_revoke_project(tmp_path: Path):
    proj = _make_python_django_project(tmp_path / "proj")
    intel = WorkspaceIntelligence()
    grant = intel.authorize_project(proj)
    assert grant.read_only is True
    assert intel.authorizer.is_authorized(proj) is True
    assert intel.revoke_project(proj) is True
    assert intel.authorizer.is_authorized(proj) is False
    with pytest.raises(WorkspaceAuthError):
        intel.analyze_project(proj)


def test_protected_folder_blocked(tmp_path: Path):
    intel = WorkspaceIntelligence()
    with pytest.raises(WorkspaceSecurityError):
        intel.authorize_project(PROTECTED_FOLDER_PATH)


def test_symlink_escape_blocked(tmp_path: Path):
    proj = tmp_path / "proj"
    proj.mkdir()
    outside = tmp_path / "secret.txt"
    outside.write_text("TOP_SECRET", encoding="utf-8")
    link = proj / "leak.txt"
    link.symlink_to(outside)

    assert is_safe_project_path(proj, link) is False
    index = scan_project(proj)
    assert "leak.txt" not in index.files


def test_symlink_root_blocked(tmp_path: Path):
    real_proj = tmp_path / "real"
    real_proj.mkdir()
    sym_proj = tmp_path / "sym"
    sym_proj.symlink_to(real_proj)
    intel = WorkspaceIntelligence()
    with pytest.raises(WorkspaceSecurityError):
        intel.authorize_project(sym_proj)


def test_hardlink_blocked(tmp_path: Path):
    proj = tmp_path / "proj"
    proj.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("secret", encoding="utf-8")
    hard = proj / "hard.txt"
    os.link(outside, hard)

    assert is_safe_project_path(proj, hard, block_hardlinks=True) is False
    index = scan_project(proj)
    assert "hard.txt" not in index.files


def test_sensitive_and_binary_and_venv_excluded(tmp_path: Path):
    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / ".env").write_text("API_KEY=secret\n", encoding="utf-8")
    (proj / ".env.local").write_text("TOKEN=secret\n", encoding="utf-8")
    (proj / "private.pem").write_text("PRIVATE KEY", encoding="utf-8")
    (proj / "credentials.json").write_text("{}", encoding="utf-8")
    (proj / "logo.png").write_bytes(b"\x89PNG\r\n")
    (proj / "venv").mkdir()
    (proj / "venv" / "lib.py").write_text("x = 1\n", encoding="utf-8")
    (proj / "node_modules").mkdir()
    (proj / "node_modules" / "pkg.js").write_text("module.exports = {}\n", encoding="utf-8")
    (proj / "app.py").write_text("print('ok')\n", encoding="utf-8")

    index = scan_project(proj)
    assert list(index.files.keys()) == ["app.py"]


def test_bounded_scan_and_cancellation(tmp_path: Path):
    proj = tmp_path / "proj"
    proj.mkdir()
    for i in range(10):
        (proj / f"f{i}.py").write_text("x = 1\n", encoding="utf-8")

    bounded = scan_project(proj, max_files=3)
    assert bounded.total_files == 3
    assert bounded.truncated is True

    cancel = threading.Event()
    cancel.set()
    cancelled = scan_project(proj, cancel_event=cancel)
    assert cancelled.cancelled is True
    assert cancelled.total_files == 0


def test_incremental_refresh_reuses_unchanged_entries(tmp_path: Path):
    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "a.py").write_text("a = 1\n", encoding="utf-8")
    idx1 = scan_project(proj)
    entry1 = idx1.files["a.py"]
    idx2 = refresh_index(idx1)
    assert idx2.files["a.py"] is entry1


def test_git_metadata_redacts_credentials(tmp_path: Path):
    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / ".git").mkdir()
    (proj / ".git" / "HEAD").write_text("ref: refs/heads/feature/test\n", encoding="utf-8")
    (proj / ".git" / "config").write_text(
        '[remote "origin"]\n\turl = https://user:ghp_secret123@github.com/org/repo.git\n',
        encoding="utf-8",
    )
    intel = WorkspaceIntelligence()
    intel.authorize_project(proj)
    summary = intel.analyze_project(proj)
    assert summary.analysis.git.branch == "feature/test"
    assert "ghp_secret123" not in (summary.analysis.git.remote_url or "")
    assert "[REDACTED]" in (summary.analysis.git.remote_url or "")


def test_save_report_confined_to_friday_reports(tmp_path: Path, monkeypatch):
    reports_dir = tmp_path / "friday_reports"
    reports_dir.mkdir()
    monkeypatch.setattr("friday.workspace.intelligence.get_workspace_path", lambda sub=None: reports_dir)
    proj = _make_python_django_project(tmp_path / "django_proj")
    intel = WorkspaceIntelligence()
    intel.authorize_project(proj)
    summary = intel.analyze_project(proj)
    saved = intel.save_report(summary, "../../evil.md")
    assert saved.resolve().is_relative_to(reports_dir.resolve())
    assert saved.exists()


def test_action_registry_and_router_integration(tmp_path: Path):
    proj = _make_react_ts_project(tmp_path / "react_proj")
    matched, res = route_macos_intent(f"authorize workspace {proj}")
    assert matched is True
    assert res is not None and res.success is True

    matched2, res2 = route_macos_intent(f"analyze workspace {proj}")
    assert matched2 is True
    assert res2 is not None and res2.success is True
    assert "React" in res2.data["frameworks"]

    res3 = default_registry.execute(
        name="query_workspace",
        path=str(proj),
        question="What frameworks are used?",
    )
    assert res3.success is True
    assert "React" in res3.data["message"]


def test_cli_analyze_project_and_ask_project(tmp_path: Path):
    proj = _make_cpp_project(tmp_path / "cpp_proj")
    proc = subprocess.run(
        [sys.executable, _MAIN_PY, "--analyze-project", str(proj), "--ask-project", "What language is this?"],
        cwd=str(_REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert proc.returncode == 0
    assert "C++" in proc.stdout


@pytest.mark.parametrize(
    "scenario_id,kind,expected",
    [
        (1, "django", "Django"),
        (2, "django", "Pytest"),
        (3, "django", "manage.py"),
        (4, "react", "React"),
        (5, "react", "React (TSX)"),
        (6, "react", "Vite"),
        (7, "react", "Tailwind CSS"),
        (8, "cpp", "C++"),
        (9, "cpp", "CMake"),
        (10, "cpp", "main.cpp"),
        (11, "fastapi", "FastAPI"),
        (12, "flask", "Flask"),
        (13, "nextjs", "Next.js"),
        (14, "express", "Express"),
        (15, "make", "Make"),
        (16, "pyproject", "Python (PEP 621)"),
        (17, "html_css", "HTML"),
        (18, "html_css", "CSS"),
        (19, "yaml_json", "YAML"),
        (20, "yaml_json", "JSON"),
        (21, "git_main", "main"),
        (22, "readme", "Sample Project"),
        (23, "env_excluded", "app.py"),
        (24, "pem_excluded", "app.py"),
        (25, "venv_excluded", "app.py"),
        (26, "node_modules_excluded", "index.js"),
        (27, "binary_excluded", "app.py"),
        (28, "max_files_bound", "truncated"),
        (29, "max_depth_bound", "top.py"),
        (30, "max_size_bound", "small.py"),
        (31, "symlink_blocked", "safe.py"),
        (32, "traversal_blocked", "denied"),
        (33, "unauthorized_fail_closed", "WorkspaceAuthError"),
        (34, "privacy_me_and_she", "PROTECTED_FOLDER"),
        (35, "query_entrypoints", "main.py"),
        (36, "query_dependencies", "requests"),
        (37, "query_git_branch", "develop"),
        (38, "incremental_refresh", "refreshed"),
        (39, "cancel_scan", "cancelled"),
        (40, "report_saved", "reports"),
    ],
)
def test_40_developer_workspace_scenarios(tmp_path: Path, monkeypatch, scenario_id: int, kind: str, expected: str):
    """40 deterministic validation scenarios for Phase 9.1."""
    proj = tmp_path / f"proj_{scenario_id}"
    proj.mkdir()
    intel = WorkspaceIntelligence()

    if kind == "django":
        _make_python_django_project(proj)
    elif kind == "react":
        _make_react_ts_project(proj)
    elif kind == "cpp":
        _make_cpp_project(proj)
    elif kind == "fastapi":
        (proj / "requirements.txt").write_text("fastapi\nuvicorn\n", encoding="utf-8")
        (proj / "main.py").write_text("from fastapi import FastAPI\n", encoding="utf-8")
    elif kind == "flask":
        (proj / "requirements.txt").write_text("flask\n", encoding="utf-8")
        (proj / "app.py").write_text("from flask import Flask\n", encoding="utf-8")
    elif kind == "nextjs":
        (proj / "package.json").write_text('{"dependencies":{"next":"14.0.0","react":"18.0.0"}}', encoding="utf-8")
    elif kind == "express":
        (proj / "package.json").write_text('{"dependencies":{"express":"4.18.0"}}', encoding="utf-8")
    elif kind == "make":
        (proj / "Makefile").write_text("all:\n\techo hi\n", encoding="utf-8")
        (proj / "main.c").write_text("int main(){return 0;}\n", encoding="utf-8")
    elif kind == "pyproject":
        (proj / "pyproject.toml").write_text('[project]\nname="x"\ndependencies=["requests"]\n', encoding="utf-8")
    elif kind == "html_css":
        (proj / "index.html").write_text("<h1>Hi</h1>\n", encoding="utf-8")
        (proj / "style.css").write_text("h1{}\n", encoding="utf-8")
    elif kind == "yaml_json":
        (proj / "config.yaml").write_text("a: 1\n", encoding="utf-8")
        (proj / "data.json").write_text("{}\n", encoding="utf-8")
    elif kind == "git_main":
        (proj / ".git").mkdir()
        (proj / ".git" / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    elif kind == "readme":
        (proj / "README.md").write_text("# Sample Project\nHello world.\n", encoding="utf-8")
    elif kind == "env_excluded":
        (proj / ".env").write_text("SECRET=1\n", encoding="utf-8")
        (proj / "app.py").write_text("x=1\n", encoding="utf-8")
    elif kind == "pem_excluded":
        (proj / "key.pem").write_text("KEY\n", encoding="utf-8")
        (proj / "app.py").write_text("x=1\n", encoding="utf-8")
    elif kind == "venv_excluded":
        (proj / "venv").mkdir()
        (proj / "venv" / "a.py").write_text("x=1\n", encoding="utf-8")
        (proj / "app.py").write_text("x=1\n", encoding="utf-8")
    elif kind == "node_modules_excluded":
        (proj / "node_modules").mkdir()
        (proj / "node_modules" / "a.js").write_text("x=1\n", encoding="utf-8")
        (proj / "index.js").write_text("x=1\n", encoding="utf-8")
    elif kind == "binary_excluded":
        (proj / "img.png").write_bytes(b"\x89PNG")
        (proj / "app.py").write_text("x=1\n", encoding="utf-8")
    elif kind == "max_files_bound":
        for i in range(5):
            (proj / f"f{i}.py").write_text("x=1\n", encoding="utf-8")
        intel.authorize_project(proj)
        s = intel.analyze_project(proj, max_files=2)
        assert s.analysis.truncated is True
        assert expected in s.markdown_report
        return
    elif kind == "max_depth_bound":
        (proj / "top.py").write_text("x=1\n", encoding="utf-8")
        deep = proj / "a" / "b" / "c"
        deep.mkdir(parents=True)
        (deep / "deep.py").write_text("x=1\n", encoding="utf-8")
        intel.authorize_project(proj)
        intel.analyze_project(proj, max_depth=1)
        assert "top.py" in intel._indexes[proj.resolve()].files
        assert "a/b/c/deep.py" not in intel._indexes[proj.resolve()].files
        return
    elif kind == "max_size_bound":
        (proj / "small.py").write_text("x=1\n", encoding="utf-8")
        (proj / "huge.py").write_text("x" * 2048, encoding="utf-8")
        intel.authorize_project(proj)
        intel.analyze_project(proj, max_file_size_bytes=100)
        assert "small.py" in intel._indexes[proj.resolve()].files
        assert "huge.py" not in intel._indexes[proj.resolve()].files
        return
    elif kind == "symlink_blocked":
        (proj / "safe.py").write_text("x=1\n", encoding="utf-8")
        outside = tmp_path / "out.py"
        outside.write_text("y=2\n", encoding="utf-8")
        (proj / "bad.py").symlink_to(outside)
        intel.authorize_project(proj)
        intel.analyze_project(proj)
        assert "safe.py" in intel._indexes[proj.resolve()].files
        assert "bad.py" not in intel._indexes[proj.resolve()].files
        return
    elif kind == "traversal_blocked":
        assert is_safe_project_path(proj, proj / ".." / "outside") is False
        return
    elif kind == "unauthorized_fail_closed":
        with pytest.raises(WorkspaceAuthError):
            intel.analyze_project(proj)
        return
    elif kind == "privacy_me_and_she":
        cleaned = sanitize_untrusted_content("secret in me and she folder")
        assert expected in cleaned
        return
    elif kind == "query_entrypoints":
        (proj / "main.py").write_text("print(1)\n", encoding="utf-8")
        intel.authorize_project(proj)
        assert expected in intel.query_project(proj, "What is the entrypoint?")
        return
    elif kind == "query_dependencies":
        (proj / "requirements.txt").write_text("requests\n", encoding="utf-8")
        intel.authorize_project(proj)
        assert expected in intel.query_project(proj, "List dependencies")
        return
    elif kind == "query_git_branch":
        (proj / ".git").mkdir()
        (proj / ".git" / "HEAD").write_text("ref: refs/heads/develop\n", encoding="utf-8")
        intel.authorize_project(proj)
        assert expected in intel.query_project(proj, "What git branch is this?")
        return
    elif kind == "incremental_refresh":
        (proj / "a.py").write_text("x=1\n", encoding="utf-8")
        intel.authorize_project(proj)
        intel.analyze_project(proj)
        s2 = intel.analyze_project(proj)
        assert s2.analysis.total_files == 1
        return
    elif kind == "cancel_scan":
        (proj / "a.py").write_text("x=1\n", encoding="utf-8")
        ev = threading.Event()
        ev.set()
        idx = scan_project(proj, cancel_event=ev)
        assert idx.cancelled is True
        return
    elif kind == "report_saved":
        reports_dir = tmp_path / "reports"
        reports_dir.mkdir()
        monkeypatch.setattr("friday.workspace.intelligence.get_workspace_path", lambda sub=None: reports_dir)
        (proj / "a.py").write_text("x=1\n", encoding="utf-8")
        intel.authorize_project(proj)
        s = intel.analyze_project(proj)
        p = intel.save_report(s, f"scen_{scenario_id}.md")
        assert expected in str(p)
        return

    intel.authorize_project(proj)
    summary = intel.analyze_project(proj)
    assert expected in summary.markdown_report
