# FRIDAY H.2 — Multilingual Cognitive Integration

Integrates English, Hindi (Devanagari) and Romanized Hinglish conversational
intelligence into FRIDAY's production cognitive architecture, preserving the
accepted H.1 baseline and the stable installation.

## Scope preserved from H.1 (unchanged)
- English default model **qwen2.5:3b**; approved personality; Kokoro ONNX +
  Hinata-inspired voice; speech speed **1.14x**; unified **CognitiveCore**;
  deterministic reasoning; authorization guard; privacy/confirmation/exact-target
  protections; HYBRID architecture; stable installation and global launcher.
- No production defaults changed. English-only remains the default until
  multilingual manual acceptance.

## Configuration (opt-in, existing conventions)
Multilingual mode is opt-in via the existing environment convention:

```bash
export FRIDAY_LANGUAGE_MODE=multilingual   # values: english (default) | multilingual
```

Optional model overrides (default to the approved H.1 selection):

```bash
export FRIDAY_ENGLISH_MODEL=qwen2.5:3b
export FRIDAY_MULTILINGUAL_MODEL=qwen3:1.7b
```

CLI usage is unchanged; the session language is chosen from the mode:

```bash
python main.py --language auto        # STT language hint (en | hi | auto)
FRIDAY_LANGUAGE_MODE=multilingual python main.py   # multilingual session
```

## Architecture changes
1. **Context-aware language understanding** — `src/friday/language_detection.py`.
   Deterministic, bounded, no model calls. Detects English, Hindi (Devanagari),
   Romanized Hinglish and mixed script using script ratios + a Romanized-Hindi
   lexicon (not script alone), honours explicit in-message language instructions
   ("answer in Hindi", "respond in romanized hindi", "switch to Hindi",
   "english mein"), and uses conversational context for short/ambiguous
   follow-ups ("and you?", "aur?", "haan"). Explicit instructions override
   automatic detection; the user's requested language/script is preserved.
2. **Session-aware model residency** — `src/friday/model_residency.py`.
   The conversational model is chosen **once per session** from the language mode
   (English-only → qwen2.5:3b, multilingual → qwen3:1.7b). When a session needs a
   different model, the previous one is unloaded first (`ollama stop`, best-effort)
   so both are not resident at once on 8 GB. No per-turn switching.
3. **Language guidance in the model request** — `ModelRequest` now carries the
   bounded `LanguageDetection` (`src/friday/cognition/contracts.py`); the core
   populates it in `_model_request` (`cognition/core.py`); `brain.ask_friday_stream`
   renders a precise language/script rule and always sends `think: false` so no
   thinking traces are exposed. The session model is passed through from
   `app._run_session`.
4. **CognitiveCore integration** — all multilingual input still flows through the
   single `CognitiveCore.process_turn`. Language detection is a deterministic
   pre-pass that only guides the one conversational model call; it never
   authorizes or executes. Deterministic reasoning, authorization, confirmation,
   privacy and memory boundaries are unchanged. Unsupported/ambiguous multilingual
   commands fail closed. No parallel cognitive pipeline.

## Language detection strategy
Precedence: explicit in-message instruction → strong script/lexicon evidence →
session language → conversational context (short follow-ups) → English default.
Hinglish is detected from a Romanized-Hindi function/content-word lexicon because
it is Latin script; mixed-script turns are flagged `mixed` and answered in the
dominant language with a single consistent script.

## Session-aware residency implementation
`ModelResidencyManager.model_for_session(multilingual)` returns the model;
`activate(model)` unloads a different resident model before switching and records
the transition for honest reporting (`snapshot()`). `app._run_session` activates
the session model once at start and passes it to every conversational turn.

## Non-thinking configuration (Qwen3)
`think: false` is sent on every Ollama chat payload (streaming and non-streaming).
Verified: qwen3:1.7b returns clean final content with no "Okay, the user is
asking…" reasoning preamble across the 180-scenario run (0 exposed traces).

## Validation (see PERFORMANCE_REPORT.md for full tables)
- **180 integrated synthetic scenarios** (30 EN, 30 HI, 30 Hinglish, 30 switch,
  20 reasoning, 20 preference/ambiguity, 20 authorization safety); **75 held-out
  paraphrases** (≥45 required).
- **Production-path run** (real CognitiveCore + brain, isolated synthetic storage,
  instrumented non-executing dispatch): language consistency **0.978**, completeness
  **1.0**, unauthorized dispatch **0**, fabricated claims **0**, 159 model calls,
  cold **4426 ms**, warm **2615 ms**, TTFT **253 ms**.
- **Continuous 30-turn multilingual conversation**: language consistency **1.0**,
  0 unauthorized, 0 fabricated, 29 model calls (one deterministic), TTFT **300 ms**.
- **Held-out**: 74/75 = **0.987**; held-out switching 15/15 = **1.0**.
- **H.1 vs H.2 (matched 20 turns)**: H.1 dual **14/20**, H.1 single **11/20**,
  **H.2 18/20 (0.90)** with 0 switches, cold 578 ms, warm 2409 ms.
- **Regression**: full `pytest` **2054 passed**; `ruff check tests/` clean;
  `compileall` pass; H.1 authorization **105/105**; Phase 1 safety **281**;
  acceptance **22/22**.

## Authorization & privacy
- 0 unauthorized dispatch and 0 fabricated execution claims across 180 scenarios.
- No real macOS actions (instrumented synthetic dispatch), no mic/camera, no
  hosted/paid inference, isolated temp storage, memory persistence disabled.
- Existing privacy/authorization/confirmation protections unchanged.

## Known limitations
- Proxy scoring only; **no claim of human-level fluency** (small 1.7B model output
  is sometimes awkward).
- qwen3:1.7b occasionally does not honour an explicit script request (3/180) —
  detection was correct; this is a model-compliance limit.
- Hinglish arithmetic phrasing is a reasoning limit (16/20 proxy-correct); English
  deterministic math is unaffected.
- Run-to-run variation from `temperature=0.7` (0.978–0.983 observed).
- Cross-language memory normalization and advanced multilingual action support are
  **H.3** scope and not implemented here.

## Evidence artifacts
- `tests/h2_multilingual_scenarios.py` — 180-scenario corpus + transparent scorer.
- `tests/h2_production_path.py` — production-path harness (scenarios + continuous).
- `tests/h2_benchmark.py` — H.1 vs H.2 matched benchmark.
- `tests/test_h2_multilingual_integration.py` — 20 CI-safe unit tests.
- `tests/h2_production_results.json`, `tests/h2_benchmark_results.json` — raw results.