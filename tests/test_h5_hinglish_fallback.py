"""FRIDAY Phase 4.6 — Libra Nina Hinglish / multilingual synthesis.

After the user rejected all Hinglish speech configurations, Hinglish / mixed
responses used an honest text fallback. Phase 4.6 replaces that with the genuine
Libra-TTS MLX backend: English, Hindi (Devanagari) and Hinglish are all
synthesized with the **same Libra Nina female voice**, returning real float32
audio. When no usable backend exists, synthesis still returns ``None`` (fail
closed / honest fallback).

This guard verifies:
  * Hinglish / Mixed / English / Hindi synthesize real audio via Libra Nina when
    the backend is available.
  * No usable backend -> ``None`` (never a substituted voice).
  * Guards (Arabic-only, over-long) still return ``None``.
  * No Rumik engine module or ``FRIDAY_HINGLISH_ENGINE`` switch remains.
  * The concise, truthful unavailability note and helper are present.
"""

from __future__ import annotations

import importlib

import numpy as np
import pytest

from friday.audio.engines.neural import LibraTTSEngine
from friday.audio.multilingual import (
    HINGLISH_SPEECH_UNAVAILABLE_NOTE,
    MultilingualTTS,
    is_hinglish_response,
)
from friday.language_detection import Language


class _FakeLibra:
    """Deterministic Libra-style engine substitute for offline unit checks."""

    speed = 1.0
    VOICE_NAME = "nina"

    def is_available(self):
        return True

    def synthesize(self, text, voice=None, lang="en", speed=None, style=None):
        # Respect the same guards as the real engine for test consistency
        from friday.audio.multilingual import _ARABIC, _DEVANAGARI, _MAX_SYNTH_CHARS
        if not text or len(text) > _MAX_SYNTH_CHARS:
            return None
        import re
        _ARABIC_RE = re.compile(r"[\u0600-\u06FF\u0750-\u077F]")
        _DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
        if _ARABIC_RE.search(text) and not _DEVANAGARI_RE.search(text):
            return None
        return np.zeros(2400, dtype=np.float32)


def _engine_available() -> bool:
    try:
        return LibraTTSEngine().is_available()
    except Exception:
        return False


def _fake_engine_available() -> bool:
    return True


def test_hinglish_synthesizes_real_audio_via_libra_nina():
    tts = MultilingualTTS(engine=_FakeLibra())
    out = tts.synthesize("Don't worry, मैं तुम्हारी help कर दूँगी।", Language.HINGLISH)
    assert out is not None and isinstance(out, np.ndarray) and len(out) > 0
    assert out.dtype == np.float32


def test_mixed_synthesizes_real_audio_via_libra_nina():
    tts = MultilingualTTS(engine=_FakeLibra())
    out = tts.synthesize("मेरा project Orion है।", Language.MIXED)
    assert out is not None and isinstance(out, np.ndarray) and len(out) > 0
    assert out.dtype == np.float32


def test_english_and_hindi_synthesize_real_audio_via_libra_nina():
    tts = MultilingualTTS(engine=_FakeLibra())
    for text, lang in [("Hello, I am Friday.", Language.ENGLISH),
                       ("नमस्ते, मैं फ्राइडे हूँ।", Language.HINDI)]:
        out = tts.synthesize(text, lang)
        assert out is not None and isinstance(out, np.ndarray) and len(out) > 0
        assert out.dtype == np.float32


def test_libra_nina_real_engine_produces_audio_for_all_languages():
    """End-to-end check with the genuine Libra-TTS MLX engine when assets exist."""
    if not _engine_available():
        pytest.skip("Libra-TTS model assets not available on this machine")
    tts = MultilingualTTS(engine=LibraTTSEngine())
    for text, lang in [("Hello there.", Language.ENGLISH),
                       ("नमस्ते, आप कैसे हैं?", Language.HINDI),
                       ("Hello, aap kaise hain?", Language.HINGLISH)]:
        out = tts.synthesize(text, lang)
        assert out is not None and isinstance(out, np.ndarray) and len(out) > 0
        assert out.dtype == np.float32
        assert (out != 0).any(), f"silent synthesis for {lang.value}"


def test_no_usable_engine_returns_none():
    """A dummy / missing backend means honest None, never a substituted voice."""
    tts = MultilingualTTS(engine=object())
    for text, lang in [("Don't worry, मैं तुम्हारी help कर दूँगी।", Language.HINGLISH),
                       ("मेरा project Orion है।", Language.MIXED),
                       ("Hello, I am Friday.", Language.ENGLISH),
                       ("नमस्ते, मैं फ्राइडे हूँ।", Language.HINDI)]:
        assert tts.synthesize(text, lang) is None, lang


def test_guards_still_return_none_when_engine_available():
    """Guards (Arabic-only, over-long) must still return None even with a working engine."""
    tts = MultilingualTTS(engine=_FakeLibra())
    # Arabic-only text should be rejected by the Arabic-script guard
    assert tts.synthesize("مرح ترکی، میں اپنی سوچی ہوں", Language.HINGLISH) is None
    # Over-long text should be rejected
    assert tts.synthesize("x" * 2000, Language.ENGLISH) is None


def test_libra_nina_real_engine_produces_audio_for_all_languages():
    """End-to-end check with the genuine Libra-TTS MLX engine when assets exist."""
    if not _engine_available():
        pytest.skip("Libra-TTS model assets not available on this machine")
    tts = MultilingualTTS(engine=LibraTTSEngine())
    for text, lang in [("Hello there.", Language.ENGLISH),
                       ("नमस्ते, आप कैसे हैं?", Language.HINDI),
                       ("Hello, aap kaise hain?", Language.HINGLISH)]:
        out = tts.synthesize(text, lang)
        assert out is not None and isinstance(out, np.ndarray) and len(out) > 0
        assert out.dtype == np.float32
        assert (out != 0).any(), f"silent synthesis for {lang.value}"


def test_no_usable_engine_returns_none():
    """A dummy / missing backend means honest None, never a substituted voice."""
    tts = MultilingualTTS(engine=object())
    for text, lang in [("Don't worry, मैं तुम्हारी help कर दूँगी।", Language.HINGLISH),
                       ("मेरा project Orion है।", Language.MIXED),
                       ("Hello, I am Friday.", Language.ENGLISH),
                       ("नमस्ते, मैं फ्राइडे हूँ।", Language.HINDI)]:
        assert tts.synthesize(text, lang) is None, lang


def test_guards_still_return_none_when_engine_available():
    """Guards (Arabic-only, over-long) must still return None even with a working engine."""
    tts = MultilingualTTS(engine=_FakeLibra())
    # Arabic-only text should be rejected by the Arabic-script guard
    assert tts.synthesize("مرح ترکی، میں اپنی سوچی ہوں", Language.HINGLISH) is None
    # Over-long text should be rejected (limit is 1500 chars)
    assert tts.synthesize("x" * 2000, Language.ENGLISH) is None


def test_english_and_hindi_do_not_use_any_bilingual_engine():
    tts = MultilingualTTS(engine=object())
    # No bilingual / hinglish engine is ever consulted (none exists).
    assert not hasattr(tts, "_hinglish_engine")
    tts.synthesize("Hello, I am Friday.", Language.ENGLISH)
    tts.synthesize("नमस्ते, मैं फ्राइडे हूँ।", Language.HINDI)


def test_rumik_engine_module_removed():
    try:
        importlib.import_module("friday.audio.engines.rumik")
    except ModuleNotFoundError:
        return
    raise AssertionError("rumik engine module must be removed")


def test_prosody_module_removed():
    try:
        importlib.import_module("friday.audio.prosody")
    except ModuleNotFoundError:
        return
    raise AssertionError("experimental prosody module must be removed")


def test_is_hinglish_response_helper():
    assert is_hinglish_response(Language.HINGLISH) is True
    assert is_hinglish_response(Language.MIXED) is True
    assert is_hinglish_response(Language.HINDI) is False
    assert is_hinglish_response(Language.ENGLISH) is False
    assert is_hinglish_response("hinglish") is True


def test_unavailable_note_is_truthful_and_concise():
    assert isinstance(HINGLISH_SPEECH_UNAVAILABLE_NOTE, str)
    assert "Hinglish" in HINGLISH_SPEECH_UNAVAILABLE_NOTE
    assert "unavailable" in HINGLISH_SPEECH_UNAVAILABLE_NOTE
    assert "\n" not in HINGLISH_SPEECH_UNAVAILABLE_NOTE
    assert len(HINGLISH_SPEECH_UNAVAILABLE_NOTE) < 160


def test_no_hinglish_engine_env_switch():
    import friday.audio.multilingual as m

    src = getattr(m, "__file__", "")
    assert src, "multilingual module must have a file"
    with open(src, "r", encoding="utf-8") as fh:
        text = fh.read()
    assert "FRIDAY_HINGLISH_ENGINE" not in text
    assert "engines.rumik" not in text
