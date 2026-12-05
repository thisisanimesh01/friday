# FRIDAY Agent Handoff

## Current checkpoint
- **H.4 BLOCKED — do NOT merge.** PR #183 open, issue #182 open, milestone #3 open. Repair benchmark (90 independent Apple `say` fixtures, one STT model/process, corrected script+number normalization on both sides): English sem **0.904 PASS** (preserved); Hindi sem **0.346 FAIL** (<0.85); Hinglish **0.196 FAIL** (<0.80). `small` improves Hindi script-CER (1.02→0.25) but not semantic content and regresses Hinglish + ~2× memory → base retained as resident. `MultilingualSpeechPipeline` is **not** wired into live `friday m` (app.py uses WhisperEngine + English `speak`). 30-turn real-audio e2e: 19/30 audio, 0 unauthorized, 0 fabricated. Regression pytest 2139, ruff/compileall clean. Evidence: `tests/h4_stt_bench.json`, `tests/h4_e2e30_results.json`, `docs/h4_multilingual_speech.md` §12.
- **H.5 (next, after H.4 unblocked)**: upgrade Hindi STT model (beyond base/small within safe memory), wire `MultilingualSpeechPipeline` into live voice runtime, pronunciation/voice approval (human listening), advanced multilingual actions/memory consistency.
- H.1/H.2/H.3 merged (main `b24584d`); do not reopen.

## Done (H.3, merged)
- Cross-language context, language-independent memory, multilingual reasoning, multilingual authorization; final validation 60 auth + 30 memory + reasoning; merged main `9097791`/`b24584d`. Details in `docs/h3_cross_language_memory_and_safety.md`.

## Next (only after H.4 unblocked + explicit go-ahead)
- H.5: upgrade Hindi STT beyond base/small within safe memory, wire `MultilingualSpeechPipeline` into live `friday m` runtime (language-aware STT/TTS selection), pronunciation/voice approval (human listening), advanced multilingual actions/memory consistency. Phase 2/3/8 not started. Keep one resident model + Kokoro/Hinata TTS; monitor swap (Phase 13).

## Constraints
- Preserve approved personality/voice/model/launcher; no production default changes; synthetic data; privacy scans; explicit staging; no direct main push; no auto-merge beyond approved PR.
- Known limits: proxy scoring (no fluency claim); qwen3:1.7b occasionally ignores explicit script (model-side, H.5); guard clarification text is English (safety-first) so blocked Hindi safety turns score lower on Devanagari script consistency; high system-wide swap (8 GB M1, Phase 13).