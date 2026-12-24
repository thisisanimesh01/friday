"""Phase 4.6.7 — Real-World Live Conversation Repair (offline, deterministic).

Regression coverage for the live-conversation failures confirmed against real
offline audio fixtures:

* ``--language auto`` reaches the multilingual Whisper backend (English-only
  base engine is only selected for an explicit ``"en"`` preference).
* Hindi/Hinglish recognition with moderate confidence is not mis-flagged for
  clarification (the old code flagged any confidence < 0.5).
* Kokao play_samples refuses silent/empty waveforms with a precise diagnostic.
* StreamingTTSCoordinator records a precise ``output_error`` on output
  failures instead of only flipping ``output_failed``.
* TTS failure notes report the stage and detail instead of a generic
  "check the output device / local voice assets" guess.
"""

import numpy as np
import pytest

from friday.app import describe_tts_failure_note
from friday.audio.streaming_tts import StreamingTTSCoordinator
from friday.audio.stt import (
    MultilingualSTTEngine,
    WhisperEngine,
    make_stt_engine,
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


def test_make_stt_engine_auto_selects_multilingual_backend():
    pytest.importorskip("faster_whisper")
    eng = make_stt_engine("auto")
    assert isinstance(eng, MultilingualSTTEngine)


def test_make_stt_engine_explicit_en_stays_english_only():
    eng = make_stt_engine("en")
    assert isinstance(eng, WhisperEngine)
    assert not isinstance(eng, MultilingualSTTEngine)


def test_recognized_hindi_with_moderate_confidence_is_not_flagged():
    # conf = exp(-0.8) ~= 0.45: above the 0.35 low-confidence floor but below
    # the old 0.5 execution/clarification cutoff; it must still be recognized.
    eng = _engine_with("नमस्ते, आप कैसे हैं?", language="hi", avg_logprob=-0.8)
    res = eng.transcribe_pcm16(_PCM)
    assert res.text.strip()
    assert res.needs_clarification is False


def test_silence_still_needs_clarification():
    eng = _engine_with("", language="en", avg_logprob=-0.1)
    res = eng.transcribe_pcm16(_PCM)
    assert res.text == ""
    assert res.needs_clarification is True


def test_very_low_confidence_still_needs_clarification():
    eng = _engine_with("open the terminal", language="en", avg_logprob=-1.5)
    res = eng.transcribe_pcm16(_PCM)
    assert res.needs_clarification is True
    assert res.text == ""


@pytest.mark.parametrize("samples", [[], [0], [float("nan")], [float("inf")]])
def test_pcm_player_refuses_invalid_waveform(monkeypatch, samples):
    from friday.audio import tts

    monkeypatch.setattr(tts, "sd", object())
    assert not tts.PCMPlayer().play_samples(np.asarray(samples))


def test_streaming_coordinator_records_output_error():
    from unittest.mock import MagicMock

    coordinator = StreamingTTSCoordinator(tts_engine=MagicMock(), min_segment_chars=10)
    assert coordinator.output_failed is False
    assert coordinator.output_error is None
    coordinator._record_output_failure("playback failed for segment: 'x'")
    assert coordinator.output_failed is True
    assert coordinator.output_error == "playback failed for segment: 'x'"


def test_describe_tts_failure_note_with_detail():
    note = describe_tts_failure_note("streaming TTS output", "playback exception: ValueError")
    assert note == "[Audio streaming TTS output failed: playback exception: ValueError]"


def test_describe_tts_failure_note_without_detail():
    note = describe_tts_failure_note("neural TTS playback")
    assert "no audio was produced" in note
