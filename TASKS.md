# FRIDAY — Deferred Work Assignments (post-H.5 conditional closure)

H.5 is conditionally accepted. The following work is **explicitly deferred** and must **not** be started
until the named phase is authorized. Advanced human-like Hinglish speech is deferred to **Phase 5** by
explicit user decision (all Hinglish speech configurations rejected as "too artificial").

## Phase 2 — Natural conversational behavior & personality
- Natural conversational behavior and turn-taking.
- Personality consistency across turns and languages.
- Warmth, wit and spontaneity.
- Natural Hinglish conversational expression (text).
- Reduction of repetitive questions and honorifics.
- Preserve approved English personality; no regression.

## Phase 3 — Advanced multilingual memory
- Advanced multilingual semantic memory.
- Relationship continuity across sessions.
- Cross-language recall quality beyond current verified readback.

## Phase 4.4 — Advanced Hinglish speech recognition
- Advanced Hinglish (code-switch) STT.
- Code-switch recognition accuracy beyond current experimental levels.

## Phase 5 — Human-like Hinglish speech (user-deferred)
- Human-like female Hinglish speech.
- Native bilingual neural synthesis.
- Emotional expressiveness.
- Natural prosody and rhythm.
- Low-latency streaming synthesis.
- Smooth multilingual voice interaction.
- Resource-efficient Apple Silicon inference.
- Personal listening approval.
- **Proposed acceptance target: 8/10 overall (subject to user approval).**

## Constraints (all phases)
- Preserve approved English (qwen2.5:3b, Kokoro/Hinata, en-us, 1.14x, Whisper Base), pure Hindi (`hf_beta`, IndicConformer), multilingual (qwen3:1.7b, non-thinking), memory, authorization, privacy, terminal UI, stable install.
- Synthetic/redacted data only; no protected directories; explicit staging; privacy scans before commit/push.
- Do not merge PR #185 until final closure review authorizes it.

---
### H.5 MERGED & CLOSED (2026-12-06)
- **PR #185 MERGED** (merge commit `5f98314c449d8ce578a3e3f1153ea1174427b52e`); merged tree **identical** to accepted candidate `4f22bcc`.
- **Issue #184 CLOSED.** **Milestone #3 CLOSED** (0 open, 10 closed).
- **Main-SHA CI success:** run `47560930972` (sha `5f98314`). Post-merge regression on merged main: **pytest 2191 passed**, ruff/compileall clean.
- **Conditional acceptance:** all Hinglish voices rejected; Rumik removed; ≈2833 MB reclaimed; English Hinata 1.14x approved; pure Hindi `hf_beta` retained; Hinglish/mixed → honest text fallback; **full multilingual speech NOT accepted**; held-out Hindi 92.9% (prior) → 78.6% (final) — 90% threshold not consistently maintained; advanced multilingual reliability deferred.
- **Roadmap:** 11/75 milestones (14.67%); multilingual checkpoint 5/5 conditionally closed. **Next: Phase 2.1 — Personality Identity and Original Personality Preservation (not started).**
