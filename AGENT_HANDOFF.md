# FRIDAY Agent Handoff

## Current checkpoint
- **H.4 PARTIAL — production voice integration DONE; Hinglish STT still blocked; do NOT merge.** PR #183 open, issue #182 open, milestone #3 open. Targeted Indic recovery via safe local **sherpa-onnx 2.0.3** (offline, ARM64, plain ONNX): **English** preserved (Whisper base, sem 0.904); **Hindi PASS** (AI4Bharat IndicConformer, sem 0.869 synthetic / **0.924** genuine human FLEURS, script-CER 0.051); **Hinglish FAIL** (best Oriserve Swift 0.632 < 0.80). **Production integration COMPLETE**: `app.py` `make_stt_engine()` (session-aware STT) + language-aware TTS (Hindi/Hinglish `speak_multilingual`, English approved streaming unchanged); validated via real `run_friday(voice_mode=True)` (CI `tests/test_h4_production_integration.py`) + 30-turn real-audio e2e (30/30 audio, RSS 818 MB). Regression pytest **2142**, ruff/compileall clean. Evidence: `tests/h4_stt_recovery_summary.json`, `tests/h4_prod_e2e30.json`, `docs/h4_multilingual_speech.md` §13.
- **H.5 (next)**: stronger code-switching (Hinglish) STT to reach ≥0.80 (production integration + Hindi already landed). Pronunciation/voice approval (human listening) still pending.
- H.1/H.2/H.3 merged (main `b24584d`); do not reopen.

## Done (H.3, merged)
- Cross-language context, language-independent memory, multilingual reasoning, multilingual authorization; final validation 60 auth + 30 memory + reasoning; merged main `9097791`/`b24584d`. Details in `docs/h3_cross_language_memory_and_safety.md`.

## Next (only after H.4 unblocked + explicit go-ahead)
- H.5: upgrade Hindi STT beyond base/small within safe memory, wire `MultilingualSpeechPipeline` into live `friday m` runtime (language-aware STT/TTS selection), pronunciation/voice approval (human listening), advanced multilingual actions/memory consistency. Phase 2/3/8 not started. Keep one resident model + Kokoro/Hinata TTS; monitor swap (Phase 13).

## Constraints
- Preserve approved personality/voice/model/launcher; no production default changes; synthetic data; privacy scans; explicit staging; no direct main push; no auto-merge beyond approved PR.
- Known limits: proxy scoring (no fluency claim); qwen3:1.7b occasionally ignores explicit script (model-side, H.5); guard clarification text is English (safety-first) so blocked Hindi safety turns score lower on Devanagari script consistency; high system-wide swap (8 GB M1, Phase 13).