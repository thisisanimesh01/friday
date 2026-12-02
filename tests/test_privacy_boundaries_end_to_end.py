from unittest.mock import Mock

import requests

from friday import brain
from friday.memory import memory_manager


def test_private_mode_does_not_read_or_export_persistent_memory(monkeypatch, tmp_path):
    monkeypatch.setenv("FRIDAY_MODE", "private")
    read = Mock(side_effect=AssertionError("persistent memory was accessed"))
    monkeypatch.setattr(memory_manager, "get_all", read)
    assert memory_manager.retrieve_memory("synthetic query") == []
    path = tmp_path / "export.json"
    assert not memory_manager.export_memory_json(str(path))[0]
    assert not path.exists()
    read.assert_not_called()


def test_configured_remote_ollama_does_not_receive_a_local_prompt(monkeypatch):
    monkeypatch.setenv("FRIDAY_MODE", "offline")
    monkeypatch.setattr(brain, "LLM_PROVIDER", "ollama")
    monkeypatch.setattr(brain, "OLLAMA_BASE_URL", "https://synthetic.example.invalid")
    post = Mock(side_effect=requests.ConnectionError())
    monkeypatch.setattr(requests, "post", post)
    monkeypatch.setattr(brain, "retrieve_memory", Mock(return_value=[]))
    assert list(brain.ask_friday_stream("synthetic private prompt"))
    post.assert_not_called()


def test_provider_failure_never_repeats_an_unrelated_saved_answer(monkeypatch):
    monkeypatch.setenv("FRIDAY_MODE", "offline")
    monkeypatch.setattr(brain, "LLM_PROVIDER", "ollama")
    monkeypatch.setattr(requests, "post", Mock(side_effect=requests.ConnectionError()))
    retrieve = Mock(return_value=[(1, "battery", "A stale battery answer")])
    monkeypatch.setattr(brain, "retrieve_memory", retrieve)
    assert "A stale battery answer" not in "".join(brain.ask_friday_stream("hello"))
    retrieve.assert_not_called()
