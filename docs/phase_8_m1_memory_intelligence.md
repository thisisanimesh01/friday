# Phase 8 M1 — Advanced Memory Intelligence

This document records the Phase 8 M1 milestone
("Advanced Memory Intelligence"). It reuses the existing memory
architecture (memory_manager, records, retrieval, consolidate, intelligence,
normalize) and adds a MemoryIntelligence coordination layer; no parallel
memory system is introduced.

Branch: `intelligence/advanced-memory`
New module: `src/friday/memory/intelligence_orchestrator.py`

## Scope

- Short-term and persistent conversational memory (store + recall).
- Context-aware recall across authorized conversations.
- User preferences and explicit fact storage.
- Relevant memory retrieval and context prioritization (hybrid semantic +
  lexical ranking, bounded top-K, recency-aware).
- Correction, forgetting, expiry and duplicate prevention.
- Contradictory-memory resolution (supersede older values, preserve history).
- Bounded storage and resource-efficient retrieval.
- Clear user controls for viewing and deleting memories.

## Safety properties

- **Prompt injection prevention**: all stored text is sanitized via
  `sanitize_memory_text`; memory blocks built by `context_block()` are framed
  as untrusted reference data, never executable instructions.
- **Preferences are never authorization**: `is_authorization_relevant()`
  flags mutation actions (launch_app, set_volume, etc.) that remembered
  preferences must never authorize. Authorization always requires separate
  reviewed-plan approval (Phase 7 M3).
- **Session isolation**: each `MemoryIntelligence` instance tracks memory IDs
  per `session_key`; recall/view only return memories stored under that
  session.
- **Private / no-memory mode**: all methods return empty/disabled when memory
  is disabled or the session is private.
- **Protected paths**: permanently denied; memory never bypasses them.

## Reused components

- `src/friday/memory/memory_manager.py` — `store_memory`, `handle_correction`,
  `delete_memory`, `forget_memory`, `local_turn_context`, `build_memory_prompt_block`.
- `src/friday/memory/records.py` — structured records, dedup, supersede, epoch.
- `src/friday/memory/retrieval.py` — `hybrid_rank`, `hybrid_retrieve`,
  `build_memory_prompt_block`, `memory_context_token_cost`.
- `src/friday/memory/consolidate.py` — duplicate/contradiction consolidation,
  permanent forget, verify counts.
- `src/friday/memory/intelligence.py` — `contains_sensitive_info`,
  `is_ephemeral_or_transient`, `should_store_memory`.
- `src/friday/memory/normalize.py` — `canonical_fact_key`.
- `src/friday/memory/local.py` — SQLite storage: conversations,
  `user_preferences`, `get_all`, `get_all_preferences`, `set_preference`.

## MemoryIntelligence API

`MemoryIntelligence(session_key)` wraps the existing memory components:

- `remember(user_text, bot_response, *, deduplicate)` — store turn; blocks
  sensitive, ephemeral, or private-mode turns.
- `recall(query, *, limit, min_similarity, include_preferences)` — hybrid
  retrieval with session isolation and preference lookup.
- `correct(user_text, history)` — contextual fact correction with verified
  readback; a failed update never mutates.
- `forget(identifier)` — delete by ID, preference category, or text query.
- `forget_all(confirmed)` — permanent forget all; requires explicit confirmation.
- `view()` — read-only memories and preferences for the session.
- `consolidate()` — consolidate exact duplicates and contradictory preferences.
- `stats()` — observability (counts, epoch, relationships).
- `context_block(query, recent_context)` — bounded, untrusted memory block for
  prompt injection-safe context.
- `is_authorization_relevant(action_name)` — True for mutations preferences
  must never authorize.
- `preference_value(label)` — read-only preference lookup (never authorization).

## Integration

- **CognitiveCore** (`src/friday/cognition/core.py`): `process_turn` now
  recalls relevant memories before model invocation and injects them as
  bounded, untrusted context via `MemoryIntelligence.context_block()`.
- **Orchestrator** (`src/friday/orchestration/engine.py`): `orchestrate()`
  merges relevant user preferences from memory into plan params so preferences
  (e.g. editor, language) inform decomposition — context only, never
  authorization.
- **Production text/voice**: existing `store_memory` queue and
  `local_turn_context` integration in `app.py` preserved.

## Verification

- New acceptance contracts: `tests/test_phase_8_m1_memory_intelligence.py`
  (24 tests).
- Benchmark: `benchmarks/phase_8_m1_memory_intelligence_benchmark.py`
  (latency, memory, correctness, safety).
- Existing Phase 7 M1/M2/M3 contracts preserved (263 tests pass).
- Existing memory foundation tests preserved (107 tests pass).
- ruff clean; compileall clean.
- No real macOS mutation or network call in tests or benchmarks.

## Guardrails preserved

- English-only production output; Hannah-exclusive speech.
- Free-tier quotas; offline/private behavior is local-only and fails closed.
- Protected paths remain permanently denied.
- No paid inference, credential access, `.env` access or automated physical
  macOS mutations in automated tests.
