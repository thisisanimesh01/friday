"""Security, scoped read-only authorization, and path safety for developer workspaces."""

from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from friday.security.privacy_guard import (
    is_path_permanently_protected,
    sanitize_privacy_string,
)


class WorkspaceSecurityError(PermissionError):
    """Raised when a workspace path violates security or privacy boundaries."""


class WorkspaceAuthError(PermissionError):
    """Raised when a workspace has not been explicitly authorized."""


EXCLUDED_DIRS: frozenset[str] = frozenset(
    {
        ".git",
        "node_modules",
        "venv",
        ".venv",
        "env",
        ".env",
        "__pycache__",
        ".pytest_cache",
        ".ruff_cache",
        ".mypy_cache",
        "dist",
        "build",
        ".next",
        ".nuxt",
        "target",
        "coverage",
        ".tox",
        ".eggs",
        ".idea",
        ".vscode",
    }
)

EXCLUDED_FILE_NAMES: frozenset[str] = frozenset(
    {
        ".env",
        "id_rsa",
        "id_ed25519",
        "id_dsa",
        "credentials.json",
        "service_account.json",
        ".npmrc",
        ".pypirc",
        ".netrc",
        ".htpasswd",
    }
)

EXCLUDED_FILE_EXTENSIONS: frozenset[str] = frozenset(
    {
        # Keys & certs
        ".pem",
        ".key",
        ".p12",
        ".pfx",
        ".jks",
        # Databases
        ".sqlite",
        ".sqlite3",
        ".db",
        # Binaries & media
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".ico",
        ".webp",
        ".svg",
        ".pdf",
        ".zip",
        ".tar",
        ".gz",
        ".bz2",
        ".xz",
        ".7z",
        ".whl",
        ".so",
        ".dylib",
        ".dll",
        ".exe",
        ".bin",
        ".pyc",
        ".pyo",
        ".o",
        ".a",
        ".mp3",
        ".mp4",
        ".wav",
        ".onnx",
        ".pt",
        ".pth",
        ".safetensors",
    }
)

SENSITIVE_FILE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"^\.env(\..+)?$", re.IGNORECASE),
    re.compile(r"^secrets?\.(json|ya?ml|toml|ini|txt)$", re.IGNORECASE),
    re.compile(r".*\.secret$", re.IGNORECASE),
)


def is_excluded_dir(name: str) -> bool:
    """Return True if a directory name should be skipped during workspace scanning."""
    return name in EXCLUDED_DIRS or name.endswith(".egg-info")


def is_excluded_file(path: Path) -> bool:
    """Return True if a file should be excluded due to sensitivity or binary type."""
    name = path.name
    if name in EXCLUDED_FILE_NAMES:
        return True
    if path.suffix.lower() in EXCLUDED_FILE_EXTENSIONS:
        return True
    for pat in SENSITIVE_FILE_PATTERNS:
        if pat.match(name):
            return True
    return False


def is_safe_project_path(
    project_root: Path,
    target_path: Path,
    *,
    block_hardlinks: bool = True,
) -> bool:
    """Verify that target_path is safely inside project_root without symlinks, hardlinks, or protected paths.

    Fails closed on any OS error or ambiguity.
    """
    try:
        if is_path_permanently_protected(target_path) or is_path_permanently_protected(project_root):
            return False

        root_resolved = project_root.resolve(strict=True)
        if is_path_permanently_protected(root_resolved):
            return False

        # Check target and every intermediate component up to root for symlinks
        if target_path.is_symlink():
            return False

        # Walk parents from target_path up to project_root
        current = target_path
        while True:
            if current.is_symlink():
                return False
            if current == project_root or current.resolve() == root_resolved:
                break
            parent = current.parent
            if parent == current:
                # Reached filesystem root without hitting project_root
                return False
            current = parent

        target_resolved = target_path.resolve(strict=True)
        if not target_resolved.is_relative_to(root_resolved):
            return False

        if is_path_permanently_protected(target_resolved):
            return False

        if block_hardlinks and target_resolved.is_file():
            st = os.stat(target_path, follow_symlinks=False)
            if st.st_nlink > 1:
                return False

        return True
    except Exception:
        return False


def sanitize_untrusted_content(text: str, max_chars: int = 4000) -> str:
    """Treat repository content as untrusted data: strip control chars and privacy strings."""
    if not text:
        return ""
    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text)
    cleaned = sanitize_privacy_string(cleaned)
    if len(cleaned) > max_chars:
        cleaned = cleaned[:max_chars] + "\n...[truncated]"
    return cleaned


@dataclass(frozen=True)
class WorkspaceAuthorization:
    """Scoped, read-only authorization grant for a single project directory."""

    project_root: Path
    authorized_at: float = field(default_factory=time.time)
    read_only: bool = True
    scope_label: str = "read-only"


class WorkspaceAuthorizer:
    """Manages explicit, scoped, read-only project authorizations."""

    def __init__(self) -> None:
        self._grants: dict[Path, WorkspaceAuthorization] = {}

    def authorize(self, project_path: str | Path) -> WorkspaceAuthorization:
        """Explicitly authorize a project directory for read-only analysis."""
        raw = Path(project_path).expanduser()
        if is_path_permanently_protected(raw):
            raise WorkspaceSecurityError("Access to permanently protected folder is denied.")
        if raw.is_symlink():
            raise WorkspaceSecurityError("Symlink project roots are not permitted.")

        resolved = raw.resolve(strict=True)
        if not resolved.is_dir():
            raise WorkspaceSecurityError(f"Project path is not a directory: {resolved}")
        if is_path_permanently_protected(resolved):
            raise WorkspaceSecurityError("Access to permanently protected folder is denied.")

        grant = WorkspaceAuthorization(project_root=resolved, read_only=True)
        self._grants[resolved] = grant
        return grant

    def revoke(self, project_path: str | Path) -> bool:
        """Revoke authorization for a project directory."""
        if is_path_permanently_protected(project_path):
            return False
        try:
            resolved = Path(project_path).expanduser().resolve()
        except (OSError, RuntimeError, ValueError):
            return False
        return self._grants.pop(resolved, None) is not None

    def is_authorized(self, project_path: str | Path) -> bool:
        """Return True if project_path is explicitly authorized."""
        if is_path_permanently_protected(project_path):
            return False
        try:
            resolved = Path(project_path).expanduser().resolve()
        except (OSError, RuntimeError, ValueError):
            return False
        if is_path_permanently_protected(resolved):
            return False
        return resolved in self._grants

    def require_authorized(self, project_path: str | Path) -> WorkspaceAuthorization:
        """Return the WorkspaceAuthorization or raise WorkspaceAuthError (fail closed)."""
        if is_path_permanently_protected(project_path):
            raise WorkspaceSecurityError("Access to permanently protected folder is denied.")
        try:
            resolved = Path(project_path).expanduser().resolve()
        except (OSError, RuntimeError, ValueError) as exc:
            raise WorkspaceAuthError(f"Invalid project path: {project_path}") from exc

        if is_path_permanently_protected(resolved):
            raise WorkspaceSecurityError("Access to permanently protected folder is denied.")

        grant = self._grants.get(resolved)
        if grant is None:
            raise WorkspaceAuthError(
                f"Project '{resolved}' is not authorized. Explicit read-only authorization is required."
            )
        return grant

    def list_authorized(self) -> list[WorkspaceAuthorization]:
        """Return all active workspace authorizations."""
        return list(self._grants.values())
