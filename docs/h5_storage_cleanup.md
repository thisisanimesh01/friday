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
| Ollama `qwen3:4b` | 2.5 GB | **Retained (re-verified this session).** It is a user-global Ollama blob (not verifiably FRIDAY-exclusive — the shared-model-blob rule forbids manual deletion), and it is the optional local LLM judge for the pending 60+20 conversational benchmark (`scripts/h5_conversation_benchmark.py` example). It therefore fails the "verified FRIDAY-exclusive AND unused AND unnecessary" removal test. Re-evaluate only with explicit user confirmation. |
| `hf_alpha` voice | (inside `voices-v1.0.bin`) | Shared Kokoro voices bundle — removing it would modify a shared bundle (forbidden). Kept as matched audition reference. |

## 3b. Follow-up cleanup (this session)

A second `--execute` run removed **6.2 MB** of reproducible development caches
(verified script total 6,384 KB): `tests/__pycache__` (3.8 MB), `scripts/__pycache__`,
`src/**/__pycache__`, `.pytest_cache`, `.ruff_cache`. These regenerate on the next
test/lint run; no model, voice asset, or source file was touched. No large
experimental model was downloaded this session (Jugnu/indicf5 blocked — see
`docs/h5_multilingual_acceptance.md` §0), so there was no new model weight to
reclaim.

### 3c. Rejected-experiment removal (genuine-bilingual-voice recovery)

The user rejected both Kokoro Hinglish approaches (Beta 4.29/10, code-switch
4.13/10). Per §8, the rejected code-switch artifacts were removed:

| Removed | Size | Reason |
|---|---|---|
| `.h5_voice_samples/` (all rejected Hinglish audition WAVs: `codeswitch/` + `hf_beta`/`hf_alpha`) | ~7 MB | rejected audition samples; regenerable but no longer wanted |
| `scripts/h5_hinglish_codeswitch_audition.py` | ~6 KB | rejected experiment script |
| `test_code_switch_planning` (in `tests/test_h4_multilingual_speech.py`) | — | test for removed experiment (required regression coverage preserved) |
| reproducible caches (this session `--execute`) | 6.4 MB | regenerated automatically |

`src/friday/audio/multilingual.py` was reverted to the approved single-language
path (5640aec). **Total measured reclaimed this session ≈ 13 MB** (6.4 MB caches
verified + ~7 MB rejected WAVs). Approved Kokoro/Hinata/IndicConformer/Whisper-base/
qwen2.5:3b/qwen3:1.7b untouched; `qwen3:4b` retained (user-global blob + optional judge).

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
## Session 2 (2026-12-05) — 151.2 MB reclaimed
`scripts/h5_storage_cleanup.py --execute` removed **151.2 MB** of verified reproducible
caches (`.venv-h5`/src/tests `__pycache__`, `.pytest_cache`, `.ruff_cache`); Data volume
32→33 GiB free. The big experimental assets from session 1 (hinglish-swift, RVC artifacts,
faster-whisper-small) were verified already absent. Preserved: approved Kokoro/Hinata
assets, shortlisted `.h5-model/rumik`, audition WAVs (`.h5_voice_samples/rumik/`),
active envs (`.venv`, `.venv-h5`), shared HF cache, Git history, Ollama models. Explicit
deletion manifest: `docs/h5_deletion_manifest.md`. No protected/unrelated dirs touched.
