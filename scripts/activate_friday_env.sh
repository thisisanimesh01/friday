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

# Resolve the repository root (this script lives in scripts/).
_FRIDAY_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")/.." && pwd)"

# Shared, repaired virtual environment (do not modify global Python).
if [ -x "$HOME/Desktop/project/venv/bin/python" ]; then
    export VIRTUAL_ENV="$HOME/Desktop/project/venv"
    export PATH="$VIRTUAL_ENV/bin:$PATH"
fi

# Project-local Hugging Face storage (tokens, cache, models) — never global.
export HF_HOME="$_FRIDAY_ROOT/.local/huggingface"
export HF_HUB_CACHE="$HF_HOME/hub"
export HF_TOKEN_PATH="$HF_HOME/token"
mkdir -p "$HF_HUB_CACHE"

# Keep experimental model downloads/caches inside the project-local tree.
export PIP_CACHE_DIR="$_FRIDAY_ROOT/.local/pip-cache"

echo "FRIDAY env ready: python=$(python --version 2>&1 | awk '{print $2}') HF_HOME=$_FRIDAY_ROOT/.local/huggingface"