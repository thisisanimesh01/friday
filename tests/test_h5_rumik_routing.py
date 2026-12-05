"""FRIDAY H.5 — rumik bilingual routing CI guard (deterministic, no model/audio).

Verifies the Hinglish/Mixed routing added in H.5 without requiring the optional
MLX runtime:

  * When the native bilingual engine is unavailable (the stable ``.venv`` has no
    ``mlx-audio``), Hinglish / Mixed synthesis returns ``None`` — an honest text
    fallback — and the rejected Kokoro Hinglish path is never used.
  * ``FRIDAY_HINGLISH_ENGINE=off`` disables the bilingual engine entirely.
  * When a bilingual engine *is* available, Hinglish / Mixed responses are
    routed to it (and only it).
  * English / Hindi routing is unchanged (never touches the bilingual engine).
"""

from __future__ import annotations

import numpy as np

from friday.audio.multilingual import MultilingualTTS
from friday.language_detection import Language


class _FakeBilingual:
    def __init__(self, available: bool):
        self._available = available
        self.calls: list[str] = []

    def is_available(self) -> bool:
        return self._available

    def synthesize(self, text, **kwargs):
        self.calls.append(text)
        return np.zeros(2400, dtype=np.float32)


def _with_engine(engine):
    tts = MultilingualTTS(engine=object())  # Kokoro engine never used for Hinglish
    tts._hinglish_checked = True
    tts._hinglish = engine
    return tts


def test_hinglish_routes_to_bilingual_engine():
    eng = _FakeBilingual(available=True)
    tts = _with_engine(eng)
    out = tts.synthesize("Don't worry, मैं तुम्हारी help कर दूँगी।", Language.HINGLISH)
    assert out is not None and len(out) == 2400
    assert eng.calls, "Hinglish must be routed to the bilingual engine"


def test_mixed_routes_to_bilingual_engine():
    eng = _FakeBilingual(available=True)
    tts = _with_engine(eng)
    out = tts.synthesize("मेरा project Orion है।", Language.MIXED)
    assert out is not None
    assert eng.calls


def test_hinglish_unavailable_is_honest_none():
    eng = _FakeBilingual(available=False)
    tts = _with_engine(eng)
    # No bilingual engine available -> honest text fallback, never Kokoro Hinglish.
    assert tts.synthesize("आज का plan क्या है?", Language.HINGLISH) is None
    assert tts.synthesize("मेरा project Orion है।", Language.MIXED) is None
    assert not eng.calls


def test_english_and_hindi_never_use_bilingual_engine():
    eng = _FakeBilingual(available=True)
    tts = _with_engine(eng)
    # English / Hindi must not touch the bilingual engine. The Kokoro engine is a
    # dummy without weights, so these return None — but the bilingual engine is
    # never called.
    tts.synthesize("Hello, I am Friday.", Language.ENGLISH)
    tts.synthesize("नमस्ते, मैं फ्राइडे हूँ।", Language.HINDI)
    assert not eng.calls


def test_engine_unavailable_without_mlx():
    from friday.audio.engines.rumik import RumikTTSEngine

    eng = RumikTTSEngine(model_path="/nonexistent/rumik")
    # Missing weights -> unavailable, with a precise reason, no import side effects.
    assert eng.is_available() is False
    assert eng.synthesize("नमस्ते") is None


def test_disabled_engine_env(monkeypatch):
    monkeypatch.setenv("FRIDAY_HINGLISH_ENGINE", "off")
    tts = MultilingualTTS(engine=object())
    # Resolution honours the off switch -> no bilingual engine -> honest None.
    assert tts._hinglish_engine() is None
    assert tts.synthesize("आज का plan क्या है?", Language.HINGLISH) is None
