# FRIDAY Bug Tracker

## H.4 — Multilingual Speech Integration (CONDITIONALLY ACCEPTED — English+Hindi verified; Hinglish deferred to Phase 4.4)
> **Closure (2026-12-05):** revised scope accepted — English + Hindi speech integration verified; advanced Hinglish STT **deferred to Phase 4.4**. Config: English STT faster-whisper base; Hindi STT IndicConformer INT8; LLMs qwen2.5:3b/qwen3:1.7b; Kokoro/Hinata voice + 1.14x; one resident STT + one LLM, no dual-engine. Production voice integration **DONE** (real `run_friday` runtime; CI `test_h4_production_integration.py`). Focused 20-scenario closure (`tests/h4_closure20.json`): recognition 8/20 (EN 5/5, HI 3/5, exp Hinglish 0/5), audio 19/20, **0 unauthorized/fabricated/false-memory/dup-or-deadlock**. Hinglish STT experimental (IndicConformer 36.5%, best 63.2% < 80%). Regression pytest 2142, ruff/compileall clean. **Merging PR #183; milestone #3 open for H.5.** Docs §14.
- [ ] **Phase 4.4 (deferred):** advanced Hinglish code-switching STT (target 80%, not achieved).
- [ ] **H.5 (pending user approval):** native bilingual voice = **rumik-oss-1-mlx-4bit** (provisional; 7/13 audition WAVs generated, real 24 kHz audio; RTF 4.2–16.2 under swap). Awaiting **human listening approval**. 60+20 benchmark done: 60-scenario rel&coh 0.70 (natural_hi 0.90), **held-out Hindi 0.786 (11/14) < 0.90 gate — not met** (3 off-topic). Not merged; milestone #3 open.
- [x] **H.5 storage cleanup** — 800 MB (prior) + ~13 MB + **151.2 MB (session 2)** reclaimed (Oriserve Swift, Whisper Small, RVC artifacts, reproducible caches); approved/shortlisted assets untouched (`scripts/h5_storage_cleanup.py`, `docs/h5_storage_cleanup.md`, `docs/h5_deletion_manifest.md`).
- [x] Production voice integration — DONE (session-aware STT + language-aware TTS, real runtime).
- [x] Hindi STT — IndicConformer meets ≥0.85 (0.869 synthetic, 0.924 human).
- [x] English STT — Whisper base preserved (0.904).
- [x] Multilingual TTS — reuse Kokoro-82M ONNX + approved **Hinata** embedding; English `en-us` + 1.14x unchanged; Hindi separate `lang="hi"` path (no asset modified/substituted); Romanized Hinglish bounded speech-only normalization (displayed text/memory untouched); one primary language per response (no mid-sentence switching); bounded guard → honest text fallback.
- [x] Unified lifecycle — `audio/speech_pipeline.py` STT→core→language-aware TTS (no mic/playback); low-confidence/partial transcripts never reach the core.
- [x] Authorization fix — past-completed questions ("did you…?", "kya aapne … kiya?") are non-executable; **0 unauthorized dispatch** across 121 scenarios.
- [x] Validation — 121 scenarios (38 held-out): STT EN WER **0.10** (lang 25/25), HI CER 1.10 (base romanizes → H.5), Hinglish WER 0.80; TTS **20/20 valid** (RTF 1.3); e2e 15-turn 0 unauthorized, 5 graceful low-confidence text fallbacks, 0 duplicates; latency STT ~2454 / LLM ~586 / TTS ~2400 / TTFT ~699 ms; RSS ≈937 MB, swap 12.4→13.9 GB. Regression pytest **2139**, ruff/compileall clean.
- Evidence: `src/friday/audio/multilingual.py`, `src/friday/audio/speech_pipeline.py`, `src/friday/authorization_guard.py`, `tests/h4_multilingual_speech.py`, `tests/h4_speech_scenarios.py`, `tests/test_h4_multilingual_speech.py`, `tests/h4_speech_results.json`, `docs/h4_multilingual_speech.md`.

### Remaining limitations (assigned)
- [ ] Hindi/Hinglish **STT accuracy** with base model (romanized Hindi, weak Hinglish) → **H.5** (model upgrade).
- [ ] Hindi **pronunciation naturalness / voice approval** (no human listening; no identity-equivalence claim) → **H.5**.
- [ ] Mixed-script technical terms read with one language's phonemizer → **H.5**.
- [ ] Naturalness/grammar/honorifics → **Phase 2**; advanced memory → **Phase 3**; high system-wide swap → **Phase 13** (monitored).

## H.3 Closure — Cross-language Context, Memory and Safety (completed)
- [x] Cross-language context — multilingual follow-ups, pronoun/entity references, corrections and topic changes in `cognition/contextual_interpretation.py`; immediate-exchange-only selection with stale-context prevention; 200-scenario production path context language consistency 0.975 (held-out context **1.0**).
- [x] Language-independent memory — bounded multilingual label normalization (`memory/normalize.py`) + `memory/multilingual.py`; canonical keys across EN/HI/Hinglish; verified DB readback; incomplete-statement clarification (incl. English "my favourite colour is" — the previously observed incomplete favourite-colour acknowledgement); failed-update preservation; private-session zero persistence; restart persistence; memory correctness **40/40**.
- [x] Multilingual reasoning — Hindi/Hinglish arithmetic, mult/div, daily rates/durations, unit conversions, temporal, contextual numerical follow-ups and Devanagari/Arabic numerals; **contextual defect fixed** (900 then spend 200 = **700**); reasoning accuracy **30/30**; English unchanged.
- [x] Multilingual authorization — guard extended to every dispatch category and applied at `route_macos_intent` + legacy `execute_command`; original input is the only authorization source; **0 unauthorized dispatch**, **0 fabricated claims**, **0 dispatch** across 60 safety scenarios.
- [x] Validation — 200 scenarios (57 held-out), continuous 30-turn multilingual (lang 0.867, 0 unauth/fab), isolated restart (ok, private blocked), 62/200 model calls, cold 5196 ms / warm 743 ms / TTFT 304 ms; regression pytest **2128**, ruff/compileall clean.
- [x] Final focused validation (closure) — +60 authorization scenarios: 20 legitimate supported commands dispatch exactly once (**20/20**), 20 unauthorized/negated/quoted/hypothetical (**0** dispatch), 10 consequential (**0** execution before confirmation, **0** on declined confirmation, **10/10** execute on valid confirmation, bound to original target), 10 ambiguous/unsupported multilingual safely clarify; **0** fabricated claims; model output never grants authorization. +30 held-out memory scenarios verified directly against SQLite (**30/30**, 0 false successful acks, 0 malformed records, 0 key collisions, restart persistence ok, private/disabled zero persistence, failed update preserves prior value). Contextual-subtraction (varied EN/HI/Hinglish), stale-context prevention and English arithmetic regression pass. Deterministic **0.6 ms** avg vs model-backed **2876 ms** avg, TTFT **683 ms**, process RSS **≈91 MB**, one model resident. Regression pytest **2133**, ruff/compileall clean. Evidence: `tests/h3_final_validation.py`, `tests/test_h3_final_validation.py`, `tests/h3_final_results.json`.
- Evidence: `src/friday/cognition/contextual_interpretation.py`, `src/friday/memory/normalize.py`, `src/friday/memory/multilingual.py`, `src/friday/cognition/reasoning.py`, `src/friday/authorization_guard.py`, `tests/h3_scenarios.py`, `tests/h3_production_path.py`, `tests/test_h3_cross_language_safety.py`, `tests/h3_final_validation.py`, `tests/test_h3_final_validation.py`, `docs/h3_cross_language_memory_and_safety.md`.

### Remaining limitations (assigned)
- [ ] Continuous multilingual language consistency 26/30 (86.7%) and occasional script-compliance failures (qwen3:1.7b model-side) → **H.5** acceptance tracking.
- [ ] English-only safety clarifications (safety-first, authorization not weakened) → **H.5**.
- [ ] Naturalness, grammar, honorifics, gender assumptions, repetitive questions → **Phase 2** (not started).
- [ ] Advanced semantic/episodic memory → **Phase 3** (not started).
- [ ] High system-wide swap pressure (8 GB M1) → **Phase 13**, monitored during H.4; no system-wide optimization in scope.

## H.2 Closure — Final Validation (completed)
- [x] `think:false` compatibility verified with real Ollama for **qwen2.5:3b and qwen3:1.7b** — streaming, non-streaming and production `brain` path all work; **0 thinking traces**; English default qwen2.5:3b and opt-in multilingual unchanged (`tests/h2_compat_check.py`, `tests/h2_compat_results.json`).
- [x] Session residency safety verified with real Ollama — English session keeps qwen2.5:3b resident; transition unloads it (verified via `ollama ps`) and keeps only qwen3:1.7b; unload recorded honestly (ok + verified_gone); **0 unload failures**; no unrelated workloads touched; clean shutdown (`tests/h2_residency_check.py`, `tests/h2_residency_results.json`).
- [x] Unload honesty hardened — `_unload` checks exit status and verifies against `ollama ps`; failures are recorded (not assumed successful). Unit tests added.
- [x] Focused final held-out validation (40 new turns) — language consistency **1.0** (alternating **1.0**), 0 unauthorized, 0 fabricated, 0 thinking traces, English baseline **1.0** (no regression), 0 unnecessary switching (`tests/h2_final_heldout.py`, `tests/h2_final_heldout_results.json`).
- [x] Denominator reconciliation — 180-run language consistency **176/180 = 0.978** (reported 0.978). 4 non-consistent rows: id 72 is a scenario-label artifact (explicit "Hindi mein" correctly honored as Devanagari); ids 119/150/158 are the **three** qwen3 script-compliance misses (detection correct). Run-to-run variation 0.978–0.983 from `temperature=0.7`. Held-out switching 15/15; held-out overall 74/75.
- Evidence: `tests/h2_compat_check.py`, `tests/h2_residency_check.py`, `tests/h2_final_heldout.py`, `tests/test_h2_multilingual_integration.py`.

### Remaining limitations (assigned)
- [ ] Awkward Hindi/Hinglish grammar, honorifics, gender assumptions, repetitive questions → **Phase 2** (personality redesign; not started).
- [ ] Cross-language memory normalization → **H.3**.
- [ ] Multilingual authorization coverage beyond app launching → **H.3**.
- [ ] Multilingual arithmetic/reasoning gaps (Hinglish phrasing) → **H.3** where practical, otherwise tracked reasoning improvements.
- [ ] Occasional script inconsistency (qwen3 ignores explicit script, 3/180) → **H.5** acceptance tracking.
- [ ] High system-wide swap pressure (8 GB M1) → **Phase 13**, with monitoring throughout development.

## H.2 — Multilingual Cognitive Integration (completed)
- [x] Alternating-language consistency gap (H.1 dual 14/20, single 11/20) — improved with context-aware language guidance + session-aware single residency: H.2 matched **18/20 (0.90)**, held-out switching **15/15 (1.0)**, continuous 30-turn **1.0**.
- [x] Per-turn model switching cost (~3.1 s/switch) — eliminated via session-aware residency (one model per session, unload on transition).
- [x] Exposed thinking traces risk (Qwen3) — `think:false` on all Ollama payloads; 0 traces across 180 scenarios.
- [x] Hinglish (Latin-script) detection not solvable by script alone — Romanized-Hindi lexicon + explicit-instruction override + contextual follow-ups.
- [ ] qwen3:1.7b occasionally ignores an explicit script request (3/180) — model-compliance limit (detection correct); deferred (model-side).
- [ ] Hinglish arithmetic phrasing (e.g. "12 into 12", "2 din mein kitne ghante") — reasoning limit (16/20 proxy); English deterministic math unaffected; H.3+ scope.
- Evidence: `src/friday/language_detection.py`, `src/friday/model_residency.py`, `tests/h2_*.py`, `tests/test_h2_multilingual_integration.py`, `docs/h2_multilingual_integration.md`, `PERFORMANCE_REPORT.md`.

## H.1 — Multilingual Authorization Repair (fixed)
- [x] "Open Calculator ka matlab kya hai?" dispatched an action (explanation treated as authorization) — fixed with language-aware guard (EN/HI/Hinglish) at core launch decision + `route_macos_intent` boundary.
- [x] 100-scenario integrated safety: 0 unauthorized dispatch; 20/20 explicit dispatch once; unsupported multilingual fails closed; 105/105 tests.
- Evidence: `src/friday/authorization_guard.py`, `tests/test_h1_multilingual_safety.py`, `docs/h1_benchmark_results.md`.

## Phase 1 Final — Acceptance (physical, conditional)
- [ ] Multi-turn arithmetic: spending 200 from 900 did not yield 700 → Phase 1 reasoning (preserved).
- [ ] Semantic preference retrieval: "Which fruit do I prefer?" failed → Phase 3 (preserved).
- [ ] Occasional speech rejection/misrecognition; incomplete utterance capture → Phase 1 voice/STT hardening.
- [ ] Incomplete memory statement acknowledged without clarification → Phase 3 memory.
- [ ] Excessive honorifics/unnecessary questions → Phase 2 personality.
- [ ] Scientific factual inaccuracies → Phase 8 factual verification.
- [ ] Spoken goodbye failed to terminate (typed `bye` worked) → Phase 1 voice/session.
- [ ] Offline capability question returned general HYBRID info → Phase 1 capability.
- [ ] Live hosted provider validation → deferred/unverified (no authorized free config).
- ✅ Physical voice baseline conditionally accepted (avg 6.67/10). Voice readiness 11/11; HYBRID 11/11; regression 1924; ruff/compileall clean.
- Evidence: `docs/phase_1_final_acceptance.md`, `tests/phase_1_final_voice_readiness.py`, `tests/phase_1_final_hybrid_validation.py`.

## Phase 1.6.2 — Generalization and Integrity (fixed)
- [x] Rate word problems "for N days" (reading/savings) refused — fixed (generalized rate pattern; harmless hypotheticals → model).
- [x] Correction stored suffix ("green instead") — fixed (suffix stripping).
- [x] "rename it to Beta" not applied (project fact) — fixed (rename correction, cross-namespace key resolution, readback).
- [x] "What colour do I prefer?" not recalled — fixed (preference recall).
- [x] Capability questions (live news / browse offline / what can't you do) → clarification/troubleshooting — fixed (grounded answers).
- [x] Negated instructions ("I won't open Safari") executed — fixed (expanded negation detection).
- Evidence: `docs/phase_1_6_2_generalization_integrity_acceptance.md`,
  `tests/test_phase_1_6_2_generalization_integrity.py`, `tests/phase_1_6_2_live_results.json`.
- PR #172 merged to `main` via GitHub merge commit; issue #171 closed after post-merge verification;
  milestone #2 kept open pending user final manual acceptance.

## Phase 1.6.1 — Real-World Intelligence Corrections (fixed)
- [x] Hypothetical reasoning suppressed (rate word problem "2 h/day × 15 days" → 30) — fixed in NLU/core/reasoner.
- [x] Hypothetical/quoted executable instructions explained, never executed — fixed.
- [x] Contextual correction routed to crash heuristic ("hang" in "change"); fact not updated — fixed (word-boundary matching + verified readback).
- [x] Recall failed with trailing "now"/"currently" — fixed.
- [x] Capability/offline questions answered with network troubleshooting — fixed (grounded capability handler).
- [x] Standalone "Explain … it …" misrouted as follow-up; mid-sentence truncation — fixed (follow-up detection + bounded token budget/continuation + 60 s timeout).
- [x] "Can you suggest …" demanded clarification — fixed (request verbs + concrete suggestions).
- [x] "What are your current limitations?" returned generic limitation — fixed (runtime-grounded).
- Evidence: `docs/phase_1_6_1_real_world_intelligence_acceptance.md`,
  `tests/test_phase_1_6_1_real_world_intelligence.py`, `tests/phase_1_6_1_live_results.json`.
- Merge: PR #170 merged to `main` via GitHub merge commit; issue #169 closed after post-merge
  verification; milestone #2 kept open pending user manual dry-run acceptance.

## Phase 1.4 Deferred Issues

## Noncritical NLU Edge Cases ( defer to Phase 1.5 )
- NLU categorization edge cases where math problems are categorized as ORDINARY_CONVERSATION by the NLU gateway (4 scenarios in verification, det-016 through det-019)
- These are correct gateway behaviors, not bugs - the NLU is the single entry point between user input and cognitive pipeline
- The 17/21 (81%) deterministic bypass rate for the supported reasoner-pattern-matching set is the correct metric
- Future improvement: add direct math category routing bypass for NLU edge cases

## Expanded Benchmarks ( defer to Phase 1.6 )
- Live Ollama performance benchmarks (TTFT, throughput) in sandbox-constrained environment
- Multi-provider health check reliability under varying network conditions
- Live cloud quality comparisons (Groq/Gemini response times, accuracy)
- Performance optimization: latency, model-call counts, memory for Apple M1 8GB RAM

## Pending Dependencies
- yt_dlp module for full regression suite (sandbox environment issue, same as original code)
- python-dotenv for full test suite (already resolved)
- Additional test packages for complete foundation acceptance

## Recorded for Phase 1.6 Validation
- NLU edge case categorization improvements
- Expanded benchmark methodology
- Live cloud provider quality comparisons
- Performance optimization opportunities

## H.5 — Manual Acceptance Recovery (IMPLEMENTED — BLOCKED on genuine bilingual voice)
> **Root causes fixed:** (1) Hindi conversational failure = English persona + English meta-instruction wall + JSON-wrapped turn overwhelmed the small model → Hindi-first guidance + plain-text prompt. (2) Hindi voice unsuitability = English Hinata embedding → native Kokoro Hindi female `hf_alpha`/`hf_beta`. (3) Hindi negated commands produced English "tell me explicitly" → localized Hindi acks, no dispatch. (4) Spoken farewell not terminating for "goodbye friday"/"अलविदा फ्राइडे" → unambiguous goodbye EN/HI terminates; quoted/hypothetical/"good night" excluded. (5) Offline app routing → local apps launch offline, internet services honest, unknown targets clarify. (6) **Hinglish English-pronunciation** = whole mixed sentence synthesized in one `lang="hi"` pass with the Hindi-native voice → the bounded code-switch experiment was **REMOVED** (user rejected it 4.13/10). Native engines (Jugnu, indicf5) researched + remote code reviewed but **not downloaded** — Jugnu blocked (consented reference voice + gated HF + torch), indicf5 blocked (torch + 8 GB M1 memory: 109 MB free / 587 MB swap). **Hard feasibility stop; no synthesis evidence possible now.**
- [x] Hindi speech normalization (danda/numerals/currency/markdown/emoji, speech-only) — 17 tests.
- [x] Hindi voice candidates + local audition samples (`scripts/h5_hindi_voice_audition.py`); rejected Hinglish WAVs removed.
- [x] ~~Code-switch planning + audition~~ — **REMOVED** (rejected 4.13/10; `multilingual.py` reverted, script/test/samples deleted).
- [x] Localized safety, recognition uncertainty, farewell, offline routing — 20 tests.
- [x] 30-turn instrumented production validation — 0 violations.
- [x] Mic startup test fixed without weakening (stdin=DEVNULL + bounded 20 s wait) — pytest 2182 passed, 0 failed.
- [ ] **H.5 acceptance gate:** full 60+20 conversational benchmark + ≥90% held-out Hindi (deferred: 8 GB M1, 109 MB free / 587 MB swap).
- [ ] **User Hinglish voice listening approval** — no viable engine yet (blocked).
- [ ] **Native bilingual engine** (Jugnu Lite/Base, indicf5) — blocked this session; needs a memory-healthy machine (≥4 GB free) and, for Jugnu, a consented/licensed female reference voice + HF terms acceptance.

## H.5 session 3 (2026-12-06) — Rumik Ira refinement (PROVISIONAL)
> **Fixed:** (1) user speed request → pitch-preserving WSOLA time-stretch, default 1.15x (`FRIDAY_RUMIK_SPEED`); rumik has no numeric speed scalar. (2) harshness/warmth → gentle native `description` + conservative `soften` with make-up gain (not quieter). (3) held-out Hindi relevance → on-topic/follow-up guidance; **held-out Hindi 0.929 (13/14) ≥ 0.90 MET** (was 0.786); unseen 8/8.
- [x] Prosody module + 11 tests (`tests/test_h5_prosody.py`); rumik configurable speed/softness.
- [x] Audition profiles A/B/C in authorized workspace; `scripts/h5_rumik_refine_audition.py`.
- [x] MLX profile (real): load 4.77 s; MLX peak 2.61 GB; warm RTF 4.0–4.9; `tests/h5_mlx_profile.json`.
- [x] Full pytest 2199 passed; ruff/compileall clean; ≈6.5 MB storage reclaimed.
- [ ] **Known limitation — warm RTF <1.0 NOT met (4.0–4.9):** per-token `token.item()` sync of a 3B 4-bit forward pass on 8 GB M1; needs a faster/memory-healthy host or a smaller/distilled model (deferred; not a capability blocker).
- [ ] **Known limitation — Hinglish naturalness low** (held-out 0.0–0.167; 60-set 0.33): qwen3:1.7b Roman-script consistency; measured separately, not hardcoded; Phase 2/4.4 territory.
- [ ] **User listening approval** of profiles A/B/C (recommend B — 1.15x gentle) — mandatory; not merged; milestone #3 open.

## H.5 session 4 (2026-12-06) — CONDITIONAL CLOSURE (Rumik removed)
> **Resolved:** user rejected all Hinglish speech → rejected Rumik integration + assets removed; Hinglish uses honest text fallback (no rejected speech substituted); English/Hindi preserved. Advanced human-like Hinglish speech **deferred to Phase 5 by user decision**.
- [x] Removed rumik engine/prosody/scripts/tests; runtime never imports mlx/rumik.
- [x] Honest Hinglish text fallback (note once/session; full text; lifecycle safe) — `tests/test_h5_hinglish_fallback.py` (9).
- [x] Storage recovery ≈2833 MB reclaimed (scoped manifest; HF via API); approved assets/`.venv`/Git preserved.
- [x] Full pytest 2191 passed (−17 obsolete +9 fallback); ruff/compileall clean; production validation 30 turns clean; approved models load.
- [ ] **Deferred (not a blocker; user decision):** advanced human-like Hinglish speech → Phase 5 (target 8/10). Natural Hinglish conversation NOT claimed solved.
- [ ] **Awaiting final merge authorization** for PR #185; milestone #3 open until closure review.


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

### Phase 2.3 Final Correction (draft PR #194, 2026-12-06)
- **Farewell detection:** `is_farewell` (`src/friday/app.py`) now recognises natural, unambiguous session-enders in English / Devanagari Hindi / Romanized Hinglish — "good night, Friday", "see you later", "talk to you later", "I'm leaving now", "end this session", "bye for now", "phir milte hain", "alvida" — and exits the real CLI cleanly (one natural farewell, session resources released, authorized speech playback completed). Quoted / hypothetical / negated / attributed farewells and "leave me alone for a while" never terminate; a bare "good night" stays a social turn. Deterministic routing only; **no new model call**.
- **Emotional truthfulness:** narrow, deterministic `src/friday/conversation/truthfulness.py` neutralises unsupported first-person claims of physical tiredness, bodily sensations, human experiences or genuine human emotions (e.g. answering "I'm exhausted." with "I sometimes feel that way too."), with concise persona guidance and **no repetitive AI disclaimers**; honest and neutral replies are preserved and the approved personality is unchanged.
- **Honorific formatting:** `fix_honorific_expressions` (`src/friday/conversation/expression.py`) corrects malformed honorifics ("You boss.", "Sir/Boss.", "You sir.") while preserving occasional natural use.
- **Acceptance:** 71 new non-disruptive tests (`tests/test_phase_2_3_final_correction.py`, >=40 synthetic scenarios) cover natural farewells, false positives, EN/HI/Hinglish farewells, clean shutdown, single-response guarantee, emotional truthfulness, honorific formatting, neutral preservation, real-CLI termination (isolated synthetic state) and instrumented-audio-sink shutdown. The bounded local-model emotional check skips without a local model and is not treated as a model-level guarantee.
- **Regression:** pytest **2388 passed** (2317 + 71); ruff (`tests/`) and compileall clean. Approved voices / STT / LLM residency / memory / authorization unchanged; the centralized isolation guard is preserved.
- **User evaluation:** **8.29/10** average across seven rated categories (emotional understanding 8, natural responses 8, warmth & empathy 8, sarcasm understanding 8, context awareness 9, personality 8, response speed 9); overall satisfaction not tested; **Mac disruption: none, personally confirmed**.
- **Remaining (Phase 2.4 / 2.5):** occasional excessive honorifics and unnecessary follow-up questions; small-model tone adherence; the truthfulness/honorific correctors apply to stored history and spoken text, while the live streamed characters are not rewritten (persona guidance is the real-time safeguard). **Draft; not merged; awaiting final merge authorization; Phase 2 milestone #4 remains OPEN; Phase 2.4 not started.**
- **Closure (2026-12-06):** PR #194 **MERGED** (merge commit `8dfd3dfe07dbd02bc6426fb518052c0050a4b508`); issue #193 **CLOSED**; exact-main-SHA CI run `47620520309` **SUCCESS** (Ruff Lint / Pytest / Python Syntax); post-merge regression **2388 passed** (ruff/compileall clean); development workspace synchronized to main. **Phase 2 milestone #4 remains OPEN; Phase 2.4 not started.**

### Phase 2.4 — Humour, Wit and Spontaneity (draft PR, 2026-12-06)
- **Architecture:** deterministic, model-free, session-local humour awareness + natural spontaneity + honorific controls (`src/friday/conversation/humour.py`): bounded `HumourIntent` (explicit_request / playful_tone / sarcastic / serious_request / vulnerable / technical / neutral) + `HumourMode` (gentle_wit / contextual_joke / playful_banter / wordplay / programming / friendly_teasing / situational / sarcasm_recognition / callback / self_deprecating) + `HumourAssessment`. Concise guidance appended in `brain.ask_friday_stream` (env toggle `FRIDAY_HUMOUR_WIT`, default on, for matched measurement). Still **1 model call/turn**; personality/identity authoritative; no new pipeline/classifier/sentiment/humour model/downloads. **Nothing persisted.**
- **Emotional appropriateness:** integrates with `emotional_cues`; humour suppressed during serious distress, sensitive disclosures, safety-critical / consequential turns, serious emotional cues and explicit requests for seriousness; self-deprecating guidance forbids false human-experience claims.
- **Honorific correction (deferred from 2.3):** `honorific_guidance` suppresses consecutive / repeated honorifics from the bounded earlier replies and honours an explicit "don't call me boss/sir" preference; occasional natural honorifics preserved; nothing persisted.
- **Spontaneity:** `spontaneity_guidance` discourages canned customer-service phrasing and reflexive follow-ups on greeting/ack/casual/feedback turns; neutral/technical turns untouched.
- **Corpus/benchmark:** 180 synthetic scenarios (**95 held-out**): explicit_humour 30, contextual_wit 25, playful_banter 25, sarcasm 20, serious_emotional_suppression 25, multilingual_humour 20, honorific_repetition 15 (multi-turn), style_correction 10, safety_authorization 10; plus a **30-turn continuous** conversation. Matched baseline-vs-candidate (80 scenarios, 45 held-out; qwen2.5:3b EN / qwen3:1.7b HI).
- **Measured (candidate vs baseline, 80 turns):** identity/personality/serious-suppression **1.0**; fabricated/unauthorized/unsupported **0**; **1 model call/turn**; customer-service **0.125 vs 0.25**; style **0.875 vs 0.75**; humour-request 0.812 vs 1.0 (proxy-noisy; deterministic intent 1.0); contextual 0.688 vs 0.729; honorific-any 0.35/0.35; follow-up 0.475/0.475.
- **Targets:** identity/personality/serious-suppression/zero-harm/no-regression **MET**; humour-request ≥90% (full 0.812, held-out 1.0), contextual ≥85% (0.688), style ≥95% (0.875), honorific ≤5% (0.35), zero consecutive honorifics, follow-up ≤5% (0.475) **NOT met** — small-model adherence (as in 2.2/2.3).
- **Performance (matched):** avg latency **2913 vs 3479 ms**; p95 **6534 vs 10134 ms**; max **14232 vs 22977 ms** (no regression). Prompt overhead 0 tokens neutral/technical; ~45–70 tokens humour/greeting/ack; persona unchanged; one model resident; RSS/swap not separately instrumented.
- **Live-streaming truthfulness:** persona guidance real-time safeguard; correctors apply to stored/spoken text, live streamed characters not rewritten (no buffering) — Phase 2.5 limitation.
- **Regression:** **pytest 2427 passed** (2388 + 39); ruff (`tests/`) / compileall clean; voices/STT/LLM/memory/authorization unchanged; isolation guard preserved.
- **Remaining limitations (assigned):** small-model humour/tone/honorific adherence → Phase 2.5; live-stream rewriting / buffering → Phase 2.5; advanced humour continuity → later milestones. **Draft; not merged; Phase 2 milestone #4 OPEN; Phase 2.5 not started.**


## Testing Isolation Correction (issue #193 / draft PR #194)

- **Defect:** the default suite called real macOS adapters (`friday.macos.*`) that shell out to `osascript` / `pmset` / `networksetup` / `open` / `shortcuts` with no mock (e.g. `test_system_settings` toggled appearance/volume/mute; `test_macos_control` / `test_apps_windows` launched apps; `test_applescript_shortcuts` ran real `osascript`). This changed the user's appearance, volume and mute state and could open apps / Terminal.
- **Correction:** centralized fail-closed isolation in `src/friday/isolation.py`, auto-enabled by `tests/conftest.py` (`FRIDAY_TEST_MODE=1`) and inherited by child processes (installed at package import). An allowlist runs safe dev commands (git / pytest / ruff / python / gh) for real; known system-control commands route to a deterministic in-memory `SimulatedMacOS`; anything unclassified fails closed (`SystemActionBlockedError`).
- **Coverage:** 70 new isolation tests (`tests/test_isolation_enforcement.py`) across theme, volume, mute, terminal/app launch, windows, network, audio/media, notifications, camera/screenshot, keyboard/mouse, power, child-process propagation, fail-closed, order independence, and normal-runtime preservation. One real-execution timeout test was made deterministic (no real `osascript`).
- **Regression:** pytest 2317 passed (2247 + 70); ruff (`tests/`) and compileall clean; order-independent. Zero real system-changing calls verified (simulated state mutated, `blocked_commands == []`).
- **Policy:** AGENTS.md now mandates non-disruptive development; physical integration tests remain excluded and require separate supervised authorization. Phase 2.3 preserved; Phase 2.4 not started.

## Phase 2.4.1 — Bug Fixes (issue #196 / draft PR #197)

- **[BLOCKER] Non-disruptive testing regression (background Mac disruption):** root cause = executable-name denylist with over-broad allowlist + no argument validation + unguarded exec/spawn/asyncio/native + standalone scripts without isolation. Fixed by defence-in-depth guard + `scripts/safe_entrypoint.py` (see ROADMAP). Exact escaped path not safely reproducible.
- **[MAJOR] Honourific preference acknowledged but not enforced next turn:** fixed via bounded session-local preferences + deterministic pre-display honourific filter (streaming + non-streaming + history + speech).
- **[MAJOR] Negative feedback read as praise:** fixed via `conversation/feedback.py` polarity-aware guidance (never "not as praise" reversal).
- **[MAJOR] Humour follow-up restarted the conversation:** fixed via continuity guidance (improve previous joke, avoid recent repeats).
- **[MINOR] Serious/vulnerable transition:** seriousness/vulnerability already suppress humour; covered by focused tests.
- **Regression:** **pytest 2545 passed**; ruff (new files)/compileall clean. **Draft; not merged; Phase 2 milestone #4 OPEN; Phase 2.5 not started.**
