"""End-to-end CLI/routing regression tests for natural-language workspace actions.

These tests run fully offline against temporary synthetic workspace fixtures.
No cloud inference, no real personal artifacts, and no protected paths are
touched.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from friday.cognition.contracts import SessionContext
from friday.cognition.core import get_core
from friday.macos.registry import default_registry
from friday.security import privacy_guard


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    root = tmp_path / "friday_workspace"
    root.mkdir()
    monkeypatch.setattr(privacy_guard, "WORKSPACE_ROOT", root)
    return root


def _core():
    return get_core()


def _turn(core, phrase, session=None):
    session = session or SessionContext()
    return core.process_turn(phrase, session), session


def test_create_note_routes_deterministically_and_creates_file(workspace):
    core = _core()
    phrase = ("Create a test note named phase1_acceptance_test.txt "
              "containing FRIDAY_PHASE1_TEST inside your authorized workspace.")
    outcome, _ = _turn(core, phrase)
    assert outcome.model_request is None
    assert outcome.effects.local_only is True
    target = workspace / "phase1_acceptance_test.txt"
    assert target.exists()
    assert target.read_text() == "FRIDAY_PHASE1_TEST"
    assert "phase1_acceptance_test.txt" in (outcome.response or "")


@pytest.mark.parametrize("phrase,content", [
    ("Create a file called notes.txt with content hello world", "hello world"),
    ("Write a note named memo.md containing line one", "line one"),
    ("Save alpha text to file notes.txt", "alpha text"),
    ("Create a file named notes.txt: kept content", "kept content"),
    ("create notes.txt", ""),
    ("FRIDAY, create a file named paraphrase.txt containing kept content", "kept content"),
])
def test_create_paraphrases_preserve_content(workspace, phrase, content):
    core = _core()
    outcome, _ = _turn(core, phrase)
    assert outcome.model_request is None
    assert outcome.effects.local_only is True
    assert "error" not in (outcome.response or "").lower()
    names = {p.name for p in workspace.iterdir() if p.is_file()}
    assert len(names) == 1
    target = workspace / next(iter(names))
    assert target.read_text() == content


def test_read_existing_file_returns_exact_content(workspace):
    core = _core()
    (workspace / "notes.txt").write_text("exact content here")
    outcome, _ = _turn(core, "Read the file notes.txt")
    assert outcome.response == "exact content here"
    assert outcome.model_request is None
    assert outcome.effects.local_only is True


def test_list_workspace_files(workspace):
    core = _core()
    (workspace / "a.txt").write_text("a")
    (workspace / "b.md").write_text("b")
    outcome, _ = _turn(core, "Show me the files in my workspace")
    assert outcome.model_request is None
    assert outcome.effects.local_only is True
    response = outcome.response or ""
    assert "a.txt" in response and "b.md" in response


def test_append_to_existing_file(workspace):
    core = _core()
    (workspace / "notes.txt").write_text("first line\n")
    outcome, _ = _turn(core, "Append second line to notes.txt")
    assert outcome.model_request is None
    assert (workspace / "notes.txt").read_text() == "first line\nsecond line"


def test_update_requires_confirmation_and_then_replaces(workspace, monkeypatch):
    core = _core()
    (workspace / "notes.txt").write_text("original\n")
    outcome, _ = _turn(core, "Update notes.txt with replaced content")
    assert outcome.model_request is None
    assert "Confirmation required" in (outcome.response or "")
    # Unconfirmed direct registry call leaves the file untouched.
    res = default_registry.execute("workspace_update", path="notes.txt", content="x\n", dry_run=False)
    assert res.success is False and res.requires_confirmation is True
    assert (workspace / "notes.txt").read_text() == "original\n"
    # Confirmed direct registry call replaces.
    res = default_registry.execute("workspace_update", path="notes.txt", content="replaced\n", confirmed=True, dry_run=False)
    assert res.success is True
    assert (workspace / "notes.txt").read_text() == "replaced\n"
    # Creating over an existing file is still refused.
    res = default_registry.execute("workspace_write", path="notes.txt", content="nope\n", dry_run=False)
    assert res.success is False and "Destination already exists" in (res.error or "")


def test_missing_file_produces_truthful_error(workspace):
    core = _core()
    outcome, _ = _turn(core, "Read the file missing.txt")
    assert outcome.model_request is None
    assert outcome.effects.local_only is True
    assert outcome.response == "File not found."


def test_traversal_path_is_blocked(workspace):
    core = _core()
    outcome, _ = _turn(core, "Read the file ../escape.txt")
    assert outcome.model_request is None
    assert "could not be verified" in (outcome.response or "").lower()
    assert not any(p.name == "escape.txt" for p in workspace.rglob("*"))


def test_protected_path_is_blocked(workspace):
    core = _core()
    outcome, _ = _turn(core, "Read the file me and she/notes.txt")
    assert outcome.model_request is None
    assert outcome.response == "FRIDAY can't access protected information."


def test_quoted_instruction_is_not_executed(workspace):
    core = _core()
    outcome, _ = _turn(core, '"Create a file named quoted.txt containing should-not-exist"')
    assert outcome.model_request is None
    assert "won't execute" in (outcome.response or "")
    assert not (workspace / "quoted.txt").exists()


def test_symlink_and_hardlink_reads_are_blocked(workspace):
    core = _core()
    outside = workspace.parent / "outside.txt"
    outside.write_text("outside secret")
    (workspace / "link.txt").symlink_to(outside)
    os.link(outside, workspace / "hard.txt")
    for phrase in ("Read the file link.txt", "Read the file hard.txt"):
        outcome, _ = _turn(core, phrase)
        assert outcome.model_request is None
        assert "could not be verified" in (outcome.response or "").lower()
    assert (workspace / "link.txt").is_symlink()
    assert (workspace / "hard.txt").is_file()


def test_offline_conversation_still_functions(workspace):
    core = _core()
    outcome, _ = _turn(core, "What is my OS version?")
    assert outcome.response and len(outcome.response) > 0


def test_cli_creates_file_end_to_end(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / "Desktop" / "friday_workspace").mkdir(parents=True)
    env = dict(os.environ)
    env.update({
        "HOME": str(home),
        "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src"),
        "FRIDAY_TEST_MODE": "1",
        "FRIDAY_MODE": "offline",
        "FRIDAY_MEMORY_ENABLED": "false",
    })
    proc = subprocess.run(
        [sys.executable, "-B", "main.py", "--mode", "offline", "--no-memory"],
        input="Create a file called cli_note.txt containing CLI_FILE_OK\n",
        text=True, capture_output=True, timeout=60,
        env=env,
        cwd=str(Path(__file__).resolve().parents[1]),
    )
    assert proc.returncode == 0, proc.stderr
    target = home / "Desktop" / "friday_workspace" / "cli_note.txt"
    assert target.exists()
    assert target.read_text() == "CLI_FILE_OK"
