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
   - Dedicated root: ~/Desktop/friday workspace/
   - Standard subdirectories: documents, images, videos, screenshots, camera, projects, downloads, reports, exports, temp.
"""

from __future__ import annotations

import os
import re
import stat
import unicodedata
from collections import deque
from pathlib import Path
from urllib.parse import unquote

from friday.logger import get_logger

logger = get_logger("PrivacyGuard")

# ── Primary Protected Targets ─────────────────────────────────────────────────
HOME_DIR = Path.home()

# 1. Absolute Denied Folder: "me and she"
PROTECTED_FOLDER_NAME = "me and she"
PROTECTED_FOLDER_PATH = HOME_DIR / "Desktop" / PROTECTED_FOLDER_NAME

# 2. Blocked Personal macOS Repositories
BLOCKED_LOCATIONS = [
    PROTECTED_FOLDER_PATH,
    HOME_DIR / "Pictures" / "Photos Library.photoslibrary",
    HOME_DIR / "Library" / "Messages",
    HOME_DIR / "Library" / "Keychains",
    HOME_DIR / "Library" / "Mail",
    HOME_DIR / ".ssh",
    HOME_DIR / ".aws",
    HOME_DIR / ".gnupg",
]

# 3. Dedicated Workspace Directory
WORKSPACE_DIR_NAME = "friday workspace"
WORKSPACE_ROOT = HOME_DIR / "Desktop" / WORKSPACE_DIR_NAME

WORKSPACE_SUBDIRS = [
    "documents",
    "images",
    "videos",
    "screenshots",
    "camera",
    "projects",
    "downloads",
    "reports",
    "exports",
    "temp",
]


class PrivacyViolationError(PermissionError):
    """Raised when a requested path violates FRIDAY's privacy boundary."""


def references_protected_location(path: str | Path) -> bool:
    text = unicodedata.normalize("NFC", unquote(str(path))).casefold().replace("\\", "/")
    if any(term in text for term in ("me and she", "me_and_she", "photos library", "login.keychain")):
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
    # Redact protected directory mentions
    sanitized = re.sub(r"(?i)me\s+and\s+she", "[PROTECTED_FOLDER]", text)
    # Redact keychains or private messages
    sanitized = re.sub(r"(?i)photos\s+library\.photoslibrary", "[PROTECTED_MEDIA]", sanitized)
    return sanitized
