#!/usr/bin/env bash
# FRIDAY project-local environment activation (Phase 4.3).
#
# Source this from a new terminal or agent session to use the correct shared
# Python environment and project-local Hugging Face storage WITHOUT modifying
# ~/.zshrc or any global setting:
#
#     source scripts/activate_friday_env.sh
#
# It only sets environment variables and PATH for the current shell. It never
# prints, copies, or publishes authentication tokens.

# Resolve this file when sourced from Bash or Zsh.
if [ -n "${ZSH_VERSION:-}" ]; then
    _FRIDAY_SCRIPT="${(%):-%x}"
else
    _FRIDAY_SCRIPT="${BASH_SOURCE[0]}"
fi
_FRIDAY_ROOT="$(cd "$(dirname "$_FRIDAY_SCRIPT")/.." && pwd)"

if [ ! -x "$_FRIDAY_ROOT/.venv/bin/python" ]; then
    echo "FRIDAY project .venv interpreter is unavailable" >&2
    return 1
fi
. "$_FRIDAY_ROOT/.venv/bin/activate"

# Project-local Hugging Face storage (tokens, cache, models) — never global.
export HF_HOME="$_FRIDAY_ROOT/.local/huggingface"
export HF_HUB_CACHE="$HF_HOME/hub"
export HF_TOKEN_PATH="$HF_HOME/token"
mkdir -p "$HF_HUB_CACHE"

# Keep experimental model downloads/caches inside the project-local tree.
export PIP_CACHE_DIR="$_FRIDAY_ROOT/.local/pip-cache"

echo "FRIDAY env ready: python=$(command "$_FRIDAY_ROOT/.venv/bin/python" -V) HF_HOME=$_FRIDAY_ROOT/.local/huggingface"