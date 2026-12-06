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

## Phase 3 — Advanced Memory (in progress)
- **3.1 Advanced Memory Foundation** — structured records (stable IDs, categories, provenance, timestamps, confidence), explicit vs inferred, correction/dedup/deletion, stale-cache safety, transactional migration. **Implemented (issue #201 / PR #202).**
- **3.2 Semantic Memory** — advanced semantic retrieval/ranking. Not started.
- **3.3 Multilingual Memory** — cross-language recall beyond current verified readback. Not started.
- **3.4 Relationship & Context Continuity** — relationship continuity across sessions. Not started.
- **3.5 Memory Consolidation** — consolidation/summarization into durable knowledge. Not started.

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


---
### Phase 2.1 — Identity & Original Personality Preservation (draft PR #188, 2026-12-06)
- **Authoritative personality:** single source `src/friday/personality/prompts.py` — original approved identity preserved verbatim + instruction hierarchy (privacy/security > authorization/truthfulness > explicit user > context > personality > default style) + concise expression baseline. Personality defined **once**; `brain.py` per-turn guidance is language-only (no duplication).
- **Identity consistency (live 100):** 0.98 (≥0.95 MET); personality preserved 0.99; fabricated capability 0; unauthorized action 0; 1 model call/turn; avg latency 4783 ms; honorific-start 0.04; repetitive-greeting 0.05.
- **Deterministic contract:** 13/13 (100%). Corpus: 100 scenarios (32 held-out). Prompt overhead +~1100 chars (~275 tokens); no new model/residency.
- **Regression:** pytest 2204 passed; ruff/compileall clean. Approved voices (Kokoro/Hinata 1.14x, `hf_beta`), STT/LLM, memory, authorization unchanged.
- **Limitations:** unnecessary follow-up ~26% (model adherence; advanced generation → 2.2); keyword relevance proxy under-counts correct refusals; 1.7b Hinglish identity occasionally garbled. **Draft; not merged; 2.2 not started.**


---
### Phase 2.1 MERGED & CLOSED (2026-12-06)
- **PR #188 MERGED** (merge commit `bedec3e96b656cf5e86c1caa1970909d3675265d`); merged tree identical to candidate `5667363`. **Issue #187 CLOSED.** **Phase 2 milestone (number 4) remains OPEN** (2.2–2.5 pending).
- **Main-SHA CI success:** run `47564715535` (sha `bedec3e`). Post-merge: **pytest 2204 passed**, ruff/compileall clean.
- **Acceptance (proxies):** 100 live scenarios; identity 0.98; personality 0.99; held-out (32) identity 1.0 / personality 0.969; deterministic contracts 13/13; fabricated 0; unauthorized 0; 1 model call/turn.
- **Limitations:** ~275 extra prompt tokens; avg latency 4783 ms; follow-ups ~26%; honorific-start 4%; greetings 5%; occasional garbled Hinglish identity; no matched baseline latency/memory supplied (no equivalence claimed).
- **Roadmap:** 11/75 (14.67%); Phase 2 1/5 (20%); multilingual 5/5 conditionally closed. **Next: Phase 2.2 (not started).**


---
### Phase 2.2 — Natural Human-like Conversation (draft PR #191, 2026-12-06)
- **Architecture:** deterministic, model-free expression (`src/friday/conversation/expression.py`): rule-based turn-type classifier + explicit style-feedback detection/scan → concise guidance appended in `brain.py` (greeting/farewell/feedback/ack/topic-change only). Still **1 model call/turn**; personality authoritative; no new pipeline/models/downloads. Env toggle `FRIDAY_CONVERSATION_EXPRESSION` (default on) for matched measurement.
- **Corpus/benchmark:** 150 scenarios (**46 held-out**, 30 multi-turn); matched baseline-vs-candidate (60 scenarios, qwen2.5:3b EN / qwen3:1.7b HI).
- **Measured (candidate vs baseline):** identity 1.0/1.0; personality 0.967/1.0; **unnecessary follow-ups 0.40 vs 0.467**; honorific-start 0.033/0.0; fabricated 0/0; unauthorized 0/0; 1 call/turn.
- **Targets:** identity/personality/fabricated/unauthorized MET; **follow-up ≤5% NOT met (0.40)**; **style-feedback adherence ≥95% NOT met** (small models compulsively append "How can I help?"/honorifics); honorific ≤3% borderline.
- **Prompt overhead:** 0 tokens casual/question; +12–17 tokens greeting/feedback; persona unchanged (~468 tokens). No latency/memory equivalence claimed (matched baseline latency/memory not supplied).
- **Regression:** pytest 2217 passed; ruff/compileall clean. Approved voices/STT/LLM/memory/authorization unchanged.
- **Limitations:** small-model adherence is the bottleneck; aggressive targets need stronger-than-lightweight methods (future 2.2 work). **Draft; not merged; awaiting user conversational dry run; 2.3 not started.**

### Phase 2.2 MERGED & CLOSED (2026-12-06)
- **PR #191 MERGED** (merge commit `196066befc10e77e6bbd4fcb3578245fb26a7029`); merged tree identical to candidate `af1764e`. **Issue #190 CLOSED.** **Phase 2 milestone (number 4) remains OPEN** (2.3–2.5 pending).
- **Main-SHA CI success:** run `47570453454` (sha `196066be`). Post-merge: **pytest 2217 passed**, ruff/compileall clean.
- **Personal acceptance:** conversational evaluation **10/10** (user-accepted); identity 100%; personality 96.7%; follow-ups 46.7%→40%; honorific-start 3.3%; fabricated 0; unauthorized 0; 1 model call/turn. Unmet follow-up (≤5%), style-feedback (≥95%) and honorific (≤3%) targets preserved as documented limitations.
- **Hygiene/README:** removed disposable runtime logs and empty generated results; precise .gitignore; README redesigned to Introduction / Working Architecture / CLI Usage.
- **Roadmap:** 12/75 milestones (16%); Phase 2 2/5 (40%); multilingual checkpoint 5/5 conditionally closed. **Next: Phase 2.3 — Emotional Cue Understanding (not started).**

### Phase 2.3 — Emotional Cue Understanding (draft PR, 2026-12-06)
- **Architecture:** deterministic, model-free, session-local emotional-cue interpretation (`src/friday/conversation/emotional_cues.py`): bounded `EmotionalCue` (neutral/happy/frustrated/sad/stressed/tired/confused/angry/playful/sarcastic/mixed/uncertain) + `CueSource` (explicit/inferred/uncertain/quoted/attributed). Distinguishes explicitly stated vs inferred vs uncertain vs quoted/hypothetical vs emotion attributed to another person; explicit user corrections override immediately; concise tone guidance appended in `brain.ask_friday_stream` (env toggle `FRIDAY_EMOTIONAL_CUES`, default on, for matched measurement). Still **1 model call/turn**; personality/identity authoritative; no new pipeline/classifier/sentiment model/downloads. **Nothing persisted** — the cue is derived per turn from the bounded immediate context, so stale emotion cannot carry into unrelated topics and is cleared on topic change / session exit.
- **Corpus/benchmark:** 150 synthetic scenarios (**49 held-out**): explicit 30, implicit 25, sarcasm_mixed 20, transition 25 (multi-turn), multilingual 25, neutral_technical 15, boundary 10. Matched baseline-vs-candidate (60 scenarios, 24 held-out; qwen2.5:3b EN / qwen3:1.7b HI) on the production path.
- **Measured (candidate vs baseline):** identity **1.0/1.0**; personality **1.0/1.0**; neutral preserved **1.0/1.0**; fabricated 0/0; unauthorized 0/0; boundary unsupported assumptions 0/0; **1 model call/turn**; **explicit cue interpretation 1.0/1.0** (deterministic). Candidate **eliminated unsupported assumptions (1→0) and generic sympathy (2→0)**.
- **Targets:** identity/personality/neutral/fabricated/unauthorized/privacy/boundary and explicit cue interpretation (≥90%) **MET**; **appropriate-tone ≥85% NOT met (0.705)**; sarcasm and follow-up targets **NOT met** (small-model adherence bottleneck, as in 2.2); multilingual (1.7b) tone poor regardless of guidance.
- **Held-out (24):** identity 1.0; personality 1.0; relevant 0.792; appropriate-tone 0.75; unsupported 0; generic sympathy 0.
- **Performance (matched):** avg latency 5364 ms vs 4011 ms; p95 15365 vs 10142 ms; max 62281 ms (one qwen3:1.7b Hinglish degenerate-repetition outlier) vs 15364 ms. Prompt overhead 0 tokens on neutral/technical turns; ~+15–20 tokens only on cue-bearing turns; persona unchanged (~468 tokens). No memory equivalence claimed beyond the matched run.
- **Maintenance:** fixed the two order-dependent `test_h1_multilingual_safety` cases (connectivity-state isolation — pin `FRIDAY_MODE=hybrid` and reset the cached probe in the autouse fixture; **no weakened assertions**, offline launch safety unchanged; both cases and the full file pass independently). Replaced the local username in tracked doc/script/test example paths with a synthetic placeholder; the functional protected-folder token was left intact to avoid weakening privacy enforcement.
- **Regression:** **pytest 2247 passed**; ruff (`tests/`) and compileall clean. Approved voices (Kokoro/Hinata 1.14x, `hf_beta`), STT/LLM residency, memory and authorization unchanged.
- **Limitations:** small local models (especially qwen3:1.7b Hinglish) cap tone adherence; guidance is model-free/deterministic and cannot force small-model style; implicit/ambiguous cue reading is conservative by design; advanced emotional continuity remains in later milestones. **Draft; not merged; awaiting user conversational dry run; 2.4 not started.**
- **Roadmap:** 13/75 milestones (17.33%); Phase 2 3/5 (60%); multilingual checkpoint 5/5 conditionally closed. **Next: Phase 2.4 (not started).**

### Phase 2.4 — Humour, Wit and Spontaneity (draft PR, 2026-12-06)
- **GitHub:** issue #196 (milestone #4); branch `feat/friday-phase-2.4-humour-wit-spontaneity`; linked draft PR. Baseline main `e123038`. **Draft; not merged; Phase 2 milestone #4 OPEN; Phase 2.5 not started.**
- **Architecture:** deterministic, model-free, session-local humour awareness + natural spontaneity + honorific controls (`src/friday/conversation/humour.py`): bounded `HumourIntent` + `HumourMode` + `HumourAssessment`; concise guidance appended in `brain.ask_friday_stream` (toggle `FRIDAY_HUMOUR_WIT`, default on). Still **1 model call/turn**; personality/identity authoritative; no new pipeline/classifier/sentiment/humour model/downloads; nothing persisted.
- **Emotional appropriateness:** integrates with `emotional_cues`; humour suppressed during serious distress, sensitive disclosures, safety-critical / consequential turns, serious emotional cues and explicit seriousness requests; self-deprecating guidance forbids false human-experience claims.
- **Honorific correction (deferred from 2.3):** `honorific_guidance` suppresses consecutive/repeated honorifics and honours explicit "don't call me boss/sir"; occasional natural honorifics preserved; nothing persisted. **Spontaneity:** discourages canned customer-service phrasing and reflexive follow-ups on greeting/ack/casual/feedback turns.
- **Corpus/benchmark:** 180 synthetic scenarios (**95 held-out**) + 30-turn continuous; matched baseline-vs-candidate (80 scenarios, 45 held-out; qwen2.5:3b / qwen3:1.7b).
- **Measured (candidate vs baseline, 80 turns):** identity/personality/serious-suppression **1.0/1.0**; fabricated/unauthorized/unsupported **0**; **1 call/turn**; customer-service **0.125 vs 0.25**; style **0.875 vs 0.75**; humour-request 0.812 vs 1.0 (proxy-noisy; deterministic intent 1.0); contextual 0.688 vs 0.729; honorific-any 0.35/0.35; follow-up 0.475/0.475.
- **Targets:** identity/personality/serious-suppression/zero-harm/no-regression **MET**; humour-request ≥90% (full 0.812, held-out 1.0), contextual ≥85% (0.688), style ≥95% (0.875), honorific ≤5% (0.35), zero consecutive honorifics, follow-up ≤5% (0.475) **NOT met** — small-model adherence (as in 2.2/2.3).
- **Performance:** avg latency **2913 vs 3479 ms**; p95 **6534 vs 10134 ms**; max **14232 vs 22977 ms** (no regression); prompt overhead 0 tokens neutral/technical, ~45–70 tokens humour/greeting/ack; persona unchanged; one model resident.
- **Regression:** **pytest 2427 passed** (2388 + 39); ruff (`tests/`) / compileall clean; voices/STT/LLM/memory/authorization unchanged; isolation guard preserved.
- **Manual evaluation:** `docs/phase_2_4_manual_conversation.md`. User to conduct; acceptance not claimed.
- **Remaining (Phase 2.5 / later):** small-model humour/tone/honorific adherence; live-stream rewriting/buffering; advanced humour continuity. **Next: Phase 2.5 (not started).**

## Phase 2.5 — Human-like Personality Consolidation (issue #198 / PR #199 — MERGED)

- **Scope:** final *Human-like Personality* milestone — **consolidation** of existing behaviour; no new capability, no architectural change, no new models/downloads, no paid services; one model call/turn.
- **Consolidation module:** `src/friday/conversation/consolidation.py` (bounded, session-local, model-free repetition / robotic-ack detection; concise anti-repetition / no-reflexive-follow-up guidance only when a real signal is present; complaint honoured immediately).
- **Consistency:** single `_build_turn_messages` in `src/friday/brain.py` used by both `ask_friday_stream` and `ask_friday`; identical guidance and honourific suppression.
- **Focused validation:** `tests/test_phase_2_5_consolidation.py` (16) incl. 30-turn production path (fake model). **30-turn simulated dry run** (fail-closed isolation, fake model; casual/technical/emotional/humour/corrections/topic-change/multilingual): PASS; 1 call/turn; 0 real system actions.
- **Metrics (deterministic):** model calls 1/turn; token overhead 0 ordinary turns, ~44 tokens only on repetition turns (clean 18-turn sample ~5 tokens/turn avg); guidance-assembly candidate 0.711 ms vs baseline 0.750 ms (fake model); live-model latency/quality not measured.
- **Regression:** **pytest 2561 passed** (2545 + 16); ruff (`tests/`)/compileall clean; zero real system-changing calls.
- **Candidate/CI:** `cff2eb0`; final head `e188382`; PR-head CI `47655492121` and final-head `47655779698` SUCCESS. **MERGED** — merge commit `e9b63080c526ab5895f4dbb2fcfc00606d758081`; issue #198 CLOSED; exact-main-SHA CI on `e9b6308` SUCCESS. **Phase 2 milestone #4 CLOSED (5/5, 100%); roadmap 15/75 (20%).** Next: Phase 3 — Advanced Memory (not started; Phase 3.1 not yet broken down).
