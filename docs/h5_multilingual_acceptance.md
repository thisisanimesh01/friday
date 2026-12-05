# FRIDAY H.5 — Manual Acceptance Recovery (Multilingual Voice & Conversation)

**Milestone:** #3 (kept open) · **Branch:** `fix/friday-h5-multilingual-acceptance`
**Baseline:** main `405c3a5` · **Manually tested candidate:** `6ebe0f7`
**Status:** implemented + synthetic/instrumented validation green; **provisional — awaiting the user's Hindi voice listening approval and focused manual acceptance.** Not merged. Phase 2 not started.

## 1. Manual evaluation baseline (from the user)
| Metric | Score |
|---|---|
| English voice | 7/10 |
| Hindi voice | 3/10 |
| Hinata similarity in Hindi | 1/10 |
| English recognition | 8/10 |
| Hindi recognition | 4/10 |
| Hinglish recognition | 4/10 |
| Hindi pronunciation | 4/10 |
| Response speed | 8/10 |
| Context & memory | 7/10 |
| Natural conversation | 6/10 |
| Overall | 6/10 (avg 5.27) |

English is conditionally accepted; **Hindi is not accepted**. Multilingual fluency is **not** claimed.

## 2. English voice preservation (unchanged)
Kokoro-82M ONNX, approved Hinata English embedding, `en-us` phonemization, approved 1.14x, English streaming synthesis, Whisper Base English STT, `qwen2.5:3b` English model and English personality are all untouched. No approved English asset was modified.

## 3. Hindi / natural-Hinglish voice selection (provisional)
The approved Hinata embedding is an English style vector and is unsuitable for Hindi, so Hindi / natural Hinglish now uses a **native Kokoro Hindi female voice** (no asset modified, English path untouched). The user prefers **`hf_beta`**, so `hf_beta` is the preferred default (`FRIDAY_HINDI_VOICE`); `hf_alpha` is kept only as a matched audition reference:

| Candidate | Type | RTF (24 kHz, warm) | Notes |
|---|---|---|---|
| `hf_beta` | native Kokoro Hindi female | 0.63–0.85 | **preferred default** (`FRIDAY_HINDI_VOICE`) |
| `hf_alpha` | native Kokoro Hindi female | 0.60–0.74 | matched reference only |

Both are real-time capable on the M1. Selection is **provisional** until listening approval. No hosted/paid TTS, no voice cloning.

### Code-switching TTS research (H.5 §3, ≤2 additional candidates, sequential)
`hf_beta` was evaluated first with the H.5 mixed-language speech normalization and `lang="hi"` phonemization (one voice per sentence → no audible mid-sentence voice change). Two additional verified offline candidates were then researched but **not downloaded** (8 GB M1 under critical swap; no large downloads):
| Candidate | Provenance / licence | Size | Why not adopted now |
|---|---|---|---|
| **DviTTS-Nano** (`prakharkhatri/dvitts-nano`) | Fun-CosyVoice3-0.5B base (Apache-2.0); ONNX, CPU/Apple Silicon | ~0.5–1 GB + ~1 GB peak RAM | Adds a new engine + ~1 GB RAM; cross-language "sounds less like the picked voice"; not resource-permitted under swap |
| **Trilavi** (`NeelVerse-Lab/trilavi`) | Apache-2.0 code, OpenRAIL-M weights; ONNX | tiny | Purpose-built one-pass Hinglish, but **immature** (sound-maker still training, renamed Nov 2026) — not production-ready |
Paradee-8M (Kokoro distillation, uses `hf_alpha`) and rumik-oss-3B (3.6 GB / 3.8 GB RAM) were rejected on size/voice grounds. **Decision: keep `hf_beta` provisional; revisit DviTTS-Nano/Trilavi in a memory-healthy window.**

### 3b. English-pronunciation root cause + native code-switch research (H.5 §1, §3, §4)
**User verdict:** `hf_beta` rejected for Hinglish (avg 4.29/10) — Hindi good, **English words pronounced poorly**. `hf_beta` retained for pure Hindi; Hindi-only embeddings are not a Hinglish solution.

**Root cause (verified by phonemizing the actual sentences):** `plan_tts_segments` synthesizes the **whole** mixed sentence in one `lang="hi"` pass with the Hindi-native `hf_beta` voice. espeak-ng *does* detect Latin words, but under `hi` it renders them with British-leaning phonemes and a Hindi timbre — e.g. `problem` → `pɹˈɒbləm` (hi) vs `pɹˈɑːbləm` (en-us), `battery` → `bˈatəɹi` (hi) vs `bˈæɾɚɹi` (en-us). So English words are phonemized as English *phonemes* but in a Hindi voice → perceived as poorly pronounced.

**Native code-switch candidates (researched, not downloaded):**
| Candidate | Licence | Size | Runtime / deps | Blocker |
|---|---|---|---|---|
| **Jugnu Pocket TTS Lite** (`altslate/jugnu-pocket-tts`, 89M) / Base (165M) | code MIT, weights CC-BY-4.0 + use terms | Lite 89M / Base 165M (+ Kyutai Mimi codec) | `jugnu_tts` → torch + Mimi; gated HF (altslate **and** kyutai/pocket-tts) | **Requires a consented reference clip for voice cloning** (none available; personal/unauthorized cloning forbidden) + gated auth + torch absent + unreviewed remote code |
| **indicf5_hindi-english_code_switch** (`Tharshan`, 0.3B) | Apache-2.0 | ~1.2 GB F32 | `trust_remote_code=True` → torch, torchaudio, x-transformers, vocos, transformers | Self-contained (ships 10 authorized ref voices incl. `ritu_hinglish`, no gating) **but** unreviewed remote code + ~2 GB torch install; **blocked by 8 GB M1 memory + unreviewed-code mandate** |
| **DviTTS-Nano / Trilavi** (above) | Apache-2.0 / OpenRAIL-M | small–1 GB | ONNX | immature / adds engine + RAM |

**Public samples reviewed before any download** (Jugnu demo page, indicf5 model card). Jugnu v0 is a research preview (no human listening study, no Indian-accented English, English WER unmeasured, `reschedule` a reliable failure). **No candidate downloaded** — exact blockers: no licensed/authorized female reference voice (Jugnu), gated HF auth, torch dependency absent, and 8 GB M1 at 56 MB free / 88% swap (this session).

**Bounded language-aware phonemization (implemented, provisional, no dictionary):** `plan_code_switch_segments` splits a mixed sentence into per-script runs (Devanagari→`hi`, Latin→`en-us`) and `MultilingualTTS` keeps **one voice** (the native Hindi voice) across every run, so English words get English phonemes without an audible mid-sentence voice change. Gated by `FRIDAY_HINGLISH_CODE_SWITCH=1` (default **off** → approved behaviour unchanged). This is a bounded experiment for the user's listening decision, **not** a claim of native code-switch quality.

### Audition samples (local, gitignored)
Matched **current vs codeswitch** samples for the 8 H.5 sentences + 5 held-out (unfamiliar English words, names, technical terms):
```
PYTHONPATH=src .venv/bin/python scripts/h5_hinglish_codeswitch_audition.py
# current (single lang=hi) vs codeswitch (per-script, one voice):
afplay .h5_voice_samples/codeswitch/current/01_mood.wav
afplay .h5_voice_samples/codeswitch/codeswitch/01_mood.wav
# …02_work_done … 08_farewell, plus 09_name_place … 13_timeline (held-out)
```
Manifest: `.h5_voice_samples/codeswitch/manifest.json`. No mic/speaker activation; audio never uploaded; `.h5_voice_samples/` gitignored. The original `hf_beta`/`hf_alpha` reference set remains via `scripts/h5_hindi_voice_audition.py`.

## 4. Hindi speech normalization (speech-only)
`src/friday/audio/hindi_normalization.py` (new) + `speech_normalize` wiring. Handles danda `।`/double danda `॥` → pauses (never spoken names), vertical bars, sentence punctuation, markdown, emojis, Devanagari + Arabic numerals → Hindi words, currency (₹/$/€/£), common English technical abbreviations, mixed Hindi-English, proper names (preserved), math/technical symbols (converted, not dropped), natural segmentation. Applied **only** to the speech input; displayed text and stored memory are never mutated. 17 regression tests.

## 5. Hindi conversational intelligence repair
**Root cause:** the English-only personality prompt ("Talk in Hinglish sometimes") + a wall of English meta-instructions + a JSON-wrapped user turn overwhelmed the small multilingual model, producing irrelevant / script-inconsistent Hindi.
**Fix (`src/friday/brain.py`):** a concise, **natural-Hinglish** guidance (`_hindi_conversation_guidance`) and **plain-text** prompt framing for Hindi/Hinglish/mixed turns; the English path (persona message + JSON framing) is unchanged. The guidance asks for a warm, casual, intelligent female partner who speaks everyday Hindi naturally mixed with English, keeps English technical terms, avoids heavy/formal Hindi, mirrors the user's language, and imposes **no artificial Hindi/English word ratio**; answers are never hardcoded.
**Matched comparison (5 Hindi prompts, earlier path):** `qwen3:1.7b` 5/5 and `qwen2.5:3b` 5/5 relevant Devanagari, on-topic; grammar still weak (small models). The approved English model (`qwen2.5:3b`) was **not** replaced; the multilingual model stays `qwen3:1.7b`.
**Benchmark harness:** `tests/h5_conversation_scenarios.py` (60 + 20 held-out, ≥12 Hindi held-out) + `scripts/h5_conversation_benchmark.py` (per-dimension scoring + optional local LLM judge). The **full 60+20 × model run and the ≥90% held-out Hindi gate remain deferred**: the 8 GB M1 is under **critical swap (12.9 GB / 14.3 GB used, 22% free memory)** this session, so ~80 model calls are unsafe (H.5 §10–§11). Prior 5-scenario smoke runs (both models, 5/5 relevant+coherent) confirm the harness works. This is the primary remaining machine task for a memory-healthy window.

## 6. Recognition & uncertainty
IndicConformer (Hindi) + Whisper Base preserved; one resident STT per session (unchanged). `MultilingualSpeechPipeline` now clarifies **uncertain, action-like** transcripts (confidence < 0.7 + action verb) instead of dispatching or emitting an unrelated explanation (H.5 §7). Advanced Hinglish STT stays in Phase 4.4.

## 7. Localized safety
Hindi/Hinglish negated commands get a **Hindi** acknowledgement and never dispatch (`localized_ack`, `is_negated_request`, `mentions_action`). Deterministic authorization and exact-target confirmation are unchanged and still fail closed.

## 8. Focused runtime fixes
- **Farewell:** unambiguous goodbye (EN/HI, optionally addressed to Friday) terminates cleanly and localized; quoted/explanatory/hypothetical references and "good night" (social) do not terminate.
- **Offline app routing:** local installed apps launch regardless of connectivity; clearly internet-dependent services are answered honestly offline; unknown targets get an honest clarification. No macOS permission expansion.

## 9. Production validation (30 turns, instrumented)
`tests/h5_production_validation.py` — 30 turns (EN/HI/Hinglish, text + speech fallback) through the real core + pipeline with synthetic STT, an instrumented (non-playing) TTS, a deterministic model and **non-executing dispatch**. Result: **clean, 0 violations**; only the two authorized local launches dispatched; English `en-us` preserved; Hindi danda normalized; localized safety; farewell shutdown; no fabricated execution / unauthorized dispatch / duplicate responses.

## 10. Resources (Apple M1, 8 GB)
One resident LLM + one resident STT; no simultaneous TTS engine residency; lazy init; bounded guards; honest text fallback. Measured this session under **system-wide swap ≈16 GB** (external apps): STT/LLM/TTS kept bounded; no unrelated apps terminated, no memory purge, no macOS settings changed. Separate latency/RSS/swap measurement on a memory-healthy run is part of the pending manual acceptance.

## 11. Regression
- `ruff check tests/` clean; `python -m compileall` clean.
- Full `pytest`: **2182 passed, 1 failed** — the single failure is the known **env-flaky** `test_cli_microphone_activation_m` (2 s subprocess startup window exceeded under system-wide swap; the app prints `friday is online!` when unbuffered — verified environmental, not a regression; CI on Ubuntu unaffected).
- New H.5 tests: normalization 17, localized safety 6, farewell 7, app routing 4, recognition uncertainty 3, scenario integrity 2, production validation 1, **code-switch planning 1** (`test_code_switch_planning` in `tests/test_h4_multilingual_speech.py`).

## 11b. Storage optimization (H.5 §6–§9)
Scoped FRIDAY-only audit + safe cleanup via `scripts/h5_storage_cleanup.py` (dry-run inventory by default). **Measured reclaimed: 800 MB** (df delta 819,252 KB) in the prior session. Removed: Oriserve Swift experimental TTS (153 MB), Whisper Small HF cache (464 MB, targeted HF API, base + shared blobs preserved), obsolete RVC conversion artifacts (pth/zip/index, ~171 MB), blend test WAV, and reproducible caches. **This session:** a follow-up `--execute` removed **6.2 MB** of reproducible caches (`__pycache__`, `.pytest_cache`, `.ruff_cache`; verified script total 6,384 KB). Approved Kokoro/Hinata/IndicConformer/Whisper-base/qwen2.5:3b/qwen3:1.7b untouched. **Ollama `qwen3:4b` (2.5 GB) retained:** it is a user-global Ollama blob (not verifiably FRIDAY-exclusive — shared-resource rule) and the optional local judge for the pending 60+20 benchmark, so it fails the "verified exclusive AND unnecessary" removal test. Full report + retention policy: `docs/h5_storage_cleanup.md`.

## 12. Privacy
Synthetic transcripts/storage only; no protected paths, production memory, credentials or private media; no camera/screenshot/mic/speaker; no paid services; audio/embeddings never uploaded; `*.wav` gitignored; explicit staging only; local secret scans before commit/push.

## 13. Deferred (tracked, not implemented)
Phase 2 (grammar/honorifics/emotional naturalness), Phase 3 (conversation summary quality), Phase 4.4 (advanced Hinglish STT), Phase 6 (broader app control), Phase 8 (broader factual knowledge), Phase 13 (swap).

## 14. Stop condition
Awaiting **personal Hinglish voice approval** (compare `current` vs `codeswitch` samples) and **focused manual acceptance**. Native code-switch models (Jugnu, indicf5) are **blocked** this session (no consented reference voice / gated auth / torch absent / 8 GB M1 memory) — to revisit in a memory-healthy window. Do not merge before approval; do not close milestone #3; do not begin Phase 2.