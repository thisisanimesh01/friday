"""FRIDAY H.5 — Honest Hinglish text-fallback routing (deterministic, no model).

After the user rejected all Hinglish speech configurations, Hinglish / mixed
responses use an **honest text fallback** (no rejected Kokoro or Rumik speech is
ever substituted). This guard verifies:

  * Hinglish / Mixed synthesis returns ``None`` (text fallback) and never touches
    a bilingual engine (none exists any more).
  * English / Hindi routing is unchanged (never a bilingual engine).
  * No Rumik engine module or ``FRIDAY_HINGLISH_ENGINE`` switch remains.
  * The concise, truthful unavailability note and helper are present.
"""

from __future__ import annotations

import importlib

import numpy as np

from friday.audio.multilingual import (
    HINGLISH_SPEECH_UNAVAILABLE_NOTE,
    MultilingualTTS,
    is_hinglish_response,
)
from friday.language_detection import Language


def test_hinglish_is_honest_text_fallback():
    tts = MultilingualTTS(engine=object())  # Kokoro engine never used for Hinglish
    assert tts.synthesize("Don't worry, मैं तुम्हारी help कर दूँगी।", Language.HINGLISH) is None
    assert tts.synthesize("आज का plan क्या है?", Language.HINGLISH) is None


def test_mixed_is_honest_text_fallback():
    tts = MultilingualTTS(engine=object())
    assert tts.synthesize("मेरा project Orion है।", Language.MIXED) is None


def test_english_and_hindi_do_not_use_any_bilingual_engine():
    tts = MultilingualTTS(engine=object())
    # The Kokoro engine is a dummy without weights, so these return None — but the
    # point is that no bilingual engine is ever consulted (none exists).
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
    # Concise: a single short sentence, no intrusive multi-line warning.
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


def test_synthesize_still_returns_array_for_english_when_available():
    class _FakeKokoro:
        speed = 1.14

        def is_available(self):
            return True

        def synthesize(self, text, speed=None, voice_vector=None, lang=None):
            return np.zeros(2400, dtype=np.float32)

    tts = MultilingualTTS(engine=_FakeKokoro())
    out = tts.synthesize("Hello there.", Language.ENGLISH)
    assert out is not None and len(out) == 2400
