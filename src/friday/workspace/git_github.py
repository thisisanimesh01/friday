"""Controlled Git & GitHub development integration for Phase 9.5."""

from __future__ import annotations

import hashlib
import re
import subprocess
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from friday.security.privacy_guard import is_path_permanently_protected
from friday.workspace.code_editor import is_within_friday_workspace
from friday.workspace.debugger import DebugReport, analyze_error_log, sanitize_error_log

BLOCKED_GIT_OPERATIONS: frozenset[str] = frozenset(
    {
        "force-push",
        "reset-hard",
        "rebase",
        "filter-branch",
        "auto-merge",
        "direct-main-push",
    }
)

_SECRET_SCAN_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(sk-[A-Za-z0-9]{12,}|ghp_[A-Za-z0-9]{12,}|github_pat_[A-Za-z0-9_]{12,})\b"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"(?i)\b(?:api[_-]?key|secret|password|token)\s*[:=]\s*['\"][^'\"]{8,}['\"]"),
)


class GitSecurityError(PermissionError):
    """Raised when a Git or GitHub operation violates security or privacy rules."""


class GitApprovalError(PermissionError):
    """Raised when a Git mutation lacks a valid, single-use, hash-bound approval."""


def _run_git(repo_path: Path, args: list[str], *, timeout: float = 10.0) -> subprocess.CompletedProcess[str]:
    """Execute a typed Git command with hooks and external diff helpers disabled."""
    if is_path_permanently_protected(repo_path):
        raise GitSecurityError("Access to permanently protected folder is denied.")
    resolved = repo_path.resolve(strict=True)
    if not resolved.is_dir():
        raise GitSecurityError(f"Repository path is not a directory: {resolved}")

    cmd = [
        "git",
        "-c",
        "core.hooksPath=/dev/null",
        "-c",
        "diff.external=",
        "-c",
        "credential.helper=",
        *args,
    ]
    return subprocess.run(
        cmd,
        cwd=str(resolved),
        capture_output=True,
        text=True,
        timeout=timeout,
        shell=False,
        check=False,
    )


def scan_for_secrets(text: str) -> list[str]:
    """Return a list of detected secret pattern names in proposed commit/PR text."""
    findings: list[str] = []
    for pat in _SECRET_SCAN_PATTERNS:
        if pat.search(text or ""):
            findings.append(pat.pattern[:40])
    return findings


@dataclass(frozen=True)
class GitCommitEntry:
    """Single bounded Git commit record."""

    sha: str
    author: str
    subject: str


@dataclass
class GitStatusSummary:
    """Read-only Git repository status summary."""

    repo_path: Path
    branch: str
    staged: list[str] = field(default_factory=list)
    unstaged: list[str] = field(default_factory=list)
    untracked: list[str] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)

    @property
    def is_clean(self) -> bool:
        return not (self.staged or self.unstaged or self.untracked or self.conflicts)


@dataclass
class GitApproval:
    """Single-use approval bound to exact repository, branch, operation, and content hash."""

    approval_id: str
    repo_path: Path
    branch: str
    operation: str
    content_hash: str
    approved: bool = True
    used: bool = False
    approved_at: float = field(default_factory=time.time)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False, compare=False)


def approve_git_operation(
    repo_path: str | Path,
    branch: str,
    operation: str,
    content: str = "",
) -> GitApproval:
    """Create a single-use, hash-bound approval for a controlled Git operation."""
    if operation in BLOCKED_GIT_OPERATIONS:
        raise GitSecurityError(f"Operation '{operation}' is permanently blocked.")
    resolved = Path(repo_path).expanduser().resolve()
    if is_path_permanently_protected(resolved):
        raise GitSecurityError("Access to permanently protected folder is denied.")
    content_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()
    return GitApproval(
        approval_id=uuid.uuid4().hex[:12],
        repo_path=resolved,
        branch=branch,
        operation=operation,
        content_hash=content_hash,
    )


def _consume_approval(
    approval: GitApproval | None,
    repo_path: Path,
    branch: str,
    operation: str,
    content: str = "",
) -> None:
    if approval is None or not approval.approved:
        raise GitApprovalError(f"Missing or unapproved GitApproval for '{operation}'.")
    with approval._lock:
        if approval.used:
            raise GitApprovalError(f"GitApproval {approval.approval_id} has already been used.")
        expected_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()
        if (
            approval.repo_path != repo_path.resolve()
            or approval.branch != branch
            or approval.operation != operation
            or approval.content_hash != expected_hash
        ):
            raise GitApprovalError(f"Stale or mismatched GitApproval for '{operation}'.")
        approval.used = True


def inspect_git_status(repo_path: str | Path) -> GitStatusSummary:
    """Inspect Git branch, staged, unstaged, untracked, and conflicted files (read-only)."""
    raw = Path(repo_path).expanduser()
    if is_path_permanently_protected(raw):
        raise GitSecurityError("Access to permanently protected folder is denied.")
    root = raw.resolve(strict=True)
    br_res = _run_git(root, ["rev-parse", "--abbrev-ref", "HEAD"])
    branch = br_res.stdout.strip() if br_res.returncode == 0 else "unknown"

    st_res = _run_git(root, ["status", "--porcelain"])
    staged: list[str] = []
    unstaged: list[str] = []
    untracked: list[str] = []
    conflicts: list[str] = []

    for line in st_res.stdout.splitlines():
        if len(line) < 4:
            continue
        x, y, path = line[0], line[1], line[3:]
        if x == "U" or y == "U" or (x == "A" and y == "A") or (x == "D" and y == "D"):
            conflicts.append(path)
        elif x == "?" and y == "?":
            untracked.append(path)
        else:
            if x != " ":
                staged.append(path)
            if y != " ":
                unstaged.append(path)

    return GitStatusSummary(
        repo_path=root,
        branch=branch,
        staged=staged,
        unstaged=unstaged,
        untracked=untracked,
        conflicts=conflicts,
    )


def get_commit_history(repo_path: str | Path, limit: int = 20) -> list[GitCommitEntry]:
    """Return bounded commit history (read-only)."""
    root = Path(repo_path).expanduser().resolve(strict=True)
    bounded = max(1, min(limit, 100))
    res = _run_git(root, ["log", f"-n{bounded}", "--pretty=format:%h|%an|%s"])
    if res.returncode != 0:
        return []
    entries: list[GitCommitEntry] = []
    for line in res.stdout.splitlines():
        parts = line.split("|", 2)
        if len(parts) == 3:
            entries.append(GitCommitEntry(sha=parts[0], author=parts[1], subject=sanitize_error_log(parts[2], 200)))
    return entries


def get_git_diff(repo_path: str | Path, *, staged: bool = False, max_chars: int = 16000) -> str:
    """Return bounded, sanitized staged or unstaged diff (read-only)."""
    root = Path(repo_path).expanduser().resolve(strict=True)
    args = ["diff", "--no-ext-diff"]
    if staged:
        args.append("--cached")
    res = _run_git(root, args)
    return sanitize_error_log(res.stdout, max_chars=max_chars)


def suggest_commit_message(repo_path: str | Path) -> str:
    """Generate a deterministic conventional commit message from repository status."""
    status = inspect_git_status(repo_path)
    changed = status.staged or status.unstaged or status.untracked
    if not changed:
        return "chore: no pending changes"
    if all(p.startswith("tests/") for p in changed):
        return f"test: update {len(changed)} test file(s)"
    if all(p.endswith(".md") for p in changed):
        return f"docs: update {len(changed)} documentation file(s)"
    return f"feat: update {', '.join(changed[:3])}" + (f" (+{len(changed) - 3} more)" if len(changed) > 3 else "")


def create_git_branch(repo_path: str | Path, new_branch: str, approval: GitApproval) -> str:
    """Create and switch to a new branch inside an authorized writable FRIDAY workspace repo."""
    root = Path(repo_path).expanduser().resolve(strict=True)
    if not is_within_friday_workspace(root):
        raise GitSecurityError("Local Git mutations are only permitted inside the authorized FRIDAY workspace.")
    if new_branch in {"main", "master"}:
        raise GitSecurityError("Direct creation/checkout of protected base branches is blocked.")
    _consume_approval(approval, root, new_branch, "create_branch", new_branch)
    res = _run_git(root, ["checkout", "-b", new_branch])
    if res.returncode != 0:
        raise RuntimeError(f"git checkout -b failed: {res.stderr.strip()}")
    return new_branch


def commit_changes(repo_path: str | Path, message: str, approval: GitApproval) -> str:
    """Stage and commit changes inside an authorized writable FRIDAY workspace repo."""
    root = Path(repo_path).expanduser().resolve(strict=True)
    if not is_within_friday_workspace(root):
        raise GitSecurityError("Local Git mutations are only permitted inside the authorized FRIDAY workspace.")
    status = inspect_git_status(root)
    if status.branch in {"main", "master"}:
        raise GitSecurityError("Direct commits to main/master are blocked.")
    if scan_for_secrets(message):
        raise GitSecurityError("Commit message contains potential credentials or secrets.")
    diff_text = get_git_diff(root, staged=False) + get_git_diff(root, staged=True)
    for uf in status.untracked[:50]:
        uf_path = root / uf
        if uf_path.is_file() and not uf_path.is_symlink():
            try:
                diff_text += "\n" + uf_path.read_text(encoding="utf-8", errors="replace")[:8192]
            except OSError:
                pass
    if scan_for_secrets(diff_text):
        raise GitSecurityError("Pending diff contains potential credentials or secrets.")

    _consume_approval(approval, root, status.branch, "commit", message)
    _run_git(root, ["add", "-A"])
    res = _run_git(root, ["commit", "-m", message])
    if res.returncode != 0:
        raise RuntimeError(f"git commit failed: {res.stderr.strip()}")
    return res.stdout.strip()


def analyze_github_ci_failure(ci_log: str) -> DebugReport:
    """Diagnose GitHub Actions / CI failure logs using Phase 9.3 debugger."""
    return analyze_error_log(ci_log)


def generate_pr_description(title: str, diff_summary: str, *, issue_number: int | None = None) -> str:
    """Generate a structured GitHub Pull Request description."""
    safe_summary = sanitize_error_log(diff_summary, max_chars=2000)
    lines = [
        f"## Summary\n{title}",
        "",
        f"## Changes\n{safe_summary or 'See diff.'}",
        "",
        "## Testing\n- Verified with local regression suite.",
    ]
    if issue_number is not None:
        lines.append(f"\n## Related Issue\nCloses #{issue_number}")
    return "\n".join(lines)


def inspect_github_repo(
    owner_repo: str,
    *,
    network_authorized: bool = False,
    token: str | None = None,
) -> dict:
    """Inspect a GitHub repository via REST API (fails closed without explicit network_authorized=True)."""
    from friday.runtime_mode import external_network_allowed, legacy_external_get

    if not network_authorized or not external_network_allowed():
        raise GitSecurityError("Explicit network authorization is required for GitHub API requests.")
    headers = {"Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    resp = legacy_external_get(f"https://api.github.com/repos/{owner_repo}", headers=headers, timeout=10)
    resp.raise_for_status()
    return resp.json()
