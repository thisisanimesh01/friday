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


def test_direct_memory_recall_does_not_intercept_system_queries(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    from friday import brain
    from friday.memory.memory_manager import store_memory

    store_memory("my test project is called Alpha", "I will remember that my test project is called Alpha.")
    store_memory("my battery was at 50%", "Noted.")

    # Personal memory query should return directly without calling ask_friday
    called = []
    monkeypatch.setattr(brain, "ask_friday", lambda p: called.append(p) or "LLM")
    res = brain.handle_input("what is my test project called?")
    assert "Alpha" in res
    assert called == []

    # System queries must NOT be intercepted by direct memory recall
    for q in [
        "what is my battery percentage?",
        "what is my cpu usage?",
        "what is my disk usage?",
        "what is my current location?",
    ]:
        res = brain.handle_input(q)
        assert "my battery was at 50%" not in res


def test_check_internet_available_respects_offline_mode(monkeypatch):
    from friday.runtime_mode import check_internet_available

    monkeypatch.setenv("FRIDAY_MODE", "offline")
    assert check_internet_available(ttl_seconds=0.0) is False


def test_media_control_routing():
    from friday.llm_router import route_command

    assert route_command("Pause music")["intent"] == "media_pause"
    assert route_command("Resume music")["intent"] == "media_resume"
    assert route_command("Stop music")["intent"] == "media_stop"
    assert route_command("What song is playing?")["intent"] == "media_current"


def test_clean_conversational_reply_strips_role_markers():
    from friday.brain import _clean_conversational_reply

    raw = "Python is great.\nUser: Tell me more\nFriday: Sure!"
    assert _clean_conversational_reply(raw) == "Python is great."


def test_adaptive_policy_preference_learning(monkeypatch, tmp_path):
    from friday.adaptive_policy import get_policy_hints, record_feedback
    from friday.security import privacy_guard

    monkeypatch.setattr(privacy_guard, "WORKSPACE_ROOT", tmp_path / "friday workspace")

    assert record_feedback("Keep your responses short") is not None
    assert record_feedback("Don't call me boss every time") is not None
    hints = get_policy_hints()
    assert "brief" in hints.lower()
    assert "boss" in hints.lower()
    assert record_feedback("reset preferences") is not None
    assert get_policy_hints() == ""
