# Phase 10.2: Reminders, Scheduling & Task Management

Extends `src/friday/proactive/` with `reminders.py`:
- Deterministic EN/HI/Hinglish date/time & recurrence parsing (`parse_schedule_text`), with explicit clarification prompts for ambiguous schedules.
- `ReminderService`: propose -> confirm -> deliver (terminal + optional Hinata TTS), snooze, complete, and `today`/`tomorrow`/`upcoming`/`overdue` summaries.
- Production confinement of `FRIDAY_PROACTIVE_DB` to FRIDAY's `proactive/` workspace and private-session persistence blocking.
- Integrated into `ActionRegistry` (`parse_reminder`) and `cli.py` (`--parse-reminder`).
