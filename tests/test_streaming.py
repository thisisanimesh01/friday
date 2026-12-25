import json
from unittest.mock import MagicMock

import pytest
import requests

from friday import brain
from friday.memory import memory_manager


@pytest.fixture(autouse=True)
def _mock_memory_for_streaming(monkeypatch):
    """Stub memory and plugin components for streaming tests safely via monkeypatch."""
    monkeypatch.setattr(memory_manager, "load_personality", lambda: "")
    monkeypatch.setattr(memory_manager, "save_personality", lambda p: None)
    monkeypatch.setattr(memory_manager, "update_context", lambda u, a: "")
    monkeypatch.setattr(memory_manager, "store_memory", lambda u, a: None)
    monkeypatch.setattr(memory_manager, "retrieve_memory", lambda p: [])
    monkeypatch.setattr(memory_manager, "search_memory", lambda q: [])
    monkeypatch.setattr(memory_manager, "get_user_preferences", lambda: {})
    monkeypatch.setattr(memory_manager, "forget_memory", lambda q: (True, "Forgotten."))
    monkeypatch.setattr(brain, "load_plugins", lambda: None)
    monkeypatch.setattr(brain, "handle_plugin", lambda p: None)
    monkeypatch.setattr(brain, "LLM_PROVIDER", "ollama")
    yield


def test_ask_friday_stream_success(monkeypatch):
    monkeypatch.setattr(brain, "OLLAMA_BASE_URL", "http://localhost:11434")

    chunks = [
        json.dumps({"message": {"content": "Hello"}}).encode("utf-8"),
        json.dumps({"message": {"content": " boss!"}}).encode("utf-8"),
        json.dumps({"done": True}).encode("utf-8"),
    ]

    mock_resp = MagicMock()
    mock_resp.raise_for_status.return_value = None
    mock_resp.iter_lines.return_value = chunks
    monkeypatch.setattr(requests, "post", lambda *args, **kwargs: mock_resp)

    streamed = list(brain.ask_friday_stream("hi"))
    assert "".join(streamed) == "Hello boss!"


def test_ask_friday_stream_fallback_offline(monkeypatch):
    monkeypatch.setattr(brain, "OLLAMA_STRICT_OFFLINE", True)
    monkeypatch.setattr(brain, "retrieve_memory", lambda p: [("1", "hi", "I remember you.")])

    def fail_post(*args, **kwargs):
        raise requests.ConnectionError("offline")

    monkeypatch.setattr(requests, "post", fail_post)
    streamed = list(brain.ask_friday_stream("explain quantum physics"))
    assert any("I'm offline" in s for s in streamed)


def test_ask_friday_stream_cancellation(monkeypatch):
    def infinite_chunks():
        yield json.dumps({"message": {"content": "Token 1"}}).encode("utf-8")
        raise KeyboardInterrupt()

    mock_resp = MagicMock()
    mock_resp.raise_for_status.return_value = None
    mock_resp.iter_lines.return_value = infinite_chunks()
    monkeypatch.setattr(requests, "post", lambda *args, **kwargs: mock_resp)

    gen = brain.ask_friday_stream("test")
    first_token = next(gen)
    assert first_token == "Token 1"
    try:
        next(gen)
    except KeyboardInterrupt:
        pass  # cancellation caught
