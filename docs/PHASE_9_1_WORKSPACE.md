# Phase 9.1: Developer Workspace & Project Understanding

## Overview
Phase 9.1 adds read-only developer workspace intelligence to FRIDAY under `src/friday/workspace/`:

- **Scoped Read-Only Authorization (`security.py`)**: Explicit project authorization (`WorkspaceAuthorizer`), fail-closed access control, `PrivacyGuard` integration, symlink/hardlink/traversal blocking, and exclusion of `.env`, keys, binaries, `node_modules`, `venv`, and `.git` internals.
- **Bounded Incremental Scanner (`scanner.py`)**: Bounded file discovery (`max_files=2000`, `max_depth=8`, `max_file_size_bytes=512KB`), cancellation support, and incremental index refresh for Apple M1 (8 GB RAM).
- **Deterministic Analyzer (`analyzer.py`)**: Language and framework detection (Python/Django/FastAPI/Flask/Pytest, JS/TS/React/Next.js/Vite/Tailwind, HTML/CSS, C/C++/CMake/Make), dependency manifest parsing (`requirements.txt`, `pyproject.toml`, `package.json`), entrypoint identification, README excerpting, and read-only Git metadata.
- **Workspace Intelligence (`intelligence.py`)**: Architecture summaries with file-level references, natural-language developer queries, and report saving confined to FRIDAY's `reports/` workspace.
- **Registry, Router & CLI Integration**: Registered `authorize_workspace`, `analyze_workspace`, `query_workspace`, and `list_workspaces` in `ActionRegistry`, added intent routing in `router.py`, and added `--analyze-project`, `--ask-project`, and `--save-project-report` to `cli.py`.
