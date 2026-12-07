# FRIDAY Phase 4.3 — Storage Consolidation & Migration Plan

**Date:** 2026-12-07
**Rule:** do **not** delete existing external assets, shared caches, or unrelated libraries. This is a plan only.

## Current FRIDAY-specific asset locations (audited)

| Asset | Location | Size | Type |
|---|---|---|---|
| Hugging Face cache (legacy) | `~/.cache/huggingface` | 142 MB | external cache |
| Kokoro / Hinata voice assets | `~/Library/Application Support/Friday/voices` | 338 MB | external app data |
| Ollama models | `~/.ollama/models` | 5.4 GB | external shared cache |
| HF cache (project-local) | `friday/.local/huggingface` | 2.0 GB | project-local |
| HF model downloads | `friday/.local/models` | 423 MB | project-local |
| Eval venv | `friday/.local/venv-eval` | 971 MB | project-local |
| Temp leftovers (prior session) | `/tmp/friday_eval_venv`, `/tmp/indus_model`, `/tmp/saryps_onnx` | ~1.6 GB | disposable temp (FRIDAY-specific) |

## Project-local storage policy (implemented)
- `scripts/activate_friday_env.sh` exports `HF_HOME`, `HF_HUB_CACHE`, `HF_TOKEN_PATH`, `PIP_CACHE_DIR` to `friday/.local/…` and activates the shared venv. It does not touch `~/.zshrc`.
- `.gitignore` excludes `.local/` (tokens, caches, models) and `audition/` (generated audio).
- Auth tokens live only in `friday/.local/huggingface/token` (mode 600) and are never printed or published.

## Safe migration plan (future, user-approved, one step at a time)
1. **HF cache** — optional: re-home `~/.cache/huggingface` → `friday/.local/huggingface` by copying (not moving) and verifying, then the user may remove the old copy. Do not delete shared caches.
2. **Kokoro voice assets** — keep `~/Library/Application Support/Friday/voices` as the production location; optionally symlink from project-local for experiments. Do not move production assets without user approval.
3. **Ollama models** — shared 5.4 GB cache; leave in place (unrelated to FRIDAY voice work). Do not modify.
4. **Temp leftovers** — `/tmp/friday_eval_venv`, `/tmp/indus_model`, `/tmp/saryps_onnx` are disposable FRIDAY-specific temp; the user may remove them to reclaim ~1.6 GB. Not deleted here.
5. **Verify** private storage stays git-excluded (`.local/`, `audition/`) before any commit.

No external assets, shared caches, or other projects were modified or deleted.