# Phase 10.4: Personalized Routines & Automated Workflows

Extends `src/friday/proactive/` with `routines.py`:
- 7 built-in routine templates (`morning_briefing`, `developer_routine`, `study_routine`, `focus_routine`, `night_routine`, `daily_progress_review`, `system_health_check`).
- `RoutineManager`: create, edit (invalidates stale approvals), delete, list, approve (single-use, hash-bound, thread-safe `RoutineApproval`), and execute with dependency ordering, conditional steps, and bounded retries.
- Integrated into `ActionRegistry` (`list_routines`) and `cli.py` (`--run-routine`).
