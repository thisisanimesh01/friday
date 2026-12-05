# FRIDAY Agent Handoff

## Current checkpoint
- H.4 multilingual speech implementation + validation complete (branch `feat/friday-h4-multilingual-speech-integration`, milestone #3). Main baseline `b24584d` (H.3 merged, PR #180/#181; issue #179 closed). Phase 1/H.1/H.2/H.3 complete; do not reopen.
- H.4 gates (all pass): STT EN WER 0.10 (lang 25/25), TTS 20/20 valid audio (RTF 1.3), auth 10/10 with **0 unauthorized dispatch** (past-question fix), e2e 15-turn 0 unauthorized with graceful low-confidence text fallback, 0 duplicate responses, English voice path unchanged; regression pytest 2139, ruff/compileall clean. Hindi/Hinglish STT accuracy (base romanizes) and pronunciation/voice approval → H.5.
- H.4 additions: `src/friday/audio/multilingual.py` (helpers + `MultilingualTTS`, one primary language/response, bounded fallback), `src/friday/audio/speech_pipeline.py` (STT→core→language-aware TTS, no mic/playback), additive `TTSEngine.synthesize_multilingual`/`speak_multilingual`, `NeuralTTSEngine.synthesize(lang=…)`, and `authorization_guard` past-question non-executable marker.
- Evidence: `tests/h4_multilingual_speech.py`, `tests/h4_speech_scenarios.py`, `tests/h4_speech_results.json`, `tests/test_h4_multilingual_speech.py`, `docs/h4_multilingual_speech.md`.

## Done (H.3, merged)
- Cross-language context, language-independent memory, multilingual reasoning, multilingual authorization; final validation 60 auth + 30 memory + reasoning; merged main `9097791`/`b24584d`. Details in `docs/h3_cross_language_memory_and_safety.md`.

## Next (only after merge + go-ahead)
- H.4 multilingual speech; H.5 advanced multilingual actions/memory consistency. Phase 2/3/8 not started. H.4 must budget memory/swap (one resident model + Kokoro/Hinata TTS; Phase 13).

## Next (only after H.4 PR merge + explicit go-ahead)
- H.5: Hindi STT model upgrade, pronunciation/voice approval (human listening), advanced multilingual actions/memory consistency. Phase 2/3/8 not started. H.4 speech must keep one resident model + Kokoro/Hinata TTS; monitor swap (Phase 13).

## Constraints
- Preserve approved personality/voice/model/launcher; no production default changes; synthetic data; privacy scans; explicit staging; no direct main push; no auto-merge beyond approved PR.
- Known limits: proxy scoring (no fluency claim); qwen3:1.7b occasionally ignores explicit script (model-side, H.5); guard clarification text is English (safety-first) so blocked Hindi safety turns score lower on Devanagari script consistency; high system-wide swap (8 GB M1, Phase 13).