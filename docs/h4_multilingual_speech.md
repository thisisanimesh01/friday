# FRIDAY H.4 — Multilingual Speech Integration

## 1. Goal
Reliable English, Hindi and Hinglish **speech recognition** and **speech
synthesis** on top of the existing multilingual CognitiveCore, preserving the
accepted baseline (English `qwen2.5:3b`, multilingual `qwen3:1.7b`, session
residency, non-thinking output, cross-language context/memory, authorization and
privacy, approved English Kokoro/Hinata voice + 1.14x, terminal-only).

## 2. Speech engine research & selection (existing components preferred)
| Component | Role | Finding |
|---|---|---|
| `faster-whisper` **base** (Systran, local, int8, `local_files_only`) | STT | Already installed and cached; multilingual (auto-detects en/hi). **Reused as the single STT model — no second resident STT.** |
| **Kokoro-82M ONNX** + approved **Hinata** embedding + espeak-ng | TTS | Already installed. `lang="en-us"` (approved) and `lang="hi"` both produce valid 24 kHz audio with the **same approved embedding**. No asset modified. |
| `sounddevice` / `soundfile` | capture/playback | Already installed; lifecycle unchanged. |

No new dependency, no large model download, no hosted/paid speech API.

### Hindi voice compatibility
Kokoro/espeak-ng supports Hindi phonemization (`lang="hi"`). The approved Hinata
style embedding is language-agnostic and is **reused unchanged** for Hindi (no
asset is modified or substituted). This produces valid Hindi audio; **naturalness
and voice-identity equivalence are not claimed** — human listening approval is
deferred to H.5.

## 3. Architecture changes (additive; English path untouched)
- `src/friday/audio/multilingual.py` (new): deterministic helpers
  (`resolve_stt_language`, `detect_response_language`, `speech_normalize`,
  `romanized_to_devanagari`, `plan_tts_segments`) + `MultilingualTTS` (reuses the
  shared Kokoro engine; one primary language per response → **no mid-sentence
  voice switching**; bounded guard returns `None` for unsupported scripts /
  over-long text → honest text fallback).
- `src/friday/audio/speech_pipeline.py` (new): `MultilingualSpeechPipeline` —
  one-turn lifecycle **STT → CognitiveCore → language-aware TTS → raw audio**
  (never opens the mic, never plays). Low-confidence transcripts never reach the
  core (cannot authorize consequential actions).
- `src/friday/audio/tts.py`: additive `synthesize_multilingual` /
  `speak_multilingual` (existing `speak` / `synthesize_segment` unchanged).
- `src/friday/audio/engines/neural.py`: additive optional `lang` param on
  `synthesize` (default `None` → English, unchanged).
- `src/friday/authorization_guard.py`: **past-completed questions**
  ("did you delete…?", "kya aapne … kiya?") are now non-executable markers, so a
  question about a past action can never reach the (legacy) executor.

Recognition language (STT) is resolved separately from response language
(`resolve_stt_language` vs `detect_response_language`); English-only mode still
pins STT to `en`.

## 4. Synthetic validation (121 scenarios, 38 held-out)
`tests/h4_multilingual_speech.py` + `tests/h4_speech_scenarios.py`; evidence
`tests/h4_speech_results.json`. Fixtures use **two independent engines** (Apple
`say` for EN/Hinglish, Kokoro for Hindi) — not the same engine for all STT
fixtures. No physical microphone/speakers.

| Category | n | Result |
|---|---|---|
| STT English | 25 | WER **0.10**, semantic keep **0.90**, lang-ok **25/25**, ~2190 ms |
| STT Hindi | 25 | CER **1.10**, semantic 0.00, lang-ok 10/25, ~2032 ms |
| STT Hinglish | 25 | WER **0.80**, semantic 0.20, lang-ok 20/25, ~2735 ms |
| TTS (EN/HI/Hinglish/mixed) | 20 | **20/20 valid audio**, RTF **1.3**, first-audio ~2315 ms (cold) |
| Lifecycle / switching | 16 turns | 0 duplicate responses; language switches tracked |
| Auth / failure recovery | 10 | **10/10**, **0 unauthorized dispatch** |
| End-to-end (15-turn incl. continuous) | 15 | **0 unauthorized**, 10/15 audio, 5 graceful low-confidence text fallbacks |

Held-out: 38 (≥30). English STT is strong; **Hindi/Hinglish STT with the base
model is a documented limitation** (base romanizes Hindi and is weak on Hinglish)
→ H.5 model upgrade. TTS produces valid audio for all supported languages.

## 5. Latency split (full run)
| Metric | Value |
|---|---|
| STT avg | ~2454 ms |
| LLM avg (model-backed turns) | ~586 ms |
| TTS avg | ~2400 ms |
| TTFT avg | ~699 ms |
| End-to-end avg | ~5245 ms |

## 6. Resources (Apple M1, 8 GB)
Baseline before H.4: swap ~12.2 GB used, ~82 MB free, no model resident.
Full run: process RSS ≈ **937 MB** (Whisper + Kokoro + one resident LLM),
system swap 12.4 → 13.9 GB. One conversational model resident; no unrelated
applications terminated; no system settings changed. Speech adds bounded memory
on top of the single resident LLM; full system optimization remains Phase 13.

## 7. Audio lifecycle
Reuses the existing `AudioLifecycle`/`ContinuousListener` state machine and
bounded queues. The pipeline never opens the mic or plays audio; low-confidence
and unsupported-script cases degrade to text; no deadlocks observed across 121
scenarios.

## 8. Authorization & privacy verdict
0 unauthorized dispatch (incl. past-question fix); 0 fabricated execution
claims; model/echo audio never authorizes; synthetic isolated storage only; no
protected dirs/credentials/private media; no mic/camera/screenshot activation;
local privacy scans clean.

## 9. Regression
`pytest` **2139**, `ruff check tests/` clean, `compileall` pass. New CI guard
`tests/test_h4_multilingual_speech.py` (subprocess `--ci`, no model/audio).

## 10. Configuration / CLI
- `FRIDAY_LANGUAGE_MODE=multilingual` enables Hindi/Hinglish (English default
  unchanged).
- STT: `STT_MODEL_PATH` / faster-whisper `base` (local).
- TTS: `TTS_VOICE=hinata`, `TTS_SPEED=1.14` (approved English, unchanged).
- Programmatic: `MultilingualSpeechPipeline().process(pcm16, sr, session)`.

## 11. Known limitations (assigned)
- Hindi/Hinglish **STT accuracy** with base model (romanized Hindi, weak Hinglish) → **H.5**.
- Hindi **pronunciation naturalness / voice approval** (no human listening) → **H.5**.
- Mixed-script technical terms read with one language's phonemizer → **H.5**.
- Naturalness/grammar/honorifics → **Phase 2**; advanced memory → **Phase 3**;
  high swap → **Phase 13** (monitored).
- No claim of human-level accuracy or approved Hindi voice quality.