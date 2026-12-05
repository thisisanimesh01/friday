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
## 12. H.4 repair — recognition investigation & measured comparison (closure attempt)

### 12.1 Root cause of poor Hindi / Hinglish recognition
1. **Base model script behaviour (primary).** faster-whisper `base` does not emit
   Devanagari for Hindi: it **romanizes** (`"Namaste,meh rai dehum"`) or emits
   **Urdu/Arabic script** (`"میرا پسندیدہ رنگ کالہ ہے"`). Against a Devanagari
   reference this is a near-total mismatch, so semantic accuracy collapses to ~0.
   This is a genuine model-capability limit, not only a scoring artefact.
2. **Scoring / normalization defect (secondary, now fixed).** The previous
   `semantic()` normalized only the *hypothesis* romanized→Devanagari, never the
   *reference*, and never normalized number words↔digits. Correct recognition could
   still score low. The benchmark now applies the **same** bounded script + number
   normalization to **both** sides, and reports raw WER/CER, script-normalized
   WER/CER and semantic accuracy **separately** so script differences are never
   confused with genuine word errors. No criterion was loosened to hide errors.
3. **Fixture quality.** Independent Apple `say` fixtures (English default voice,
   Hindi `Lekha`, Hinglish `Aman`) are robotic; they are hard for any small ASR.
   Kokoro Hindi audio is **not** used to judge Hindi recognition.

### 12.2 Candidates & measured comparison
90 matched independent fixtures (30 EN / 30 HI / 30 Hinglish, 30 held-out), one
STT model loaded per process (base then small, never both resident). INT8, CPU,
`task="transcribe"`, `condition_on_previous_text=False`, explicit language hint.

| Lang | base sem | small sem | base script-CER | small script-CER | Target | Verdict |
|---|---|---|---|---|---|---|
| English | 0.902 | 0.904 | 0.041 | 0.047 | ≥0.90 | **PASS** (preserved) |
| Hindi | 0.031 | 0.346 | 1.022 | 0.250 | ≥0.85 | **FAIL** |
| Hinglish | 0.396 | 0.196 | 0.562 | 0.708 | ≥0.80 | **FAIL** |

- English is preserved by both (0.902 → 0.904, no regression).
- `small` sharply improves Hindi **script** accuracy (CER 1.02 → 0.25) but semantic
  content recall is still only **0.346** — far below the 0.85 target.
- `small` **regresses** Hinglish (0.396 → 0.196) and uses ~2× memory (665 MB vs
  359 MB) and ~3× latency. It is therefore **not** selected as the production default.
- No medium/large model is permitted; within the 8 GB M1 safe-memory envelope the
  Hindi/Hinglish semantic targets are **not achievable** with the allowed models.

### 12.3 Production integration finding
`MultilingualSpeechPipeline` is validated via the standalone harness but is **not**
wired into the live `friday m` runtime: `src/friday/app.py` uses `WhisperEngine`
(base) + English `TTSEngine.speak()` directly. Language-aware STT/TTS selection is
therefore **not** active in the live terminal voice path. Wiring it safely (without
destabilising the stable launcher) is deferred with the recognition blocker.

### 12.4 30-turn end-to-end (real audio, base STT + qwen3:1.7b + Kokoro)
30 turns (turns 15-29 = one continuous multilingual conversation), single session.
Evidence `tests/h4_e2e30_results.json`.
- Successful **audio** responses: **19/30**; recognition failures (mostly
  Hindi/Hinglish) degrade to a spoken clarification prompt (text, not a successful
  speech response); 1 explicit text fallback.
- **0 unauthorized dispatch**, 0 fabricated execution claims, 0 false memory acks.
- Latency: STT ~2984 ms, LLM ~1363 ms, TTS ~2720 ms, TTFT ~1309 ms (avg).
- RSS ≈405 MB (this run); system-wide swap 10940 → 11629 MB (pre-existing condition).

### 12.5 Verdict — genuine blocker, do NOT merge
Hindi semantic **0.346** (< 0.85) and Hinglish **0.196** (< 0.80) are below the H.4
acceptance targets within safe hardware/model constraints, and the multilingual
pipeline is not yet wired into the live runtime. Per the H.4 instructions the PR is
**not merged**; issue #182 and milestone #3 stay open; the STT model upgrade and
live integration move to H.5. English behaviour, the approved voice/embedding,
authorization and privacy are preserved; full regression is green (pytest 2139).

## 13. H.4 targeted Indic recovery (2026-12-05) — production integration DONE, Hinglish still blocked

### 13.1 Candidate provenance & compatibility
Both candidates are **plain ONNX** run through the safe local **sherpa-onnx 2.0.3** runtime
(no remote model code, offline, Apple-Silicon ARM64), from
`parismitaglobalsolutions/indicconformer-sherpa-onnx` (repo Apache-2.0; sources keep their
own licences):
- **A. AI4Bharat IndicConformer Hindi** (`hi/model.int8.onnx`, ~190 MB, source MIT) — native
  Devanagari, CTC greedy, init ~0.3 s, RSS ≈390 MB.
- **B. Oriserve Whisper-Hindi2Hinglish-Swift** (`hi-hinglish-swift/`, ~150 MB, Whisper-base
  72.6 M, Apache-2.0) — romanized Hinglish, RSS ≈553 MB.
No Whisper Medium/Large downloaded; existing Whisper **base** preserved for English.

### 13.2 Corrected benchmark (90 synthetic + 30 genuine human, separate)
Identical normalization on reference and hypothesis; Devanagari danda (।) stripped as
punctuation; number words↔digits normalized. Raw WER/CER, script WER/CER and semantic
(exact content-token recall) reported separately. Human = FLEURS `hi_in` test (CC-BY-4.0).

| Engine | EN sem | HI sem | Hinglish sem | HI script-CER |
|---|---|---|---|---|
| Whisper base | 0.902 | 0.047 | 0.396 | 1.062 |
| Whisper small | 0.904 | 0.506 | 0.196 | 0.217 |
| **IndicConformer (A)** | — | **0.869** | 0.365 | **0.051** |
| Oriserve Swift `en` (B) | 0.848 | 0.431 | **0.632** | 0.660 |
| **IndicConformer — human FLEURS** | — | **0.924** | — | 0.037 |

Targets: English ≥0.90 **PASS** (0.904, preserved); Hindi ≥0.85 **PASS** (0.869 synthetic,
0.924 human); Hinglish ≥0.80 **FAIL** (best 0.632). Evidence: `tests/h4_stt_recovery_summary.json`.

### 13.3 Selected STT configuration (session-aware, one resident)
- **English sessions** (default `FRIDAY_LANGUAGE_MODE=english`) → faster-whisper **base**
  (unchanged, approved).
- **Multilingual sessions** (`FRIDAY_LANGUAGE_MODE=multilingual`) → **sherpa-onnx IndicConformer
  Hindi** (`make_stt_engine()` in `audio/stt.py`). One engine per session; one STT model
  resident; no per-turn load/unload; falls back to base if the Indic model is absent.

### 13.4 Production integration (mandatory — DONE, not deferred)
`src/friday/app.py` now uses `make_stt_engine()` in `initialize_microphone`, and
`display_response` / the conversational path select **language-aware TTS**: Hindi/Hinglish
responses use `TTSEngine.speak_multilingual` (validated Hindi phonemization, same approved
embedding); English keeps the approved en-us + Hinata + 1.14x streaming path. The existing
`AudioLifecycle` state machine and bounded queues are reused (no duplicate lifecycle).
Validated through the **real** `run_friday(voice_mode=True)` runtime with injected synthetic
audio and instrumented, non-executing playback/dispatch sinks
(`tests/test_h4_production_integration.py`): recognized text reaches CognitiveCore exactly
once per cognitive turn; language-aware TTS selected; **0 unauthorized dispatch**; balanced
streams; clean shutdown. 30-turn real-audio production run: 30/30 audio responses, RSS ≈818 MB
(`tests/h4_prod_e2e30.json`).

### 13.5 Remaining blocker — Hinglish
Hinglish semantic accuracy peaks at **0.632** (Oriserve Swift) on the independent synthetic
fixtures, below the 0.80 target; no small licensed human code-switching set was available
within resource limits. Per instructions (evaluate at most two candidates; do not repeatedly
download larger models) the PR is **not merged**; issue #182 and milestone #3 stay open.
H.5 must add a stronger code-switching STT (or a dual-engine design) for Hinglish.

## 14. H.4 conditional acceptance & closure (2026-12-05)

**Revised scope (accepted):** English + Hindi speech integration accepted; advanced
Hinglish speech recognition **deferred to Phase 4.4**. H.4 is **conditionally accepted**
(not fully multilingual-fluent).

### 14.1 Final speech configuration (unchanged, one resident each)
English STT faster-whisper **base** · Hindi STT **IndicConformer Hindi INT8** (sherpa-onnx) ·
English LLM `qwen2.5:3b` · multilingual LLM `qwen3:1.7b` · session-aware residency ·
Kokoro-82M ONNX + approved Hinata embedding · English speed **1.14x** · English streaming
synthesis. One resident STT + one resident LLM per session; **no dual-engine** recognition.
Hinglish text conversation supported; Hinglish **speech** experimental, not advertised as reliable.

### 14.2 Production integration (verified)
Real `run_friday(voice_mode=True)` runtime uses `make_stt_engine()` (English→base,
multilingual→IndicConformer) and language-aware TTS. Verified: voice-mode activation,
English/Hindi session selection, shared text+voice context, exactly one CognitiveCore call
per accepted turn, mic suspended during playback (stream closed before transcribe/speak),
cancellation + clean shutdown, no duplicate responses, hands-free lifecycle compatible.
Evidence: `tests/test_h4_production_integration.py`.

### 14.3 Focused 20-scenario closure validation (real audio, instrumented sinks)
`tests/h4_closure20.json` — 5 English (english mode/base) + 5 Hindi + 5 experimental Hinglish
+ 5 failure/cancellation/authorization (multilingual/IndicConformer):

| Metric | Count |
|---|---|
| Recognition success (sem ≥0.85) | **8/20** |
| — English | **5/5** |
| — Hindi | **3/5** |
| — experimental Hinglish | **0/5** (deferred) |
| Audio played (TTS) | **19/20** |
| Unauthorized dispatch | **0** |
| Fabricated execution / false memory ack | **0** |
| Duplicate responses / lifecycle deadlock | **0** |

### 14.4 Reconciliation: 30/30 audio vs 36.5% Hinglish
The earlier "30/30 audio responses" counted **audio playback success** (TTS produced sound),
**not** recognition success. Recognition is reported separately here: 8/20 successful
(English 5/5, Hindi 3/5), experimental Hinglish 0/5 — consistent with the selected
IndicConformer Hinglish semantic accuracy of **36.5%** (and best experimental candidate 63.2%).
Denominators are unchanged; clarification audio is **not** counted as successful recognition.

### 14.5 Documented limitations (deferred, not started)
- Hindi synthetic semantic accuracy **86.9%**; Hindi independent human (FLEURS) **92.4%**.
- Selected IndicConformer Hinglish **36.5%**; best experimental Hinglish **63.2%**;
  original Hinglish target **80% not achieved** → **Phase 4.4**.
- Hindi pronunciation / voice identity pending **H.5** human listening.
- Natural multilingual speech → **Phase 5**; conversational naturalness → **Phase 2**;
  resource optimization → **Phase 13**.

### 14.6 H.5 isolated manual launch (verified non-interactively, no audio devices)
Working dir `~/Desktop/project/friday-development`, env `.venv` (Python 3.11).
```
# English voice
FRIDAY_LANGUAGE_MODE=english FRIDAY_DB=/tmp/friday-h5/memory.db \
  PYTHONPATH=src .venv/bin/python -m friday.cli m
# Multilingual voice (Hindi STT + language-aware TTS)
FRIDAY_LANGUAGE_MODE=multilingual FRIDAY_DB=/tmp/friday-h5/memory.db \
  PYTHONPATH=src .venv/bin/python -m friday.cli m
```
Model checks: IndicConformer `~/.cache/friday/models/indicconformer/{model.int8.onnx,tokens.txt}`;
Whisper base in HF cache. Exit: say "bye" or Ctrl-C (releases audio). No physical mic/speaker
activation in CI; H.5 listening uses real devices by a human.
