# FRIDAY H.5 — Final Deletion Manifest (Rumik conditional closure)

Tool: `scripts/h5_storage_cleanup.py --execute` (dry-run default; authorized FRIDAY roots only).
Date: 2026-12-06. Host: Apple M1 8 GB. Baseline candidate `9c41e45`.

User decision: **all Hinglish speech configurations rejected** (Kokoro Beta 4.29, code-switch 4.13,
Rumik Ira 5.38, Rumik refined 5.50 — "too artificial"). Advanced human-like Hinglish speech **deferred
to Phase 5** by user decision. H.5 conditionally closed.

## Scoped targets (verified rejected / disposable / FRIDAY-exclusive / unused)

| Target | Before (MB) | Kind | Reason | Ownership |
|---|---|---|---|---|
| `.h5-model/rumik` | 1885.9 | local weights | Rejected Rumik MLX weights; no code refs after removal | FRIDAY-exclusive (H.5 trial) |
| `.venv-h5` | 628.3 | environment | MLX-only env for rejected Rumik; approved functionality runs in `.venv` (full suite passes) | FRIDAY-exclusive (H.5 trial) |
| `audition/h5_rumik` | 2.2 | audition WAVs | Rejected Rumik originals | FRIDAY-exclusive (H.5 trial) |
| `audition/h5_rumik_refined` | 3.7 | audition WAVs | Rejected Rumik speed/softness profiles | FRIDAY-exclusive (H.5 trial) |
| HF `rumik-ai/rumik-oss-1-mlx-4bit` | 0.0 | HF cache (API) | Rumik stub; removed via supported HF cache API | FRIDAY download |
| HF `kyutai/moshiko-pytorch-bf16` | 367.0 | HF cache (API) | Mimi codec (Rumik-only); removed via supported HF cache API; shared blobs preserved | FRIDAY download |

**Selected total (before): ~2834 MB.** Actual reclaimed is measured after execution (not estimated from nominal sizes).

## Method / safety
- Local FRIDAY-exclusive directories removed only after canonical-path validation against authorized roots.
- HF cache edited **only** through the supported `huggingface_hub` cache API (`scan_cache_dir` + `delete_revisions`); shared blobs referenced by retained snapshots are preserved.
- No system-wide cleanup; no protected/unrelated personal directories; no shared model blobs deleted manually.

## Preserved (verified NOT collected)
- Approved Kokoro-82M ONNX, `voices-v1.0.bin`, Hinata embedding/reference (PROTECTED_NAMES).
- Approved pure-Hindi Kokoro `hf_beta` path (code, no asset change).
- Whisper Base (`faster-whisper-base`), IndicConformer Hindi INT8.
- Ollama `qwen2.5:3b`, `qwen3:1.7b` (approved); `qwen3:4b` retained (user-global blob, not verifiably FRIDAY-exclusive; optional judge).
- Active `.venv`, stable FRIDAY install, October reference, Git history, shared HF blobs/caches.

## After execution
Executed 2026-12-06. All targets removed and verified gone (except the empty 0 MB HF rumik stub, which had no revisions).

**Actual reclaimed: ~2833 MB (≈2.77 GiB)** — measured from the tool's per-target deletion sizes
(rumik-model 1841.7 + venv-h5 613.6 + audition 2.1 + 3.6 + moshiko 366.8 + caches ≈5.2 MB),
**not** estimated from nominal model sizes. HF hub 508 MB → 441 MB (shared blobs preserved).
Data volume free 33 GiB → 39 GiB. Preserved assets verified intact (approved Kokoro/Whisper/IndicConformer/qwen models, `.venv`, Git).