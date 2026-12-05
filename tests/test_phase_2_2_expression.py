"""FRIDAY Phase 2.2 — Deterministic natural-conversation expression tests.

Model-free: turn-type classification, explicit style-feedback detection/scan,
concise expression guidance, and integration into the single-model flow
(expression guidance appended; still one model request; personality authoritative).
"""

from __future__ import annotations

import friday.brain as brain
from friday.conversation import (
    StyleFeedback,
    TurnType,
    classify_turn,
    detect_style_feedback,
    expression_guidance,
    scan_feedback,
)


def test_classify_greeting():
    assert classify_turn("Hey") is TurnType.GREETING
    assert classify_turn("Good morning") is TurnType.GREETING
    assert classify_turn("नमस्ते") is TurnType.GREETING


def test_classify_farewell():
    assert classify_turn("bye") is TurnType.FAREWELL
    assert classify_turn("good night") is TurnType.FAREWELL
    assert classify_turn("अलविदा") is TurnType.FAREWELL


def test_classify_question_and_technical():
    assert classify_turn("What is 2+2?") is TurnType.QUESTION
    assert classify_turn("How do I reverse a list in python?") is TurnType.TECHNICAL
    assert classify_turn("kya haal hai?") is TurnType.QUESTION


def test_classify_ack_and_casual():
    assert classify_turn("ok") is TurnType.ACK
    assert classify_turn("hmm") is TurnType.ACK
    assert classify_turn("I finally finished my project") is TurnType.CASUAL


def test_classify_feedback_dominates():
    assert classify_turn("just answer directly, keep it short") is TurnType.FEEDBACK
    assert classify_turn("don't call me boss") is TurnType.FEEDBACK


def test_classify_continuity():
    ctx = "Earlier question: I had a rough day\nEarlier reply: sorry to hear"
    assert classify_turn("tell me more", ctx) in (TurnType.FOLLOWUP, TurnType.TOPIC_CHANGE)
    # A topic-changing statement (not a question) is a topic change.
    assert classify_turn("I want to talk about the weather in Paris now", ctx) is TurnType.TOPIC_CHANGE
    # A topic-changing question is answered as a question (answering is primary).
    assert classify_turn("what's the weather in Paris", ctx) is TurnType.QUESTION


def test_detect_style_feedback():
    assert StyleFeedback.KEEP_SHORT in detect_style_feedback("keep it short")
    assert StyleFeedback.NO_HONORIFIC in detect_style_feedback("don't call me boss")
    assert StyleFeedback.STOP_QUESTIONS in detect_style_feedback("stop asking so many questions")
    assert detect_style_feedback("hello there") == []


def test_scan_feedback_sustains_in_session():
    ctx = "Earlier question: stop asking so many questions\nEarlier reply: okay"
    assert StyleFeedback.STOP_QUESTIONS in scan_feedback(ctx)
    assert scan_feedback("") == []


def test_expression_guidance_concise_and_typed():
    g = expression_guidance(TurnType.GREETING)
    assert "warmly" in g and "do not ask a question" in g
    g2 = expression_guidance(TurnType.FEEDBACK, [StyleFeedback.KEEP_SHORT])
    assert "short" in g2
    # Casual/question turns are intentionally left to the persona (no dilution).
    assert expression_guidance(TurnType.CASUAL) == ""
    assert expression_guidance(TurnType.QUESTION) == ""
    # Concise: a short fragment, not a large prompt expansion.
    assert len(g) < 200


def _capture(monkeypatch, text, ctx=""):
    captured = {}

    def fake_post(url, **kwargs):
        captured["messages"] = kwargs["json"]["messages"]
        raise RuntimeError("stop")

    monkeypatch.setattr(brain, "post_to_local_ollama", fake_post)
    try:
        list(brain.ask_friday_stream(text, local_context=ctx))
    except Exception:
        pass
    return captured["messages"]


def test_expression_guidance_appended(monkeypatch):
    msgs = _capture(monkeypatch, "Hey")
    guidance = msgs[1]["content"].casefold()
    assert "warmly" in guidance
    # Personality stays authoritative in the system message.
    assert msgs[0]["content"] == brain.build_personality_system_prompt()


def test_style_feedback_applied_in_session(monkeypatch):
    msgs = _capture(monkeypatch, "just answer directly, keep it short")
    guidance = msgs[1]["content"].casefold()
    assert "answer directly" in guidance
    assert "keep it short" in guidance


def test_feedback_sustained_from_context(monkeypatch):
    ctx = "Earlier question: stop asking so many questions\nEarlier reply: okay"
    msgs = _capture(monkeypatch, "what's the time vibe today", ctx)
    guidance = msgs[1]["content"].casefold()
    assert "do not ask any questions" in guidance


def test_single_model_request_per_turn(monkeypatch):
    calls = {"n": 0}

    def fake_post(url, **kwargs):
        calls["n"] += 1
        raise RuntimeError("stop")

    monkeypatch.setattr(brain, "post_to_local_ollama", fake_post)
    try:
        list(brain.ask_friday_stream("hello"))
    except Exception:
        pass
    assert calls["n"] == 1
