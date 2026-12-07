"""FRIDAY Phase 4.4 — Multilingual / Hinglish STT tests (mocked audio only).

No real microphone, speaker, camera or screen access; no model loading.
A fake faster-whisper model is injected to exercise the real engine logic.
"""

from __future__ import annotations

from friday.audio.stt import (
    MultilingualSTTEngine,
    TranscriptionResult,
    WhisperEngine,
    is_safe_to_execute,
    make_stt_engine,
    normalize_transcript,
)


class _Seg:
    def __init__(self, text: str, avg_logprob: float):
        self.text = text
        self.avg_logprob = avg_logprob


class _Info:
    def __init__(self, language: str, language_probability: float):
        self.language = language
        self.language_probability = language_probability


class _FakeModel:
    def __init__(self, text: str, language: str = "en", avg_logprob: float = -0.1,
                 language_probability: float = 0.9):
        self._text = text
        self._language = language
        self._lp = avg_logprob
        self._prob = language_probability

    def transcribe(self, audio, **kwargs):
        return [_Seg(self._text, self._lp)], _Info(self._language, self._prob)


def _engine_with(text: str, language: str = "en", avg_logprob: float = -0.1,
                 language_probability: float = 0.9) -> MultilingualSTTEngine:
    eng = MultilingualSTTEngine()
    eng._faster_whisper_model = _FakeModel(text, language, avg_logprob, language_probability)
    return eng


_PCM = b"\x00\x01" * 16000  # 1 s of 16 kHz PCM16


def test_english_transcription_preserved():
    eng = _engine_with("Hello, I am Friday.", language="en")
    res = eng.transcribe_pcm16(_PCM)
    assert res.text == "Hello, I am Friday."
    assert res.raw_text == "Hello, I am Friday."
    assert res.language == "en"
    assert res.code_switched is False
    assert res.needs_clarification is False
    assert is_safe_to_execute(res) is True


def test_devanagari_hindi_not_flagged_as_switch():
    eng = _engine_with("नमस्ते, मैं फ्राइडे हूँ।", language="hi")
    res = eng.transcribe_pcm16(_PCM)
    assert "नमस्ते" in res.text
    assert res.code_switched is False
    assert res.needs_clarification is False


def test_hinglish_code_switch_detected():
    eng = _engine_with("Mera phone battery low hai, charger la do.", language="hi")
    res = eng.transcribe_pcm16(_PCM)
    assert res.code_switched is True
    assert res.needs_clarification is False


def test_mixed_script_code_switch_detected():
    eng = _engine_with("मेरा project Orion है।", language="hi")
    res = eng.transcribe_pcm16(_PCM)
    assert res.code_switched is True


def test_low_confidence_needs_clarification_and_is_not_executable():
    eng = _engine_with("open the terminal", language="en", avg_logprob=-1.5)
    res = eng.transcribe_pcm16(_PCM)
    assert res.needs_clarification is True
    assert is_safe_to_execute(res) is False
    # Very low confidence blanks the text (no risky guess).
    assert res.text == ""


def test_silence_no_hallucinated_transcript():
    eng = _engine_with("", language="en")
    res = eng.transcribe_pcm16(_PCM)
    assert res.text == ""
    assert res.needs_clarification is True
    assert is_safe_to_execute(res) is False


def test_raw_preserved_separate_from_normalized():
    eng = _engine_with("um, please open the file", language="en")
    res = eng.transcribe_pcm16(_PCM)
    assert res.raw_text == "um, please open the file"
    assert res.text == "please open the file"  # filler dropped only in normalized


def test_technical_terms_and_numbers_preserved():
    raw = "Update API config for Orion 16GB server"
    eng = _engine_with(raw, language="en")
    res = eng.transcribe_pcm16(_PCM)
    for token in ("API", "Orion", "16GB"):
        assert token in res.raw_text
        assert token in res.text


def test_normalize_transcript_collapses_whitespace():
    assert normalize_transcript("  hello   world  ") == "hello world"


def test_make_stt_engine_multilingual_is_whisper_compatible(monkeypatch):
    monkeypatch.setenv("FRIDAY_LANGUAGE_MODE", "multilingual")
    eng = make_stt_engine()
    # MultilingualSTTEngine subclasses WhisperEngine (backward compatible).
    assert isinstance(eng, (WhisperEngine, MultilingualSTTEngine))


def test_empty_pcm_returns_empty():
    eng = _engine_with("should not be used")
    res = eng.transcribe_pcm16(b"")
    assert res.text == ""
    assert res.duration_s == 0.0


def test_confidence_boundary_is_safe():
    ok = TranscriptionResult(text="do it", language="en", duration_s=1.0, confidence=0.6)
    low = TranscriptionResult(text="do it", language="en", duration_s=1.0, confidence=0.4)
    assert is_safe_to_execute(ok) is True
    assert is_safe_to_execute(low) is False
