# Phase 8 M2 — Proactive Intelligence

This document records the Phase 8 M2 milestone
("Proactive Intelligence"). It reuses the existing proactive foundation
(ProactiveManager, ReminderService, ContextEngine, NotificationService,
RoutineManager, ProactiveTaskStore) together with MemoryIntelligence and the
planning/orchestration layer, adding a ProactiveIntelligence coordination
layer; no parallel memory or scheduling system is introduced.

Branch: `intelligence/proactive-assistance`
New module: `src/friday/proactive/intelligence.py`

## Scope

- Context-aware proactive suggestions (advisory-only, never auto-executed)
- User-authorized reminders and task tracking (propose-then-confirm)
- Intelligent follow-ups for unfinished objectives
- Preference-aware workflow recommendations
- System-health alerts with cooldowns and deduplication
- User controls to enable, disable and dismiss suggestions
- Lightweight scheduling and bounded resource usage

## Safety properties

- **Fail-closed by default**: all proactive features are disabled until
  explicitly enabled by the user.
- **Suggestions never authorize actions**: `ProactiveSuggestion.advisory_only`
  is always `True`; suggestions are read-only advisory data.
- **Reminders require explicit approval**: `propose_reminder()` returns a
  proposal; `confirm_reminder()` creates the task. Nothing is auto-created.
- **System-health alerts are deduplicated and cooldown-bounded**: duplicate
  alerts within the cooldown window are suppressed.
- **No automatic physical mutations, surveillance or unauthorized cloud
  requests**: proactive execution never touches the macOS system without
  explicit user approval through the planning/orchestration layer.
- **Session isolation**: each `ProactiveIntelligence` instance tracks its own
  unfinished objectives, dismissed suggestions and health alerts.
- **Private / no-memory mode**: all methods return empty/disabled when memory
  is disabled or the session is private.
- **Protected paths**: permanently denied; proactive never bypasses them.
- **Preferences never authorize**: `is_authorization_relevant()` (from
  MemoryIntelligence) flags mutation actions that remembered preferences must
  never authorize.

## Reused components

- `src/friday/proactive/manager.py` — `ProactiveManager`: task scheduling,
  hash-bound single-use approvals, bounded queue, restart recovery,
  emergency stop.
- `src/friday/proactive/reminders.py` — `ReminderService`: natural-language
  reminder parsing (EN/HI/Hinglish), recurrence, propose-then-confirm.
- `src/friday/proactive/context_engine.py` — `ContextEngine`, `Suggestion`:
  contextual awareness, overdue-task detection, schedule conflict detection,
  project/conversation continuation, cooldown and dismiss filtering.
- `src/friday/proactive/background_service.py` — `NotificationService`:
  native macOS notifications with quiet hours, cooldowns, privacy masking.
- `src/friday/proactive/store.py` — `ProactiveTaskStore`: persistent SQLite
  storage confined to the FRIDAY workspace.
- `src/friday/memory/intelligence_orchestrator.py` — `MemoryIntelligence`:
  preferences, facts, session-isolated recall.
- `src/friday/planning/engine.py` — `PlanningEngine`: plan decomposition,
  approval, execution.
- `src/friday/orchestration/engine.py` — `Orchestrator`: plan coordination.

## ProactiveIntelligence API

`ProactiveIntelligence(session_key)` wraps the existing proactive foundation:

- `suggest(*, recent_topics, authorized_projects, limit)` — context-aware
  suggestions via ContextEngine; advisory-only.
- `propose_reminder(text, *, timezone_name, priority, category)` — parse and
  propose a reminder; never auto-creates.
- `confirm_reminder(proposal)` — create a reminder from a proposal; requires
  explicit confirmation.
- `list_reminders(scope)` — read-only reminder list.
- `snooze_reminder(task_id, minutes)` / `complete_reminder(task_id)` — reminder
  lifecycle controls.
- `track_objective(objective, *, completed)` — track an objective for
  follow-up; mark completed to remove.
- `follow_ups(limit)` — unfinished objectives needing follow-up; respects
  cooldown; first follow-up is immediate.
- `dismiss_follow_up(objective_id)` — dismiss a follow-up.
- `recommend_workflows(limit)` — preference-aware workflow recommendations;
  preferences inform but never authorize.
- `health_alert(category, title, detail, *, severity, cooldown_seconds)` —
  system-health alert with deduplication and cooldown.
- `list_health_alerts()` — read-only health alerts.
- `scheduler_tick()` — lightweight periodic tick: due reminders + follow-ups.
- `enable_suggestions()` / `disable_suggestions()` — user control.
- `enable_reminders()` / `disable_reminders()` — user control.
- `enable_health_alerts()` / `disable_health_alerts()` — user control.
- `dismiss_suggestion(suggestion_id)` — dismiss a suggestion.
- `stats()` — observability.

## Integration

- **CognitiveCore** (`src/friday/cognition/core.py`): `process_turn` now
  handles proactive intelligence before model selection: reminder
  proposals/confirmations, proactive suggestions, and follow-ups for unfinished
  objectives. All are deterministic (0 model calls) and advisory-only.
- **Orchestrator** (`src/friday/orchestration/engine.py`): proactive
  suggestions feed into plan params as context only, never authorization.
- **Production text/voice**: existing proactive foundation (CLI, registry
  handlers, background service) preserved.

## Verification

- New acceptance contracts: `tests/test_phase_8_m2_proactive_intelligence.py`
  (28 tests).
- Benchmark: `benchmarks/phase_8_m2_proactive_intelligence_benchmark.py`
  (latency, memory, correctness, safety).
- Existing Phase 7 M1/M2/M3 contracts preserved (263 tests pass).
- Existing Phase 8 M1 memory contracts preserved (24 tests pass).
- Existing proactive foundation tests preserved (40 validation scenarios).
- ruff clean; compileall clean.
- No real macOS mutation, notification or network call in tests/benchmarks.

## Guardrails preserved

- English-only production output; Hannah-exclusive speech.
- Free-tier quotas; offline/private behavior is local-only and fails closed.
- Protected paths remain permanently denied.
- No paid inference, credential access, `.env` access or automated physical
  macOS mutations in automated tests.
