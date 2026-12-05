"""Phase 0.4 natural conversation + runtime self-knowledge tests (fixtures only)."""

from friday import runtime_mode
from friday.app import (
    _conversation_context,
    answer_runtime_state_question,
    handle_compound,
    is_do_anything,
    is_farewell,
    is_unsupported_transcription,
    spontaneous_contribution,
    summarize_conversation,
)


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
    system = captured["messages"][0]["content"].casefold()
    guidance = captured["messages"][1]["content"].casefold()
    assert "conversation" in guidance
    # Phase 2.1: the no-pushy-follow-up rule is centralized in the authoritative
    # personality (system message), not duplicated in the per-turn guidance.
    assert "follow-up question" in system
    # Must not prime honorifics by naming them in the guidance.
    assert "boss" not in guidance and "sir" not in guidance


def test_context_includes_most_recent_turn_for_pronouns():
    history = [("Tell me about AI.", "AI is a broad field of study.")]
    ctx = _conversation_context("What are its main uses?", history)
    assert "AI is a broad field of study." in ctx


def test_summary_uses_actual_history_only():
    history = [("Hi", "Hello there."), ("What is 2+2?", "4")]
    summary = summarize_conversation(history)
    # Concise, grounded topic summary of the actual user turns.
    assert "hi" in summary.casefold()
    assert "2 2" in summary
    # Must not reproduce full transcripts / bot replies verbatim.
    assert "Hello there." not in summary
    assert "weekend" not in summary.casefold()


def test_do_anything_and_farewell_detection():
    assert is_do_anything("Do anything") is True
    assert is_do_anything("What is 2+2?") is False
    assert is_farewell("Goodbye") is True
    assert is_farewell("Tell me a joke") is False


def test_spontaneous_contribution_rotates_without_asking():
    a = spontaneous_contribution()
    b = spontaneous_contribution()
    assert a and b
    assert "?" not in a  # does not demand instructions


def test_compound_math_handles_both_actions():
    out = handle_compound("add 6 plus 9 and add 2 plus 3")
    assert "6 + 9 = 15" in out and "2 + 3 = 5" in out


def test_compound_returns_none_for_non_actions():
    assert handle_compound("I like tea and coffee") is None
