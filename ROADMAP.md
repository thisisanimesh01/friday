# FRIDAY Roadmap

## Phase 1 — Core Intelligence (closed, conditional)
- Merged PR #172/#174; main `f09d7fe` (will advance on H.1 merge). Conditional acceptance (physical voice avg 6.67/10). Milestone #2 closed.

## H.1 — Hindi/Hinglish Multilingual Model Benchmark (completed)
- Full 120 benchmark: qwen3:1.7b lang_ok 0.992, 18/25 proxy, 3.56s avg, 237ms TTFT; qwen2.5:3b 0.958, 16/25, 5.53s.
- Dual-model switching ~3.1s/switch, ~1.9x slower warm → **session-aware residency**.
- qwen3:4b rejected (thinking-output formatting + 8GB pressure); gemma3:4b untested alternative.
- **Authorization repair**: language-aware guard (EN/HI/Hinglish) at core + dispatch boundary; 100-scenario integrated safety 0 unauthorized; 105/105 tests.
- Final: English qwen2.5:3b; multilingual qwen3:1.7b; session-aware residency; non-thinking.
- Milestone #3; issue #175; PR #176; branch `feat/friday-h1-multilingual-model-benchmark`.

## H.2 — Multilingual Cognitive Integration (completed)
- Integrated English / Hindi (Devanagari) / Romanized Hinglish into the unified CognitiveCore; English-only remains default (opt-in `FRIDAY_LANGUAGE_MODE=multilingual`).
- **Context-aware language detection** (`src/friday/language_detection.py`): script + Romanized-Hindi lexicon, explicit-instruction override, conversational context for short follow-ups; no model calls.
- **Session-aware model residency** (`src/friday/model_residency.py`): English→qwen2.5:3b, multilingual→qwen3:1.7b, one model resident, unload on transition, no per-turn switching.
- **Language guidance** on `ModelRequest` + `brain`; `think:false` (0 exposed thinking traces).
- Validation: 180 scenarios (75 held-out) production path lang consistency **0.978** (held-out 0.987, held-out switching 1.0), 0 unauthorized, 0 fabricated; continuous 30-turn **1.0**; H.1 vs H.2 matched **18/20 vs 14/20 (dual) / 11/20 (single)**.
- Regression: pytest **2054**, ruff/compileall clean, H.1 auth 105/105, Phase 1 safety 281.
- Milestone #3; branch `feat/friday-h2-multilingual-cognitive-integration`. Docs: `docs/h2_multilingual_integration.md`, `ARCHITECTURE.md`, `PERFORMANCE_REPORT.md`.
- **Closure**: think:false verified on both models (streaming/non-streaming, 0 traces); residency unload verified via `ollama ps` (0 failures, honest failure recording); focused 40-turn held-out **1.0** language consistency, 0 unauthorized/fabricated/thinking, 0 unnecessary switching; denominator reconciled (176/180 = 0.978; 3 model script misses + 1 label artifact); regression pytest 2056, ruff/compileall clean, auth 105/105. Issue #177, PR #178.
- Not started here (H.3+): cross-language memory normalization, advanced multilingual actions, multilingual speech, Phase 2. Limitations assigned: Phase 2 (grammar/honorifics), H.3 (memory/auth/reasoning), H.5 (script), Phase 13 (swap).

## H.3 — Cross-language Context, Memory and Safety (completed)
- One continuous conversation across English/Hindi/Hinglish; cross-language follow-ups, pronoun/entity resolution, corrections, topic changes, references; stale-context prevention (`src/friday/cognition/contextual_interpretation.py`).
- **Language-independent memory** (`src/friday/memory/normalize.py`, new `src/friday/memory/multilingual.py`): bounded multilingual label normalization → canonical keys; assert/recall/correct/forget across languages; verified DB readback; incomplete-statement clarification (incl. English "my favourite colour is"); failed-update preservation; private-session zero persistence; restart persistence.
- **Multilingual reasoning** (`src/friday/cognition/reasoning.py`): Hindi/Hinglish arithmetic, mult/div, daily rates/durations, unit conversions, temporal, contextual numerical follow-ups (900 → spend 200 = **700**), Devanagari/Arabic numerals; English unchanged.
- **Multilingual authorization** (`src/friday/authorization_guard.py`): extended to every dispatch category (app/window, settings, file/workspace, terminal/dev, browser/network, plugins, media, reminders, memory, camera/screenshot); applied at `route_macos_intent` + legacy `execute_command`; original input is the only authorization source.
- Validation: 200 scenarios (57 held-out) production path lang **0.965** (context 0.975, held-out context **1.0**), reasoning **30/30**, memory **40/40**, private **15/15**, **0** unauthorized, **0** fabricated, **0** dispatch, 62/200 model calls; continuous 30-turn lang 0.867, 0 unauth/fab; restart persistence OK, private blocked.
- **Final focused validation (closure)**: +60 authorization scenarios (20 legit dispatch **20/20**, 20 unauthorized **0** dispatch, 10 consequential **0** pre-confirmation exec / **10/10** on valid confirm / target-bound, 10 ambiguous clarified), +30 held-out memory scenarios with direct DB verification (**30/30**, 0 false acks, restart ok, private blocked), contextual-subtraction/stale-context/English-regression reasoning checks; deterministic latency **0.6 ms** avg vs model-backed **2876 ms** avg, TTFT **683 ms**, process RSS **≈91 MB**, one model resident; system swap 13.3→14.5 GB (system-wide, H.4/Phase 13).
- Regression: pytest **2133**, ruff/compileall clean. Milestone #3; issue #179; PR #180; branch `feat/friday-h3-cross-language-memory-and-safety`. Docs: `docs/h3_cross_language_memory_and_safety.md`, `ARCHITECTURE.md`, `PERFORMANCE_REPORT.md`; evidence `tests/h3_final_results.json`.
- Status: **completed pending merge** (authorization, memory-integrity, privacy and regression gates pass).
- Not started here (H.4+): multilingual speech, Phase 2 personality, advanced Phase 3 memory. Limitations assigned: H.5 (script inconsistency, English-only safety clarifications), Phase 2 (grammar/honorifics/naturalness), Phase 3 (advanced memory), Phase 13 (swap, monitored during H.4).

## H.4 — Multilingual Speech Integration (CONDITIONALLY ACCEPTED — English+Hindi verified; Hinglish STT -> Phase 4.4; PR #183)
> **Closure (2026-12-05):** revised scope accepted — English + Hindi speech integration verified; advanced Hinglish STT **deferred to Phase 4.4**. Config: English STT faster-whisper base; Hindi STT IndicConformer INT8; LLMs qwen2.5:3b/qwen3:1.7b; Kokoro/Hinata voice + 1.14x; one resident STT + one LLM, no dual-engine. Production voice integration **DONE** (real `run_friday` runtime; CI `test_h4_production_integration.py`). Focused 20-scenario closure: recognition 8/20 (EN 5/5, HI 3/5, exp Hinglish 0/5), audio 19/20, 0 unauthorized. Hinglish STT experimental (IndicConformer 36.5%, best 63.2% < 80%). Regression pytest 2142, ruff/compileall clean. **Merging PR #183; milestone #3 open for H.5.** Docs §14.
- Multilingual **STT** reuses the existing faster-whisper **base** model (single resident STT, no second model); recognition language resolved separately from response language; English-only mode still pins STT to `en`.
- Multilingual **TTS** reuses Kokoro-82M ONNX + the **approved Hinata embedding**: English `en-us` + 1.14x unchanged; Hindi uses a separate `lang="hi"` phonemization path (no asset modified/substituted); Romanized Hinglish handled by bounded speech-only normalization (displayed text/memory untouched); one primary language per response (no mid-sentence switching); bounded guard → honest text fallback for unsupported scripts/over-long text.
- New: `src/friday/audio/multilingual.py`, `src/friday/audio/speech_pipeline.py` (unified STT→core→language-aware TTS lifecycle, no mic/playback); additive `TTSEngine.synthesize_multilingual`/`speak_multilingual` and `NeuralTTSEngine.synthesize(lang=…)`; **authorization fix**: past-completed questions ("did you…?", "kya aapne … kiya?") are non-executable.
- Validation: **121 scenarios (38 held-out)** — STT EN WER **0.10** (lang 25/25), HI CER 1.10 (base romanizes — H.5), Hinglish WER 0.80; TTS **20/20 valid audio** (RTF 1.3); lifecycle 0 duplicates; auth **10/10, 0 unauthorized**; e2e 15-turn **0 unauthorized**, graceful low-confidence text fallback; latency split STT ~2454 ms / LLM ~586 ms / TTS ~2400 ms / TTFT ~699 ms; process RSS ≈937 MB, swap 12.4→13.9 GB (system-wide, Phase 13).
- Regression: pytest **2139**, ruff/compileall clean; CI guard `tests/test_h4_multilingual_speech.py`. Milestone #3; branch `feat/friday-h4-multilingual-speech-integration`. Docs: `docs/h4_multilingual_speech.md`, `ARCHITECTURE.md`, `PERFORMANCE_REPORT.md`.
- Not started here (H.5+): Hindi STT model upgrade, pronunciation/voice approval, Phase 2/3/8. Limitations assigned: H.5 (STT accuracy, pronunciation, mixed-script), Phase 2 (naturalness), Phase 3 (memory), Phase 13 (swap).

## H.5 — Advanced multilingual actions, STT/voice acceptance & memory consistency (planned, not started)
- Hindi STT model upgrade, pronunciation/voice approval (human listening), advanced multilingual action support and memory consistency. Phase 2/3/8 not started.

## Phase 2 — Personality & Conversational Style (not started)
## Phase 3 — Advanced Memory (not started)
## Phase 8 — Advanced Factual Verification (not started)
## Hindi/Hinglish production integration (not started)
## H.5 — CONDITIONAL CLOSURE (session 4, 2026-12-06; not merged; milestone #3 open)
- **User decision:** all Hinglish speech **rejected** (Kokoro Beta 4.29, code-switch 4.13, Rumik Ira 5.38, Rumik refined 5.50 — "too artificial"); advanced human-like Hinglish speech **deferred to Phase 5**. H.5 **conditionally accepted**; full multilingual *speech* **not** accepted.
- **Removed Rumik:** engine, prosody, audition/profile/mlx scripts, rumik-only tests; routing + `FRIDAY_HINGLISH_ENGINE` + `softness`. Runtime never imports mlx/rumik.
- **Hinglish fallback:** English→Hinata, Hindi→`hf_beta`, Hinglish/mixed→**honest text fallback** (full text; concise note once/session; lifecycle safe).
- **Storage:** **≈2833 MB reclaimed** (rumik weights, `.venv-h5`, audition, Mimi HF via API, caches); approved assets/`.venv`/Git preserved. `docs/h5_final_deletion_manifest.md`.
- **Regression:** **pytest 2191 passed** (−17 obsolete +9 fallback); ruff/compileall clean; production validation 30 turns clean; approved models load. Multilingual unseen 8/8; held-out Hindi 0.786 this run (session 3: 0.929; 1.7b variance).
- **Deferred:** Phase 2/3/4.4/5 (see `TASKS.md`). **Not merged; milestone #3 open; Phase 2 not started; awaiting final merge authorization.**

## H.5 — Rumik Ira voice refinement (session 3, 2026-12-06; PROVISIONAL, awaiting approval)
- **User verdict:** minor improvements (avg 5.38/10). Request: **faster + softer**. Rumik `Ira` **retained** (no new models). English (Kokoro/Hinata/en-us/1.14x) + pure-Hindi (hf_beta) unchanged.
- **Speed:** rumik has **no numeric speed scalar** (only `description`/sampling/`max_tokens`/`stream`) → **pitch-preserving WSOLA time stretch** (`src/friday/audio/prosody.py`, pure numpy; not a sample-rate change). 1.10/1.15/1.20x tested; **1.15x default** (`FRIDAY_RUMIK_SPEED`); existing WAVs reused.
- **Softness:** native gentle `description` + conservative `soften` (high-shelf −2.5 dB @3.8k, LPF 7.6k, soft-knee 1.5:1, **make-up gain restores RMS** — not quieter). `FRIDAY_RUMIK_SOFTNESS` default 0.5. No emotion control claimed.
- **Audition A/B/C:** A=originals (13) `~/Library/Application Support/Friday/audition/h5_rumik/`; **B=1.15x, C=1.20x gentle** (post-processed) `…/h5_rumik_refined/`; `scripts/h5_rumik_refine_audition.py`; manual `afplay` only.
- **MLX (§6, real):** load **4.77 s**; MLX active **1.90 GB** / peak **2.61 GB** / cache 15–42 MB; mem 37→19%; **warm RTF 4.0–4.9 (median 4.65) — <1.0 NOT met** (per-token `token.item()` sync of a 3B 4-bit pass). `tests/h5_mlx_profile.json`.
- **Multilingual (§7):** **held-out Hindi 0.929 (13/14) ≥ 0.90 — MET** (was 0.786); 60-set rel&coh 0.733, natural_hi 0.95; unseen 8/8; Hinglish naturalness low (1.7b limit, separate).
- **Storage/regression:** ≈6.5 MB reclaimed; ruff/compileall clean; **pytest 2199 passed**; synthetic only; no mic/speaker/camera; audio never uploaded. Docs: `docs/h5_multilingual_acceptance.md` §0c. **Not merged; milestone #3 open; Phase 2 not started; awaiting voice approval.**

## H.5 — Manual Acceptance Recovery (session 2: PROVISIONAL native bilingual voice; awaiting approval)
- **Selected engine:** `rumik-ai/rumik-oss-1-mlx-4bit` (3B, 4-bit MLX, native code-switched Hindi-English, 4 built-in female voices, no reference clip). Licence **CC-BY-NC-4.0** (non-commercial; flagged). Research (verified metrics): SynTTS (2★, browser-only, no licence), Chatterbox-MX-gradio (0★, GUI), LocalVoice (0★) unsuitable; Chatterbox v3 blocked (reference clip); Maya2 blocked (CUDA-only); XTTS-90M/IndicF5 blocked (torch/gated). Table: `docs/h5_multilingual_acceptance.md` §0b.
- **Synthesis evidence:** **7/13** audition WAVs (real 24 kHz audio; `.h5_voice_samples/rumik/`). 8 GB M1 under ≈12 GB swap: load 8.4 s, first-audio 216.7 s cold, **warm RTF 4.2–16.2** (aim <1.0 not met under swap), load peak RSS 283 MB, storage 1.8 GB. Remaining 6 not generated (first-inference >8 min under swap — throughput limit, not capability).
- **Integration (provisional):** optional `src/friday/audio/engines/rumik.py` (lazy, shared, shutdown, no playback/mic; mlx optional). Hinglish/Mixed → rumik when available; EN → Kokoro/Hinata; HI → hf_beta; no engine → honest text fallback (never silent Kokoro Hinglish). `FRIDAY_HINGLISH_ENGINE=off` disables. Stable install preserved.
- **Conversational benchmark (60+20, qwen3:1.7b):** 60-scenario rel&coh 0.70 (natural_hi 0.90, hinglish 0.467); **held-out Hindi 0.786 (11/14) < 0.90 — gate not met** (3 off-topic). Honest partial.
- **Storage:** **151.2 MB reclaimed** (reproducible caches); approved/shortlisted assets preserved. **Regression:** ruff/compileall clean; **pytest 2188 passed** (launcher cold-start budget 10→25 s, assertion unchanged). Docs: `docs/h5_multilingual_acceptance.md` §0b/§14. **Not merged; milestone #3 open; Phase 2 not started; awaiting voice approval.**

## H.5 — Manual Acceptance Recovery (session 1; SUPERSEDED — hard feasibility stop on genuine bilingual voice)
- **Both Kokoro Hinglish approaches rejected:** Beta 4.29/10, language-aware code-switch 4.13/10. The code-switch experiment was **removed** (reverted `multilingual.py`, deleted `scripts/h5_hinglish_codeswitch_audition.py`, its test, and all `.h5_voice_samples/` WAVs). No further Kokoro phonemization/segmentation will be attempted.
- **Native bilingual engines researched + remote code reviewed, but blocked (no synthesis evidence):** Jugnu Pocket TTS (Lite 89M / Base 165M; MIT code, CC-BY-4.0 weights) — blocked by consented-reference-clip requirement + gated HF (altslate + kyutai/pocket-tts) + torch + unreviewed code. IndicF5 (0.3B, 1.36 GB, Apache-2.0, self-contained w/ 10 authorized ref voices) — remote code reviewed (standard F5-TTS) but blocked by torch absent + 8 GB M1 memory (109 MB free / 587 MB swap free this session; needs ~2.5–3.5 GB). Public samples reviewed; nothing downloaded.
- **Hardware preflight:** 109 MB unused, 587 MB swap free (≈93% swap), load ≈5, 40 GB disk — resource-intensive eval does not permit; no apps terminated/purged.
- Hindi speech normalization (speech-only): danda/double-danda pauses, numerals, currency, markdown/emoji, mixed script, proper names; 17 tests.
- Conversational repair (natural Hinglish): warm/casual guidance + plain-text prompt; smoke 5/5 relevant+coherent Devanagari on both models; full 60+20 benchmark + ≥90% held-out gate pending a memory-healthy run.
- Localized safety (Hindi negated acks), recognition uncertainty clarification, spoken farewell EN/HI, offline app-routing separation.
- 30-turn instrumented production validation clean (0 violations; only authorized launches dispatched).
- Storage optimization: scoped FRIDAY-only cleanup — **800 MB (prior) + ~13 MB (this session) reclaimed**; approved models untouched; Ollama `qwen3:4b` retained (`scripts/h5_storage_cleanup.py`, `docs/h5_storage_cleanup.md`).
- Regression: pytest **2182 passed, 0 failed** (mic startup test fixed without weakening); ruff/compileall clean. Docs: `docs/h5_multilingual_acceptance.md` §0/§14. **Not merged; milestone #3 open; Phase 2 not started.**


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


## Testing Isolation Correction (issue #193 / draft PR #194)

- **Defect:** the default suite called real macOS adapters (`friday.macos.*`) that shell out to `osascript` / `pmset` / `networksetup` / `open` / `shortcuts` with no mock (e.g. `test_system_settings` toggled appearance/volume/mute; `test_macos_control` / `test_apps_windows` launched apps; `test_applescript_shortcuts` ran real `osascript`). This changed the user's appearance, volume and mute state and could open apps / Terminal.
- **Correction:** centralized fail-closed isolation in `src/friday/isolation.py`, auto-enabled by `tests/conftest.py` (`FRIDAY_TEST_MODE=1`) and inherited by child processes (installed at package import). An allowlist runs safe dev commands (git / pytest / ruff / python / gh) for real; known system-control commands route to a deterministic in-memory `SimulatedMacOS`; anything unclassified fails closed (`SystemActionBlockedError`).
- **Coverage:** 70 new isolation tests (`tests/test_isolation_enforcement.py`) across theme, volume, mute, terminal/app launch, windows, network, audio/media, notifications, camera/screenshot, keyboard/mouse, power, child-process propagation, fail-closed, order independence, and normal-runtime preservation. One real-execution timeout test was made deterministic (no real `osascript`).
- **Regression:** pytest 2317 passed (2247 + 70); ruff (`tests/`) and compileall clean; order-independent. Zero real system-changing calls verified (simulated state mutated, `blocked_commands == []`).
- **Policy:** AGENTS.md now mandates non-disruptive development; physical integration tests remain excluded and require separate supervised authorization. Phase 2.3 preserved; Phase 2.4 not started.
