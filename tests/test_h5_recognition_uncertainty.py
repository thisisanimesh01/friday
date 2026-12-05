"""FRIDAY H.5 — Recognition uncertainty handling (deterministic).

An uncertain, action-like transcript is clarified and never reaches the core,
so uncertain speech can never authorize a consequential action. One resident
STT engine is used per session (unchanged).
"""

from __future__ import annotations

from friday.audio.speech_pipeline import MultilingualSpeechPipeline
from friday.audio.stt import TranscriptionResult


class _RecordingCore:
    def __init__(self):
        self.calls = []

    def process_turn(self, text, session):  # pragma: no cover - must not run when uncertain
        self.calls.append(text)
        raise AssertionError("uncertain transcript reached the core")


def _stt(text, conf):
    class _E:
        def transcribe_pcm16(self, pcm, sr=16000, language_hint=None):
            return TranscriptionResult(text=text, language="en",
                                       duration_s=0.0, confidence=conf)
    return _E()


def test_uncertain_action_is_clarified_not_dispatched():
    core = _RecordingCore()
    pipe = MultilingualSpeechPipeline(core=core, stt_engine=_stt("delete file x", 0.6))
    r = pipe.process(b"\x00\x00", 16000)
    assert r.reason == "uncertain"
    assert core.calls == []
    assert r.response_text


def test_low_confidence_still_blocked():
    core = _RecordingCore()
    pipe = MultilingualSpeechPipeline(core=core, stt_engine=_stt("delete file x", 0.4))
    r = pipe.process(b"\x00\x00", 16000)
    assert r.reason == "low_confidence"
    assert core.calls == []


def test_confident_non_action_not_blocked_by_uncertainty():
    # A confident, non-action transcript is not stopped by the uncertainty gate.
    class _OkCore:
        def process_turn(self, text, session):
            from friday.cognition.contracts import TurnKind, TurnOutcome

            return TurnOutcome(kind=TurnKind.RESPOND, response="ok")

    pipe = MultilingualSpeechPipeline(core=_OkCore(), stt_engine=_stt("hello there", 0.9))
    r = pipe.process(b"\x00\x00", 16000)
    assert r.reason != "uncertain"
