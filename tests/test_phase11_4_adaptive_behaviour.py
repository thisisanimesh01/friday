"""Phase 11.4 tests for Adaptive Humour, Empathy, Feedback, Corrections, and TTS Delivery."""

from __future__ import annotations

import time
from unittest.mock import MagicMock

import pytest

from friday.audio.streaming_tts import StreamingTTSCoordinator
from friday.audio.voice_profile import VoiceRegistry
from friday.cognition.contracts import SessionContext
from friday.cognition.core import CognitiveCore
from friday.conversation import apply_turn, reset_preferences
from friday.personality import (
    PersonalityConfig,
    SimulatedState,
    get_personality_engine,
)


@pytest.fixture(autouse=True)
def _reset_all():
    reset_preferences()
    engine = get_personality_engine()
    engine.reset_emotional_state("test_setup")
    yield
    reset_preferences()
    engine.reset_emotional_state("test_teardown")


def test_contextual_humour_selection_and_zero_inappropriate_humour():
    engine = get_personality_engine()

    # Subtle wit in casual/technical chat
    d_wit = engine.decide("How's the afternoon looking?")
    assert d_wit.humour_mode == "subtle_wit"

    # Light banter when light humour enabled
    d_banter = engine.decide("How's the afternoon looking?", config=PersonalityConfig(humor="light"))
    assert d_banter.humour_mode == "light_banter"

    # Playful when explicitly playful
    d_play = engine.decide("Haha tell me a joke!")
    assert d_play.humour_mode == "playful"

    # Strict suppression across all serious/negative/security scenarios (0% inappropriate humour)
    inappropriate_cases = [
        ("There is a security breach.", {"is_security": True}),
        ("Please confirm deleting the workspace.", {"outcome_status": "security_warning"}),
        ("The deployment failed.", {"outcome_status": "failed"}),
        ("I'm really frustrated and stressed.", {}),
        ("Need this fixed asap.", {}),
        ("Open Safari.", {"outcome_status": "executing"}),
    ]
    for prompt, kw in inappropriate_cases:
        dec = engine.decide(prompt, **kw)
        assert dec.humour == "none" and dec.humour_mode == "none"


def test_explicit_feedback_persists_across_followup_turns():
    engine = get_personality_engine()

    # 1. Keep it short -> persists to next turn
    d1 = engine.decide("Keep it short.")
    assert d1.length == "concise"
    d2 = engine.decide("What is HTTP?")
    assert d2.length == "concise"

    # 2. Explain in detail -> persists to next turn
    d3 = engine.decide("Explain in detail.")
    assert d3.length == "detailed"
    d4 = engine.decide("What is HTTP?")
    assert d4.length == "detailed"

    # 3. Talk normally -> resets back to adaptive
    d5 = engine.decide("Talk normally.")
    assert d5.length == "adaptive"

    # 4. Stop joking / Be serious / Don't call me Boss every time
    apply_turn("Stop joking.")
    assert engine.decide("Tell me something fun.").humour_mode == "none"

    apply_turn("Be serious.")
    assert engine.decide("How's it going?", config=PersonalityConfig(humor="light")).humour_mode == "none"

    apply_turn("Don't call me Boss every time.")
    d_hon = engine.decide("Check status.", history=[("Hi", "Hello.")])
    assert d_hon.address_mode == "none"


def test_correction_handling_and_anti_repetition_polish():
    engine = get_personality_engine()

    d_corr = engine.decide("You misunderstood me, that's not what I asked.")
    assert d_corr.correction_ack is True
    assert d_corr.humour_mode == "none"
    assert d_corr.emotional_state.state == SimulatedState.FOCUSED
    assert "without defensiveness" in d_corr.prompt_guidance.lower()

    # Flattery, excessive apology, and trailing filler stripped cleanly
    raw = "I'm so sorry for the confusion! Python uses a GIL. Anything else I can help you with?"
    polished = engine.finalize_response(raw, decision=d_corr)
    assert polished == "Python uses a GIL."


def test_expressive_delivery_reaches_streaming_tts_synthesis_boundary():
    engine = get_personality_engine()
    decision = engine.decide("Urgent security alert!", is_security=True)
    assert decision.delivery is not None
    assert decision.delivery.speech_expression.value == "concerned"

    mock_tts = MagicMock()
    mock_tts.engine_type = "neural"
    mock_tts.voice = "bf_lily"
    mock_tts.speak.return_value = True
    mock_playback = MagicMock()
    mock_playback.speak.return_value = True

    from dataclasses import replace

    profile = replace(VoiceRegistry().get_profile(), primary_voice="bf_lily")
    base_rate = profile.speech_rate
    coord = StreamingTTSCoordinator(
        tts_engine=mock_tts,
        voice_profile=profile,
        min_segment_chars=10,
    )
    list(coord.stream_and_speak(
        iter(["Security confirmation is required before proceeding."]),
        explicit_style=decision.delivery.speech_expression.value,
    ))
    mock_tts.speak.assert_called()
    called_rate = mock_tts.speak.call_args.kwargs["rate"]
    assert called_rate == int(base_rate * 0.88)  # CONCERNED rate_multiplier=0.88


def test_provider_independence_and_authorization_invariance():
    core = CognitiveCore()
    session = SessionContext(session_key="p11-4-auth")
    denied = core.process_turn("Tell me a joke and open ~/Desktop/me and she/notes.txt", session, dry_run=True)
    assert denied.effects.set_pending is None


def test_adaptive_behaviour_overhead():
    engine = get_personality_engine()
    t0 = time.perf_counter()
    for _ in range(100):
        engine.decide("Explain how TCP congestion control works.")
    avg_ms = (time.perf_counter() - t0) * 1000.0 / 100.0
    assert avg_ms < 10.0
