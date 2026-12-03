"""Deterministic project structure, framework, dependency, entrypoint, Git, and README analysis."""

from __future__ import annotations

import json
import os
import re
import stat
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import tomllib

from friday.workspace.scanner import DEFAULT_MAX_FILE_SIZE_BYTES, ProjectIndex
from friday.workspace.security import is_safe_project_path, sanitize_untrusted_content


@dataclass(frozen=True)
class DependencyInfo:
    """Parsed dependency manifest information."""

    manifest_path: str
    ecosystem: str
    dependencies: list[str] = field(default_factory=list)
    dev_dependencies: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class GitMetadata:
    """Read-only Git repository metadata."""

    is_git_repo: bool
    branch: str | None = None
    remote_url: str | None = None


@dataclass
class ProjectAnalysis:
    """Complete deterministic analysis of an indexed project."""

    project_name: str
    project_root: Path
    total_files: int
    languages: dict[str, int]
    frameworks: list[str]
    entrypoints: list[str]
    dependencies: list[DependencyInfo]
    git: GitMetadata
    readme_summary: str
    top_level_dirs: list[str]
    truncated: bool = False


def _safe_read_text(project_root: Path, rel_path: str, max_bytes: int = 64 * 1024) -> str:
    """Safely read a bounded text file inside project_root."""
    target = project_root / rel_path
    if not is_safe_project_path(project_root, target, block_hardlinks=True):
        return ""
    try:
        with target.open("rb") as fh:
            raw = fh.read(max_bytes)
        return raw.decode("utf-8", errors="replace")
    except OSError:
        return ""


def _parse_requirements_txt(content: str) -> list[str]:
    deps: list[str] = []
    for line in content.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or line.startswith("-"):
            continue
        pkg = re.split(r"[=<>!~;\[\s]", line, maxsplit=1)[0].strip()
        if pkg:
            deps.append(pkg)
    return deps


def _parse_pyproject_toml(content: str) -> tuple[list[str], list[str], list[str]]:
    """Return (deps, dev_deps, script_entrypoints) from pyproject.toml."""
    deps: list[str] = []
    dev_deps: list[str] = []
    scripts: list[str] = []
    try:
        data = tomllib.loads(content)
    except Exception:
        return deps, dev_deps, scripts

    project = data.get("project", {})
    if isinstance(project, dict):
        for item in project.get("dependencies", []) or []:
            if isinstance(item, str):
                pkg = re.split(r"[=<>!~;\[\s]", item, maxsplit=1)[0].strip()
                if pkg:
                    deps.append(pkg)
        opt = project.get("optional-dependencies", {})
        if isinstance(opt, dict):
            for group_items in opt.values():
                if isinstance(group_items, list):
                    for item in group_items:
                        if isinstance(item, str):
                            pkg = re.split(r"[=<>!~;\[\s]", item, maxsplit=1)[0].strip()
                            if pkg:
                                dev_deps.append(pkg)
        proj_scripts = project.get("scripts", {})
        if isinstance(proj_scripts, dict):
            for name, target in proj_scripts.items():
                scripts.append(f"{name} -> {target}")

    return deps, dev_deps, scripts


def _parse_package_json(content: str) -> tuple[list[str], list[str], list[str]]:
    """Return (deps, dev_deps, entrypoints) from package.json."""
    deps: list[str] = []
    dev_deps: list[str] = []
    entries: list[str] = []
    try:
        data = json.loads(content)
    except Exception:
        return deps, dev_deps, entries

    if isinstance(data, dict):
        if isinstance(data.get("dependencies"), dict):
            deps = sorted(data["dependencies"].keys())
        if isinstance(data.get("devDependencies"), dict):
            dev_deps = sorted(data["devDependencies"].keys())
        if isinstance(data.get("main"), str):
            entries.append(data["main"])
    return deps, dev_deps, entries


def _read_git_metadata_file(project_root: Path, path: Path) -> str:
    if not is_safe_project_path(project_root, path):
        return ""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as source:
            info = os.fstat(source.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                return ""
            limit = DEFAULT_MAX_FILE_SIZE_BYTES
            data = source.read(limit + 1)
            return data.decode("utf-8", errors="replace") if len(data) <= limit else ""
    except OSError:
        return ""


def _read_git_metadata(project_root: Path) -> GitMetadata:
    """Read bounded, confined .git metadata without executing git subprocesses."""
    git_dir = project_root / ".git"
    if not is_safe_project_path(project_root, git_dir) or not git_dir.is_dir():
        return GitMetadata(is_git_repo=False)

    head_text = _read_git_metadata_file(project_root, git_dir / "HEAD").strip()
    branch = None
    if head_text.startswith("ref: refs/heads/"):
        branch = head_text[len("ref: refs/heads/") :]
    elif head_text:
        branch = head_text[:12]

    remote_url = None
    cfg_text = _read_git_metadata_file(project_root, git_dir / "config")
    if match := re.search(r'\[remote\s+"origin"\][^\[]*?url\s*=\s*(.+)', cfg_text):
        # Strip any embedded credentials in remote URL.
        remote_url = re.sub(r"://[^/@]+@", "://[REDACTED]@", match.group(1).strip())

    return GitMetadata(is_git_repo=True, branch=branch, remote_url=remote_url)


def _detect_frameworks(index: ProjectIndex, all_deps: set[str]) -> list[str]:
    """Detect frameworks deterministically from files and dependencies."""
    frameworks: list[str] = []
    rel_paths = set(index.files.keys())
    lower_deps = {d.lower() for d in all_deps}

    if "django" in lower_deps or "manage.py" in rel_paths:
        frameworks.append("Django")
    if "fastapi" in lower_deps:
        frameworks.append("FastAPI")
    if "flask" in lower_deps:
        frameworks.append("Flask")
    if "pytest" in lower_deps or any(p.startswith("tests/") for p in rel_paths):
        frameworks.append("Pytest")
    if "react" in lower_deps or any(p.endswith((".jsx", ".tsx")) for p in rel_paths):
        frameworks.append("React")
    if "next" in lower_deps or any(p.startswith("next.config.") for p in rel_paths):
        frameworks.append("Next.js")
    if "vue" in lower_deps:
        frameworks.append("Vue")
    if "express" in lower_deps:
        frameworks.append("Express")
    if "vite" in lower_deps or any(p.startswith("vite.config.") for p in rel_paths):
        frameworks.append("Vite")
    if "tailwindcss" in lower_deps or any(p.startswith("tailwind.config.") for p in rel_paths):
        frameworks.append("Tailwind CSS")
    if "CMakeLists.txt" in rel_paths:
        frameworks.append("CMake")
    if "Makefile" in rel_paths:
        frameworks.append("Make")

    return frameworks


def _identify_entrypoints(index: ProjectIndex, extra_entries: list[str]) -> list[str]:
    """Identify likely project entrypoints."""
    candidates = {
        "main.py",
        "app.py",
        "manage.py",
        "wsgi.py",
        "asgi.py",
        "cli.py",
        "__main__.py",
        "index.js",
        "index.ts",
        "server.js",
        "src/main.py",
        "src/app.py",
        "src/index.js",
        "src/index.ts",
        "src/index.tsx",
        "src/App.tsx",
        "src/main.tsx",
        "main.c",
        "main.cpp",
        "src/main.c",
        "src/main.cpp",
    }
    found = [p for p in sorted(index.files.keys()) if p in candidates or Path(p).name == "__main__.py"]
    for item in extra_entries:
        if item not in found:
            found.append(item)
    return found


def analyze_project_structure(index: ProjectIndex) -> ProjectAnalysis:
    """Perform deterministic analysis on a scanned ProjectIndex."""
    lang_counts: Counter[str] = Counter()
    top_dirs: set[str] = set()

    for rel_path, entry in index.files.items():
        if entry.language != "Other":
            lang_counts[entry.language] += 1
        parts = rel_path.split("/")
        if len(parts) > 1:
            top_dirs.add(parts[0])

    dependencies: list[DependencyInfo] = []
    all_dep_names: set[str] = set()
    extra_entries: list[str] = []

    if "requirements.txt" in index.files:
        txt = _safe_read_text(index.project_root, "requirements.txt")
        reqs = _parse_requirements_txt(txt)
        all_dep_names.update(reqs)
        dependencies.append(
            DependencyInfo(manifest_path="requirements.txt", ecosystem="Python (pip)", dependencies=reqs)
        )

    if "pyproject.toml" in index.files:
        txt = _safe_read_text(index.project_root, "pyproject.toml")
        deps, dev_deps, scripts = _parse_pyproject_toml(txt)
        all_dep_names.update(deps)
        all_dep_names.update(dev_deps)
        extra_entries.extend(scripts)
        dependencies.append(
            DependencyInfo(
                manifest_path="pyproject.toml",
                ecosystem="Python (PEP 621)",
                dependencies=deps,
                dev_dependencies=dev_deps,
            )
        )

    if "package.json" in index.files:
        txt = _safe_read_text(index.project_root, "package.json")
        deps, dev_deps, pkg_entries = _parse_package_json(txt)
        all_dep_names.update(deps)
        all_dep_names.update(dev_deps)
        extra_entries.extend(pkg_entries)
        dependencies.append(
            DependencyInfo(
                manifest_path="package.json",
                ecosystem="Node.js (npm)",
                dependencies=deps,
                dev_dependencies=dev_deps,
            )
        )

    readme_summary = ""
    for readme_name in ("README.md", "readme.md", "README.rst", "README.txt"):
        if readme_name in index.files:
            raw_readme = _safe_read_text(index.project_root, readme_name, max_bytes=8192)
            readme_summary = sanitize_untrusted_content(raw_readme, max_chars=1200)
            break

    frameworks = _detect_frameworks(index, all_dep_names)
    entrypoints = _identify_entrypoints(index, extra_entries)
    git_meta = _read_git_metadata(index.project_root)

    return ProjectAnalysis(
        project_name=index.project_root.name,
        project_root=index.project_root,
        total_files=index.total_files,
        languages=dict(lang_counts.most_common()),
        frameworks=frameworks,
        entrypoints=entrypoints,
        dependencies=dependencies,
        git=git_meta,
        readme_summary=readme_summary,
        top_level_dirs=sorted(top_dirs),
        truncated=index.truncated,
    )
