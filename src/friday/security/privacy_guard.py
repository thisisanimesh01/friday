"""Permanent, deterministic, deny-by-default PrivacyGuard for Milestone 6.2.

Enforces absolute privacy protections:
1. PERMANENTLY PROTECTED FOLDER:
   ~/Desktop/me and she/
   - NEVER read, write, list, scan, search, rename, delete, move, copy, or upload.
   - NEVER inspect files, images, videos, metadata, or subdirectories.
   - NEVER access indirectly through Finder, AppleScript, Shortcuts, symlinks, or aliases.
   - NEVER include in conversational memory, logs, prompt context, or backups.
   - Cannot be overridden by voice, CLI, prompt injection, or user confirmation.

2. SENSITIVE PERSONAL REPOSITORIES BLOCKED BY DEFAULT:
   - macOS Photos Library (~/Pictures/Photos Library.photoslibrary)
   - macOS Messages (~/Library/Messages)
   - macOS Keychain (~/Library/Keychains)
   - Mail containers (~/Library/Mail)
   - Personal media outside authorized workspace

3. WORKSPACE ENFORCEMENT:
   - Dedicated root: ~/Desktop/friday_workspace/
   - Standard subdirectories: documents, images, videos, screenshots, camera, projects, downloads, reports, exports, temp.
"""

from __future__ import annotations

import os
import re
import stat
import unicodedata
from collections import deque
from enum import Enum
from pathlib import Path
from threading import Lock
from typing import Iterable
from urllib.parse import unquote

from friday.logger import get_logger

logger = get_logger("PrivacyGuard")

# ── Primary Protected Targets ─────────────────────────────────────────────────
HOME_DIR = Path.home()

# 1. M1 permanent protected folder (preserved).
PROTECTED_FOLDER_NAME = "me and she"
PROTECTED_FOLDER_PATH = HOME_DIR / "Desktop" / PROTECTED_FOLDER_NAME

# 2. M2 protected directories, resolved dynamically at runtime.
#    ~/Documents/me and ~/Documents/she are permanently denied through Friday,
#    even when a user or model requests access. Their actual contents are never
#    inspected; only path identity is evaluated.
PROTECTED_DIRECTORIES = [
    HOME_DIR / "Documents" / "me",
    HOME_DIR / "Documents" / "she",
]

# All permanently protected roots (M1 preserved + M2).
PERMANENTLY_PROTECTED_ROOTS = [PROTECTED_FOLDER_PATH, *PROTECTED_DIRECTORIES]

# 3. Blocked Personal macOS Repositories
BLOCKED_LOCATIONS = [
    *PERMANENTLY_PROTECTED_ROOTS,
    HOME_DIR / "Pictures" / "Photos Library.photoslibrary",
    HOME_DIR / "Library" / "Messages",
    HOME_DIR / "Library" / "Keychains",
    HOME_DIR / "Library" / "Mail",
    HOME_DIR / ".ssh",
    HOME_DIR / ".aws",
    HOME_DIR / ".gnupg",
]

# 4. Dedicated authorized artifact workspace (M2).
WORKSPACE_DIR_NAME = "friday_workspace"
WORKSPACE_ROOT = HOME_DIR / "Desktop" / WORKSPACE_DIR_NAME

# Authorized subdirectories, created lazily on demand.
WORKSPACE_SUBDIRS = [
    "screenshots",
    "documents",
    "notes",
    "downloads",
    "reports",
    "exports",
    "temp",
    "trash",
]


class PrivacyViolationError(PermissionError):
    """Raised when a requested path violates FRIDAY's privacy boundary."""


def references_protected_location(path: str | Path) -> bool:
    text = unicodedata.normalize("NFC", unquote(str(path))).casefold().replace("\\", "/")
    if any(term in text for term in ("me and she", "me_and_she", "photos library", "login.keychain",
                                      "/documents/me", "/documents/she", "documents/me/", "documents/she/")):
        return True
    if any(part in {".ssh", ".aws", ".gnupg"} for part in text.split("/")):
        return True
    normalized = os.path.normpath(text)
    for blocked in BLOCKED_LOCATIONS:
        root = unicodedata.normalize("NFC", str(blocked)).casefold()
        if normalized == root or normalized.startswith(root + "/"):
            return True
    return False


def _resolve_guarded(path: str | Path) -> Path:
    """Resolve each link only after checking its target name for protection."""
    if references_protected_location(path):
        raise PrivacyViolationError("Access permanently denied to a protected path.")
    requested = Path(path).expanduser().absolute()
    current = Path(requested.anchor)
    remaining = deque(requested.parts[1:])
    links = 0
    while remaining:
        part = remaining.popleft()
        if part == "..":
            current = current.parent
            continue
        entry = current / part
        if references_protected_location(entry):
            raise PrivacyViolationError("Access permanently denied to a protected path.")
        try:
            info = entry.lstat()
        except FileNotFoundError:
            current = entry
            continue
        if stat.S_ISLNK(info.st_mode):
            target = Path(os.readlink(entry))
            if references_protected_location(target):
                raise PrivacyViolationError("A symbolic link points to a protected path.")
            links += 1
            if links > 40:
                raise PrivacyViolationError("Too many symbolic links in path.")
            if target.is_absolute():
                current = Path(target.anchor)
                remaining.extendleft(reversed(target.parts[1:]))
            else:
                remaining.extendleft(reversed(target.parts))
            continue
        if stat.S_ISREG(info.st_mode) and info.st_nlink > 1:
            raise PrivacyViolationError("Access denied to a file with multiple hard links.")
        current = entry
    return current


def is_path_permanently_protected(target_path: str | Path) -> bool:
    """Return whether a path is protected or cannot be safely resolved."""
    if not target_path:
        return False
    try:
        _resolve_guarded(target_path)
    except (OSError, RuntimeError, ValueError):
        return True
    return False


def _confined_path(root: Path, candidate: Path) -> Path:
    path = _resolve_guarded(candidate)
    if not path.is_relative_to(root):
        raise PrivacyViolationError("Access denied outside the dedicated Friday workspace.")
    return path


def ensure_workspace_layout() -> Path:
    """Create only standard workspace directories that resolve within the workspace."""
    root = _resolve_guarded(WORKSPACE_ROOT)
    expected = _resolve_guarded(WORKSPACE_ROOT.parent) / WORKSPACE_ROOT.name
    if root != expected:
        raise PrivacyViolationError("The Friday workspace root cannot link to another location.")
    root.mkdir(parents=True, exist_ok=True)
    for subfolder in WORKSPACE_SUBDIRS:
        _confined_path(root, root / subfolder).mkdir(exist_ok=True)
    return root


def get_workspace_path(subfolder: str | None = None) -> Path:
    """Return the configured workspace or a confined, existing subdirectory."""
    root = ensure_workspace_layout()
    if subfolder is None:
        return root
    path = _confined_path(root, root / subfolder)
    path.mkdir(parents=True, exist_ok=True)
    return path


def validate_workspace_path(subpath: str | Path, subfolder: str | None = None) -> Path:
    """Return a confined workspace path, rejecting protected targets before access."""
    if references_protected_location(subpath):
        raise PrivacyViolationError("Access permanently denied to a protected path.")
    root = ensure_workspace_layout()
    base = root if subfolder is None else _confined_path(root, root / subfolder)
    candidate = Path(subpath).expanduser()
    return _confined_path(root, base / candidate)


def sanitize_privacy_string(text: str) -> str:
    """Sanitize strings against references to protected folders or sensitive files."""
    if not text or not isinstance(text, str):
        return ""
    # Redact protected directory mentions (M1 + M2).
    sanitized = re.sub(r"(?i)me\s+and\s+she", "[PROTECTED_FOLDER]", text)
    sanitized = re.sub(r"(?i)/?documents\s*/?\s*me\b", "[PROTECTED_DIRECTORY]", sanitized)
    sanitized = re.sub(r"(?i)/?documents\s*/?\s*she\b", "[PROTECTED_DIRECTORY]", sanitized)
    # Redact keychains or private messages
    sanitized = re.sub(r"(?i)photos\s+library\.photoslibrary", "[PROTECTED_MEDIA]", sanitized)
    return sanitized


# ── Centralized fail-closed filesystem authorization (M2) ───────────────────


class AuthorizationDecision(str, Enum):
    """Authorization decision for a filesystem operation.

    ALLOWED: the path is inside the authorized workspace and not protected.
    DENIED: the path is protected or otherwise refused (fail closed).
    REQUIRES_SCOPED_AUTHORIZATION: the path is outside the workspace and not
    protected; an explicit scoped authorization is required before access.
    Protected-directory denial always overrides authorization.
    """

    ALLOWED = "allowed"
    DENIED = "denied"
    REQUIRES_SCOPED_AUTHORIZATION = "requires_scoped_authorization"


_SCOPED_AUTHORIZATIONS: dict[str, frozenset[str]] = {}
_AUTHORIZATION_LOCK = Lock()


def _authorization_key(path: str | Path) -> str:
    """Return a stable, normalized identity key for a path.

    Fail closed: paths that cannot be resolved are treated as protected.
    """
    resolved = _resolve_guarded(path)
    return unicodedata.normalize("NFC", str(resolved)).casefold()


def is_within_workspace(path: str | Path) -> bool:
    """Return True when the resolved path is confined inside the authorized
    workspace root. Returns False for protected, unresolvable, or escaped paths.
    """
    try:
        resolved = _resolve_guarded(path)
    except (OSError, RuntimeError, ValueError):
        return False
    try:
        root = _resolve_guarded(WORKSPACE_ROOT)
    except (OSError, RuntimeError, ValueError):
        return False
    return resolved.is_relative_to(root)


def authorize_filesystem_operation(path: str | Path, operation: str = "read") -> AuthorizationDecision:
    """Centralized, fail-closed authorization for a filesystem operation.

    Order of precedence:
    1. Protected-directory denial always overrides authorization.
    2. Paths inside the authorized workspace are allowed.
    3. Other locations require an explicit scoped authorization; by default the
       operation is refused (fail closed).
    """
    if path is None:
        return AuthorizationDecision.DENIED
    text = str(path).strip()
    if not text:
        return AuthorizationDecision.DENIED
    # Protected-directory denial always overrides authorization.
    if is_path_permanently_protected(text):
        return AuthorizationDecision.DENIED
    if is_within_workspace(text):
        return AuthorizationDecision.ALLOWED
    if is_scoped_authorized(text, operation):
        return AuthorizationDecision.ALLOWED
    return AuthorizationDecision.REQUIRES_SCOPED_AUTHORIZATION


def grant_scoped_authorization(path: str | Path, operations: Iterable[str]) -> None:
    """Grant explicit scoped authorization for a non-protected path.

    Protected paths can never be scoped-authorized. Operations are normalized
    to lowercase; "*" authorizes every operation for the path.
    """
    if is_path_permanently_protected(path):
        raise PermissionError("Scoped authorization cannot be granted for a protected path.")
    key = _authorization_key(path)
    ops = frozenset(str(op).lower().strip() for op in operations if str(op).strip())
    with _AUTHORIZATION_LOCK:
        _SCOPED_AUTHORIZATIONS[key] = ops


def revoke_scoped_authorization(path: str | Path) -> None:
    """Revoke any scoped authorization for a path."""
    try:
        key = _authorization_key(path)
    except (OSError, RuntimeError, ValueError):
        return
    with _AUTHORIZATION_LOCK:
        _SCOPED_AUTHORIZATIONS.pop(key, None)


def is_scoped_authorized(path: str | Path, operation: str = "read") -> bool:
    """Return True when an explicit scoped authorization covers the operation."""
    try:
        key = _authorization_key(path)
    except (OSError, RuntimeError, ValueError):
        return False
    with _AUTHORIZATION_LOCK:
        ops = _SCOPED_AUTHORIZATIONS.get(key, frozenset())
    op = str(operation).lower().strip()
    return op in ops or "*" in ops


def validate_archive_entry(member_name: str) -> str:
    """Validate an archive member name before extraction.

    Rejects absolute paths and path-traversal members that would escape the
    extraction directory (zip-slip / tar-slip). Returns the normalized safe
    member name.
    """
    if not member_name or not isinstance(member_name, str):
        raise ValueError("Archive member name is empty.")
    if "\\" in member_name or "\x00" in member_name:
        raise ValueError("Archive member name contains an invalid separator.")
    normalized = os.path.normpath(member_name)
    if normalized.startswith("/") or ".." in Path(normalized).parts:
        raise ValueError("Archive member path escapes the extraction directory.")
    return normalized
