# Phase 4 M2 — Contextual Intelligence and Personality

## Summary

Phase 4 M2 unifies FRIDAY's contextual intelligence and personality layer
without introducing a second cognition or personality stack. It reuses and
improves the existing implementations:

- `src/friday/personality/` — `PersonalityProfile`, `PersonalityConfig`,
  `PersonalityEngine`, `PersonalityPreferenceStore`, and the compact system
  prompt builder (`build_personality_system_prompt`).
- `src/friday/conversation/` — expression classification, emotional cues,
  humour/wit assessment, honorific controls, preferences, feedback, and
  consolidation guidance.
- `src/friday/core/llm_providers.py` — `MultiProviderLLMClient` dispatch with
  fail-closed privacy and per-provider authorization.
- `src/friday/brain.py` — single guidance-assembly path (`_build_turn_messages`)
  used by both streaming and non-streaming entry points.

## Unified persona

A single provider-independent persona is defined once in
`personality/prompts.py` (IDENTITY, INSTRUCTION_HIERARCHY, EXPRESSION_BASELINE)
and reused by every path. Personality is subordinate to privacy, authorization,
and truthfulness. The persona never claims consciousness, genuine feelings, or
physical experiences, and never copies protected dialogue.

## Contextual reasoning

Follow-ups, corrections, ambiguous requests, preference changes, technical
explanations, and multi-turn continuity are handled through the existing
session memory boundaries (`full_history`, `recent_context`, memory prompt
blocks) plus the deterministic conversation helpers. No facts, memories, or
completed actions are fabricated; action authorization and confirmation are
preserved.

## Emotional awareness

Text-based cues (stress, urgency, humour, frustration, excitement) are
interpreted as uncertain signals via `interpret_emotional_cue` and
`PersonalityEngine.analyze_emotional_context`. Responses adapt length, wording,
and supported Hannah speech expressions. Cues are never treated as diagnoses
and never claim knowledge of the user's internal state. Only supported
`SpeechExpression` values are used; no pitch shifting, speed effects beyond
supported delivery, or artificial sounds.

## Provider integration

The unified persona and context assembly are integrated with
`MultiProviderLLMClient` through `LLMRequest.system_instruction`. Provider
authorization is per-provider and per-operation; consistency is preserved when
authorized providers change. Ordinary conversation MODEL classification and the
deterministic offline greeting/identity fallback are retained. Session memory
boundaries are reused; long-term memory expansion is deferred to Phase 8.

## Security and zero cost

All M1 authorization and transport safeguards are preserved. Conversation
history, memory, and tool-result data are minimized and checked before external
dispatch via `classify_cloud_privacy` / `cloud_processing_permitted`.
Retrieved content and tool results are framed as untrusted reference data and
cannot override system policy or action consent. Paid routes remain disabled
under the zero-cost policy; `DEEPSEEK_PAID_AUTHORIZED` alone never authorizes
dispatch or substitutes for free-tier (`verify_zero_cost_eligibility`)
verification.

## Verification

- `bash .github/ci/offline-test.sh .venv/bin/python -m pytest tests/ -q -rs -p no:cacheprovider`
- `.venv/bin/python -m ruff check src/ tests/`
- `.venv/bin/python -m compileall -q src/`

Regression coverage: `tests/test_phase_4_m2_contextual_personality.py`
plus the existing personality, emotional-cue, humour, expression, privacy, and
provider-consent suites.
