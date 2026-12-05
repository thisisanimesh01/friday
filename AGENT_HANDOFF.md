# FRIDAY Agent Handoff

## H.5 — Manual Acceptance Recovery (implemented; PROVISIONAL — awaiting Hindi voice approval)
Branch `fix/friday-h5-multilingual-acceptance` (from main `405c3a5`). Not merged; milestone #3 open; Phase 2 not started.
- **Hindi / natural-Hinglish voice:** native Kokoro **`hf_beta` (preferred default)** / `hf_alpha` (reference); English Hinata untouched. Samples: `PYTHONPATH=src .venv/bin/python scripts/h5_hindi_voice_audition.py` → `afplay .h5_voice_samples/hf_beta/01_mood.wav` (8 matched Hinglish sentences). Code-switching candidates DviTTS-Nano / Trilavi researched, not downloaded.
- **Speech normalization (speech-only):** `src/friday/audio/hindi_normalization.py` (danda pauses, numerals, currency, markdown/emoji, mixed, proper names).
- **Conversation fix (natural Hinglish):** `brain.py` warm/casual natural-Hinglish guidance (everyday Hindi + English, English tech terms kept, no formal Hindi, no artificial ratios) + plain-text prompt (root cause: English persona + JSON framing). Smoke 5/5 rel+coh on both models; full 60+20 benchmark + ≥90% held-out gate PENDING (8 GB M1 under critical swap 12.9/14.3 GB).
- **Safety/runtime:** localized Hindi negated acks (no dispatch); uncertain-action clarification; EN/HI farewell; offline app routing (local vs internet, unknown clarifies).
- **Storage:** `scripts/h5_storage_cleanup.py` (dry-run default) — **800 MB reclaimed**; approved models untouched. Report: `docs/h5_storage_cleanup.md`.
- **Validation:** 30-turn instrumented run 0 violations; ruff/compileall clean; pytest **2182 passed, 0 failed** (incl. `test_cli_microphone_activation_m`; CI unaffected).
- **Next:** user Hindi voice listening approval + focused manual acceptance; then the 60+20 conversational benchmark on a memory-healthy machine. Docs: `docs/h5_multilingual_acceptance.md`.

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