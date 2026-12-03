"""Safe typed terminal execution and development workflows for Phase 9.6."""

from __future__ import annotations

import hashlib
import os
import selectors
import signal
import subprocess
import sys
import threading
import time
import uuid
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path

from friday.security.privacy_guard import is_path_permanently_protected
from friday.workspace.code_editor import is_within_friday_workspace
from friday.workspace.debugger import DebugReport, analyze_error_log, sanitize_error_log

ALLOWED_EXECUTABLES: frozenset[str] = frozenset(
    {
        "python",
        "python3",
        "pytest",
        "ruff",
        "git",
        "ls",
        "pwd",
        "which",
        "echo",
    }
)

BLOCKED_EXECUTABLES: frozenset[str] = frozenset(
    {
        "sudo",
        "su",
        "doas",
        "rm",
        "mkfs",
        "dd",
        "chmod",
        "chown",
        "kill",
        "pkill",
        "shutdown",
        "reboot",
        "sh",
        "bash",
        "zsh",
        "fish",
        "osascript",
        "curl",
        "wget",
        "nc",
        "ssh",
        "scp",
    }
)

_FORBIDDEN_ARG_TOKENS: tuple[str, ...] = (";", "&&", "||", "|", "`", "$(", ">", "<")
_SENSITIVE_ENV_SUBSTRINGS: tuple[str, ...] = ("SECRET", "TOKEN", "PASSWORD", "PASSWD", "API_KEY", "PRIVATE_KEY", "GROQ_API", "GEMINI_API", "DEEPSEEK_API", "SUPABASE")

DEFAULT_TIMEOUT_SECONDS = 15.0
DEFAULT_MAX_OUTPUT_CHARS = 16000


class CommandSecurityError(PermissionError):
    """Raised when a terminal command violates allowlist, confinement, or privacy rules."""


class CommandApprovalError(PermissionError):
    """Raised when a command lacks a valid, single-use, hash-bound approval."""


def build_sanitized_env(extra_env: dict[str, str] | None = None) -> dict[str, str]:
    """Build a child environment with inherited secrets and credentials stripped."""
    clean: dict[str, str] = {}
    for k, v in os.environ.items():
        upper_k = k.upper()
        if any(sub in upper_k for sub in _SENSITIVE_ENV_SUBSTRINGS):
            continue
        clean[k] = v
    if extra_env:
        for k, v in extra_env.items():
            upper_k = k.upper()
            if not any(sub in upper_k for sub in _SENSITIVE_ENV_SUBSTRINGS):
                clean[k] = v
    return clean


def validate_command(executable: str, args: list[str], cwd: str | Path) -> tuple[str, list[str], Path]:
    """Validate executable, arguments, and working directory (fail closed)."""
    exe_name = Path(executable).name
    if exe_name in BLOCKED_EXECUTABLES or exe_name not in ALLOWED_EXECUTABLES:
        raise CommandSecurityError(f"Executable '{exe_name}' is not allowlisted for safe execution.")

    for arg in args:
        if not isinstance(arg, str):
            raise CommandSecurityError("All command arguments must be strings.")
        for tok in _FORBIDDEN_ARG_TOKENS:
            if tok in arg:
                raise CommandSecurityError(f"Forbidden shell token '{tok}' in argument: {arg}")
        if is_path_permanently_protected(arg):
            raise CommandSecurityError("Access to permanently protected folder in arguments is denied.")

    raw_cwd = Path(cwd).expanduser()
    if is_path_permanently_protected(raw_cwd):
        raise CommandSecurityError("Access to permanently protected folder as cwd is denied.")
    resolved_cwd = raw_cwd.resolve(strict=True)
    if not resolved_cwd.is_dir():
        raise CommandSecurityError(f"Working directory is not a directory: {resolved_cwd}")

    # Resolve python/python3 to sys.executable for deterministic venv execution
    resolved_exe = sys.executable if exe_name in {"python", "python3"} else executable
    return resolved_exe, list(args), resolved_cwd


@dataclass
class CommandApproval:
    """Single-use approval bound to executable, args, cwd, env hash, and operation."""

    approval_id: str
    executable: str
    args: tuple[str, ...]
    cwd: Path
    env_hash: str
    operation: str
    approved: bool = True
    used: bool = False
    approved_at: float = field(default_factory=time.time)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False, compare=False)


@dataclass
class CommandResult:
    """Structured result from a bounded terminal command execution."""

    executable: str
    args: list[str]
    cwd: Path
    exit_code: int
    stdout: str
    stderr: str
    duration_ms: float
    timed_out: bool = False
    cancelled: bool = False
    debug_report: DebugReport | None = None


def _hash_env(env: dict[str, str]) -> str:
    payload = "\n".join(f"{k}={env[k]}" for k in sorted(env.keys()))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def approve_command(
    executable: str,
    args: list[str],
    cwd: str | Path,
    *,
    operation: str = "run",
    extra_env: dict[str, str] | None = None,
) -> CommandApproval:
    """Create a single-use, hash-bound approval for a validated command."""
    resolved_exe, clean_args, resolved_cwd = validate_command(executable, args, cwd)
    env = build_sanitized_env(extra_env)
    return CommandApproval(
        approval_id=uuid.uuid4().hex[:12],
        executable=resolved_exe,
        args=tuple(clean_args),
        cwd=resolved_cwd,
        env_hash=_hash_env(env),
        operation=operation,
    )


def execute_approved_command(
    executable: str,
    args: list[str],
    cwd: str | Path,
    approval: CommandApproval | None,
    *,
    operation: str = "run",
    extra_env: dict[str, str] | None = None,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    cancel_event: threading.Event | None = None,
    max_output_chars: int = DEFAULT_MAX_OUTPUT_CHARS,
) -> CommandResult:
    """Execute an approved, typed command inside the authorized FRIDAY workspace with process-tree cleanup."""
    resolved_exe, clean_args, resolved_cwd = validate_command(executable, args, cwd)

    if not is_within_friday_workspace(resolved_cwd):
        raise CommandSecurityError(
            f"Execution denied: '{resolved_cwd}' is outside the authorized FRIDAY workspace."
        )

    env = build_sanitized_env(extra_env)
    env_hash = _hash_env(env)

    if approval is None or not approval.approved:
        raise CommandApprovalError("Missing or unapproved CommandApproval.")
    with approval._lock:
        if approval.used:
            raise CommandApprovalError(f"CommandApproval {approval.approval_id} has already been used.")
        if (
            approval.executable != resolved_exe
            or approval.args != tuple(clean_args)
            or approval.cwd != resolved_cwd
            or approval.env_hash != env_hash
            or approval.operation != operation
        ):
            raise CommandApprovalError("Stale or mismatched CommandApproval.")
        approval.used = True

    t0 = time.perf_counter()
    timed_out = False
    cancelled = False
    # Drain both pipes while the process is running. A blocked pipe must not
    # stall the child, and discarded output should not occupy Python memory.
    captured = [bytearray(), bytearray()]
    byte_limit = max(0, max_output_chars) * 4 + 4
    deadline = time.monotonic() + timeout_seconds
    with selectors.DefaultSelector() as selector, subprocess.Popen(
        [resolved_exe, *clean_args],
        cwd=str(resolved_cwd),
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        shell=False,
        start_new_session=True,
    ) as proc:
        try:
            selector.register(proc.stdout, selectors.EVENT_READ, captured[0])
            selector.register(proc.stderr, selectors.EVENT_READ, captured[1])
            while selector.get_map() or proc.poll() is None:
                cancelled = cancel_event is not None and cancel_event.is_set()
                remaining = deadline - time.monotonic()
                if cancelled or remaining <= 0:
                    timed_out = not cancelled
                    break
                wait = min(remaining, 0.02)
                if not selector.get_map():
                    time.sleep(wait)
                    continue
                for key, _ in selector.select(wait):
                    chunk = os.read(key.fd, 65536)
                    if not chunk:
                        selector.unregister(key.fileobj)
                        continue
                    buf = key.data
                    buf.extend(chunk[: max(0, byte_limit - len(buf))])
        finally:
            # Include descendants that still hold a pipe after the leader exits,
            # and tear down the process group on callback errors or interruption.
            if selector.get_map() or proc.poll() is None:
                with suppress(ProcessLookupError):
                    os.killpg(proc.pid, signal.SIGKILL)
        exit_code = proc.wait()
    stdout_str, stderr_str = (
        sanitize_error_log(bytes(buffer).decode("utf-8", errors="replace"), max_chars=max_output_chars)
        for buffer in captured
    )

    duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    debug_rep = None
    if exit_code != 0 and not cancelled and not timed_out:
        combined_err = (stderr_str + "\n" + stdout_str).strip()
        if combined_err:
            debug_rep = analyze_error_log(combined_err)

    return CommandResult(
        executable=resolved_exe,
        args=clean_args,
        cwd=resolved_cwd,
        exit_code=exit_code,
        stdout=stdout_str,
        stderr=stderr_str,
        duration_ms=duration_ms,
        timed_out=timed_out,
        cancelled=cancelled,
        debug_report=debug_rep,
    )


DEV_WORKFLOWS: dict[str, list[tuple[str, list[str]]]] = {
    "python_setup": [("python3", ["--version"]), ("python3", ["-m", "pip", "--version"])],
    "project_health": [("python3", ["--version"]), ("git", ["status", "--short"])],
    "regression_tests": [("pytest", ["-q"])],
    "lint_syntax": [("ruff", ["check", "tests/"]), ("python3", ["-m", "compileall", "-q", "."])],
    "build_verify": [("python3", ["-m", "compileall", "-q", "."])],
    "pre_commit_readiness": [("git", ["status", "--short"]), ("ruff", ["check", "tests/"])],
}


def plan_dev_workflow(workflow_name: str, project_path: str | Path) -> dict:
    """Plan a reusable development workflow; suggests manual commands for external projects."""
    if workflow_name not in DEV_WORKFLOWS:
        raise ValueError(f"Unknown development workflow: {workflow_name}")
    steps = DEV_WORKFLOWS[workflow_name]
    if is_path_permanently_protected(project_path):
        raise ValueError("This project path is protected.")
    resolved = Path(project_path).expanduser().resolve()
    writable = is_within_friday_workspace(resolved)
    return {
        "workflow": workflow_name,
        "project_path": str(resolved),
        "writable_workspace": writable,
        "steps": [f"{exe} {' '.join(args)}" for exe, args in steps],
        "mode": "executable_with_approval" if writable else "read_only_manual_suggestion",
    }
