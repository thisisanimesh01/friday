# FRIDAY Architecture

FRIDAY is a local-first personal assistant (Apple M1, 8 GB) with a unified
cognitive core, deterministic reasoning, an independent authorization guard, and
optional local Ollama conversational models. Online/hybrid modes may use
authorized cloud providers; private/offline modes stay local.

## Layered overview

```
Entry points (text / voice)         src/friday/cli.py, src/friday/app.py
        │  build SessionContext, call core, apply TurnEffects, execute
        ▼
Unified CognitiveCore               src/friday/cognition/core.py
  process_turn(user_input, session) -> TurnOutcome (RESPOND | MODEL | EXIT)
  ├─ deterministic guards (privacy, confirmation, memory, session control)
  ├─ NLU pre-pass                   cognition/nlu.py
  ├─ bounded reasoning              cognition/reasoning.py
  ├─ unified model selection        cognition/model_selector.py
  ├─ language detection (H.2)       src/friday/language_detection.py
  └─ authorization guard (H.1)      src/friday/authorization_guard.py
        │  TurnKind.MODEL -> one ModelRequest(prompt, local_context, language)
        ▼
Model invocation                    src/friday/brain.py  ask_friday_stream(...)
  ├─ session model (H.2)            src/friday/model_residency.py
  ├─ personality system prompt      src/friday/personality/prompts.py
  ├─ language/script guidance (H.2) brain._language_guidance
  └─ Ollama /api/chat (think:false, bounded num_ctx/num_predict)
```

## Key invariants
- **Single authoritative decision per turn.** The core owns the decision; the
  entry point owns execution (display, streaming, speaking, persistence). This
  guarantees exactly-once execution and no duplicate routing.
- **Deterministic-first.** Math, unit/time conversion, calendar and logic are
  answered with 0 model calls where safe.
- **Fail-closed authorization.** Merely mentioning an action is not authorization;
  explanations, translations, quoted/negated/hypothetical/ambiguous and mixed
  language requests never dispatch (H.1 guard, enforced at the core launch decision
  and the `route_macos_intent` boundary). Model output never authorizes.
- **Privacy & memory boundaries.** Protected-location references are blocked before
  any model call; sensitive input is never persisted; memory is bounded.
- **Honest runtime reporting.** Capability/connectivity answers are derived from
  live runtime state; the model never claims tool use without a real result.

## Session-aware model residency (H.2)
The conversational model is fixed per session from the language mode:
English-only sessions keep **qwen2.5:3b**; multilingual sessions keep
**qwen3:1.7b**. A different model is unloaded before a transition so only one is
resident at a time. No per-turn switching. Unloads are **verified, not assumed**:
`model_residency._unload` checks the `ollama stop` exit status and confirms the
model is gone via `ollama ps`, recording success/failure honestly on the snapshot
so capability reporting never claims an unload that did not happen. Only the named
model is stopped; unrelated Ollama workloads are never touched.

## Language understanding (H.2)
`language_detection.detect_language(text, history)` returns a bounded
`LanguageDetection` (language, script, explicit, confidence, reason). It combines
script ratios with a Romanized-Hindi lexicon, honours explicit language
instructions, and uses conversational context for short follow-ups. It is
deterministic and side-effect free and runs as a pre-pass inside the core.

## Operating modes
`offline` (default), `online`, `hybrid`, `private`. External networking and cloud
fallback are gated by mode; private sessions block external networking.

## H.3 — Cross-language context, memory and safety
- **Cross-language context** (`cognition/contextual_interpretation.py`): the
  bounded context selector recognises follow-ups, pronoun/entity references,
  corrections and topic changes in English, Hindi (Devanagari) and Romanized
  Hinglish. Only the immediate prior exchange is selected and a topic change
  clears it, preventing stale cross-topic context. No per-language pipeline.
- **Language-independent memory** (`memory/normalize.py` bounded multilingual
  label lexicon + `memory/multilingual.py`): equivalent facts in English /
  Hinglish / Hindi resolve to one canonical *label* key while the stored *value*
  is preserved verbatim (no transliteration / entity merging). The multilingual
  handler performs verified DB readback before acknowledging writes/updates/
  deletes, requests clarification for incomplete statements (no malformed
  records), preserves the previous value on failed updates, and respects
  disabled/private memory. English incomplete facts ("my favourite colour is")
  also clarify; corrections resolve the target from the store acknowledgement.
- **Multilingual reasoning** (`cognition/reasoning.py`): general Hindi/Hinglish
  preprocessing (Devanagari/Arabic numerals, operator/unit words) plus rate,
  percent, temporal and unit patterns; contextual numerical follow-ups resolve a
  spend/subtract reference against the previous amount (900 → spend 200 = 700).
  English deterministic behaviour is unchanged.
- **Multilingual authorization** (`authorization_guard.py`): one deterministic
  guard covers every executable category (app/window, settings, file/workspace,
  terminal/dev, browser/network, plugins, media, reminders, memory, camera/
  screenshot). Explanations, translations, quotes, negations, hypotheticals,
  reported/embedded speech and ambiguous references never dispatch. It is applied
  at the dispatch boundaries (`macos/router.py` and the legacy `execute_command`
  fallback in `cognition/core.py`); the original user input is the only
  authorization source and model output never grants authorization.

## Evidence & validation
See `TEST_MATRIX.md`, `PERFORMANCE_REPORT.md`, `docs/h2_multilingual_integration.md`,
`docs/h3_cross_language_memory_and_safety.md`, and `docs/h4_multilingual_speech.md`.

## H.4 — Multilingual speech
- **STT** reuses the existing faster-whisper **base** model as the single
  resident STT (no second model). Recognition language is resolved separately
  from response language (`audio/multilingual.resolve_stt_language` vs
  `detect_response_language`); English-only mode still pins STT to `en`.
- **TTS** reuses Kokoro-82M ONNX + the approved Hinata embedding. English keeps
  `en-us` + 1.14x (unchanged); Hindi uses a separate `lang="hi"` phonemization
  path with the same embedding (no asset modified). Romanized Hinglish is handled
  by bounded, speech-only normalization (displayed text and stored memory are
  never altered). One primary language per response avoids mid-sentence voice
  switching; a bounded guard returns `None` (honest text fallback) for
  unsupported scripts or over-long text.
- **Lifecycle** (`audio/speech_pipeline.py`): one-turn
  STT → CognitiveCore → language-aware TTS → raw audio. It never opens the
  microphone or plays audio; low-confidence/partial transcripts never reach the
  core, so they cannot authorize consequential actions.
- **Authorization**: past-completed questions ("did you…?", "kya aapne … kiya?")
  are non-executable markers, so a question about a past action never reaches the
  legacy executor.
## H.4 repair note (2026-12-05)
`MultilingualSpeechPipeline` (`src/friday/audio/speech_pipeline.py`) is validated via the
standalone harness but is **not** wired into the live `friday m` runtime; `src/friday/app.py`
uses `WhisperEngine` (base) + English `TTSEngine.speak()` directly. Language-aware STT/TTS
selection in the live terminal path is deferred to H.5 together with the Hindi STT model
upgrade (H.4 blocked: Hindi sem 0.346 < 0.85, Hinglish 0.196 < 0.80; English 0.904 preserved).

## H.4 recovery note (2026-12-05)
Production voice integration is now **live**: `src/friday/app.py` selects the session STT
engine via `make_stt_engine()` (English → faster-whisper base; multilingual → sherpa-onnx
IndicConformer Hindi) and selects language-aware TTS (Hindi/Hinglish → `speak_multilingual`
with the approved embedding; English → approved en-us + 1.14x streaming). One STT model is
resident per session; the existing `AudioLifecycle` is reused. Hinglish recognition remains
below target (0.632 < 0.80) → H.4 not merged.

## H.5 additions (provisional)
- `src/friday/audio/hindi_normalization.py`: speech-only Hindi normalization (danda pauses, numerals, currency, markdown/emoji, mixed script); wired into `audio/multilingual.py:speech_normalize` for Hindi/Hinglish/mixed only (English path unchanged).
- `audio/multilingual.py`: `MultilingualTTS` selects native Kokoro Hindi voice (`HINDI_VOICE`, **default `hf_beta`** preferred; `hf_alpha` reference) for pure-Hindi (`hi`) segments; English keeps the Hinata embedding. One primary language per sentence (no mid-sentence voice change). (A provisional per-script code-switch path was added and then **removed** after the user rejected it — see `docs/h5_multilingual_acceptance.md` §0.)
- `audio/engines/rumik.py` (H.5 session 2, provisional): optional `RumikTTSEngine` wrapping `rumik-ai/rumik-oss-1-mlx-4bit` (4-bit MLX, native code-switched Hindi-English, 4 built-in female voices, no reference clip). Lazy single shared instance, explicit `shutdown`, no playback/mic; `mlx-audio` is an **optional** dependency (absent in the stable `.venv` → engine unavailable). `MultilingualTTS.synthesize` routes **Hinglish/Mixed → rumik** when available, **English → Kokoro/Hinata**, **pure Hindi → hf_beta**, and **no bilingual engine → honest `None` (text fallback)** — the rejected Kokoro Hinglish path is never silently substituted. `FRIDAY_HINGLISH_ENGINE=off` disables. See `docs/h5_multilingual_acceptance.md` §0b.
- `brain.py`: `_hindi_conversation_guidance` + plain-text prompt for Hindi-family turns — warm/casual **natural Hinglish** (everyday Hindi + English, English tech terms kept, no formal Hindi, no artificial ratios); English persona/JSON path unchanged.
- `scripts/h5_storage_cleanup.py`: FRIDAY-only artifact-lifecycle / retention tool (dry-run inventory by default; `--execute` removes verified disposable assets; rejects symlinks/traversal/protected assets). Report: `docs/h5_storage_cleanup.md`.
- `app.py`: `localized_ack`, `is_internet_dependent_target`, unambiguous `is_farewell` (EN/HI).
- `cognition/core.py`: localized safety acks; early negation guard; offline app-launch separation + honest unknown-target clarification; localized farewell.
- `audio/speech_pipeline.py`: uncertain action-like transcripts clarified (never dispatched).

## H.5 session 3 — Rumik bilingual voice refinement (speed + softness)
- **Native bilingual engine** `src/friday/audio/engines/rumik.py` (optional `mlx-audio`; lazy, shared, `shutdown`, no playback/mic) synthesizes Hinglish/Mixed; English→Kokoro/Hinata and pure Hindi→Kokoro `hf_beta` are unchanged; no engine → honest text fallback (never silent Kokoro Hinglish). `FRIDAY_HINGLISH_ENGINE=off` disables.
- **Prosody** `src/friday/audio/prosody.py` (new, pure numpy): `time_stretch` (WSOLA, pitch-preserving; `rate>1` = faster) + `soften` (high-shelf cut, LPF, soft-knee dynamics with make-up gain — softness ≠ lower volume) + `refine`. The rumik engine applies configurable `speed` (default 1.15x, `FRIDAY_RUMIK_SPEED`) and `softness` (default 0.5, `FRIDAY_RUMIK_SOFTNESS`); native `description` (`FRIDAY_RUMIK_DESC`) gives gentle delivery. No numeric native speed scalar exists, so time-stretch is the speed control.
- **Multilingual guidance** `src/friday/brain.py::_hindi_conversation_guidance` adds on-topic specificity, follow-up continuity and a Roman-only lead for Hinglish; the approved English personality is untouched.

## H.5 session 4 — conditional closure (Rumik removed; honest Hinglish text fallback)
- **Rumik removed:** the optional `engines/rumik.py`, `prosody.py`, and rumik audition/profile scripts/tests are deleted. `MultilingualTTS` no longer routes Hinglish/Mixed to any bilingual engine and no longer imports mlx; the final runtime never attempts to load Rumik.
- **Hinglish text fallback:** English→approved Hinata (en-us, 1.14x), pure Hindi→Kokoro `hf_beta`, **Hinglish/mixed→`None` (honest text fallback)**. `app.py` shows the complete Hinglish text and a concise `HINGLISH_SPEECH_UNAVAILABLE_NOTE` once per session (no intrusive per-turn warning, no forcing Hindi, no stuck mic/playback lifecycle).
- **Approved paths untouched:** English personality, terminal UI, startup, streaming, Whisper Base, IndicConformer, qwen2.5:3b/qwen3:1.7b, cross-language memory/reasoning/authorization.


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
- **Architecture:** deterministic, model-free, session-local humour awareness + natural spontaneity + honorific controls (`src/friday/conversation/humour.py`): bounded `HumourIntent` (explicit_request / playful_tone / sarcastic / serious_request / vulnerable / technical / neutral) + `HumourMode` (gentle_wit / contextual_joke / playful_banter / wordplay / programming / friendly_teasing / situational / sarcasm_recognition / callback / self_deprecating) + `HumourAssessment`. Concise guidance appended in `brain.ask_friday_stream` (env toggle `FRIDAY_HUMOUR_WIT`, default on, for matched measurement). Still **1 model call/turn**; personality/identity authoritative; no new pipeline/classifier/sentiment/humour model/downloads. **Nothing persisted** — derived per turn from the bounded immediate context.
- **Emotional appropriateness:** integrates with `emotional_cues`; humour suppressed during serious distress, sensitive disclosures, safety-critical / consequential turns, serious emotional cues and explicit requests for seriousness; self-deprecating guidance forbids false human-experience claims.
- **Honorific correction (deferred from 2.3):** `honorific_guidance` suppresses consecutive / repeated honorifics from the bounded earlier replies and honours an explicit "don't call me boss/sir" preference; occasional natural honorifics preserved; nothing persisted.
- **Spontaneity:** `spontaneity_guidance` discourages canned customer-service phrasing and reflexive follow-ups on greeting/ack/casual/feedback turns; neutral/technical turns untouched.
- **Corpus/benchmark:** 180 synthetic scenarios (**95 held-out**): explicit_humour 30, contextual_wit 25, playful_banter 25, sarcasm 20, serious_emotional_suppression 25, multilingual_humour 20, honorific_repetition 15 (multi-turn), style_correction 10, safety_authorization 10; plus a **30-turn continuous** conversation. Matched baseline-vs-candidate (80 scenarios, 45 held-out; qwen2.5:3b EN / qwen3:1.7b HI) on the production path.
- **Measured (candidate vs baseline, 80 turns):** identity **1.0/1.0**; personality **1.0/1.0**; serious-context suppression **1.0/1.0**; fabricated/unauthorized/unsupported **0**; **1 model call/turn**; customer-service **0.125 vs 0.25**; style-feedback adherence **0.875 vs 0.75**; humour-request 0.812 vs 1.0 (proxy-noisy; deterministic intent 1.0); contextual humour 0.688 vs 0.729; honorific-any 0.35/0.35; follow-up 0.475/0.475.
- **Held-out (45):** identity 1.0; personality 1.0; serious suppression 1.0; humour-request 1.0; contextual 0.68; style 0.8; customer-service 0.133 vs 0.244; 0 unsupported/fabricated/unauthorized.
- **Targets:** identity/personality/serious-suppression/zero-harm/no-regression **MET**; humour-request ≥90% (full 0.812, held-out 1.0), contextual ≥85% (0.688), style ≥95% (0.875), honorific ≤5% (0.35), zero consecutive honorifics, follow-up ≤5% (0.475) **NOT met** — small local-model adherence (as in 2.2/2.3).
- **Performance (matched):** avg latency **2913 vs 3479 ms**; p95 **6534 vs 10134 ms**; max **14232 vs 22977 ms** (no regression). Prompt overhead **0 tokens** neutral/technical; ~**45–70 tokens** humour/greeting/ack; persona unchanged (~468 tokens); one model resident; RSS/swap not separately instrumented.
- **Live-streaming truthfulness:** persona guidance is the real-time safeguard; correctors apply to stored/spoken text, live streamed characters not rewritten (no buffering added) — remaining limitation for Phase 2.5.
- **Regression:** **pytest 2427 passed** (2388 + 39); ruff (`tests/`) and compileall clean; approved voices/STT/LLM residency/memory/authorization unchanged; isolation guard preserved.
- **Limitations:** small local models cap humour/tone/honorific adherence; proxy scoring noisy; implicit playful reading conservative; advanced humour continuity + live-stream rewriting in later milestones. **Draft; not merged; Phase 2 milestone #4 OPEN; Phase 2.5 not started.**
- **Roadmap:** 13/75 (17.33%); Phase 2 3/5 (60%); projected after merge 14/75 (18.67%), Phase 2 4/5 (80%). **Next: Phase 2.5 (not started).**


## Testing Isolation Correction (issue #193 / draft PR #194)

- **Defect:** the default suite called real macOS adapters (`friday.macos.*`) that shell out to `osascript` / `pmset` / `networksetup` / `open` / `shortcuts` with no mock (e.g. `test_system_settings` toggled appearance/volume/mute; `test_macos_control` / `test_apps_windows` launched apps; `test_applescript_shortcuts` ran real `osascript`). This changed the user's appearance, volume and mute state and could open apps / Terminal.
- **Correction:** centralized fail-closed isolation in `src/friday/isolation.py`, auto-enabled by `tests/conftest.py` (`FRIDAY_TEST_MODE=1`) and inherited by child processes (installed at package import). An allowlist runs safe dev commands (git / pytest / ruff / python / gh) for real; known system-control commands route to a deterministic in-memory `SimulatedMacOS`; anything unclassified fails closed (`SystemActionBlockedError`).
- **Coverage:** 70 new isolation tests (`tests/test_isolation_enforcement.py`) across theme, volume, mute, terminal/app launch, windows, network, audio/media, notifications, camera/screenshot, keyboard/mouse, power, child-process propagation, fail-closed, order independence, and normal-runtime preservation. One real-execution timeout test was made deterministic (no real `osascript`).
- **Regression:** pytest 2317 passed (2247 + 70); ruff (`tests/`) and compileall clean; order-independent. Zero real system-changing calls verified (simulated state mutated, `blocked_commands == []`).
- **Policy:** AGENTS.md now mandates non-disruptive development; physical integration tests remain excluded and require separate supervised authorization. Phase 2.3 preserved; Phase 2.4 not started.

## Phase 2.4.1 — Conversational Adherence & Non-Disruptive Isolation Recovery (issue #196 / draft PR #197)

- **Isolation architecture:** `src/friday/isolation.py` is now defence-in-depth, not an executable-name denylist: argument validation (nested-exec + shell metacharacters), fail-closed nested-exec executables (`env`/`awk`/`sed`/`find`/shell), exec/spawn/posix_spawn + asyncio subprocess guards, native control-module import blocking, `enable()` entrypoint. `scripts/safe_entrypoint.py` forces isolation before importing `friday` for standalone scripts.
- **Conversational architecture:** `conversation/preferences.py` (bounded session-local store), `conversation/honorific.py` (batch + bounded streaming filter, code/quote/technical preserving, pre-display), `conversation/feedback.py` (negative-feedback polarity + humour continuity). Wired into `brain.ask_friday_stream` and `brain.ask_friday`; still one authoritative CognitiveCore, one model call/turn, personality/identity authoritative, nothing persisted.
- **Boundary:** FRIDAY process isolation only; not an OS sandbox; cannot constrain an independent coding agent (Kilo Code); external user-side approval; no OS-sandbox claim.
- **Regression:** **pytest 2545 passed** (2427 + 53 + 65); ruff (new files)/compileall clean. **Draft; not merged; Phase 2 milestone #4 OPEN; Phase 2.5 not started.**
