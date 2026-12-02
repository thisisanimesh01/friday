"""Controlled code generation, unified diff preview, hash-bound approval, and transactional editing."""

from __future__ import annotations

import ast
import difflib
import hashlib
import json
import os
import re
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from friday.security.privacy_guard import get_workspace_path, is_path_permanently_protected
from friday.workspace.security import sanitize_untrusted_content


class EditSecurityError(PermissionError):
    """Raised when an edit violates workspace confinement or path safety."""


class EditApprovalError(PermissionError):
    """Raised when an edit lacks valid, fresh, hash-bound approval."""


class EditConflictError(RuntimeError):
    """Raised when a target file was modified externally after proposal creation."""


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_text(text: str) -> str:
    return _sha256_bytes(text.encode("utf-8"))


def is_within_friday_workspace(target_path: Path) -> bool:
    """Verify target_path is strictly inside the authorized FRIDAY workspace without symlinks/hardlinks."""
    try:
        if is_path_permanently_protected(target_path):
            return False
        ws_root = get_workspace_path().resolve()
        if target_path.is_symlink():
            return False
        resolved = target_path.resolve()
        if not resolved.is_relative_to(ws_root):
            return False
        if resolved.exists() and resolved.is_file():
            st = os.stat(resolved, follow_symlinks=False)
            if st.st_nlink > 1:
                return False
        return True
    except Exception:
        return False


def validate_generated_syntax(content: str, language: str = "Python") -> tuple[bool, str | None]:
    """Validate syntax without executing generated code."""
    if not content or not isinstance(content, str):
        return False, "Empty content."
    lang = language.lower()
    if lang == "python":
        try:
            ast.parse(content)
            return True, None
        except SyntaxError as exc:
            return False, f"SyntaxError at line {exc.lineno}: {exc.msg}"
    if lang == "json":
        try:
            json.loads(content)
            return True, None
        except json.JSONDecodeError as exc:
            return False, f"JSONDecodeError at line {exc.lineno}: {exc.msg}"
    return True, None


@dataclass(frozen=True)
class FileEditProposal:
    """Previewable, hash-bound code edit proposal."""

    proposal_id: str
    target_path: Path
    original_hash: str
    proposed_content: str
    proposed_hash: str
    unified_diff: str
    syntax_valid: bool
    syntax_error: str | None = None


@dataclass(frozen=True)
class EditApproval:
    """Explicit approval bound to exact target path, original hash, and proposed hash."""

    proposal_id: str
    target_path: Path
    original_hash: str
    proposed_hash: str
    approved: bool = True
    approved_at: float = field(default_factory=time.time)


@dataclass
class TransactionBackup:
    """Versioned backup record enabling full transactional rollback."""

    backup_id: str
    entries: list[tuple[Path, bytes | None, Path | None]] = field(default_factory=list)
    applied_at: float = field(default_factory=time.time)


def create_edit_proposal(
    target_path: str | Path,
    proposed_content: str,
    *,
    language: str = "Python",
) -> FileEditProposal:
    """Create a unified-diff edit proposal without modifying any files."""
    target = Path(target_path).expanduser()
    if is_path_permanently_protected(target):
        raise EditSecurityError("Access to permanently protected folder is denied.")
    if target.is_symlink():
        raise EditSecurityError("Symlink targets are not permitted.")

    if target.exists():
        if not target.is_file():
            raise EditSecurityError(f"Target is not a regular file: {target}")
        original_text = target.read_text(encoding="utf-8", errors="replace")
        orig_hash = _sha256_text(original_text)
    else:
        original_text = ""
        orig_hash = ""

    diff_lines = difflib.unified_diff(
        original_text.splitlines(keepends=True),
        proposed_content.splitlines(keepends=True),
        fromfile=f"a/{target.name}",
        tofile=f"b/{target.name}",
    )
    diff_text = "".join(diff_lines)
    syntax_ok, syntax_err = validate_generated_syntax(proposed_content, language=language)

    return FileEditProposal(
        proposal_id=uuid.uuid4().hex[:12],
        target_path=target.resolve(),
        original_hash=orig_hash,
        proposed_content=proposed_content,
        proposed_hash=_sha256_text(proposed_content),
        unified_diff=diff_text,
        syntax_valid=syntax_ok,
        syntax_error=syntax_err,
    )


def approve_proposal(proposal: FileEditProposal) -> EditApproval:
    """Create an explicit hash-bound approval for a validated proposal."""
    if not proposal.syntax_valid:
        raise EditApprovalError(f"Cannot approve proposal with invalid syntax: {proposal.syntax_error}")
    return EditApproval(
        proposal_id=proposal.proposal_id,
        target_path=proposal.target_path,
        original_hash=proposal.original_hash,
        proposed_hash=proposal.proposed_hash,
        approved=True,
    )


def save_external_patch_proposal(proposal: FileEditProposal, filename: str | None = None) -> Path:
    """Save a patch proposal for an external project strictly inside FRIDAY's patches/ workspace."""
    patches_dir = get_workspace_path("patches")
    safe_name = Path(filename or f"{proposal.target_path.name}_{proposal.proposal_id}.patch").name
    if not safe_name.endswith(".patch"):
        safe_name += ".patch"
    out_path = (patches_dir / safe_name).resolve()
    if not out_path.is_relative_to(patches_dir.resolve()):
        raise EditSecurityError("Patch path escapes authorized FRIDAY patches directory.")
    out_path.write_text(proposal.unified_diff or proposal.proposed_content, encoding="utf-8")
    return out_path


def rollback_transaction(tx: TransactionBackup) -> bool:
    """Restore all files in a TransactionBackup to their pre-transaction state."""
    for target, orig_bytes, _backup_path in reversed(tx.entries):
        if not is_within_friday_workspace(target):
            continue
        if orig_bytes is None:
            if target.exists():
                target.unlink()
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(orig_bytes)
    return True


def apply_approved_edits(
    proposals: list[FileEditProposal],
    approvals: list[EditApproval],
) -> TransactionBackup:
    """Transactionally apply approved edits strictly inside the authorized FRIDAY workspace."""
    approval_map = {a.proposal_id: a for a in approvals}
    tx = TransactionBackup(backup_id=uuid.uuid4().hex[:12])
    backups_dir = get_workspace_path("backups")

    # Pre-flight validation for all proposals (fail closed before any write)
    for prop in proposals:
        app = approval_map.get(prop.proposal_id)
        if app is None or not app.approved:
            raise EditApprovalError(f"Missing or unapproved EditApproval for proposal {prop.proposal_id}.")
        if (
            app.target_path != prop.target_path
            or app.original_hash != prop.original_hash
            or app.proposed_hash != prop.proposed_hash
        ):
            raise EditApprovalError(f"Stale or mismatched approval for proposal {prop.proposal_id}.")
        if not prop.syntax_valid:
            raise EditApprovalError(f"Proposal {prop.proposal_id} failed syntax validation.")
        if not is_within_friday_workspace(prop.target_path):
            raise EditSecurityError(
                f"Direct write denied: '{prop.target_path}' is outside the authorized FRIDAY workspace."
            )

        current_hash = _sha256_text(prop.target_path.read_text(encoding="utf-8", errors="replace")) if prop.target_path.exists() else ""
        if current_hash != prop.original_hash:
            raise EditConflictError(
                f"Conflicting external modification detected on '{prop.target_path}'."
            )

    try:
        for prop in proposals:
            orig_bytes: bytes | None = prop.target_path.read_bytes() if prop.target_path.exists() else None
            backup_path: Path | None = None
            if orig_bytes is not None:
                backup_path = (backups_dir / f"{prop.target_path.name}.{tx.backup_id}.bak").resolve()
                backup_path.write_bytes(orig_bytes)

            tx.entries.append((prop.target_path, orig_bytes, backup_path))
            prop.target_path.parent.mkdir(parents=True, exist_ok=True)
            prop.target_path.write_text(prop.proposed_content, encoding="utf-8")
        return tx
    except Exception:
        rollback_transaction(tx)
        raise


def generate_code_proposal(prompt: str, *, language: str = "Python", use_llm: bool = False) -> str:
    """Generate code deterministically or via local Ollama (treating context as untrusted)."""
    clean_prompt = sanitize_untrusted_content(prompt, max_chars=1000)
    if use_llm:
        from friday.brain import PROVIDER_UNAVAILABLE, ask_friday

        proposal = ask_friday(
            f"Generate clean {language} code for the following request. "
            f"Return only valid code.\n\nRequest: {clean_prompt}"
        ).strip()
        if not proposal or proposal == PROVIDER_UNAVAILABLE:
            raise RuntimeError("Local code generation is unavailable.")
        fenced = re.fullmatch(r"```[a-zA-Z0-9_+-]*\s*\n(.*)\n```", proposal, re.DOTALL)
        return fenced[1] if fenced else proposal

    if language.lower() == "python":
        return (
            f'"""Generated module for: {clean_prompt[:80]}"""\n\n'
            "def generated_function() -> str:\n"
            '    """Auto-generated stub."""\n'
            '    return "ok"\n'
        )
    return f"// Generated {language} stub for: {clean_prompt[:80]}\n"
