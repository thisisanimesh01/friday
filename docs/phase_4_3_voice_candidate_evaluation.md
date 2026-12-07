# FRIDAY Phase 4.3 — Voice Candidate Evaluation & Audition Preparation

**Date:** 2026-12-07
**Baseline:** main `ef971b3`, 2803 tests, Phase 4.2 complete.
**Scope:** evaluation and audition *preparation* only. **No production voice changed. No audio auto-played. No paid services. No voice cloning of a real person. No copyrighted movie audio.** Audition files are synthetic text only, stored inside the authorized workspace (`audition/phase_4_3/`, gitignored).

## 1. Candidate comparison (verified from official Hugging Face model cards, 2026-12-07)

| Candidate | Repo (official) | License | Params / size | Languages / code-switch | Deps | M1 8 GB | Offline | Evaluated here |
|---|---|---|---|---|---|---|---|---|
| **Kokoro hf_beta** (approved baseline) | https://huggingface.co/hexgrad/Kokoro-82M | Apache-2.0 | 82M / ~338 MB | hi, en / no | kokoro-onnx + onnxruntime (already in FRIDAY) | Yes (measured 652 MB peak) | Yes | **Yes** |
| **Indus Pocket TTS** | https://huggingface.co/Indus-Labs/indus-pocket-tts | CC-BY-4.0 weights; MIT scripts/runtime | 110M / ~438 MB | hi, hinglish / **yes** | CPU PyTorch + `pocket-tts` + HF hub | ~1.2 GB (vendor) | Yes | Blocked (gated codec) |
| **Saryps Pocket TTS Hindi** | https://huggingface.co/saryps-labs/pocket-tts-hindi | CC-BY-4.0 weights; MIT runtime | 109.5M / 219 MB BF16 (+240 MB ONNX) | hi / no (not systematically tested) | `pocket-tts` + reference WAV, or native ONNX build | ~1.2–1.3 GB (vendor) | Yes | Blocked (gated codec / ONNX asset 404) |
| **Jugnu Pocket TTS** | https://huggingface.co/altslate/jugnu-pocket-tts | CC-BY-4.0 weights; MIT code | 89M (Lite) / 165M (Base) | hi, en, hinglish / **yes** | HF account + accepted terms + Kyutai Mimi codec (own account) + PyTorch | ~1.5 GB (vendor) | Yes | Blocked (gated) |

All four are **free**; all weights are CC-BY-4.0 (Kokoro Apache-2.0); all runtimes MIT. None is a paid service.

## 2. Controlled evaluation outcome (one candidate at a time, isolated venv)

An isolated Python 3.11 venv (`/tmp/friday_eval_venv`, outside the FRIDAY production environment) was used with CPU PyTorch + `pocket-tts`. The production venv and voice assets were **not** modified.

### 2.1 Kokoro hf_beta — evaluated
Generated 8 audition WAVs (synthetic text) + metrics. Measured on this M1 8 GB:
- Model size **338.1 MB**; startup **0.62 s**; time-to-first-audio **0.84 s**.
- Per-item latency 0.84–3.05 s; real-time factor (first item) 2.31.
- **Peak RSS 651.8 MB**; offline; **0 synthesis failures**.
- With a bounded synthetic "local LLM" load present: 2.47 s (no failure).

### 2.2 Indus / Saryps / Jugnu — blocked (documented, not bypassed)
- **Indus & Saryps (PyTorch path):** the `pocket-tts` runtime loads the **Mimi audio codec from `kyutai/pocket-tts`, which is gated (`gated: auto`)**. Unauthenticated download returns **401 Unauthorized**. Accepting a third-party license / creating an HF account on the user's behalf is **not authorized**, so the candidate is stopped and documented.
- **Saryps (native ONNX path):** the self-contained ONNX bundle is ungated, but its first-run CMake build fetches `onnxruntime-osx-universal2-1.23.2.tgz`, which returns **404 (upstream asset missing)**. Build fails; candidate stopped and documented.
- **Jugnu:** the model repo is **gated** (requires HF login + accepted conditions + the Kyutai codec fetched with the user's own account). Blocked.

No gating was bypassed and no credentials were used.

## 3. Audition dataset (identical synthetic texts across compatible candidates)

`AUDITION_TEXTS` (in `scripts/phase_4_3_audition.py`), one speaker per response:
1. `01_natural_english` — "Hello, I am Friday. How can I help you today?"
2. `02_devanagari_hindi` — "नमस्ते, मैं फ्राइडे हूँ। आज आप कैसे हैं?"
3. `03_roman_hindi` — "Aaj mausam accha hai, chalo bahar chalte hain."
4. `04_everyday_hinglish` — "Mera phone battery low hai, please charger la do."
5. `05_technical_hinglish` — "Server RAM 16GB hai, API config update kar do."
6. `06_gentle_emotional` — "Bilkul, main aapki madad karungi. Aap bas thoda intezaar kijiye."
7. `07_professional_assistant` — "Aapka appointment kal subah das baje set hai."
8. `08_longer_conversational` — (longer code-switched paragraph).

Generated (Kokoro baseline): `audition/phase_4_3/kokoro/{01..08}_*.wav` + `metrics.json` + `eval.json`.

## 4. Architecture (isolated, disabled by default)

- `src/friday/audio/candidates.py` — lightweight `CandidateInfo` registry (all `enabled=False`, Jugnu `gated=True`) + `experimental_voice_profile()` producing non-custom `VoiceProfile`s. No heavy imports.
- `scripts/phase_4_3_audition.py` / `scripts/phase_4_3_eval.py` — isolated, no-playback generation + measurement (safe entrypoint).
- Reuses `VoiceProfile`/`VoiceRegistry`/`VoiceRouter`; candidates are never auto-selected; honest text fallback and approved voices (Hinata 1.14x, `hf_beta`) unchanged; safe rollback preserved; future unified human voice unaffected.

## 5. Recommendation for manual listening (strongest two)

1. **Kokoro hf_beta (baseline)** — the only candidate executable now; use as the reference to beat.
2. **Indus Pocket TTS (Inaya)** — best documented everyday **Hinglish** fit (110M, CC-BY-4.0, CPU, ~1.2 GB); **blocked only by the gated codec** — the user can enable it by accepting `kyutai/pocket-tts` terms in their own HF account, after which the isolated script can generate the same 8 texts.

**Saryps** (Hindi-only) and **Jugnu** (Hindi/English/Hinglish + cloning) are the next options once their access/build blockers are resolved.

**No production voice is selected from automated tests.** Stop for the user's manual listening evaluation before any promotion.

## 6. Limitations & privacy

- Only Kokoro was executable; the three Pocket candidates are blocked by gating/upstream-asset issues (documented, not bypassed).
- Automated metrics do not establish human-like quality; no listening study was performed here.
- Audition audio is synthetic, stored in the gitignored workspace, never published; no real recordings, protected dirs, memory DBs, or devices were accessed. Process isolation is not an OS sandbox.
- No model weights/embeddings/consent docs are committed.

## 7. Next action

User accepts the required third-party terms in their own HF account (or provides a consented reference WAV) so the isolated Indus/Saryps scripts can run; then the user manually listens to the generated WAVs and selects a candidate for Phase 4.4 promotion. Do not auto-play or auto-promote.
---

## Addendum — Resumed evaluation (authenticated HF, project-local storage)

Environment repaired: shared venv (Python 3.13) verified; project-local eval venv (`.local/venv-eval`, Python 3.11) with CPU PyTorch + `pocket-tts`; HF authenticated as `thisisanimesh01` (token never printed); `HF_HOME`/`HF_HUB_CACHE`/`HF_TOKEN_PATH` project-local via `scripts/activate_friday_env.sh`; `.local/` and `audition/` gitignored.

### Executed candidates (8 identical synthetic texts each, no playback, 24 kHz)
| Candidate | Startup* | Peak RSS | RTF (mean) | Latency range | Audition dir |
|---|---|---|---|---|---|
| Kokoro hf_beta (baseline) | 0.78 s | 601 MB | 3.0× | 0.84–3.05 s | `audition/phase_4_3/kokoro/` |
| **Indus Pocket TTS (Inaya)** | 86.9 s* | 1001 MB | 3.9× | 0.16–2.67 s | `audition/phase_4_3/indus/` |
| **Jugnu Pocket TTS (Lite)** | 220.4 s* | 857 MB | 4.5× | 0.76–2.52 s | `audition/phase_4_3/jugnu/` |

\* Startup includes first-time model download/assemble; steady-state load is much lower. RTF = audio duration / synthesis latency (>1 = faster than real time).

### Blockers resolved / remaining
- **Indus & Jugnu:** now **executed** via the authenticated HF client (gated `kyutai/pocket-tts` Mimi codec accessible). The config `__REPO__` placeholder is substituted locally before loading.
- **Saryps:** **not necessary** (Hindi-only; two Hinglish-capable candidates already evaluated). Its native ONNX build remains blocked by the upstream onnxruntime macOS asset 404; the PyTorch path needs the same gated codec (now accessible) if ever required.

### Recommendation (updated, for manual listening)
Strongest two to audition: **Indus Pocket TTS (Inaya)** (best everyday Hinglish, fastest TTFB, 3.9× RT) and **Jugnu Pocket TTS (Lite)** (Hindi/English/Hinglish + cloning, 4.5× RT), compared against the **Kokoro hf_beta** baseline. **No automated metric establishes human-like quality — the user must listen.** Do not auto-play or promote; English production stays Hinata @ 1.14x.

Listening index: `audition/phase_4_3/LISTENING_INDEX.md`. Storage plan: `docs/phase_4_3_storage_migration_plan.md`.

---

## Addendum 2 — Provenance, new candidates & Libra evaluation

### Hinata embedding provenance
`hinata_voice.npy` is a **(510, 1, 256) float32 multi-style vector blend** (per `docs/hinata-neural-voice-integration.md:21-26`): an **original** Kokoro style-vector blend conditioned to a soft feminine persona — **not** a clone of a real person and **not** an official/copyrighted Hinata model (`docs/voice-model-feasibility.md:9-14`). **No authorized downloadable Hinata TTS model exists** — Komiko (<https://komiko.app/voice/hinata-hyuga/ai-voice>) is a hosted voice-clone service, not a downloadable model. The approved original blend remains the production English voice (Kokoro, en-us, 1.14x).

### New candidates (verified official sources, 2026-12-07)
| Candidate | Source | License | Size | M1 8 GB | Verdict |
|---|---|---|---|---|---|
| **Libra-TTS** | huggingface.co/Ekam/Libra-TTS | Apache-2.0 | 0.3B + 114M codec; MLX ~1 GB | **Yes** (735 MB peak) | **Evaluated** |
| Qwen3-TTS VoiceDesign | huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign | Apache-2.0 | 1.7B / 4.5 GB | No (CPU too slow; 4.5 GB) | Not M1-8GB-lightweight |
| Chatterbox Multilingual V3 | huggingface.co/ResembleAI/chatterbox | MIT | 500M / 3.2 GB | Marginal (3.7 GB, retired, PerTh watermark) | Not preferred |

### Libra-TTS measured (M1 8 GB, MLX, voice 'nina', calm, 24 kHz)
Startup 1.16 s (cached); peak RSS 735 MB; latency 2.6–6.7 s; 8 WAVs in `audition/phase_4_3/libra/`. 16 languages incl Hindi; 8 voices (4 female) + 12 styles; **no cloning** (preset voices only); Apache-2.0 (commercial OK).

### Updated recommendation (manual listening)
Audition **Libra-TTS (Nina)** alongside **Indus (Inaya)** and **Jugnu (Lite)** vs the **Kokoro hf_beta** Hindi baseline; English stays **Kokoro Hinata @ 1.14x**. **No automated metric establishes human-like quality — the user must listen.** Do not auto-play or promote.
