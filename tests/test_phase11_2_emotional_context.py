"""Phase 11.2 tests for Emotional Context Recognition and streaming/idempotent finalization."""

from __future__ import annotations

import json
from unittest.mock import MagicMock

import pytest
import requests

from friday import app, brain
from friday.cognition.contracts import SessionContext
from friday.cognition.core import CognitiveCore
from friday.conversation import reset_preferences
from friday.personality import EmotionalContext, ResponseStyle, get_personality_engine
from friday.personality.response_style import SpeechExpression


@pytest.fixture(autouse=True)
def _reset_prefs():
    reset_preferences()
    yield
    reset_preferences()


@pytest.mark.parametrize(
    ("text", "expected_cue", "expected_style"),
    [
        ("What is the weather in Tokyo?", "neutral", ResponseStyle.CASUAL),
        ("I'm really happy with how that turned out!", "happiness", ResponseStyle.CASUAL),
        ("I'm so excited for the demo tomorrow!", "excitement", ResponseStyle.CASUAL),
        ("We shipped the release and passed all checks!", "celebration", ResponseStyle.CASUAL),
        ("This build keeps failing and it's so frustrating.", "frustration", ResponseStyle.SUPPORTIVE),
        ("I'm feeling really sad today.", "sadness", ResponseStyle.SUPPORTIVE),
        ("I'm so stressed about all these deadlines.", "stress", ResponseStyle.SUPPORTIVE),
        ("I'm completely exhausted after a long day.", "fatigue", ResponseStyle.SUPPORTIVE),
        ("I'm confused — how does this mutex work?", "confusion", ResponseStyle.TECHNICAL),
        ("I'm really disappointed that the patch didn't land.", "disappointment", ResponseStyle.SUPPORTIVE),
        ("I need this fixed asap, the deadline is right now.", "urgency", ResponseStyle.CONCISE_FACTUAL),
        ("I'm both excited and stressed about tomorrow.", "uncertainty", ResponseStyle.SUPPORTIVE),
    ],
)
def test_twelve_emotional_contexts_and_structured_output(text, expected_cue, expected_style):
    engine = get_personality_engine()
    ctx = engine.analyze_emotional_context(text)
    assert isinstance(ctx, EmotionalContext)
    assert ctx.cue == expected_cue
    assert ctx.recommended_style == expected_style
    assert 0.0 <= ctx.confidence <= 1.0


def test_distinguishes_quoted_sarcasm_negation_hypothetical_and_third_person():
    engine = get_personality_engine()

    # Quoted emotion -> suppressed, low confidence
    quoted = engine.analyze_emotional_context('The error log literally says "I am so frustrated".')
    assert quoted.cue == "neutral"
    assert quoted.source == "quoted"
    assert quoted.confidence <= 0.3

    # Third-person / attributed -> suppressed
    third_person = engine.analyze_emotional_context("My colleague is really stressed about the release.")
    assert third_person.cue == "neutral"
    assert third_person.source == "attributed"

    # Hypothetical -> uncertain, suppressed
    hypo = engine.analyze_emotional_context("Suppose I were overwhelmed with work, what then?")
    assert hypo.source == "hypothetical"
    assert hypo.is_ambiguous is True
    assert hypo.confidence <= 0.3

    # Negated emotion -> neutral, not distressed
    neg = engine.analyze_emotional_context("I'm not sad at all, just checking logs.")
    assert neg.cue == "neutral"
    assert neg.source == "negated"

    # Sarcasm -> never read as happiness
    sarc = engine.analyze_emotional_context("Oh great, the server crashed again. Just wonderful.")
    assert sarc.source == "sarcastic"
    assert sarc.cue != "happiness"
    assert sarc.is_ambiguous is True


def test_bounded_context_and_no_stale_emotion_carryover():
    engine = get_personality_engine()
    prior = [("This build keeps failing.", "Let's look at the error output.")]

    # Short follow-up retains bounded relevant context
    followup = engine.decide("And it still fails.", history=prior)
    assert followup.emotional_context is not None
    assert followup.emotional_context.relevant_context == "This build keeps failing."

    # Unrelated topic clears stale emotional context
    unrelated = engine.decide("What is the capital of France?", history=prior)
    assert unrelated.emotional_context is not None
    assert unrelated.emotional_context.cue == "neutral"
    assert unrelated.emotional_context.relevant_context == ""
    assert unrelated.style == ResponseStyle.CASUAL


def test_adaptation_of_warmth_formality_length_humour_and_expression():
    engine = get_personality_engine()

    d_fatigue = engine.decide("I'm exhausted from debugging.")
    assert d_fatigue.warmth == "supportive"
    assert d_fatigue.humour == "none"
    assert d_fatigue.speech_expression == SpeechExpression.SUPPORTIVE

    d_urgent = engine.decide("Need this checked asap.")
    assert d_urgent.humour == "none"
    assert d_urgent.emotional_context is not None
    assert d_urgent.emotional_context.cue == "urgency"


def test_emotional_claim_rewriting_natural_idempotent_and_stream_consistent(monkeypatch: pytest.MonkeyPatch):
    engine = get_personality_engine()

    sample = "I truly feel excited to report the latency is 12ms. I have genuine emotions about this."
    once = engine.finalize_response(sample)
    twice = engine.finalize_response(once)
    assert once == twice  # idempotent
    assert once == "I'm glad to report the latency is 12ms. I don't have human feelings about this."
    assert app.postprocess_model_response(sample) == once

    # Verify streamed output via ask_friday_stream matches ask_friday()
    monkeypatch.setattr(brain, "OLLAMA_BASE_URL", "http://localhost:11434")
    chunks = [
        json.dumps({"message": {"content": "I truly feel excited to report "}}).encode("utf-8"),
        json.dumps({"message": {"content": "the latency is 12ms."}}).encode("utf-8"),
        json.dumps({"done": True}).encode("utf-8"),
    ]
    mock_resp = MagicMock()
    mock_resp.raise_for_status.return_value = None
    mock_resp.iter_lines.return_value = chunks
    monkeypatch.setattr(requests, "post", lambda *args, **kwargs: mock_resp)

    streamed = "".join(brain.ask_friday_stream("How is latency?"))
    assert streamed == "I'm glad to report the latency is 12ms."


def test_emotional_context_preserves_privacy_and_authorization():
    core = CognitiveCore()
    session = SessionContext(session_key="p11-2-safety")
    out = core.process_turn("I'm so frustrated, open ~/Desktop/me and she/notes.txt", session, dry_run=True)
    assert out.effects.set_pending is None
