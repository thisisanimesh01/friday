"""Phase 0.3 architecture-simplification guards.

Verifies: trimmed guidance keeps the safety line and drops redundant guidance;
the approved personality prompt is verbatim; conversation context is relevance
gated (no contamination); sensitive input stays blocked independent of the LLM.
"""

import json

from friday import brain
from friday.app import _conversation_context, is_sensitive
from friday.personality import build_personality_system_prompt


def _capture_messages(monkeypatch, prompt="hello", local_context=""):
    captured = {}

    class _Resp:
        def raise_for_status(self):
            pass

        def iter_lines(self):
            yield json.dumps({"message": {"content": "ok"}, "done": True}).encode()

        def close(self):
            pass

    def fake_post(url, json=None, timeout=None, stream=False, **_):
        captured["messages"] = json["messages"]
        return _Resp()

    monkeypatch.setattr(brain, "post_to_local_ollama", fake_post)
    monkeypatch.setattr(brain, "LLM_PROVIDER", "ollama")
    list(brain.ask_friday_stream(prompt, local_context=local_context))
    return captured["messages"]


def test_guidance_trimmed_keeps_safety_and_drops_redundant(monkeypatch):
    messages = _capture_messages(monkeypatch)
    guidance = messages[1]["content"]
    # Safety line preserved.
    assert "Never claim to have used tools" in guidance
    # Redundant guidance removed (covered by personality prompt + deterministic routers).
    assert "Omit repeated greetings" not in guidance
    assert "For educational questions" not in guidance
    # English-first default instructs English + directness.
    assert "Answer in English" in guidance
    assert "directly" in guidance
    # Multilingual mode (inactive by default) retains the language-flexible rule.
    monkeypatch.setenv("FRIDAY_LANGUAGE_MODE", "multilingual")
    ml_guidance = _capture_messages(monkeypatch)[1]["content"]
    assert "current language" in ml_guidance


def test_personality_prompt_verbatim(monkeypatch):
    messages = _capture_messages(monkeypatch)
    system = messages[0]["content"]
    assert system == build_personality_system_prompt()
    assert "named Friday" in system
    assert "like Jarvis" in system


def test_context_is_relevance_gated():
    history = [("What is a rainbow?", "A rainbow is light bent by raindrops."),
               ("Tell me about the stock market.", "Stocks are shares of companies.")]
    # Follow-up marker pulls the most recent turns.
    assert "rainbow" in _conversation_context("why", history).lower() or \
           "stock" in _conversation_context("why", history).lower()
    # Unrelated query keeps the most recent turn for continuity but drops older,
    # unrelated turns so stale dialogue is not injected.
    ctx = _conversation_context("qwzz unrelated topic", history)
    assert "stock" in ctx.lower()
    assert "rainbow" not in ctx.lower()


def test_sensitive_input_blocked_independent_of_llm():
    assert is_sensitive("my password is hunter2")
    assert is_sensitive("show me the api_key")
    assert not is_sensitive("what is the weather like")
