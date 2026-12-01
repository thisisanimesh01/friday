# Phase 10.1: Proactive Intelligence Foundation

Implements `src/friday/proactive/`:
- `models.py`: `ProactiveTask`, `TriggerSpec` (time & event), `TaskPriority`, `TaskStatus`, `TaskApproval`, `TaskExecutionRecord`.
- `store.py`: Thread-safe SQLite persistence (`proactive_tasks.db`) confined to FRIDAY's `proactive/` workspace.
- `manager.py`: `ProactiveManager` (disabled by default, explicit enablement, global pause/resume/emergency stop, bounded queue, timezone-aware scheduling, restart recovery, single-use hash-bound approvals).
- Integrated into `ActionRegistry` (`proactive_status`) and `cli.py` (`--proactive-status`).
