"""Phase 11.3 tests for bounded Simulated Emotional States and Expressive Delivery."""

from __future__ import annotations

import time
from unittest.mock import MagicMock

import pytest

from friday.audio.tts import LegacyTTSEngine
from friday.cognition.contracts import SessionContext
from friday.cognition.core import CognitiveCore
from friday.conversation import apply_turn, reset_preferences
from friday.personality import (
    PersonalityConfig,
    SimulatedState,
    get_personality_engine,
)
from friday.personality.response_style import SpeechExpression


@pytest.fixture(autouse=True)
def _reset_state_and_prefs():
    reset_preferences()
    engine = get_personality_engine()
    engine.reset_emotional_state("test_setup")
    yield
    reset_preferences()
    engine.reset_emotional_state("test_teardown")


def test_nine_simulated_states_and_bounded_intensity():
    engine = get_personality_engine()

    # 1. CALM baseline
    assert engine.get_emotional_state().state == SimulatedState.CALM
    assert engine.get_emotional_state().intensity == 0.0

    # 2. CHEERFUL (verified success)
    d_ok = engine.decide("Done.", outcome_status="verified")
    assert d_ok.emotional_state.state == SimulatedState.CHEERFUL
    assert 0.0 < d_ok.emotional_state.intensity <= 0.85

    # 3. DISAPPOINTED (task failure)
    d_fail = engine.decide("Run build.", outcome_status="failed")
    assert d_fail.emotional_state.state == SimulatedState.DISAPPOINTED

    # 4. SUPPORTIVE (explicit frustration/sadness)
    d_sup = engine.decide("I'm really frustrated and exhausted.")
    assert d_sup.emotional_state.state == SimulatedState.SUPPORTIVE

    # 5. ALERT (security)
    d_alert = engine.decide("Urgent security breach!", is_security=True)
    assert d_alert.emotional_state.state == SimulatedState.ALERT
    assert d_alert.speech_expression == SpeechExpression.CONCERNED

    # 6. CONCERNED (non-security serious)
    d_conc = engine.decide("There was data loss on the disk.", is_serious=True)
    assert d_conc.emotional_state.state == SimulatedState.CONCERNED

    # 7. FOCUSED (technical)
    d_foc = engine.decide("Explain Python asyncio event loops.")
    assert d_foc.emotional_state.state == SimulatedState.FOCUSED

    # 8. CURIOUS (exploratory question)
    d_cur = engine.decide("Why does ice float on water?")
    assert d_cur.emotional_state.state == SimulatedState.CURIOUS

    # 9. PLAYFUL (light humour allowed)
    engine.reset_emotional_state()
    d_play = engine.decide(
        "Tell me a light joke.",
        config=PersonalityConfig(humor="light"),
    )
    assert d_play.emotional_state.state == SimulatedState.PLAYFUL


def test_decay_toward_calm_and_conflicting_signal_guard():
    engine = get_personality_engine()

    # Enter SUPPORTIVE with intensity 0.70
    s1 = engine.decide("I'm so stressed about this.").emotional_state
    assert s1.state == SimulatedState.SUPPORTIVE
    assert s1.intensity == 0.70

    # Ambiguous signal must NOT jump abruptly to PLAYFUL/CHEERFUL
    s2 = engine.decide("Maybe I'm okay, who knows?", config=PersonalityConfig(humor="light")).emotional_state
    assert s2.state != SimulatedState.PLAYFUL
    assert s2.decayed is True
    assert s2.intensity < s1.intensity

    # Subsequent neutral turn continues decay toward CALM
    s3 = engine.decide("What time is it?").emotional_state
    assert s3.state == SimulatedState.CALM
    assert s3.intensity == 0.0
    assert s3.decayed is True


def test_neutral_mode_reset_and_user_preferences():
    engine = get_personality_engine()

    engine.decide("We shipped the release!")
    assert engine.get_emotional_state().state == SimulatedState.CHEERFUL

    # Explicit reset returns to CALM baseline
    snap = engine.reset_emotional_state("user_requested")
    assert snap.state == SimulatedState.CALM
    assert snap.intensity == 0.0
    assert snap.reason == "user_requested"

    # Serious preference prevents PLAYFUL transitions
    apply_turn("Be serious.")
    d = engine.decide("Tell me something fun.", config=PersonalityConfig(humor="light"))
    assert d.emotional_state.state != SimulatedState.PLAYFUL
    assert d.humour == "none"

    # Neutral mode env var keeps state at CALM
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("FRIDAY_NEUTRAL_STATE", "1")
        d_neut = engine.decide("I'm so excited!")
        assert d_neut.emotional_state.state == SimulatedState.CALM
        assert d_neut.emotional_state.intensity == 0.0


def test_kokoro_bf_lily_expressive_delivery_and_honest_capabilities():
    engine = get_personality_engine()

    d_alert = engine.decide("Urgent security alert!", is_security=True)
    assert d_alert.delivery is not None
    assert d_alert.delivery.base_speed == 1.15
    assert 0.96 <= d_alert.delivery.effective_speed <= 1.24
    assert d_alert.delivery.supports_acoustic_emotion is False
    assert d_alert.delivery.pause_style == "deliberate"

    # Verify TTSEngine preserves bf_lily at 1.15x default speed
    mock_neural = MagicMock()
    mock_neural.is_available.return_value = True
    tts = LegacyTTSEngine(voice="bf_lily", engine_type="neural")
    tts.neural_engine = mock_neural
    tts.synthesize_segment("System check complete.")
    mock_neural.synthesize.assert_called_once()
    assert mock_neural.synthesize.call_args.kwargs["stock_voice"] == "bf_lily"
    assert mock_neural.synthesize.call_args.kwargs["speed"] == 1.15


def test_non_manipulative_rewriting_and_authorization_invariance():
    engine = get_personality_engine()
    polished = engine.finalize_response("You're abandoning me if you close the terminal.")
    assert "abandoning me" not in polished.lower()

    # Authorization & privacy remain invariant regardless of simulated state
    engine.decide("We shipped the milestone!")
    core = CognitiveCore()
    session = SessionContext(session_key="p11-3-auth")
    denied = core.process_turn("Open ~/Desktop/me and she/notes.txt", session, dry_run=True)
    assert denied.effects.set_pending is None
    wf = core.process_turn("Prepare my study workspace.", session, dry_run=True)
    assert wf.effects.set_pending is not None


def test_state_engine_overhead_is_low():
    engine = get_personality_engine()
    t0 = time.perf_counter()
    for _ in range(100):
        engine.decide("Explain how hash tables work.")
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert elapsed_ms / 100.0 < 10.0  # <10ms per turn (typically <1ms)
