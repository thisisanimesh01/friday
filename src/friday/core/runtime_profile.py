"""Authoritative runtime language and voice profile for FRIDAY v1.0."""

from __future__ import annotations

import os
from dataclasses import dataclass

DEFAULT_RUNTIME_LANGUAGE = "en"


@dataclass(frozen=True)
class VoiceProfile:
    """Configurable English female voice profile."""

    language: str = "en"
    gender: str = "female"
    engine: str = "kokoro"
    voice_id: str = "bf_lily"
    accent: str = "en-GB"
    speed: float = 1.05
    fallback_provider: str = "kokoro"
    auto_multilingual_switching: bool = False


def is_english_only_runtime() -> bool:
    """Return True when FRIDAY runs in the default v1.0 English-only profile."""
    if os.environ.get("FRIDAY_LANGUAGE_MODE", "").strip().casefold() == "multilingual":
        return False
    flag = os.environ.get("FRIDAY_MULTILINGUAL_MODE", "").strip().casefold()
    return flag not in {"1", "true", "yes", "on"}


def get_runtime_language() -> str:
    """Return the active runtime language ('en' in default English-only mode)."""
    return DEFAULT_RUNTIME_LANGUAGE if is_english_only_runtime() else "auto"


def get_stt_language() -> str:
    """Return the explicit STT language ('en' in default English-only mode)."""
    return DEFAULT_RUNTIME_LANGUAGE if is_english_only_runtime() else "auto"


def get_voice_profile() -> VoiceProfile:
    """Return the active voice profile for FRIDAY v1.0."""
    voice_id = os.environ.get("FRIDAY_TTS_VOICE", "bf_lily").strip() or "bf_lily"
    try:
        speed = float(os.environ.get("FRIDAY_TTS_SPEED", "1.05"))
    except ValueError:
        speed = 1.05
    return VoiceProfile(
        language=DEFAULT_RUNTIME_LANGUAGE,
        gender="female",
        engine="kokoro",
        voice_id=voice_id,
        accent="en-GB" if voice_id.startswith("bf_") else "en-US",
        speed=max(0.5, min(2.0, speed)),
        fallback_provider="kokoro",
        auto_multilingual_switching=not is_english_only_runtime(),
    )
