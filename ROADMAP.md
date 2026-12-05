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

## H.4 — Multilingual Speech Integration (BLOCKED — repair done, NOT merged; PR #183 open)
> **Blocker (2026-12-05):** repair benchmark (90 independent Apple `say` fixtures, one STT model/process, corrected script+number normalization on both sides) — English sem **0.904 PASS** (preserved); **Hindi sem 0.346 FAIL** (<0.85); **Hinglish sem 0.196 FAIL** (<0.80). `small` improves Hindi script-CER (1.02→0.25) but not semantic content and regresses Hinglish + ~2× memory → base retained. `MultilingualSpeechPipeline` not wired into live `friday m` (app.py uses WhisperEngine + English `speak`). 30-turn real-audio e2e 19/30 audio, 0 unauthorized, 0 fabricated. Regression pytest 2139, ruff/compileall clean. **Do NOT merge; H.5 must upgrade Hindi STT and wire live integration.** Evidence: `tests/h4_stt_bench.json`, `tests/h4_e2e30_results.json`, `docs/h4_multilingual_speech.md` §12.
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