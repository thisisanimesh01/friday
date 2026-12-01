"""Regression tests for STT error propagation and startup animation."""

import os
from unittest.mock import patch

from friday.audio.stt import TranscriptionResult, WhisperEngine


def test_whisper_engine_unconfigured_returns_empty_text_with_error():
    engine = WhisperEngine(model_path=None, binary_path=None)
    # Force faster_whisper and whisper imports to fail
    with patch.dict("sys.modules", {"faster_whisper": None, "whisper": None}):
        res = engine.transcribe_pcm16(b"\x00\x01" * 1600, sample_rate=16000)
    assert isinstance(res, TranscriptionResult)
    assert res.text == ""
    assert res.confidence == 0.0
    assert res.error is not None
    assert "Local STT engine not configured" in res.error


def test_startup_animation_clears_line_before_online_message():
    app_path = os.path.join(os.path.dirname(__file__), "..", "src", "friday", "app.py")
    with open(app_path, "r", encoding="utf-8") as f:
        src = f.read()
    assert 'print("\\r\\033[2K", end="", flush=True)' in src
    assert 'print("friday is online!", flush=True)' in src
