"""Central language-mode configuration for FRIDAY.

Development is English-first. The full Hindi/Hinglish implementation is
preserved but inactive by default and can be re-enabled with
``FRIDAY_LANGUAGE_MODE=multilingual`` (values: ``english`` (default),
``multilingual``).

English-only mode:
  * STT is pinned to English (``language="en"``) — no language auto-detection
    drift and no multilingual model/prompt tuning.
  * Conversational output is English.
  * No multilingual model downloads are triggered (faster-whisper already runs
    with ``local_files_only=True``).

A mandatory Hindi/Hinglish integration checkpoint is required after Phase 1 and
before Phase 2; until then multilingual mode stays inactive.
"""

from __future__ import annotations

import os

_ENGLISH = "english"
_MULTILINGUAL = "multilingual"


def language_mode() -> str:
    """Return the active language mode: ``"english"`` (default) or ``"multilingual"``."""
    raw = os.getenv("FRIDAY_LANGUAGE_MODE", _ENGLISH).strip().lower()
    return _MULTILINGUAL if raw in (_MULTILINGUAL, "multi", "hinglish", "hi") else _ENGLISH


def is_multilingual_enabled() -> bool:
    """Return True only when multilingual (Hindi/Hinglish) mode is explicitly active."""
    return language_mode() == _MULTILINGUAL


def active_stt_language(preferred: str | None = None) -> str:
    """Resolve the STT language for the active mode.

    English-only pins English. Multilingual honours the caller's preference
    (``"auto"`` by default) so Hindi/Hinglish detection stays available.
    """
    if not is_multilingual_enabled():
        return "en"
    return (preferred or "auto").strip() or "auto"


def active_conversation_language(preferred: str | None = None) -> str:
    """Resolve the conversational output language hint for the active mode."""
    if not is_multilingual_enabled():
        return "en"
    return (preferred or "auto").strip() or "auto"


def english_model() -> str:
    """Return the English-only conversational model (approved default)."""
    from friday.model_residency import ENGLISH_MODEL

    return ENGLISH_MODEL


def multilingual_model() -> str:
    """Return the multilingual conversational model (Hindi/Hinglish/English)."""
    from friday.model_residency import MULTILINGUAL_MODEL

    return MULTILINGUAL_MODEL


def session_model_name(multilingual: bool | None = None) -> str:
    """Return the model a session should keep resident.

    ``multilingual`` defaults to the active language mode. English-only sessions
    use the approved ``qwen2.5:3b``; multilingual sessions use ``qwen3:1.7b``.
    """
    if multilingual is None:
        multilingual = is_multilingual_enabled()
    return multilingual_model() if multilingual else english_model()
