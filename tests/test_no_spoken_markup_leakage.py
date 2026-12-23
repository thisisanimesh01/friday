"""FRIDAY Phase 4.6.5 — Regression tests: no speech-control markup leakage.

Verifies that ``speech_normalize()`` and the production synthesis input never
contain literal ``<short pause>``/``<long pause>``/``<pause>`` control markup
that the Libra-TTS backend would pronounce as spoken words. Ordinary
punctuation and natural sentence boundaries are preserved, and legitimate user
text containing the words "long pause" / "short pause" is spoken as-is.

Deterministic tests (no model/audio) run unconditionally; model-backed tests
skip when the Libra-Nina assets are unavailable.
"""

from __future__ import annotations

import numpy as np
import pytest

from friday.audio.multilingual import (
    HINGLISH_VARIANT_SELECTIVE_DEVANAGARI,
    MultilingualTTS,
    speech_normalize,
)
from friday.audio.tts import LegacyTTSEngine
from friday.language_detection import Language

_CONTROL_MARKUP = ("<short pause>", "<long pause>", "<pause>")


def _libra_nina_engine_available() -> bool:
    from friday.audio.engines.neural import LIBRA_MODEL_DIR, LibraTTSEngine

    return LibraTTSEngine(model_dir=LIBRA_MODEL_DIR).is_available()


# --- deterministic: normalization never emits spoken control markup -----------


@pytest.mark.parametrize("lang", [Language.ENGLISH, Language.HINGLISH, Language.HINDI])
@pytest.mark.parametrize("baseline", [True, False])
def test_speech_normalize_emits_no_control_markup(lang, baseline):
    text = "I am sorry to hear that. You are not alone, and this will pass."
    if lang is Language.HINDI:
        text = "\u0928\u092e\u0938\u094d\u0924\u0947, \u0906\u092a\u094d\u0930\u0947 \u0915\u0947\u0936\u094d\u092e\u093e\u0902"
    normalized = speech_normalize(text, lang, baseline=baseline)
    for markup in _CONTROL_MARKUP:
        assert markup not in normalized, f"{markup!r} leaked into {lang} (baseline={baseline})"


def test_english_punctuation_preserved_no_tags():
    out = speech_normalize("I am sorry to hear that. You are not alone.", Language.ENGLISH)
    assert "<short pause>" not in out and "<long pause>" not in out
    # Optimized mode adds natural pause spacing (trailing space after punctuation)
    assert out == "I am sorry to hear that. You are not alone. "


def test_legitimate_long_pause_text_is_preserved():
    # User text containing the words must be spoken, not treated as markup.
    out = speech_normalize("There was a long pause before the alarm.", Language.ENGLISH)
    assert "long pause" in out
    assert "<long pause>" not in out and "<short pause>" not in out
    out = speech_normalize("After a short pause, continue.", Language.ENGLISH)
    assert "short pause" in out
    assert "<long pause>" not in out and "<short pause>" not in out


def test_default_hinglish_variant_is_selective_devanagari():
    out = speech_normalize("Aaj ka plan kya hai?", Language.HINGLISH)
    # selective_devanagari converts common Hindi words to Devanagari, keeps English.
    assert "आज" in out and "क्या" in out and "है" in out
    assert "plan" in out
    assert "कैसा" not in out  # not romanized


# --- model-backed: production synthesis input never receives markup -----------


@pytest.mark.skipif(not _libra_nina_engine_available(),
                    reason="Libra-Nina model assets not available on this machine")
def test_synthesis_input_never_receives_control_markup():
    """Instrument the engine to capture the exact text passed for synthesis."""
    tts = MultilingualTTS()
    captured = []

    original = tts.engine.synthesize

    def capture(text, **kwargs):
        captured.append(text)
        return original(text, **kwargs)

    tts.engine.synthesize = capture

    texts = [
        "I am sorry to hear that. You are not alone.",
        "There was a long pause before the alarm.",
        "\u0928\u092e\u0938\u094d\u0924\u0947, \u0906\u092a\u094d\u0930\u0947 \u0915\u0947\u0936\u094d\u092e\u093e\u0902",
        "Aaj ka plan kya hai? Project Orion ki deadline kal hai.",
    ]
    for text in texts:
        tts.synthesize(text, Language.ENGLISH, speed=1.0)
        tts.synthesize(text, Language.HINGLISH, speed=1.0)
        tts.synthesize(text, Language.HINDI, speed=1.0)

    for spoken in captured:
        for markup in _CONTROL_MARKUP:
            assert markup not in spoken, f"control markup {markup!r} sent to synthesis: {spoken!r}"


@pytest.mark.skipif(not _libra_nina_engine_available(),
                    reason="Libra-Nina model assets not available on this machine")
def test_default_speed_is_1x_no_time_stretch():
    tts = MultilingualTTS()
    text = "I am here to help you. You are not alone."
    s_default = tts.synthesize(text, Language.ENGLISH)
    s_none = tts.synthesize(text, Language.ENGLISH, speed=None)
    s_one = tts.synthesize(text, Language.ENGLISH, speed=1.0)
    assert s_default is not None and len(s_default) > 0
    assert np.array_equal(s_default, s_none)
    assert np.array_equal(s_default, s_one)


def test_tts_production_defaults_warm_and_selective():
    """speak_multilingual/synthesize_multilingual default to warm style and
    selective_devanagari Hinglish (settings reach production synthesis)."""
    import inspect

    sig = inspect.signature(LegacyTTSEngine.speak_multilingual)
    assert sig.parameters["style"].default == "warm"
    assert sig.parameters["hinglish_variant"].default == HINGLISH_VARIANT_SELECTIVE_DEVANAGARI
    sig = inspect.signature(LegacyTTSEngine.synthesize_multilingual)
    assert sig.parameters["style"].default == "warm"
    assert sig.parameters["hinglish_variant"].default == HINGLISH_VARIANT_SELECTIVE_DEVANAGARI
