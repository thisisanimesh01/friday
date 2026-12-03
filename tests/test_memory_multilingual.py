"""Phase 0.4 memory punctuation + multilingual STT config (synthetic only)."""

import sys
from types import SimpleNamespace
from unittest.mock import Mock

from friday.memory.intelligence import parse_memory_command


def test_remember_with_comma_parses():
    cmd, target = parse_memory_command("Remember, my favorite color is black")
    assert cmd == "remember"
    assert target == "my favorite color is black"


def test_remember_plain_still_parses():
    cmd, target = parse_memory_command("Remember that my name is Sam")
    assert cmd == "remember"
    assert "my name is Sam" in target


def test_faster_whisper_uses_transcribe_no_drift(monkeypatch):
    captured = {}

    class FakeModel:
        def transcribe(self, audio, **kwargs):
            captured.update(kwargs)
            seg = SimpleNamespace(text="hello", avg_logprob=-0.2)
            return [seg], SimpleNamespace(language="hi")

    monkeypatch.setitem(sys.modules, "faster_whisper",
                        SimpleNamespace(WhisperModel=Mock(return_value=FakeModel())))
    from friday.audio.stt import WhisperEngine

    engine = WhisperEngine(binary_path="/not/a/real/binary")
    res = engine.transcribe_pcm16(b"\x50\x20" * 320, language_hint="hi")
    assert captured["task"] == "transcribe"
    assert captured["condition_on_previous_text"] is False
    assert captured["language"] == "hi"
    assert res.language == "hi"
    assert res.confidence > 0.5


def test_low_confidence_flagged(monkeypatch):
    class FakeModel:
        def transcribe(self, audio, **kwargs):
            seg = SimpleNamespace(text="hmm", avg_logprob=-3.0)
            return [seg], SimpleNamespace(language="en")

    monkeypatch.setitem(sys.modules, "faster_whisper",
                        SimpleNamespace(WhisperModel=Mock(return_value=FakeModel())))
    from friday.audio.stt import WhisperEngine

    engine = WhisperEngine(binary_path="/not/a/real/binary")
    res = engine.transcribe_pcm16(b"\x50\x20" * 320)
    assert res.error == "low_confidence"
    assert res.confidence < 0.5
