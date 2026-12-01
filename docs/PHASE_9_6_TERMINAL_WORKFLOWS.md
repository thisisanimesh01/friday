# Phase 9.6: Safe Terminal & Development Workflows

Extends `src/friday/workspace/` with `terminal_runner.py`:
- Typed command execution (`shell=False`, allowlisted executables, blocked shell tokens and privilege escalation).
- Secret-scrubbed child environment (`build_sanitized_env`).
- Single-use, hash-bound `CommandApproval` (executable, args, cwd, env hash, operation).
- Bounded stdout/stderr, timeout, cancellation, process-tree cleanup (`os.killpg`), and automatic Phase 9.3 failure diagnosis.
- Reusable workflows (`python_setup`, `project_health`, `regression_tests`, `lint_syntax`, `build_verify`, `pre_commit_readiness`).
- Integrated into `ActionRegistry` (`plan_dev_workflow`) and `cli.py` (`--plan-workflow`).
