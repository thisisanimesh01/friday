# Phase 9.5: Git & GitHub Development Integration

Extends `src/friday/workspace/` with `git_github.py`:
- Read-only Git inspection (`inspect_git_status`, `get_commit_history`, `get_git_diff`, `suggest_commit_message`) with `core.hooksPath=/dev/null` and `--no-ext-diff`.
- Controlled local Git mutations (`create_git_branch`, `commit_changes`) confined to authorized FRIDAY workspace repositories with single-use `GitApproval` and `scan_for_secrets`.
- GitHub repository inspection (`inspect_github_repo` gated by `network_authorized=True`), PR description generation, and CI failure diagnosis via Phase 9.3 `analyze_error_log`.
- Integrated into `ActionRegistry` (`git_status_workspace`) and `cli.py` (`--git-status`).
