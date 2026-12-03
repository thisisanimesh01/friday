"""Phase 0.4 natural conversation + runtime self-knowledge tests (fixtures only)."""

from friday import runtime_mode
from friday.app import answer_runtime_state_question, is_unsupported_transcription


def test_unsupported_transcription_flags_cjk():
    assert is_unsupported_transcription("你好吗", "zh") is True
    assert is_unsupported_transcription("Hello there", "en") is False


def test_unsupported_transcription_flags_unrelated_nonascii_language():
    assert is_unsupported_transcription("Как дела", "ru") is True
    # Roman Hindi is ASCII and must never be flagged.
    assert is_unsupported_transcription("Tum kasi ho", "hi") is False
    assert is_unsupported_transcription("Tum kasi ho", "auto") is False


def test_runtime_state_offline(monkeypatch):
    monkeypatch.delenv("FRIDAY_PRIVATE_SESSION", raising=False)
    runtime_mode.set_mode("offline")
    ans = answer_runtime_state_question("Are you online right now?")
    assert ans and "offline" in ans.casefold()


def test_runtime_state_hybrid_uses_verified_internet(monkeypatch):
    monkeypatch.delenv("FRIDAY_PRIVATE_SESSION", raising=False)
    runtime_mode.set_mode("hybrid")
    monkeypatch.setattr(runtime_mode, "check_internet_available", lambda *a, **k: True)
    ans = answer_runtime_state_question("Do you have internet access?")
    assert ans and "available" in ans.casefold()

    monkeypatch.setattr(runtime_mode, "check_internet_available", lambda *a, **k: False)
    ans = answer_runtime_state_question("Are you connected?")
    assert ans and "local inference" in ans.casefold()


def test_runtime_state_mode_question(monkeypatch):
    monkeypatch.delenv("FRIDAY_PRIVATE_SESSION", raising=False)
    runtime_mode.set_mode("hybrid")
    ans = answer_runtime_state_question("What mode are you in?")
    assert ans and "HYBRID" in ans


def test_runtime_state_private_blocks(monkeypatch):
    monkeypatch.setenv("FRIDAY_PRIVATE_SESSION", "1")
    ans = answer_runtime_state_question("Are you online?")
    assert ans and "private" in ans.casefold()
    monkeypatch.delenv("FRIDAY_PRIVATE_SESSION", raising=False)


def test_non_runtime_question_returns_none():
    assert answer_runtime_state_question("What is a rainbow?") is None


def test_original_personality_prompt_preserved():
    from friday.personality import build_personality_system_prompt

    prompt = build_personality_system_prompt()
    assert "female AI assistant named Friday" in prompt
    assert "companion who understands and cares" in prompt


def test_guidance_encourages_natural_conversation(monkeypatch):
    import friday.brain as brain

    captured = {}

    def fake_post(url, **kwargs):
        captured["messages"] = kwargs["json"]["messages"]
        raise RuntimeError("stop")

    monkeypatch.setattr(brain, "post_to_local_ollama", fake_post)
    try:
        list(brain.ask_friday_stream("Hey"))
    except Exception:
        pass
    guidance = captured["messages"][1]["content"].casefold()
    assert "conversation" in guidance
    assert "offers of assistance" in guidance
    # Must not prime honorifics by naming them.
    assert "boss" not in guidance and "sir" not in guidance
