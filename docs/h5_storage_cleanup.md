# FRIDAY H.5 — Storage Optimization & Cleanup Report

**Milestone:** #3 (kept open) · **Branch:** `fix/friday-h5-multilingual-acceptance`
**Scope:** FRIDAY-owned model directories, development artifacts and explicitly identified model-cache entries only.
**Method:** `scripts/h5_storage_cleanup.py` (dry-run inventory by default; `--execute` to remove verified targets).
**Policy:** §6–§9 of the H.5 brief. No system-wide cleanup, no blanket cache clear, no approved voice asset touched.

## 1. Disk space (measured)

| | Available | Used |
|---|---|---|
| **Before cleanup** | 40,444,548 KB (38.6 GB) | — |
| **After cleanup** | 41,263,800 KB (39.4 GB) | — |
| **Reclaimed (measured `df` delta)** | — | **819,252 KB = 800 MB** |

> The cleanup script's verified target sum is 817,100 KB (797.9 MB); the measured `df` delta is 800 MB (filesystem rounding + concurrent activity). Only the measured delta is reported as reclaimed — the selection estimate is not.

## 2. Deletion manifest (verified disposable, FRIDAY-exclusive)

| Identifier | Size | Reason | Ownership | Dependency check | Reproducible |
|---|---|---|---|---|---|
| `models/hinglish-swift` | 153.3 MB | Oriserve Swift experimental TTS download; rejected candidate | FRIDAY-exclusive (H.5 TTS trials) | no code refs in src/scripts/tests | yes (re-downloadable) |
| `voices/hinata/HinataHyuga.pth` | 52.7 MB | RVC voice-conversion model; obsolete conversion artifact | FRIDAY-exclusive (voice experiment) | no code refs | yes |
| `voices/hinata/HinataHyuga_RVC.zip` | 74.7 MB | RVC voice-conversion bundle; obsolete conversion artifact | FRIDAY-exclusive | no code refs | yes |
| `voices/hinata/added_IVF358_Flat_nprobe_1_HinataHyuga_v2.index` | 42.1 MB | RVC FAISS index; obsolete conversion artifact | FRIDAY-exclusive | no code refs | yes |
| `voices/hinata/test_blend.wav` | 0.15 MB | voice-blend test artifact | FRIDAY-exclusive | no code refs | yes (regenerable) |
| `hf/faster-whisper-small` | 464.0 MB | Whisper Small experimental download (default STT = base) | FRIDAY HF download | base snapshot + shared blobs preserved (targeted HF API) | yes |
| `dev/.pytest_cache`, `dev/.ruff_cache`, `dev/**/__pycache__` | ~25 MB | reproducible test/lint/bytecode caches | FRIDAY workspace | regenerated automatically | yes |

**Approved assets retained untouched:** `kokoro-v1.0.onnx`, `voices-v1.0.bin` (incl. `hf_alpha`/`hf_beta`), `hinata_voice.npy`, `hinata_reference.wav`.

## 3. Retained because ownership/dependency status is uncertain

| Asset | Size | Reason retained |
|---|---|---|
| Ollama `qwen3:4b` | 2.5 GB | Not in the explicit retain list, but is the optional local LLM judge for the conversational benchmark and a plausible Hindi-quality upgrade. Retained pending explicit user confirmation. |
| `hf_alpha` voice | (inside `voices-v1.0.bin`) | Shared Kokoro voices bundle — removing it would modify a shared bundle (forbidden). Kept as matched audition reference. |

## 4. Required models retained

| Model | Size |
|---|---|
| Kokoro-82M ONNX + voices bundle + Hinata embedding | ~354 MB |
| IndicConformer Hindi INT8 | 192 MB |
| faster-whisper base | 148 MB |
| Ollama `qwen2.5:3b` | 1.9 GB |
| Ollama `qwen3:1.7b` | 1.4 GB |

## 5. Post-cleanup runtime verification

- `huggingface_hub.scan_cache_dir()` → only `Systran/faster-whisper-base` (147.9 MB) remains; `faster-whisper-small` gone; shared tokenizer/vocab blobs preserved (base snapshot intact).
- Approved Kokoro assets intact: `kokoro-v1.0.onnx` (325 MB), `voices-v1.0.bin` (28 MB), `hinata_voice.npy`, `hinata_reference.wav`.
- `IndicConformer` INT8 retained (192 MB); `hinglish-swift` removed.
- `ruff check tests/` clean; `python -m compileall` clean; **full `pytest`: 2182 passed, 0 failed** (incl. `test_cli_microphone_activation_m`, STT/TTS/voice pipeline, H.5 production validation).
- H.5 audition regeneration succeeded post-cleanup (hf_beta preferred, hf_alpha reference) — Kokoro ONNX loads and synthesizes from the retained assets.

## 6. Permanent storage hygiene / retention policy (for future milestones)

The FRIDAY-specific lifecycle policy is implemented in `scripts/h5_storage_cleanup.py`
(dry-run inventory by default; `--execute` removes only verified targets):

1. **Temporary artifacts** (benchmark audio, audition WAVs, failed/partial downloads)
   live under gitignored, workspace-local dirs and are cleaned after successful use.
2. **Rejected model candidates** (e.g. Whisper Small, Oriserve Swift, RVC conversion
   artifacts) are removed once no longer needed; approved models are never touched.
3. **No duplicate model downloads** — one copy per model; shared caches are edited only
   through the supported targeted HF cache API (never a blanket clear).
4. **Bounded generated diagnostics** — `.pytest_cache`/`.ruff_cache`/`__pycache__` are
   reproducible and removed freely; rotating logs are bounded by the logger.
5. **Only necessary audition samples** are retained pending the user's approval; the rest
   are regenerable via `scripts/h5_hindi_voice_audition.py`.
6. **Dry-run inventory** (`scripts/h5_storage_cleanup.py` with no flags) is the mechanism
   for future FRIDAY-specific cleanup; it rejects symlinks, path traversal, protected
   approved assets and anything outside authorized FRIDAY roots.
7. No background deletion, no automatic system cleaning, no new macOS permissions, and
   no deletion of personal files, production memory or approved models.