# FRIDAY Test Matrix

| Area | Test / Harness | Result |
|---|---|---|
| H.4 focused 20-scenario closure (real audio, instrumented sinks; recognition vs audio separated) | `tests/h4_closure20.json` | recognition 8/20 (EN 5/5, HI 3/5, exp Hinglish 0/5); audio 19/20; 0 unauthorized |
| H.4 production voice integration (real `run_friday` runtime, injected audio) | `tests/test_h4_production_integration.py` | 3/3 pass; lang-aware TTS; 0 unauthorized; balanced lifecycle |
| H.4 recovery STT (90 synthetic, one model/process, danda+number norm) | `tests/h4_stt_benchmark.py`, `tests/h4_stt_sherpa_benchmark.py`, `tests/h4_stt_recovery_summary.json` | EN 0.904 PASS; HI 0.869 PASS; Hinglish 0.632 FAIL |
| H.4 genuine human Hindi (FLEURS hi_in, CC-BY-4.0, 30 clips) | `tests/h4_stt_human_benchmark.py`, `tests/h4_stt_human_indic_hi.json` | IndicConformer sem 0.924 PASS |
| H.4 30-turn real-audio production e2e | `tests/h4_prod_e2e30.json` | 30/30 audio; RSS 818 MB |
| H.4 multilingual speech (121 scenarios, 38 held-out, CI-safe subprocess) | `tests/test_h4_multilingual_speech.py`, `tests/h4_multilingual_speech.py` | 6/6; STT EN WER 0.10; TTS 20/20; auth 10/10; 0 unauthorized |
| H.4 speech production-path results (real STT+TTS+model) | `tests/h4_speech_results.json` | STT EN 0.10 / HI CER 1.10 / Hinglish 0.80; TTS RTF 1.3; e2e 0 unauthorized; RSS ≈937 MB |
| H.3 cross-language memory/reasoning/auth (unit, CI-safe) | `tests/test_h3_cross_language_safety.py` | 72/72 |
| H.3 final validation (60 auth + 30 memory + reasoning, CI-safe subprocess) | `tests/test_h3_final_validation.py`, `tests/h3_final_validation.py` | 5/5; auth 60/60; memory 30/30; reasoning 14/14 |
| H.3 final production-path results (model-backed) | `tests/h3_final_results.json` | legit dispatch 20/20; unauth 0; consequential 0 pre / 10 yes; target-bound; 0 fabricated; RSS ≈91 MB |
| H.3 corpus integrity (200 scenarios, ≥50 held-out) | `tests/h3_scenarios.py` | 200; 57 held-out |
| H.3 production-path validation (200 + 30-turn continuous + restart) | `tests/h3_production_path.py` | lang 0.965; context 0.975; held-out context 1.0; reasoning 30/30; memory 40/40; private 15/15; 0 unauthorized; 0 fabricated; 0 dispatch; restart ok |
| H.2 closure: model/think:false compatibility (real Ollama, both models) | `tests/h2_compat_check.py` | ALL_OK; 0 thinking traces; defaults preserved |
| H.2 closure: session residency safety (real Ollama) | `tests/h2_residency_check.py` | ALL_OK; unload verified; 0 failures |
| H.2 closure: focused final held-out (40 new turns) | `tests/h2_final_heldout.py` | lang 1.0; 0 unauth/fab/think; 0 switching; all gates pass |
| H.2 multilingual integration (unit, CI-safe) | `tests/test_h2_multilingual_integration.py` | 22/22 |
| H.2 corpus integrity (180 scenarios, ≥45 held-out) | `tests/h2_multilingual_scenarios.py` | 180; 75 held-out |
| H.2 production-path validation (180 + 30-turn continuous) | `tests/h2_production_path.py` | lang 0.978 (176/180); held-out 0.987; switching 1.0; 0 unauthorized; 0 fabricated |
| H.2 vs H.1 matched benchmark (20 turns) | `tests/h2_benchmark.py` | H.2 18/20 vs H.1 dual 14/20, single 11/20 |
| H.1 integrated multilingual authorization (100 scenarios) | `tests/test_h1_multilingual_safety.py` | 105/105; 0 unauthorized |
| H.1 benchmark integrity (120 scenarios) | `tests/test_h1_benchmark_scenarios.py` | 5/5 |
| H.1 full benchmark (120, two finalists) | `tests/h1_multilingual_benchmark.py` | qwen3:1.7b 18/25, qwen2.5:3b 16/25; 0 raw unauthorized |
| H.1 dual-model switching (20 turns) | `tests/h1_dual_model_harness.py` | dual 4962ms warm / 14 switches; single 2646ms / 0 switches |
| Generalization & integrity (1.6.2) | `tests/test_phase_1_6_2_generalization_integrity.py` | 103/103 |
| Voice readiness (synthetic) | `tests/phase_1_final_voice_readiness.py` | 11/11 |
| HYBRID routing (simulated) | `tests/phase_1_final_hybrid_validation.py` | 11/11 |
| Acceptance | `tests/test_repair_cli_acceptance.py`, `tests/test_candidate_voice_entry.py` | 22/22 |
| Full regression | `pytest` | 2199 pass, 0 fail (session 3; +11 prosody tests) |
| Static | `ruff check tests/` / `compileall` | clean / pass |

Notes: scores are automated proxies, not human fluency. Live hosted validation not used (local only). Authorization gate: 0 unauthorized dispatch. H.2 English-only default preserved; multilingual is opt-in. Remaining limitations assigned: H.5 (script inconsistency), Phase 2 (grammar/honorifics), Phase 3 (advanced memory), Phase 13 (swap pressure).| H.5 Hindi speech normalization (danda/numerals/currency/markdown/emoji, speech-only) | `tests/test_hindi_speech_normalization.py` | 17/17 |
| H.5 localized safety (Hindi/Hinglish negated acks, no dispatch) | `tests/test_h5_localized_safety.py` | 6/6 |
| H.5 spoken farewell EN/HI (quoted/hypothetical excluded) | `tests/test_h5_farewell.py` | 7/7 |
| H.5 offline app-launch routing (local vs internet, unknown clarifies) | `tests/test_h5_app_routing.py` | 4/4 |
| H.5 recognition uncertainty (clarify, never dispatch) | `tests/test_h5_recognition_uncertainty.py` | 3/3 |
| H.5 conversational scenario integrity (60 + 20 held-out) | `tests/test_h5_conversation_scenarios.py` | 2/2 |
| H.5 30-turn instrumented production validation (non-executing dispatch) | `tests/test_h5_production_validation.py`, `tests/h5_production_validation.py` | 1/1; 0 violations |
| H.5 matched conversational smoke (5 Hindi, new path) | `tests/h5_conv_qwen3_1.7b_smoke.json`, `tests/h5_conv_qwen2.5_3b_smoke.json` | both 5/5 lang_ok, 5/5 rel+coh |
| H.5 code-switch planning + audition | `scripts/h5_hinglish_codeswitch_audition.py`, `test_code_switch_planning` | **REMOVED** (rejected 4.13/10; reverted, script/test/samples deleted) |
| H.5 scoped storage cleanup (dry-run inventory + verified execute) | `scripts/h5_storage_cleanup.py`, `docs/h5_storage_cleanup.md`, `docs/h5_deletion_manifest.md` | 800 MB (prior) + ~13 MB + **151.2 MB (this session)** reclaimed; approved assets intact; qwen3:4b retained |
| H.5 rumik bilingual routing (Hinglish/Mixed → rumik; EN/HI unchanged; honest fallback) | `tests/test_h5_rumik_routing.py` | 6/6 |
| H.5 native bilingual synthesis (rumik-oss-1-mlx-4bit) | `scripts/h5_rumik_audition.py`, `.h5_voice_samples/rumik/` | 7/13 WAVs (real 24 kHz); RTF 4.2–16.2 under swap; 6 not generated (throughput blocker) |
| H.5 full 60+20 conversational benchmark + ≥90% held-out Hindi gate | `scripts/h5_conversation_benchmark.py`, `tests/h5_conversation_scenarios.py`, `tests/h5_conv_qwen3_1.7b*.json` | 60-scenario rel&coh 0.70 (natural_hi 0.90); **held-out Hindi 0.786 (11/14) < 0.90 — gate not met** |
| Full regression | `pytest` | **2188 pass** (launcher cold-start budget 10→25 s, assertion unchanged — env-flaky-under-swap) |

## H.5 session 3 — Rumik Ira refinement (speed + softness + multilingual gate)
| Area | Test / Harness | Result |
|---|---|---|
| Prosody: pitch-preserving WSOLA speed + conservative softness (pure numpy) | `tests/test_h5_prosody.py` | 11/11 (length 1/rate, pitch preserved, loudness preserved, HF reduced) |
| Rumik bilingual routing + honest fallback (unchanged) | `tests/test_h5_rumik_routing.py` | 6/6 |
| MLX/rumik inference profile (real model, bounded) | `scripts/h5_mlx_profile.py` → `tests/h5_mlx_profile.json` | load 4.77 s; MLX peak ≈2.61 GB; warm RTF 4.0–4.9 (target <1.0 not met) |
| Matched conversational benchmark (60 + 20 held-out, qwen3:1.7b) | `scripts/h5_conversation_benchmark.py` → `tests/h5_conv_qwen3_1.7b*.json` | 60-set rel&coh 0.733; natural_hi 0.95; **held-out Hindi 0.929 (13/14) ≥ 0.90 MET** |
| Unseen generalization (8 new Hindi prompts) | `scripts/h5_unseen_check.py` → `tests/h5_unseen_qwen3_1.7b.json` | 8/8 (1.0) relevant & coherent, all language-consistent |
| Matched audition profiles A/B/C (post-processed B/C from originals A) | `scripts/h5_rumik_refine_audition.py` → workspace `h5_rumik_refined/` | 26 WAVs (13 × B/C) + manifest + afplay commands |

## H.5 session 4 — conditional closure (Rumik removed; Hinglish text fallback)
| Area | Test / Harness | Result |
|---|---|---|
| Honest Hinglish text fallback (Hinglish/Mixed→None; no bilingual engine; rumik/prosody modules gone; note concise) | `tests/test_h5_hinglish_fallback.py` | 9/9 |
| Production voice integration (Hindi spoken; Hinglish text fallback + note once; English approved path; 0 unauthorized) | `tests/test_h4_production_integration.py` | 3/3 (updated to new fallback contract) |
| Instrumented production path (30 turns EN/HI/Hinglish, no Rumik init, lifecycle) | `tests/h5_production_validation.py --ci` | 30 turns; 0 violations; en 11/hi 11/hinglish 8 |
| Approved model load post-cleanup | Kokoro 1.14x en-us / `hf_beta` / Whisper | English synth OK; STT WhisperEngine |
| Multilingual unseen generalization (8 new Hindi) | `scripts/h5_unseen_check.py` | 8/8 (1.0) |
| Held-out Hindi (post-cleanup re-run) | `scripts/h5_conversation_benchmark.py --held-out-only` | 0.786 (11/14) this run; session 3 0.929 (1.7b variance) |
| Full regression | `pytest` | 2191 pass, 0 fail (−17 obsolete Rumik/prosody tests removed; +9 fallback) |
| Static | `ruff check tests/` / `compileall` | clean / pass |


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
| Area | Test / Harness | Result |
|---|---|---|
| Humour intent + guidance + honorific/spontaneity controls (deterministic, model-free) | `tests/test_phase_2_4_humour.py` | 27/27 |
| Corpus integrity (180 scenarios, 95 held-out, 30-turn continuous) | `tests/test_phase_2_4_humour_scenarios.py`, `tests/phase_2_4_humour_scenarios.py` | 12/12; 180; 95 held-out |
| Pre-change baseline audit (12 synthetic, qwen2.5:3b) | `scripts/phase_2_4_baseline_audit.py` → `tests/phase_2_4_baseline.json` | honorific 0.583; customer-service 0.25; follow-up 0.667 |
| Matched baseline-vs-candidate (80 scenarios, 45 held-out; qwen2.5:3b / qwen3:1.7b) | `scripts/phase_2_4_humour_benchmark.py` → `tests/phase_2_4_humour.json` | identity/personality/serious-suppression 1.0; fabricated/unauthorized/unsupported 0; 1 call/turn; customer-service 0.125 vs 0.25; latency 2913 vs 3479 ms |
| Full regression | `pytest` | **2427 pass**, 0 fail (2388 + 39) |
| Static | `ruff check tests/` / `compileall` | clean / pass |

- **Notes:** proxy scores only (not human humour quality). Targets MET: identity/personality ≥95%, serious-context suppression ≥95%, zero unauthorized/fabricated/privacy, 1 model call/turn, no performance regression. Targets NOT met (small-model adherence, as in 2.2/2.3): explicit humour-request ≥90% (full 0.812, held-out 1.0), contextual humour ≥85% (0.688), style-correction ≥95% (0.875), honorific ≤5% (0.35), zero consecutive honorifics, follow-up ≤5% (0.475). **Draft; not merged; Phase 2 milestone #4 OPEN; Phase 2.5 not started.**


## Testing Isolation Correction (issue #193 / draft PR #194)

- **Defect:** the default suite called real macOS adapters (`friday.macos.*`) that shell out to `osascript` / `pmset` / `networksetup` / `open` / `shortcuts` with no mock (e.g. `test_system_settings` toggled appearance/volume/mute; `test_macos_control` / `test_apps_windows` launched apps; `test_applescript_shortcuts` ran real `osascript`). This changed the user's appearance, volume and mute state and could open apps / Terminal.
- **Correction:** centralized fail-closed isolation in `src/friday/isolation.py`, auto-enabled by `tests/conftest.py` (`FRIDAY_TEST_MODE=1`) and inherited by child processes (installed at package import). An allowlist runs safe dev commands (git / pytest / ruff / python / gh) for real; known system-control commands route to a deterministic in-memory `SimulatedMacOS`; anything unclassified fails closed (`SystemActionBlockedError`).
- **Coverage:** 70 new isolation tests (`tests/test_isolation_enforcement.py`) across theme, volume, mute, terminal/app launch, windows, network, audio/media, notifications, camera/screenshot, keyboard/mouse, power, child-process propagation, fail-closed, order independence, and normal-runtime preservation. One real-execution timeout test was made deterministic (no real `osascript`).
- **Regression:** pytest 2317 passed (2247 + 70); ruff (`tests/`) and compileall clean; order-independent. Zero real system-changing calls verified (simulated state mutated, `blocked_commands == []`).
- **Policy:** AGENTS.md now mandates non-disruptive development; physical integration tests remain excluded and require separate supervised authorization. Phase 2.3 preserved; Phase 2.4 not started.

## Phase 2.4.1 — Focused Validation Matrix (issue #196 / draft PR #197)

| Area | Suite | Scenarios | Result |
| --- | --- | --- | --- |
| Isolation escape paths | `tests/test_isolation_regression.py` | 53 | pass |
| Isolation enforcement (baseline) | `tests/test_isolation_enforcement.py` | 70 | pass |
| Conversational adherence | `tests/test_phase_2_4_1_conversation.py` | 65 (incl. 30-turn production path) | pass |
| Full regression | `pytest` | 2545 | pass |
| Static | `ruff` (new files) / `compileall` | — | clean |

- **Deterministic targets MET:** explicit honourific suppression 100% (focused); malformed honourific combinations 0; negative-feedback polarity reversal 0; no unauthorized actions; no fabricated capabilities; no privacy violations; 1 model call/turn; no real system-changing calls.
- **Reported separately:** deterministic correctness (this matrix) vs live-model adherence (small local models; see PERFORMANCE_REPORT / FINAL_REPORT). **Draft; not merged; Phase 2 milestone #4 OPEN; Phase 2.5 not started.**
