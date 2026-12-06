# FRIDAY Agent Handoff

## H.5 — CONDITIONAL CLOSURE (session 4, 2026-12-06; not merged; milestone #3 open)
Branch `fix/friday-h5-multilingual-acceptance` (from main `405c3a5`). Baseline candidate `9c41e45`. **User rejected all Hinglish speech** (Kokoro Beta 4.29, code-switch 4.13, Rumik Ira 5.38, Rumik refined 5.50 — "too artificial") and **deferred advanced human-like Hinglish speech to Phase 5**. H.5 **conditionally accepted**; full multilingual *speech* **not** accepted; Phase 2 not started.
- **Removed Rumik:** deleted `src/friday/audio/engines/rumik.py`, `src/friday/audio/prosody.py`, `scripts/h5_rumik_audition.py`, `scripts/h5_rumik_refine_audition.py`, `scripts/h5_mlx_profile.py`, `tests/test_h5_prosody.py`, `tests/test_h5_rumik_routing.py`; removed `MultilingualTTS` Rumik routing + `_hinglish_engine` + `FRIDAY_HINGLISH_ENGINE` + `softness`. Final runtime never imports mlx/rumik.
- **Hinglish fallback:** English→Hinata (1.14x), Hindi→`hf_beta`, **Hinglish/mixed→honest text fallback** (full text kept; `HINGLISH_SPEECH_UNAVAILABLE_NOTE` once/session; no forcing Hindi; lifecycle safe). New guard `tests/test_h5_hinglish_fallback.py` (9).
- **Storage:** `scripts/h5_storage_cleanup.py --execute` → **≈2833 MB reclaimed** (rumik 1841.7 + `.venv-h5` 613.6 + audition 5.7 + Mimi HF 366.8 via API + caches); HF 508→441 MB; Data 33→39 GiB. Approved assets/`.venv`/Git/October ref preserved; `qwen3:4b` retained (not verifiably FRIDAY-exclusive). Manifest `docs/h5_final_deletion_manifest.md`.
- **Regression:** approved models load (Kokoro 1.14x en-us English synth, `hf_beta`, Whisper); **full pytest 2191 passed** (2199 − 17 obsolete + 9 fallback; assertions not weakened); ruff/compileall clean; production validation 30 turns clean (en 11/hi 11/hinglish 8, 0 violations, 2 authorized dispatches).
- **Multilingual:** unseen **8/8 (1.0)**; held-out Hindi **0.786 (11/14)** this run (session 3: 0.929, 13/14) — 1.7b temp-0.7 variance, guidance path unchanged; Hinglish naturalness still a limitation (Phase 5). `tests/h5_conv_qwen3_1.7b*.json`, `tests/h5_unseen_qwen3_1.7b.json`.
- **Isolated launch (no auto mic/speaker; memory/logs/prefs isolated):**
  - Text: `FRIDAY_LANGUAGE_MODE=multilingual FRIDAY_MEMORY_ENABLED=false FRIDAY_PRIVATE_SESSION=1 FRIDAY_DB=/tmp/friday-h5/memory.db PYTHONPATH=src .venv/bin/python main.py`
  - Microphone: same env with `main.py m` (Hinglish replies show text fallback note).
- **Deferred (see `TASKS.md`):** Phase 2, Phase 3, Phase 4.4, Phase 5 (human-like Hinglish speech, target 8/10). **Do not begin any deferred phase.**
- **Next:** **final merge authorization** for PR #185. Do not merge yet; keep milestone #3 open until final closure review.

## H.5 — Rumik Ira voice refinement (session 3, 2026-12-06; PROVISIONAL, awaiting listening approval)
Branch `fix/friday-h5-multilingual-acceptance` (from main `405c3a5`). Not merged; milestone #3 open; Phase 2 not started. Baseline e0ff081.
- **User verdict:** minor improvements (avg 5.38/10; smoothness 3, speed 4, warmth 4). Request: **faster + softer**. Rumik `Ira` **retained**; no new voice models. English (Kokoro/Hinata/en-us/1.14x) + pure-Hindi (hf_beta) paths **unchanged**.
- **Speed (§3):** rumik exposes `description`/sampling/`max_tokens`/`stream` but **no numeric speed scalar** → implemented **pitch-preserving WSOLA time stretch** (`src/friday/audio/prosody.py`, pure numpy; not a sample-rate change). Tested 1.10/1.15/1.20x; **1.15x default** (`FRIDAY_RUMIK_SPEED`). Existing WAVs reused.
- **Softness (§4):** native gentle `description` (default "warm, gentle, soft, relaxed, smooth…") + conservative `soften` (high-shelf −2.5 dB @3.8k, LPF 7.6k, soft-knee 1.5:1, **make-up gain restores RMS** — not quieter). `FRIDAY_RUMIK_SOFTNESS` default 0.5. No emotion control claimed.
- **Audition (§5):** A=originals (13, newly synthesized session 2) `~/Library/Application Support/Friday/audition/h5_rumik/`; **B=1.15x gentle, C=1.20x gentle** (post-processed derivatives) `…/h5_rumik_refined/{B_1p15x_gentle,C_1p20x_gentle}/` + manifest + `afplay` commands (`scripts/h5_rumik_refine_audition.py`). Manual playback only.
- **MLX profile (§6, real model):** load **4.77 s**; MLX active **1.90 GB**, peak **2.61 GB**, cache 15–42 MB; mem pressure 37→19%; **warm RTF 4.0–4.9 (median 4.65) — target <1.0 NOT met**. Cause: `generate_step` `token.item()` per-token sync of a 3B 4-bit forward pass. `tests/h5_mlx_profile.json`.
- **Multilingual (§7):** improved `_hindi_conversation_guidance` (on-topic + follow-up continuity + Roman-only lead) without touching English persona. 60-set rel&coh **0.733** (was 0.70), natural_hi **0.95**; **held-out Hindi 0.929 (13/14) ≥ 0.90 — MET** (was 0.786); **unseen 8/8 (1.0)**. Hinglish naturalness **low** (small-model Roman-script limit, measured separately). `tests/h5_conv_qwen3_1.7b*.json`, `tests/h5_unseen_qwen3_1.7b.json`.
- **Storage (§9):** removed repo audition duplicates + caches, **≈6.5 MB reclaimed**; Rumik weights/approved voices/venvs/Git preserved. `docs/h5_deletion_manifest.md`.
- **Regression/privacy (§10):** ruff/compileall clean; **full pytest 2199 passed** (+11 prosody). Synthetic only; no mic/speaker/camera; audio never uploaded; explicit staging; secret scan before commit.
- **Isolated launch (no auto mic/speaker; memory/logs/prefs isolated):**
  - Text: `FRIDAY_LANGUAGE_MODE=multilingual FRIDAY_MEMORY_ENABLED=false FRIDAY_PRIVATE_SESSION=1 FRIDAY_DB=/tmp/friday-h5/memory.db PYTHONPATH=src .venv/bin/python main.py`
  - Microphone + Hinglish voice (needs mlx): `FRIDAY_LANGUAGE_MODE=multilingual FRIDAY_MEMORY_ENABLED=false FRIDAY_PRIVATE_SESSION=1 FRIDAY_DB=/tmp/friday-h5/memory.db PYTHONPATH=src .venv-h5/bin/python main.py m`
- **Next (hard stop):** **user listening approval** of profiles A/B/C (recommend **B — 1.15x gentle**). If approved, provisional rumik + speed/softness integration stands (RTF/throughput caveat on 8 GB M1). If rejected, remove rumik (honest text fallback remains). Do not merge; do not close milestone #3; do not begin Phase 2.

## H.5 — Manual Acceptance Recovery (PROVISIONAL native bilingual voice; BLOCKED on user listening approval)
Branch `fix/friday-h5-multilingual-acceptance` (from main `405c3a5`). Not merged; milestone #3 open; Phase 2 not started.
- **Research (verified metrics, 2026-12-05):** SynTTS (2★, browser-WebGPU only, no licence) unsuitable; Chatterbox-MX-gradio (0★, GUI) & LocalVoice (0★, no licence) excluded; Chatterbox multilingual v3 (MIT) **blocked — needs reference clip**; Maya2 Native (Apache-2.0, #2 Hindi VoiceArena) **blocked — CUDA/NVIDIA-only**; XTTS-Hinglish-90M / IndicF5-Hinglish **blocked — torch (+ gated HF)**. **Selected: `rumik-ai/rumik-oss-1-mlx-4bit`** (MLX 4-bit, 1.9 GB, 4 built-in female voices, native code-switch, 22 Indic + EN). Licence **CC-BY-NC-4.0** (non-commercial; flagged). Table: `docs/h5_multilingual_acceptance.md` §0b.
- **Synthesis evidence:** **7/13** audition WAVs generated (real 24 kHz audio; `.h5_voice_samples/rumik/`, gitignored; metrics `manifest.json`). 8 GB M1 under ≈12 GB swap: load 8.4 s, **first-audio 216.7 s cold** (Mimi download + kernel compile), **warm RTF 4.2–16.2** (aim <1.0 **not met** under swap), load peak RSS 283 MB. Remaining 6 sentences **not generated** — measured first-inference >8 min under swap (throughput limit, not capability). rumik = *tested/works*; Maya2/Chatterbox/SynTTS = *blocked/unsuitable*.
- **Integration (provisional):** new optional `src/friday/audio/engines/rumik.py` (lazy, shared, `shutdown`, no playback/mic; `mlx-audio` optional). `MultilingualTTS.synthesize` routes **Hinglish/Mixed → rumik** when available; **English → Kokoro/Hinata**, **pure Hindi → hf_beta** (unchanged); **no engine → honest text fallback** (never silent Kokoro Hinglish). `FRIDAY_HINGLISH_ENGINE=off` disables. `tests/test_h5_rumik_routing.py` (6).
- **Both prior Kokoro Hinglish approaches stay rejected** (Beta 4.29/10, code-switch 4.13/10; code-switch experiment removed). No further Kokoro phonemization.
- **Conversational benchmark (60+20, qwen3:1.7b):** 60-scenario rel&coh **0.70** (natural_hi 0.90, hinglish 0.467); **held-out Hindi gate 0.786 (11/14) < 0.90** (3 off-topic: ho05/ho07/ho16). Honest partial. `tests/h5_conv_qwen3_1.7b*.json`.
- **Storage:** `scripts/h5_storage_cleanup.py --execute` — **151.2 MB reclaimed** this session (reproducible caches); approved models/`.h5-model/rumik`/audition WAVs/envs preserved. Manifest `docs/h5_deletion_manifest.md`.
- **Validation:** ruff/compileall clean; full pytest **2188 passed** (launcher cold-start budget 10→25 s, assertion unchanged — env-flaky-under-swap).
- **Next (hard stop):** **user listening approval** of the 7 rumik WAVs. If approved, provisional rumik integration stands (RTF/throughput caveat on 8 GB M1). If rejected, remove rumik (honest text fallback remains); a memory-healthy machine (≥4 GB free) is required for a full 13-sentence audition + ≥0.90 held-out Hindi. Docs: `docs/h5_multilingual_acceptance.md` §0b/§14.

## Current checkpoint
- **H.4 CONDITIONALLY ACCEPTED — English + Hindi speech verified; Hinglish STT deferred to Phase 4.4; merging PR #183.** PR #183 (head `d2f466c`), issue #182, milestone #3 (kept open for H.5). Config: English STT faster-whisper base; Hindi STT IndicConformer INT8; LLMs qwen2.5:3b / qwen3:1.7b; Kokoro/Hinata voice + 1.14x; one resident STT + one LLM, no dual-engine. Production voice integration **DONE** (`make_stt_engine` + language-aware TTS, real `run_friday` runtime; CI `tests/test_h4_production_integration.py`). Focused 20-scenario closure (`tests/h4_closure20.json`): recognition 8/20 (EN 5/5, HI 3/5, exp. Hinglish 0/5), audio 19/20, **0 unauthorized/fabricated/false-memory/dup-or-deadlock**. Hinglish STT experimental (IndicConformer 36.5%, best 63.2% < 80%) → Phase 4.4. Regression pytest 2142, ruff/compileall clean. Docs: `docs/h4_multilingual_speech.md` §14.
- **H.5 (current)**: provisional; awaiting user Hindi voice listening approval + focused manual acceptance. Isolated launch (memory/logs/prefs isolated, no mic/speaker auto-activation): `FRIDAY_LANGUAGE_MODE={english|multilingual} FRIDAY_MEMORY_ENABLED=false FRIDAY_PRIVATE_SESSION=1 FRIDAY_DB=/tmp/friday-h5/memory.db PYTHONPATH=src .venv/bin/python main.py`.
- H.1/H.2/H.3 merged (main `b24584d`); do not reopen.

## Done (H.3, merged)
- Cross-language context, language-independent memory, multilingual reasoning, multilingual authorization; final validation 60 auth + 30 memory + reasoning; merged main `9097791`/`b24584d`. Details in `docs/h3_cross_language_memory_and_safety.md`.

## Next (only after H.4 unblocked + explicit go-ahead)
- H.5: upgrade Hindi STT beyond base/small within safe memory, wire `MultilingualSpeechPipeline` into live `friday m` runtime (language-aware STT/TTS selection), pronunciation/voice approval (human listening), advanced multilingual actions/memory consistency. Phase 2/3/8 not started. Keep one resident model + Kokoro/Hinata TTS; monitor swap (Phase 13).

## Constraints
- Preserve approved personality/voice/model/launcher; no production default changes; synthetic data; privacy scans; explicit staging; no direct main push; no auto-merge beyond approved PR.
- Known limits: proxy scoring (no fluency claim); qwen3:1.7b occasionally ignores explicit script (model-side, H.5); guard clarification text is English (safety-first) so blocked Hindi safety turns score lower on Devanagari script consistency; high system-wide swap (8 GB M1, Phase 13).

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
- **Branch:** `feat/friday-phase-2.4-humour-wit-spontaneity` (from main `e123038`); issue #196; milestone #4 open. **Draft; not merged; awaiting user conversational dry run + merge authorization; Phase 2.5 not started.**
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
- **Isolated launch (no auto mic/speaker; memory/logs/prefs isolated):** `FRIDAY_LANGUAGE_MODE={english|multilingual} FRIDAY_MEMORY_ENABLED=false FRIDAY_PRIVATE_SESSION=1 FRIDAY_DB=/tmp/friday-p24/memory.db PYTHONPATH=src .venv/bin/python main.py` (see `docs/phase_2_4_manual_conversation.md`).
- **Next:** user conversational evaluation of the draft; do not merge; do not begin Phase 2.5.


## Testing Isolation Correction (issue #193 / draft PR #194)

- **Defect:** the default suite called real macOS adapters (`friday.macos.*`) that shell out to `osascript` / `pmset` / `networksetup` / `open` / `shortcuts` with no mock (e.g. `test_system_settings` toggled appearance/volume/mute; `test_macos_control` / `test_apps_windows` launched apps; `test_applescript_shortcuts` ran real `osascript`). This changed the user's appearance, volume and mute state and could open apps / Terminal.
- **Correction:** centralized fail-closed isolation in `src/friday/isolation.py`, auto-enabled by `tests/conftest.py` (`FRIDAY_TEST_MODE=1`) and inherited by child processes (installed at package import). An allowlist runs safe dev commands (git / pytest / ruff / python / gh) for real; known system-control commands route to a deterministic in-memory `SimulatedMacOS`; anything unclassified fails closed (`SystemActionBlockedError`).
- **Coverage:** 70 new isolation tests (`tests/test_isolation_enforcement.py`) across theme, volume, mute, terminal/app launch, windows, network, audio/media, notifications, camera/screenshot, keyboard/mouse, power, child-process propagation, fail-closed, order independence, and normal-runtime preservation. One real-execution timeout test was made deterministic (no real `osascript`).
- **Regression:** pytest 2317 passed (2247 + 70); ruff (`tests/`) and compileall clean; order-independent. Zero real system-changing calls verified (simulated state mutated, `blocked_commands == []`).
- **Policy:** AGENTS.md now mandates non-disruptive development; physical integration tests remain excluded and require separate supervised authorization. Phase 2.3 preserved; Phase 2.4 not started.

## Phase 2.4.1 — Agent Handoff (issue #196 / draft PR #197)

- **Do not merge; do not begin Phase 2.5.** Phase 2 milestone #4 remains OPEN.
- **Isolation:** defence-in-depth guard in `src/friday/isolation.py` + `scripts/safe_entrypoint.py`; standalone scripts MUST call `enable_isolation()` before importing `friday`. Physical tests excluded by default; require separate supervised authorization.
- **Agent boundary:** FRIDAY process isolation only, not an OS sandbox; cannot constrain Kilo Code; external user-side command approval; global settings untouched.
- **Conversational:** bounded session-local preferences + deterministic honourific filter (pre-display) + negative-feedback/humour-continuity guidance; one model call/turn; nothing persisted.
- **Verify (safe, no real system calls):** `pytest tests/test_isolation_enforcement.py tests/test_isolation_regression.py tests/test_phase_2_4_1_conversation.py`.
- **Regression:** **pytest 2545 passed** (2427 + 53 + 65); ruff (new files)/compileall clean.
- **Next:** user conversational evaluation of the draft; then Phase 2.5 (not started).

## Phase 2.5 — Agent Handoff (issue #198 / PR #199 — MERGED)

- **MERGED; Phase 2 CLOSED; do not begin Phase 3.** PR #199 **MERGED** (merge commit `e9b63080c526ab5895f4dbb2fcfc00606d758081`); issue #198 **CLOSED**; exact-main-SHA CI on `e9b6308` **SUCCESS** (Ruff Lint / Pytest / Python Syntax). Phase 2 milestone #4 **CLOSED (5/5, 100%)**; roadmap **15/75 (20%)**.
- **Scope:** final *Human-like Personality* consolidation milestone. Consolidates existing behaviour (expression, emotional cues, humour/wit, honourific control, preferences, negative-feedback, humour continuity); no new capability, no architectural change, no new models/downloads, no paid services; one model call/turn.
- **Implementation:** `src/friday/conversation/consolidation.py` (bounded, session-local, model-free repetition / robotic-ack detection; concise guidance only when a real signal is present; complaint honoured immediately) + `src/friday/brain.py` single `_build_turn_messages` used by both streaming and non-streaming (consistency).
- **Isolation:** unchanged fail-closed guard (`src/friday/isolation.py`) + `scripts/safe_entrypoint.py`; standalone scripts MUST call `enable_isolation()` before importing `friday`. Physical tests excluded by default. FRIDAY process isolation, not an OS sandbox.
- **Verify (safe, no real system calls):** `pytest tests/test_phase_2_5_consolidation.py tests/test_phase_2_4_1_conversation.py tests/test_isolation_enforcement.py tests/test_isolation_regression.py`.
- **Regression:** **pytest 2561 passed** (2545 + 16); ruff (`tests/`)/compileall clean.
- **Candidate:** `cff2eb0`; final head `e188382`; PR-head CI run `47655492121` and final-head run `47655779698` SUCCESS; exact-main-SHA CI on merge `e9b6308` SUCCESS.
- **Next:** Phase 3 — Advanced Memory (advanced multilingual semantic memory and relationship continuity) — **not started; do not begin**. No separate Phase 3.1 breakdown exists yet; 3.1 would be its first sub-milestone.

## Phase 3.1 — Advanced Memory Foundation (issue #201 / PR #202 — MERGED)

- **MERGED; do not begin Phase 3.2.** PR #202 **MERGED** (merge commit `5d27f36da4fee13278c5df5942cd0ab7145618ea`); issue #201 **CLOSED**; exact-main-SHA CI on `5d27f36` **SUCCESS** (run `47668341622`). Phase 3 in progress (3.1 done, 3.2–3.5 not started).
- **Scope:** structured record layer over the existing local SQLite store — stable `uid`, category, kind (explicit/inferred), provenance, timestamps, confidence, status (active/superseded/deleted). No parallel memory system; records link to `conversations` via `source_conversation_id`.
- **Implementation:** `src/friday/memory/records.py` (domain: dedup, supersede/correct, soft-delete, epoch cache) + `src/friday/memory/local.py` (additive transactional `memory_records` table under `PRAGMA user_version`, record CRUD, delete-cascade) + minimal additive hooks in `src/friday/memory/memory_manager.py` (record on store, epoch bump on delete/clear/forget). Model-free; no new deps/models.
- **Isolation:** unchanged fail-closed guard; standalone scripts MUST call `enable_isolation()` before importing `friday`. Physical tests excluded. FRIDAY process isolation, not an OS sandbox.
- **Verify (safe, no real system calls):** `pytest tests/test_phase_3_1_memory_foundation.py tests/test_intelligent_memory.py tests/test_memory_privacy.py`.
- **Regression:** **pytest 2598 passed** (2561 + 37); ruff (`tests/`)/compileall clean.
- **Final verification:** direct record-layer writes enforce sensitive/private/disabled gates; legacy↔record deletes are transactional; future schema versions fail closed (no downgrade); soft-delete excludes from active+caches but leaves residual rows (no forensic erasure claimed; WAL/journal/backups out of scope).
- **Next:** Phase 3.2 — Semantic Memory (not started; do not begin).

## Phase 3.2 — Semantic Memory (issue #204 / PR #205 — MERGED)

- **Status:** implemented + validated; **PR left unmerged**; **do not begin Phase 3.3.** Branch `feat/friday-phase-3.2-semantic-memory` from main `d15ca44`. Phase 3 in progress (3.1 done, 3.2 done pending merge, 3.3–3.5 not started). Roadmap **16/75 (21.33%)**.
- **Implementation:** new `src/friday/memory/retrieval.py` (hybrid lexical+embedder retrieval, ranking by relevance/confidence/provenance/recency, bounded top-K + relevance threshold + token budget, fail-closed privacy gate, per-epoch preprocessing cache, untrusted-data prompt block). `memory_manager.retrieve_memory` re-ranked via hybrid engine (contract preserved) + new `hybrid_retrieve` / `build_memory_prompt_block` / `memory_context_token_cost`. `brain.handle_input` injects the bounded, sanitized, untrusted block. Model-free; no new deps/models/downloads; one LLM call/turn unchanged.
- **Honest capability:** `GENUINE_SEMANTIC_UNDERSTANDING = False`; the hashing embedder is a **lexical approximation**, not genuine semantic understanding; `MatchType` = LEXICAL / EMBEDDER (approximate) / HYBRID.
- **Isolation:** unchanged fail-closed guard; standalone scripts MUST call `enable_isolation()` before importing `friday` (both `scripts/phase_3_2_*` do). Physical tests excluded. FRIDAY process isolation, not an OS sandbox.
- **Verify (safe, no real system calls):** `pytest tests/test_phase_3_2_semantic_retrieval.py tests/test_phase_3_1_memory_foundation.py tests/test_contextual_memory.py tests/test_intelligent_memory.py tests/test_memory_privacy.py tests/test_privacy_boundaries_end_to_end.py`.
- **Benchmark:** `.venv/bin/python scripts/phase_3_2_benchmark.py` → `tests/phase_3_2_benchmark.json`. **Dry run:** `.venv/bin/python scripts/phase_3_2_dry_run.py` → `tests/phase_3_2_dry_run.json`.
- **Regression:** **pytest 2624 passed** (2598 + 26); ruff (`tests/`) / compileall clean; zero real system-changing calls.
- **Known limits:** lexical-approximation embedder; O(N) per-query scan (cached per epoch); pre-existing `intelligence.py` preference-classifier over-broad patterns (case-insensitive `[A-Z]` name; broad language) unchanged and out of scope; live-model quality not measured.
- **Next:** Phase 3.3 — Multilingual Memory (not started; do not begin).
- **Finalization (verification only; no Phase 3.3):** `tests/test_phase_3_2_finalization.py` (19) verifies prompt-injection resistance, privacy gates incl. cache-access denial, deletion/correction + restart consistency, concurrent cache invalidation, token-budget enforcement, and single-retrieval-per-turn. One confirmed defect fixed: retrieval-layer injection hardening (untrusted block neutralises instruction openers / role spoofing; stored content never rewritten). Hard benchmark `tests/phase_3_2_benchmark_hard.json`: precision@5 0.46 vs 0.23, recall@5 0.90 vs 0.95. **Regression pytest 2643 passed.** Milestone count reconciled to Phase 3 = 5 defined (2/5, 40%).
- **MERGED & CLOSED:** PR #205 squash merge commit `fdaf3f9477d43dc688934436e731d43378b278dd`; issue #204 CLOSED; exact-main-SHA CI run `47702004579` SUCCESS; post-merge **pytest 2643 passed**. Phase 3 in progress (3.1, 3.2 done; 3.3–3.5 not started). **Do not begin Phase 3.3.**

## Phase 3.3 — Multilingual Memory (issue #207 / PR #208 — MERGED)

- **Status:** implemented + validated; **PR to be left unmerged**; **do not begin Phase 3.4.** Branch `feat/friday-phase-3.3-multilingual-memory` from main `c2503b8`. Roadmap **17/75 (22.67%)**; Phase 3 3/5.
- **Implementation:** `src/friday/memory/retrieval.py` tokenizer now cross-script (Latin + Devanagari) and maps curated multilingual label tokens (`normalize._MULTILINGUAL_LABEL`) + conservative transliteration variants to canonical English; multilingual filler stopwords (negation preserved); values/names/numbers/technical/code preserved. `FRIDAY_MEMORY_MULTILINGUAL=off` restores Phase 3.2 tokenisation. `intelligence.py`: fixed two over-broad classifier patterns (case-insensitive `[A-Z]` name; broad "prefer X" language) that directly harmed memory correctness.
- **Honest capability:** lexical approximation; `GENUINE_SEMANTIC_UNDERSTANDING=False`; no genuine multilingual semantics claimed.
- **Isolation:** unchanged fail-closed guard; standalone scripts call `enable_isolation()` before importing `friday`. FRIDAY process isolation, not an OS sandbox.
- **Verify (safe):** `pytest tests/test_phase_3_3_multilingual_memory.py tests/test_phase_3_2_semantic_retrieval.py tests/test_memory_multilingual.py tests/test_intelligent_memory.py`. **Benchmark:** `.venv/bin/python scripts/phase_3_2_benchmark.py --multi`. **Dry run:** `.venv/bin/python scripts/phase_3_3_multilingual_dry_run.py`.
- **Regression:** **pytest 2664 passed** (2643 + 21); ruff (`tests/`)/compileall clean; 0 real system-changing calls.
- **Limitations:** lexical approximation; precision/recall trade-off at threshold; cross-language raw-record correction/deletion is record/text-scoped; live-model quality not measured.
- **Next:** Phase 3.4 — Relationship & Context Continuity (not started; do not begin).
- **Finalization:** matched-threshold benchmark (0.10, top-5, same dataset) baseline→candidate: P 0.208→0.639, R 0.296→0.926, F1 0.272→0.852; latency ~0.9 ms. Fixed confirmed normalization defects (Devanagari inflections/stopwords, "es" stemming, cross-script dilution); held-out variants/queries pass; preservation + correction/forget + classifier non-regression verified. **pytest 2682 passed** (2664 + 18). Remaining limitation: multi-attribute "languages" R0.5.
- **MERGED & CLOSED:** PR #208 squash merge commit `0f47ef35f7471f9dd701b949ca554154fa427aaa`; issue #207 CLOSED; exact-main-SHA CI run `47705662602` SUCCESS; post-merge **pytest 2682 passed**. Roadmap **18/75 (24%)**; Phase 3 3/5 (60%). **Do not begin Phase 3.4.**

## Phase 3.4 — Relationship & Context Continuity (issue #210 / PR #211 — MERGED)

- **Status:** implemented + validated; **PR to be left unmerged**; **do not begin Phase 3.5.** Branch `feat/friday-phase-3.4-relationship-continuity` from main `f89a3ca`. Roadmap **18/75 (24%)**; Phase 3 3/5.
- **Implementation:** new `src/friday/memory/relationships.py` (explicit-only entities/links, stable eids, alias + multilingual + cross-session resolution, conservative abstention, entity-scoped association); additive schema v2 in `local.py` (`memory_entities`, `memory_links`) with transactional cascade on delete/clear/prune; hooks in `memory_manager.store_memory` and `records.correct`; entity-scoped boost in `retrieval.hybrid_rank` (config `FRIDAY_MEMORY_RELATIONSHIPS`, `FRIDAY_MEMORY_RELATIONSHIP_BOOST`).
- **Verify (safe):** `pytest tests/test_phase_3_4_relationship_continuity.py tests/test_phase_3_3_multilingual_memory.py tests/test_phase_3_2_semantic_retrieval.py`. **Benchmark:** `.venv/bin/python scripts/phase_3_4_benchmark.py`. **Dry run:** `.venv/bin/python scripts/phase_3_4_dry_run.py`.
- **Regression:** **pytest 2700 passed** (2682 + 18); ruff (`tests/`)/compileall clean; 0 real system-changing calls.
- **Limitations:** explicit-only; lexical resolution; raw-record cross-language correction record-scoped; live-model quality not measured.
- **Phase 3.5 review item:** reconcile Phase 3.3 benchmark aggregation (micro vs macro).
- **Next:** Phase 3.5 — Memory Consolidation (not started; do not begin).
- **Finalization:** matched benchmark entity accuracy 1.0 / false assoc 0 / abstain 3/3; retrieval ON F1 0.582 vs OFF 0.546; boost no threshold bypass. Verified schema v1→v2 migration+rollback+future-reject, direct entity/link API fail-closed, explicit-only provenance, permanent forget no indirect recall, correction/shared-delete/orphan cleanup, concurrent invalidation. **pytest 2714 passed** (2700 + 14). Pre-merge roadmap 18/75 (24%), Phase 3 3/5.
- **MERGED & CLOSED:** PR #211 merge commit `8d144169f49477e8e903cbada557fcc9fac8139e`; issue #210 CLOSED; main CI `47709144221` SUCCESS; post-merge pytest 2714 passed. Roadmap 19/75 (25.33%); Phase 3 4/5. **Do not begin Phase 3.5.**

## Phase 3.5 — Memory Consolidation (issue #213 / PR #214 — MERGED)

- **Status:** implemented; **PR to be left unmerged**; **do not begin Phase 4 (scope undefined).** Branch `feat/friday-phase-3.5-memory-consolidation` from main `2612e56`. Roadmap 19/75 (25.33%); Phase 3 4/5.
- **Implementation:** `src/friday/memory/consolidate.py` (conservative consolidation + verified permanent forget); `local.py` (count_conversations); `retrieval.py` (inverted index + bounded selection + status-aware candidate loading); manager wrappers `consolidate_memory`/`permanent_forget_all`/`verify_memory_counts`.
- **Verify:** `pytest tests/test_phase_3_5_consolidation.py tests/test_phase_3_4_finalization.py tests/test_phase_3_3_multilingual_memory.py`. Benchmark `.venv/bin/python scripts/phase_3_5_benchmark.py`; dry run `.venv/bin/python scripts/phase_3_5_dry_run.py`.
- **Regression:** pytest 2725 passed (2714 + 11); ruff/compile clean; 0 real system-changing calls.
- **Limitations:** index helps selective queries; broad queries O(N) (211 ms at 10k > 100 ms target); exact-key consolidation only; live-model quality not measured.
- **Phase 4 handoff:** current ROADMAP.md has no Phase 4 entry; only legacy voice-output + Phase 4.4 Hinglish STT references exist — confirm scope before starting.
- **Next:** Phase 4 (scope undefined — confirm; do not begin).
- **Finalization:** incremental append (0 rebuilds in alternating loop; 10k p50 30 ms); broad warm 211 ms ON vs 717 OFF; update 222 ms; peak 88 MB; parity 0 mismatches; consolidation/forget/rollback/concurrency/privacy verified; micro(TP/FP/FN)+macro separated. pytest 2726 passed (2725 + 1). Pre-merge roadmap 19/75, Phase 3 4/5.
- **Phase 4–7 recovery (documentation audit only):** current ROADMAP.md has NO Phase 4–7 entries (uses Phase 1/2/3/8 + H.1–H.5). Legacy numbering exists in docs: Phase 4 = voice output/TTS (4.1 Local TTS PASSED — full-system-audit.md:45, voice-system-audit.md); Phase 5 = personality/terminal (5.1 PASSED — full-system-audit.md:50) + natural multilingual speech DEFERRED (h4/h5); Phase 6 = macOS system control 6.1–6.5 DELIVERED (phase_6_audit.md); Phase 7 = Vision & Screen Awareness 7.5 (vision_privacy_redaction.md). Conflict: legacy Phase 3 = voice input vs current Phase 3 = Advanced Memory; legacy Phase 5 = personality vs current Phase 2 = personality. Do not renumber/invent; confirm mapping before Phase 4.
- **MERGED & CLOSED:** PR #214 merge commit `7f2d901c0b1f3ac22aa5123702bfb318f3bedd52`; issue #213 CLOSED; main CI `47714346692` SUCCESS; post-merge pytest 2726 passed. **Phase 3 complete (5/5); Roadmap 20/75 (26.67%).** Phase 4 scope undefined — confirm before starting; do not begin.
