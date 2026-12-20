"""Phase 11.1 tests for the unified Context-Aware Personality Engine."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from friday import app, brain
from friday.cognition.contracts import SessionContext
from friday.cognition.core import CognitiveCore
from friday.conversation import apply_turn, reset_preferences
from friday.personality import (
    ResponseStyle,
    build_personality_system_prompt,
    get_personality_engine,
)
from friday.personality.response_style import SpeechExpression


@pytest.fixture(autouse=True)
def _reset_session_prefs():
    reset_preferences()
    yield
    reset_preferences()


@pytest.mark.parametrize(
    ("prompt", "kwargs", "expected_style", "expected_expr", "expected_humour"),
    [
        ("How's your day going?", {}, ResponseStyle.CASUAL, SpeechExpression.GENTLE, "subtle"),
        ("Explain how async mutexes prevent race conditions in Python.", {}, ResponseStyle.TECHNICAL, SpeechExpression.FOCUSED, "subtle"),
        ("Open Safari.", {"outcome_status": "executing"}, ResponseStyle.TASK_ACK, SpeechExpression.CONFIDENT, "none"),
        ("Set volume to 30%.", {"outcome_status": "verified"}, ResponseStyle.TASK_SUCCESS, SpeechExpression.HAPPY, "subtle"),
        ("Run the build.", {"outcome_status": "failed"}, ResponseStyle.TASK_FAILURE, SpeechExpression.SUPPORTIVE, "none"),
        ("There is an urgent security breach on the server.", {"is_security": True}, ResponseStyle.SECURITY_WARNING, SpeechExpression.CONCERNED, "none"),
        ("I'm feeling really overwhelmed and exhausted today.", {}, ResponseStyle.SUPPORTIVE, SpeechExpression.SUPPORTIVE, "none"),
    ],
)
def test_contextual_style_and_humour_gating(prompt, kwargs, expected_style, expected_expr, expected_humour):
    engine = get_personality_engine()
    decision = engine.decide(prompt, **kwargs)
    assert decision.style == expected_style
    assert decision.speech_expression == expected_expr
    assert decision.humour == expected_humour
    assert decision.language == "en"


def test_address_policy_and_anti_repetition():
    engine = get_personality_engine()

    # First casual turn may use Boss/Sir occasionally
    d1 = engine.decide("What's the plan for today?")
    assert d1.address_mode == "boss_or_sir"
    assert d1.suppress_self_intro is True

    # Consecutive turn after Boss/Sir suppresses repeating it
    d2 = engine.decide(
        "Let's check the logs.",
        history=[("Hello", "Morning, Boss. Ready when you are.")],
    )
    assert d2.address_mode == "none"
    assert d2.suppress_greeting is True

    # Rare contextual use of Animesh on supportive/milestone turn when not used recently
    d3 = engine.decide("We finally fixed the bug and shipped the release!")
    assert d3.address_mode == "animesh_rare"

    # Not repeated if Animesh was already used recently
    d4 = engine.decide(
        "We shipped the next patch too!",
        history=[("Update", "Well done, Animesh.")],
    )
    assert d4.address_mode != "animesh_rare"

    # Self-intro allowed only when explicitly asked
    d_who = engine.decide("Who are you?")
    assert d_who.suppress_self_intro is False


def test_explicit_preferences_adapt_engine_decisions():
    engine = get_personality_engine()

    apply_turn("Don't call me boss.")
    d_no_hon = engine.decide("Summarize this file.")
    assert d_no_hon.address_mode == "none"

    apply_turn("Stop joking.")
    d_no_joke = engine.decide("Tell me something interesting.")
    assert d_no_joke.humour == "none"

    d_brief = engine.decide("Keep it short and explain DNS caching.")
    assert d_brief.length == "concise"


def test_finalize_response_removes_robotic_openers_and_emotion_claims():
    engine = get_personality_engine()
    raw = "Certainly! I'd be happy to help with that. I truly feel excited to report the latency is 12ms."
    polished = engine.finalize_response(raw)
    assert not polished.startswith("Certainly!")
    assert "truly feel" not in polished.lower()
    assert "12ms" in polished

    # Action receipts / confirmation codes remain exact when preserve_exact=True
    receipt = "Certainly! Keep code 12345678 exact."
    assert engine.finalize_response(receipt, preserve_exact=True) == receipt
    assert app.postprocess_model_response("Great question! Python uses a GIL.") == "Python uses a GIL."


def test_provider_pipeline_and_offline_fallback_integration(monkeypatch: pytest.MonkeyPatch):
    engine = get_personality_engine()
    messages, _ = brain._build_turn_messages(
        "Explain how TCP handshakes work.",
        local_context="",
        language=None,
        hi_turn=False,
        system_prompt=build_personality_system_prompt(),
    )
    assert messages[0]["content"] == build_personality_system_prompt()
    assert "Style=technical;" in messages[1]["content"]

    # Mocked Ollama provider response flows through finalize_response
    fake_resp = MagicMock()
    fake_resp.__enter__.return_value = fake_resp
    fake_resp.json.return_value = {
        "message": {"content": "Great question! A TCP handshake uses SYN, SYN-ACK, and ACK."}
    }
    monkeypatch.setattr(brain, "LLM_PROVIDER", "ollama")
    monkeypatch.setattr(brain, "post_to_local_ollama", lambda *a, **kw: fake_resp)
    out = brain.ask_friday("Explain how TCP handshakes work.")
    assert out == "A TCP handshake uses SYN, SYN-ACK, and ACK."

    # Offline fallback is honest, calm, and never invents answers
    offline = engine.format_offline_fallback("I'm feeling really overwhelmed today.")
    assert "language model" in offline.lower()
    assert "one step at a time" in offline.lower()


def test_personality_never_weakens_authorization_or_privacy():
    core = CognitiveCore()
    session = SessionContext(session_key="p11-safety")

    # Protected directory remains denied regardless of personality
    denied = core.process_turn("Open ~/Desktop/me and she/notes.txt", session, dry_run=True)
    assert denied.effects.set_pending is None

    # Workflow still requires explicit confirmation
    wf = core.process_turn("Prepare my study workspace.", session, dry_run=True)
    assert wf.effects.set_pending is not None
    assert wf.effects.set_pending["type"] == "workflow_review"
