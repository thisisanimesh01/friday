"""Bounded, incremental file discovery and indexing for developer workspaces."""

from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from friday.security.privacy_guard import is_path_permanently_protected
from friday.workspace.security import (
    WorkspaceSecurityError,
    is_excluded_dir,
    is_excluded_file,
    is_safe_project_path,
)

DEFAULT_MAX_FILES = 2000
DEFAULT_MAX_DEPTH = 8
DEFAULT_MAX_FILE_SIZE_BYTES = 512 * 1024  # 512 KB

EXTENSION_LANGUAGE_MAP: dict[str, str] = {
    ".py": "Python",
    ".js": "JavaScript",
    ".mjs": "JavaScript",
    ".cjs": "JavaScript",
    ".jsx": "React (JSX)",
    ".ts": "TypeScript",
    ".tsx": "React (TSX)",
    ".html": "HTML",
    ".htm": "HTML",
    ".css": "CSS",
    ".scss": "SCSS",
    ".c": "C",
    ".h": "C/C++ Header",
    ".cpp": "C++",
    ".cc": "C++",
    ".cxx": "C++",
    ".hpp": "C++ Header",
    ".json": "JSON",
    ".yaml": "YAML",
    ".yml": "YAML",
    ".toml": "TOML",
    ".md": "Markdown",
    ".rst": "reStructuredText",
    ".sh": "Shell",
    ".bash": "Shell",
    ".zsh": "Shell",
}


def detect_language(path: Path) -> str:
    """Detect programming or configuration language from file name/extension."""
    name = path.name.lower()
    if name == "dockerfile":
        return "Dockerfile"
    if name == "makefile":
        return "Makefile"
    if name == "cmakelists.txt":
        return "CMake"
    return EXTENSION_LANGUAGE_MAP.get(path.suffix.lower(), "Other")


@dataclass(frozen=True)
class FileEntry:
    """Metadata for a single indexed project file."""

    rel_path: str
    size_bytes: int
    mtime: float
    extension: str
    language: str


@dataclass
class ProjectIndex:
    """In-memory bounded index of an authorized project."""

    project_root: Path
    files: dict[str, FileEntry] = field(default_factory=dict)
    skipped_count: int = 0
    truncated: bool = False
    cancelled: bool = False
    indexed_at: float = field(default_factory=time.time)

    @property
    def total_files(self) -> int:
        return len(self.files)


def scan_project(
    project_root: Path,
    *,
    max_files: int = DEFAULT_MAX_FILES,
    max_depth: int = DEFAULT_MAX_DEPTH,
    max_file_size_bytes: int = DEFAULT_MAX_FILE_SIZE_BYTES,
    cancel_event: threading.Event | None = None,
) -> ProjectIndex:
    """Perform a bounded, read-only scan of project_root."""
    if is_path_permanently_protected(project_root):
        raise WorkspaceSecurityError("Access to permanently protected folder is denied.")
    root = project_root.resolve(strict=True)
    index = ProjectIndex(project_root=root)

    for current_dir, dirnames, filenames in os.walk(root, followlinks=False):
        if cancel_event is not None and cancel_event.is_set():
            index.cancelled = True
            break

        cur_path = Path(current_dir)
        try:
            rel_dir = cur_path.relative_to(root)
            depth = 0 if rel_dir == Path(".") else len(rel_dir.parts)
        except ValueError:
            dirnames[:] = []
            continue

        if depth >= max_depth:
            dirnames[:] = []
        else:
            # Prune excluded and unsafe directories in-place
            safe_dirs = []
            for d in sorted(dirnames):
                if is_excluded_dir(d):
                    index.skipped_count += 1
                    continue
                d_path = cur_path / d
                if not is_safe_project_path(root, d_path, block_hardlinks=False):
                    index.skipped_count += 1
                    continue
                safe_dirs.append(d)
            dirnames[:] = safe_dirs

        for fname in sorted(filenames):
            if cancel_event is not None and cancel_event.is_set():
                index.cancelled = True
                break

            if len(index.files) >= max_files:
                index.truncated = True
                break

            fpath = cur_path / fname
            if is_excluded_file(fpath):
                index.skipped_count += 1
                continue

            if not is_safe_project_path(root, fpath, block_hardlinks=True):
                index.skipped_count += 1
                continue

            try:
                st = os.stat(fpath, follow_symlinks=False)
            except OSError:
                index.skipped_count += 1
                continue

            if st.st_size > max_file_size_bytes:
                index.skipped_count += 1
                continue

            rel_str = fpath.relative_to(root).as_posix()
            index.files[rel_str] = FileEntry(
                rel_path=rel_str,
                size_bytes=st.st_size,
                mtime=st.st_mtime,
                extension=fpath.suffix.lower(),
                language=detect_language(fpath),
            )

        if index.truncated or index.cancelled:
            break

    index.indexed_at = time.time()
    return index


def refresh_index(
    previous: ProjectIndex,
    *,
    max_files: int = DEFAULT_MAX_FILES,
    max_depth: int = DEFAULT_MAX_DEPTH,
    max_file_size_bytes: int = DEFAULT_MAX_FILE_SIZE_BYTES,
    cancel_event: threading.Event | None = None,
) -> ProjectIndex:
    """Incrementally refresh an existing ProjectIndex, reusing unchanged FileEntry objects."""
    fresh = scan_project(
        previous.project_root,
        max_files=max_files,
        max_depth=max_depth,
        max_file_size_bytes=max_file_size_bytes,
        cancel_event=cancel_event,
    )
    for rel_path, entry in list(fresh.files.items()):
        old = previous.files.get(rel_path)
        if old is not None and old.mtime == entry.mtime and old.size_bytes == entry.size_bytes:
            fresh.files[rel_path] = old
    return fresh
