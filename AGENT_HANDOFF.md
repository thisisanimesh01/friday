# FRIDAY Agent Handoff

## H.5 — Manual Acceptance Recovery (implemented; BLOCKED — hard feasibility stop on genuine bilingual voice)
Branch `fix/friday-h5-multilingual-acceptance` (from main `405c3a5`). Not merged; milestone #3 open; Phase 2 not started.
- **BOTH Kokoro Hinglish approaches rejected:** Beta 4.29/10, language-aware code-switch 4.13/10. The code-switch experiment was **REMOVED**: `src/friday/audio/multilingual.py` reverted to the approved single-language path (5640aec); `scripts/h5_hinglish_codeswitch_audition.py`, its test, and all `.h5_voice_samples/` WAVs deleted. **Do not run another Kokoro phonemization/segmentation experiment for Hinglish.**
- **Native bilingual engines researched + remote code reviewed, but BLOCKED (no synthesis evidence):** Jugnu Pocket TTS (Lite 89M / Base 165M; MIT code, CC-BY-4.0 weights) — needs a **consented reference clip** (none available) + **gated HF** (altslate + kyutai/pocket-tts) + torch + Mimi + unreviewed code. IndicF5 (0.3B, 1.36 GB, Apache-2.0, self-contained w/ 10 authorized ref voices incl. `ritu_hinglish`) — remote code **reviewed** (standard F5-TTS, no exfiltration) but needs **torch** + ~2.5–3.5 GB peak; this 8 GB M1 has **109 MB free / 587 MB swap free**. Nothing downloaded.
- **Hardware preflight:** 109 MB unused, 587 MB swap free (≈93% swap), load ≈5, 40 GB disk. Resource-intensive eval does not permit; no apps terminated/purged, no macOS changes.
- **Preserved:** English Kokoro/Hinata/en-us/1.14x/streaming; pure Hindi `hf_beta`; LLMs/STT/personality/memory/reasoning/authorization.
- **Speech normalization (speech-only):** `src/friday/audio/hindi_normalization.py` (danda pauses, numerals, currency, markdown/emoji, mixed, proper names).
- **Conversation fix (natural Hinglish):** `brain.py` warm/casual natural-Hinglish guidance + plain-text prompt. Smoke 5/5 rel+coh on both models; full 60+20 benchmark + ≥90% held-out gate **deferred** (memory: 109 MB free / 587 MB swap).
- **Safety/runtime:** localized Hindi negated acks (no dispatch); uncertain-action clarification; EN/HI farewell; offline app routing.
- **Storage:** `scripts/h5_storage_cleanup.py` (dry-run default) — **800 MB (prior) + ~13 MB (this session: 6.4 MB caches + ~7 MB rejected WAVs)**; approved models untouched; `qwen3:4b` retained. Report: `docs/h5_storage_cleanup.md`.
- **Validation:** 30-turn instrumented run 0 violations; ruff/compileall clean; pytest **2182 passed, 0 failed** (the recurring `test_cli_microphone_activation_m` was fixed **without weakening the assertion** — `stdin=DEVNULL` clean-EOF exit + bounded 20 s wait).
- **Next (hard stop):** needs a memory-healthy machine (≥4 GB free) and, for Jugnu, an authorized female reference voice + HF terms acceptance; then native bilingual audition + 60+20 benchmark + focused manual acceptance. Docs: `docs/h5_multilingual_acceptance.md` §0/§14.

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