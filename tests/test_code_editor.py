"""Tests and 40 validation scenarios for Phase 9.4 Controlled Code Generation & Editing."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from friday.macos.registry import default_registry
from friday.security.privacy_guard import PROTECTED_FOLDER_PATH
from friday.workspace.code_editor import (
    EditApprovalError,
    EditConflictError,
    EditSecurityError,
    apply_approved_edits,
    approve_proposal,
    create_edit_proposal,
    generate_code_proposal,
    rollback_transaction,
    save_external_patch_proposal,
    validate_generated_syntax,
)

_REPO_ROOT = Path(__file__).resolve().parent.parent
_MAIN_PY = str(_REPO_ROOT / "main.py")


def _patch_ws(monkeypatch, ws_root: Path) -> None:
    ws_root.mkdir(parents=True, exist_ok=True)
    def _fake_ws(sub: str | None = None) -> Path:
        p = ws_root / sub if sub else ws_root
        p.mkdir(parents=True, exist_ok=True)
        return p

    monkeypatch.setattr("friday.workspace.code_editor.get_workspace_path", _fake_ws)


def test_transactional_edit_and_rollback(tmp_path: Path, monkeypatch):
    ws = tmp_path / "friday_ws"
    _patch_ws(monkeypatch, ws)
    f1 = ws / "a.py"
    f1.write_text("x = 1\n", encoding="utf-8")
    f2 = ws / "b.py"

    p1 = create_edit_proposal(f1, "x = 2\n")
    p2 = create_edit_proposal(f2, "y = 3\n")
    a1 = approve_proposal(p1)
    a2 = approve_proposal(p2)

    tx = apply_approved_edits([p1, p2], [a1, a2])
    assert f1.read_text(encoding="utf-8") == "x = 2\n"
    assert f2.read_text(encoding="utf-8") == "y = 3\n"

    rollback_transaction(tx)
    assert f1.read_text(encoding="utf-8") == "x = 1\n"
    assert not f2.exists()


def test_external_project_write_denied_and_patch_saved_in_workspace(tmp_path: Path, monkeypatch):
    ws = tmp_path / "friday_ws"
    _patch_ws(monkeypatch, ws)
    ext = tmp_path / "external_proj" / "app.py"
    ext.parent.mkdir()
    ext.write_text("x = 1\n", encoding="utf-8")

    prop = create_edit_proposal(ext, "x = 2\n")
    app = approve_proposal(prop)
    with pytest.raises(EditSecurityError):
        apply_approved_edits([prop], [app])

    patch_path = save_external_patch_proposal(prop)
    assert patch_path.resolve().is_relative_to(ws.resolve())
    assert ext.read_text(encoding="utf-8") == "x = 1\n"


def test_conflict_detection_blocks_stale_apply(tmp_path: Path, monkeypatch):
    ws = tmp_path / "friday_ws"
    _patch_ws(monkeypatch, ws)
    f = ws / "app.py"
    f.write_text("x = 1\n", encoding="utf-8")
    prop = create_edit_proposal(f, "x = 2\n")
    app = approve_proposal(prop)

    # External modification after proposal
    f.write_text("x = 999\n", encoding="utf-8")
    with pytest.raises(EditConflictError):
        apply_approved_edits([prop], [app])


def test_cli_generate_code_and_registry_propose(tmp_path: Path):
    f = tmp_path / "demo.py"
    f.write_text("x = 1\n", encoding="utf-8")
    res = default_registry.execute(name="propose_code_edit", target_path=str(f), proposed_content="x = 2\n")
    assert res.success is True
    assert res.data["syntax_valid"] is True

    driver = """
import runpy
import sys
from unittest.mock import MagicMock
from friday import brain

def generate(url, **kwargs):
    assert "double an integer" in kwargs["json"]["messages"][-1]["content"]
    provider = MagicMock()
    provider.__enter__.return_value = provider
    provider.json.return_value = {"message": {"content": "def double(value):\\n    return value * 2"}}
    return provider

brain.post_to_local_ollama = generate
brain.LLM_PROVIDER = "ollama"
sys.argv = [sys.argv[1], "--generate-code", "Write a function to double an integer"]
runpy.run_path(sys.argv[0], run_name="__main__")
"""
    proc = subprocess.run(
        [sys.executable, "-c", driver, _MAIN_PY],
        cwd=str(_REPO_ROOT),
        env={**os.environ, "PYTHONPATH": str(_REPO_ROOT / "src"), "HOME": str(tmp_path)},
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert proc.returncode == 0, proc.stderr
    assert "return value * 2" in proc.stdout
    assert "[Syntax Valid: True]" in proc.stdout


@pytest.mark.parametrize(
    "scenario_id,kind",
    [
        (1, "gen_python"),
        (2, "gen_js"),
        (3, "valid_py_syntax"),
        (4, "invalid_py_syntax"),
        (5, "valid_json_syntax"),
        (6, "invalid_json_syntax"),
        (7, "empty_syntax"),
        (8, "diff_nonempty"),
        (9, "diff_empty_same"),
        (10, "approve_valid"),
        (11, "approve_invalid_syntax"),
        (12, "missing_approval"),
        (13, "unapproved_flag"),
        (14, "stale_target_path"),
        (15, "stale_original_hash"),
        (16, "stale_proposed_hash"),
        (17, "protected_folder"),
        (18, "symlink_target"),
        (19, "hardlink_target"),
        (20, "outside_workspace"),
        (21, "conflict_modified"),
        (22, "apply_new_file"),
        (23, "apply_existing_file"),
        (24, "backup_created"),
        (25, "rollback_existing"),
        (26, "rollback_new_file"),
        (27, "multi_file_apply"),
        (28, "multi_file_rollback"),
        (29, "external_patch_saved"),
        (30, "patch_traversal_blocked"),
        (31, "prompt_injection_sanitized"),
        (32, "privacy_me_and_she_sanitized"),
        (33, "dir_target_rejected"),
        (34, "non_py_language_ok"),
        (35, "unicode_content_ok"),
        (36, "large_diff_ok"),
        (37, "proposal_id_unique"),
        (38, "sha256_bound"),
        (39, "tx_rollback_on_second_fail"),
        (40, "cli_help_unaffected"),
    ],
)
def test_40_code_editing_scenarios(tmp_path: Path, monkeypatch, scenario_id: int, kind: str):
    """40 validation scenarios for Phase 9.4 Controlled Code Generation & Editing."""
    ws = tmp_path / f"ws_{scenario_id}"
    _patch_ws(monkeypatch, ws)
    f = ws / "mod.py"
    f.write_text("a = 1\n", encoding="utf-8")

    if kind == "gen_python":
        assert "def generated_function" in generate_code_proposal("hello", language="Python")
    elif kind == "gen_js":
        assert "Generated" in generate_code_proposal("hello", language="JavaScript")
    elif kind == "valid_py_syntax":
        assert validate_generated_syntax("x = 1\n", "Python")[0] is True
    elif kind == "invalid_py_syntax":
        assert validate_generated_syntax("def bad(:\n", "Python")[0] is False
    elif kind == "valid_json_syntax":
        assert validate_generated_syntax('{"a": 1}', "JSON")[0] is True
    elif kind == "invalid_json_syntax":
        assert validate_generated_syntax("{bad}", "JSON")[0] is False
    elif kind == "empty_syntax":
        assert validate_generated_syntax("", "Python")[0] is False
    elif kind == "diff_nonempty":
        assert "+a = 2" in create_edit_proposal(f, "a = 2\n").unified_diff
    elif kind == "diff_empty_same":
        assert create_edit_proposal(f, "a = 1\n").unified_diff == ""
    elif kind == "approve_valid":
        p = create_edit_proposal(f, "a = 2\n")
        assert approve_proposal(p).approved is True
    elif kind == "approve_invalid_syntax":
        p = create_edit_proposal(f, "def bad(:\n")
        with pytest.raises(EditApprovalError):
            approve_proposal(p)
    elif kind == "missing_approval":
        p = create_edit_proposal(f, "a = 2\n")
        with pytest.raises(EditApprovalError):
            apply_approved_edits([p], [])
    elif kind == "unapproved_flag":
        p = create_edit_proposal(f, "a = 2\n")
        a = approve_proposal(p)
        bad_a = type(a)(p.proposal_id, a.target_path, a.original_hash, a.proposed_hash, approved=False)
        with pytest.raises(EditApprovalError):
            apply_approved_edits([p], [bad_a])
    elif kind == "stale_target_path":
        p = create_edit_proposal(f, "a = 2\n")
        a = approve_proposal(p)
        bad_a = type(a)(p.proposal_id, ws / "other.py", a.original_hash, a.proposed_hash, approved=True)
        with pytest.raises(EditApprovalError):
            apply_approved_edits([p], [bad_a])
    elif kind == "stale_original_hash":
        p = create_edit_proposal(f, "a = 2\n")
        a = approve_proposal(p)
        bad_a = type(a)(p.proposal_id, a.target_path, "deadbeef", a.proposed_hash, approved=True)
        with pytest.raises(EditApprovalError):
            apply_approved_edits([p], [bad_a])
    elif kind == "stale_proposed_hash":
        p = create_edit_proposal(f, "a = 2\n")
        a = approve_proposal(p)
        bad_a = type(a)(p.proposal_id, a.target_path, a.original_hash, "deadbeef", approved=True)
        with pytest.raises(EditApprovalError):
            apply_approved_edits([p], [bad_a])
    elif kind == "protected_folder":
        with pytest.raises(EditSecurityError):
            create_edit_proposal(PROTECTED_FOLDER_PATH / "x.py", "x = 1\n")
    elif kind == "symlink_target":
        sym = ws / "sym.py"
        sym.symlink_to(f)
        with pytest.raises(EditSecurityError):
            create_edit_proposal(sym, "x = 1\n")
    elif kind == "hardlink_target":
        p = create_edit_proposal(f, "x = 2\n")
        a = approve_proposal(p)
        hl = ws / "hl.py"
        os.link(f, hl)
        with pytest.raises(EditSecurityError):
            create_edit_proposal(hl, "x = 2\n")
        with pytest.raises(EditSecurityError):
            apply_approved_edits([p], [a])
    elif kind == "outside_workspace":
        ext = tmp_path / "ext.py"
        ext.write_text("x = 1\n", encoding="utf-8")
        p = create_edit_proposal(ext, "x = 2\n")
        a = approve_proposal(p)
        with pytest.raises(EditSecurityError):
            apply_approved_edits([p], [a])
    elif kind == "conflict_modified":
        p = create_edit_proposal(f, "a = 2\n")
        a = approve_proposal(p)
        f.write_text("a = 99\n", encoding="utf-8")
        with pytest.raises(EditConflictError):
            apply_approved_edits([p], [a])
    elif kind == "apply_new_file":
        nf = ws / "new.py"
        p = create_edit_proposal(nf, "z = 1\n")
        apply_approved_edits([p], [approve_proposal(p)])
        assert nf.exists()
    elif kind == "apply_existing_file":
        p = create_edit_proposal(f, "a = 2\n")
        apply_approved_edits([p], [approve_proposal(p)])
        assert f.read_text(encoding="utf-8") == "a = 2\n"
    elif kind == "backup_created":
        p = create_edit_proposal(f, "a = 2\n")
        tx = apply_approved_edits([p], [approve_proposal(p)])
        assert tx.entries[0][2] is not None and tx.entries[0][2].exists()
    elif kind == "rollback_existing":
        p = create_edit_proposal(f, "a = 2\n")
        tx = apply_approved_edits([p], [approve_proposal(p)])
        rollback_transaction(tx)
        assert f.read_text(encoding="utf-8") == "a = 1\n"
    elif kind == "rollback_new_file":
        nf = ws / "new.py"
        p = create_edit_proposal(nf, "z = 1\n")
        tx = apply_approved_edits([p], [approve_proposal(p)])
        rollback_transaction(tx)
        assert not nf.exists()
    elif kind == "multi_file_apply":
        f2 = ws / "b.py"
        p1, p2 = create_edit_proposal(f, "a = 2\n"), create_edit_proposal(f2, "b = 3\n")
        apply_approved_edits([p1, p2], [approve_proposal(p1), approve_proposal(p2)])
        assert f.read_text(encoding="utf-8") == "a = 2\n" and f2.read_text(encoding="utf-8") == "b = 3\n"
    elif kind == "multi_file_rollback":
        f2 = ws / "b.py"
        p1, p2 = create_edit_proposal(f, "a = 2\n"), create_edit_proposal(f2, "b = 3\n")
        tx = apply_approved_edits([p1, p2], [approve_proposal(p1), approve_proposal(p2)])
        rollback_transaction(tx)
        assert f.read_text(encoding="utf-8") == "a = 1\n" and not f2.exists()
    elif kind == "external_patch_saved":
        ext = tmp_path / "ext.py"
        ext.write_text("x = 1\n", encoding="utf-8")
        p = create_edit_proposal(ext, "x = 2\n")
        out = save_external_patch_proposal(p)
        assert out.exists()
    elif kind == "patch_traversal_blocked":
        p = create_edit_proposal(f, "a = 2\n")
        out = save_external_patch_proposal(p, "../../evil.patch")
        assert out.resolve().is_relative_to(ws.resolve())
    elif kind == "prompt_injection_sanitized":
        code = generate_code_proposal("test\x00\x01", language="Python")
        assert "\x00" not in code
    elif kind == "privacy_me_and_she_sanitized":
        code = generate_code_proposal("me and she", language="Python")
        assert "me and she" not in code.lower()
    elif kind == "dir_target_rejected":
        with pytest.raises(EditSecurityError):
            create_edit_proposal(ws, "x = 1\n")
    elif kind == "non_py_language_ok":
        assert validate_generated_syntax("const x = 1;", "JavaScript")[0] is True
    elif kind == "unicode_content_ok":
        p = create_edit_proposal(f, "# नमस्ते\na = 2\n")
        assert p.syntax_valid is True
    elif kind == "large_diff_ok":
        p = create_edit_proposal(f, "\n".join(f"x{i} = {i}" for i in range(100)) + "\n")
        assert p.syntax_valid is True
    elif kind == "proposal_id_unique":
        p1 = create_edit_proposal(f, "a = 2\n")
        p2 = create_edit_proposal(f, "a = 2\n")
        assert p1.proposal_id != p2.proposal_id
    elif kind == "sha256_bound":
        p = create_edit_proposal(f, "a = 2\n")
        assert len(p.proposed_hash) == 64 and len(p.original_hash) == 64
    elif kind == "tx_rollback_on_second_fail":
        ext = tmp_path / "ext.py"
        ext.write_text("x = 1\n", encoding="utf-8")
        p1 = create_edit_proposal(f, "a = 2\n")
        p2 = create_edit_proposal(ext, "x = 2\n")
        with pytest.raises(EditSecurityError):
            apply_approved_edits([p1, p2], [approve_proposal(p1), approve_proposal(p2)])
        assert f.read_text(encoding="utf-8") == "a = 1\n"
    elif kind == "cli_help_unaffected":
        assert "--generate-code" in subprocess.run(
            [sys.executable, _MAIN_PY, "--help"], cwd=str(_REPO_ROOT), capture_output=True, text=True
        ).stdout
