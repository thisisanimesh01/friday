# Phase 10.3: Contextual Awareness & Intelligent Suggestions

Extends `src/friday/proactive/` with:
- `detect_local_timezone()` in `reminders.py` (resolves local IANA timezone such as `Asia/Kolkata` instead of defaulting to UTC).
- `context_engine.py`: `ContextEngine` (disabled by default, advisory-only `Suggestion` ranking by relevance/urgency/confidence, schedule conflict detection, quiet hours, cooldowns, dismissal/feedback, private-session & disabled-memory enforcement).
- Integrated into `ActionRegistry` (`context_suggestions_status`).
