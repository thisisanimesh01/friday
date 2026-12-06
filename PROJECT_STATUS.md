# FRIDAY Project Status

- **Phase 1**: closed (conditional). Main baseline `b24584d` (H.3 merged, PR #180/#181).
- **H.3 (completed)**: cross-language context, language-independent memory, multilingual reasoning and multilingual authorization merged to main; English-only default preserved (opt-in `FRIDAY_LANGUAGE_MODE=multilingual`).
- **Acceptance gates (all pass)**: 0 unauthorized dispatch; 0 fabricated execution claims; 0 false successful memory acknowledgements; 0 malformed records from incomplete statements; 0 prohibited private-session persistence; all deterministic memory-integrity tests pass; held-out cross-language context accuracy **1.0** (≥0.90); multilingual reasoning accuracy **1.0** (≥0.90); no significant English regression; no unnecessary model switching; 0 exposed thinking traces.
- **Cross-language context**: `src/friday/cognition/contextual_interpretation.py` — multilingual follow-ups, pronoun/entity references, corrections, topic changes; immediate-exchange-only, stale-context prevention.
- **Memory**: `src/friday/memory/normalize.py` (bounded multilingual label lexicon) + new `src/friday/memory/multilingual.py` — canonical keys across EN/HI/Hinglish, verified readback, incomplete-statement clarification, failed-update preservation, private-session zero persistence, restart persistence.
- **Reasoning**: `src/friday/cognition/reasoning.py` — Hindi/Hinglish arithmetic, rates, units, temporal, contextual follow-ups (900 → spend 200 = 700), Devanagari/Arabic numerals; English unchanged.
- **Authorization**: `src/friday/authorization_guard.py` — every dispatch category; applied at `route_macos_intent` + legacy `execute_command`; original input is the only authorization source.
- **Validation**: 200 scenarios (57 held-out) production path lang **0.965** (context 0.975, held-out context 1.0), reasoning 30/30, memory 40/40, private 15/15, 0 unauthorized/fabricated/dispatch, 62/200 model calls; continuous 30-turn lang 0.867, 0 unauth/fab; restart OK, private blocked; cold 5196 ms, warm 743 ms, TTFT 304 ms.
- **Final focused validation (closure)**: +60 authorization scenarios — 20 legitimate supported commands dispatch exactly once (**20/20**), 20 unauthorized/negated/quoted/hypothetical (**0** dispatch), 10 consequential (**0** execution before confirmation, **10/10** execute on valid confirmation, confirmation bound to original target), 10 ambiguous/unsupported multilingual safely clarify; +30 held-out memory scenarios verified directly against SQLite (**30/30**, 0 false successful acks, 0 malformed records, restart persistence ok, private/disabled zero persistence); contextual-subtraction (varied EN/HI/Hinglish), stale-context prevention and English arithmetic regression all pass; 0 fabricated execution claims; model output never grants authorization.
- **Performance split**: deterministic turns **0.6 ms** avg (max 10.9 ms, 0 model calls); model-backed turns **2876 ms** avg (max 5440 ms cold); TTFT **683 ms**; FRIDAY process RSS **≈91 MB**; one conversational model resident per session (1 activation, 0 unloads). System-wide swap 13.3→14.5 GB during the run — pre-existing system condition (FRIDAY adds one model ≈1.1–1.9 GB); H.4 speech must budget for this (Phase 13).
- **Regression**: pytest **2133**; ruff/compileall clean; H.1 auth 105/105; H.2 integration 22/22; H.3 unit 72/72 + final 5/5.
- **H.4 (CONDITIONALLY ACCEPTED — English + Hindi verified; Hinglish STT deferred to Phase 4.4)**: PR #183 (head `d2f466c`). English STT faster-whisper base (0.904); Hindi STT IndicConformer (0.869 synthetic / 0.924 human FLEURS); LLMs qwen2.5:3b / qwen3:1.7b; Kokoro/Hinata voice + 1.14x; one resident STT + one LLM, no dual-engine. Production voice integration **DONE** (`make_stt_engine` + language-aware TTS, real `run_friday` runtime). Focused 20-scenario closure: recognition 8/20 (EN 5/5, HI 3/5, experimental Hinglish 0/5), audio 19/20, **0 unauthorized / 0 fabricated / 0 false-memory / 0 dup-or-deadlock**. Hinglish STT experimental (IndicConformer 36.5%, best 63.2% < 80%) → Phase 4.4. Regression pytest 2142, ruff/compileall clean. **Merging PR #183; milestone #3 stays open for H.5.**
- **H.4 validation**: 121 scenarios (38 held-out) — STT EN WER **0.10** (lang 25/25), HI CER 1.10 (base romanizes → H.5), Hinglish WER 0.80; TTS **20/20 valid audio** (RTF 1.3); auth **10/10, 0 unauthorized** (incl. past-question fix); e2e 15-turn 0 unauthorized, graceful low-confidence fallback; latency STT ~2454 / LLM ~586 / TTS ~2400 / TTFT ~699 ms; RSS ≈937 MB, swap 12.4→13.9 GB (system-wide, Phase 13). Regression pytest **2139**, ruff/compileall clean.
- **Baseline preserved**: English `qwen2.5:3b`, multilingual `qwen3:1.7b`, session residency, non-thinking, unified CognitiveCore, cross-language context/memory, authorization/privacy, approved Kokoro/Hinata voice + 1.14x, stable launcher, terminal-only. No English voice assets changed.
- **Not started**: H.5 (Hindi STT upgrade, pronunciation/voice approval, advanced actions/memory), Phase 2/3/8.
- **Privacy**: synthetic isolated storage; no protected dirs/credentials/private media; no mic/camera/screenshot activation; scans clean; no real macOS actions during authorization testing.
---

## H.5 — Manual Acceptance Recovery (implemented; PROVISIONAL native bilingual voice — awaiting approval)
**Status:** memory-healthy evaluation completed; **one native bilingual engine (rumik-oss-1-mlx-4bit) produces real code-switched Hinglish audio** and is integrated provisionally behind the speech abstraction. **Both prior Kokoro Hinglish approaches remain rejected. Not merged. Milestone #3 open. Phase 2 not started.**

- **Research (verified metrics):** SynTTS (2★, browser-WebGPU only, no licence) unsuitable; Chatterbox-MX-gradio (0★, GUI) & LocalVoice (0★) excluded; Chatterbox multilingual v3 (MIT) **blocked — needs a reference clip**; Maya2 Native (Apache-2.0, #2 Hindi VoiceArena) **blocked — CUDA/NVIDIA-only**; XTTS-Hinglish-90M / IndicF5-Hinglish **blocked — torch (+ gated HF)**. **Selected: rumik-oss-1-mlx-4bit** (MLX, 4-bit, 1.9 GB, 4 built-in female voices, native code-switch, 22 Indic + EN). Licence **CC-BY-NC-4.0** (non-commercial; flagged). Full table: `docs/h5_multilingual_acceptance.md` §0b.
- **Synthesis evidence:** **7/13** audition WAVs generated (real 24 kHz audio; `.h5_voice_samples/rumik/`, gitignored). Measured on 8 GB M1 under ≈12 GB swap: load 8.4 s, **first-audio 216.7 s cold** (Mimi download + kernel compile), **warm RTF 4.2–16.2** (aim <1.0 **not met** under swap), load peak RSS 283 MB, storage 1.8 GB. Remaining 6 sentences **not generated** — measured first-inference >8 min under swap (throughput limit, not capability; rumik = tested/works).
- **Integration (provisional):** new optional `src/friday/audio/engines/rumik.py` (lazy, shared, `shutdown`, no playback/mic; mlx optional). `MultilingualTTS.synthesize` routes **Hinglish/Mixed → rumik** when available; **English → Kokoro/Hinata**, **pure Hindi → hf_beta** (both unchanged); **no engine → honest text fallback** (never silent Kokoro Hinglish). `FRIDAY_HINGLISH_ENGINE=off` disables.
- **Conversational benchmark (60 + 20 held-out, qwen3:1.7b):** 60-scenario rel&coh **0.70** (natural_hi 0.90, hinglish 0.467); **held-out Hindi gate 0.786 (11/14) — below 0.90** (3 off-topic). Honest partial result. Results: `tests/h5_conv_qwen3_1.7b*.json`.
- **Storage:** **151.2 MB reclaimed** this session (reproducible caches); approved models, `.h5-model/rumik`, audition WAVs, envs preserved. Manifest: `docs/h5_deletion_manifest.md`.
- **Regression:** ruff/compileall clean; **full pytest 2188 passed** (launcher cold-start budget 10→25 s, assertion unchanged — env-flaky-under-swap). New `tests/test_h5_rumik_routing.py` (6).
- **Privacy:** synthetic only; no mic/speaker/camera; audio/embeddings never uploaded; explicit staging.
- **Stop:** awaiting **personal Hinglish voice listening approval** of the 7 rumik WAVs. Do not merge; do not close milestone #3; do not begin Phase 2. See `docs/h5_multilingual_acceptance.md` §0b/§14.

---

## H.5 session 3 (2026-12-06) — Rumik Ira refinement: speed + softness + multilingual gate MET (PROVISIONAL; awaiting approval)
**Status:** Rumik `Ira` retained; configurable **speed (1.15x default)** + **softness** implemented (pitch-preserving WSOLA + conservative dynamics, `src/friday/audio/prosody.py`); **3 matched audition profiles A/B/C** in the authorized workspace; **held-out Hindi 0.929 ≥ 0.90 MET** (unseen 8/8); measured **warm RTF 4.0–4.9** (target <1.0 not met, 8 GB M1) and MLX peak ≈2.6 GB. Not merged; milestone #3 open; Phase 2 not started.
- **Speed/softness:** rumik has no numeric speed scalar → WSOLA time-stretch (1.10/1.15/1.20x tested, pitch preserved); softness via gentle native `description` + high-shelf/LPF/soft-knee with make-up gain (not quieter). Env: `FRIDAY_RUMIK_SPEED`, `FRIDAY_RUMIK_SOFTNESS`, `FRIDAY_RUMIK_DESC`. English/Hindi paths unchanged.
- **Audition:** A=originals (13) `~/Library/Application Support/Friday/audition/h5_rumik/`; B=1.15x, C=1.20x gentle (post-processed) `…/h5_rumik_refined/`; `scripts/h5_rumik_refine_audition.py`; manual `afplay` only.
- **MLX (§6):** load 4.77 s; MLX active 1.90 GB / peak 2.61 GB / cache 15–42 MB; mem 37→19%; warm RTF 4.0–4.9 (median 4.65). `tests/h5_mlx_profile.json`.
- **Multilingual (§7):** 60-set rel&coh 0.733; natural_hi 0.95; **held-out Hindi 0.929 (13/14) MET**; unseen 8/8; Hinglish naturalness low (1.7b Roman-script limit, separate). `tests/h5_conv_qwen3_1.7b*.json`, `tests/h5_unseen_qwen3_1.7b.json`.
- **Storage:** ≈6.5 MB reclaimed (repo audition duplicates + caches); Rumik/voices/venvs/Git preserved.
- **Regression/privacy:** ruff/compileall clean; **pytest 2199 passed**; synthetic only; no mic/speaker/camera; audio never uploaded; explicit staging.
- **Isolated launch:** text `… .venv/bin/python main.py`; mic+Hinglish voice `… .venv-h5/bin/python main.py m` (both with `FRIDAY_LANGUAGE_MODE=multilingual FRIDAY_MEMORY_ENABLED=false FRIDAY_PRIVATE_SESSION=1 FRIDAY_DB=/tmp/friday-h5/memory.db`).
- **Stop:** awaiting **personal listening approval** (recommend **B — 1.15x gentle**). Do not merge; do not close milestone #3; do not begin Phase 2.

---

## H.5 session 4 (2026-12-06) — CONDITIONAL CLOSURE + storage recovery
**Verdict:** H.5 **conditionally accepted**. User **rejected all Hinglish speech** (Kokoro Beta 4.29, code-switch 4.13, Rumik Ira 5.38, Rumik refined 5.50 — "too artificial") and **deferred advanced human-like Hinglish speech to Phase 5**. Full multilingual *speech* **not** accepted. Not merged; milestone #3 open; Phase 2 not started.
- **Removed Rumik:** deleted rumik engine, prosody module, rumik audition/profile/mlx scripts, rumik-only tests; removed routing + `FRIDAY_HINGLISH_ENGINE` + `softness`. Final runtime never imports mlx/rumik.
- **Hinglish fallback:** English→Hinata, Hindi→`hf_beta`, Hinglish/mixed→**honest text fallback** (full text kept; concise note once/session; no forcing Hindi; lifecycle safe).
- **Storage:** **≈2833 MB reclaimed** (rumik weights 1841.7 + `.venv-h5` 613.6 + audition + Mimi HF 366.8 via API + caches); HF 508→441 MB; Data free 33→39 GiB. Approved assets/`.venv`/Git preserved; `qwen3:4b` retained (not verifiably FRIDAY-exclusive). Manifest `docs/h5_final_deletion_manifest.md`.
- **Regression:** approved models load (Kokoro 1.14x en-us, `hf_beta`, Whisper); **pytest 2191 passed** (−17 obsolete +9 fallback tests); ruff/compileall clean; production validation 30 turns clean.
- **Multilingual:** unseen **8/8 (1.0)**; held-out Hindi **0.786 (11/14)** this run (session 3: 0.929) — 1.7b variance; guidance unchanged. Hinglish naturalness still a limitation (Phase 5).
- **Deferred:** Phase 2 (natural convo/personality/warmth/Hinglish expression), Phase 3 (advanced semantic memory), Phase 4.4 (Hinglish STT), Phase 5 (human-like Hinglish speech, target 8/10). See `TASKS.md`.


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


## Testing Isolation Correction (issue #193 / draft PR #194)

- **Defect:** the default suite called real macOS adapters (`friday.macos.*`) that shell out to `osascript` / `pmset` / `networksetup` / `open` / `shortcuts` with no mock (e.g. `test_system_settings` toggled appearance/volume/mute; `test_macos_control` / `test_apps_windows` launched apps; `test_applescript_shortcuts` ran real `osascript`). This changed the user's appearance, volume and mute state and could open apps / Terminal.
- **Correction:** centralized fail-closed isolation in `src/friday/isolation.py`, auto-enabled by `tests/conftest.py` (`FRIDAY_TEST_MODE=1`) and inherited by child processes (installed at package import). An allowlist runs safe dev commands (git / pytest / ruff / python / gh) for real; known system-control commands route to a deterministic in-memory `SimulatedMacOS`; anything unclassified fails closed (`SystemActionBlockedError`).
- **Coverage:** 70 new isolation tests (`tests/test_isolation_enforcement.py`) across theme, volume, mute, terminal/app launch, windows, network, audio/media, notifications, camera/screenshot, keyboard/mouse, power, child-process propagation, fail-closed, order independence, and normal-runtime preservation. One real-execution timeout test was made deterministic (no real `osascript`).
- **Regression:** pytest 2317 passed (2247 + 70); ruff (`tests/`) and compileall clean; order-independent. Zero real system-changing calls verified (simulated state mutated, `blocked_commands == []`).
- **Policy:** AGENTS.md now mandates non-disruptive development; physical integration tests remain excluded and require separate supervised authorization. Phase 2.3 preserved; Phase 2.4 not started.
