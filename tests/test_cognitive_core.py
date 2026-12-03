"""Phase 1.1 unified cognitive core decision-layer tests.

These exercise the authoritative single-route decision in
``friday.cognition.core.CognitiveCore.process_turn`` without touching the
network, audio, or persistent memory. The core owns the *decision*; the app
owns execution, so these tests assert the returned ``TurnOutcome`` and the
requested ``TurnEffects`` only.
"""

from friday import runtime_mode
from friday.cognition import SessionContext, TurnKind, get_core


def _session(**overrides):
    base = dict(
        conversation_history=[],
        pending_action=None,
        last_input=None,
        mode="hybrid",
        mic_active=False,
        voice_active=False,
    )
    base.update(overrides)
    return SessionContext(**base)


def test_ordinary_conversation_is_single_model_route():
    outcome = get_core().process_turn("tell me a fun fact", _session())
    assert outcome.kind == TurnKind.MODEL
    assert outcome.model_request is not None
    assert outcome.model_request.prompt == "tell me a fun fact"
    assert outcome.record is True


def test_math_is_deterministic_response_not_model():
    outcome = get_core().process_turn("2+2", _session())
    assert outcome.kind == TurnKind.RESPOND
    assert "4" in outcome.response
    assert outcome.model_request is None


def test_voice_mode_command_sets_effect():
    outcome = get_core().process_turn("voice mode", _session())
    assert outcome.kind == TurnKind.RESPOND
    assert outcome.effects.voice_active is True


def test_sensitive_input_is_blocked_before_model():
    outcome = get_core().process_turn("my password is hunter2", _session())
    assert outcome.kind == TurnKind.RESPOND
    assert "sensitive" in outcome.response.casefold()
    assert outcome.model_request is None


def test_memory_clear_requires_confirmation_then_consumes_pending(monkeypatch):
    import friday.memory.memory_manager as mm

    monkeypatch.setattr(mm, "forget_memory", lambda *a, **k: (True, "All memories cleared."))

    first = get_core().process_turn("forget all memories", _session())
    assert first.kind == TurnKind.RESPOND
    assert first.effects.set_pending is not None
    assert first.effects.set_pending["type"] == "memory_clear"

    pending = first.effects.set_pending
    second = get_core().process_turn("yes", _session(pending_action=pending))
    assert second.kind == TurnKind.RESPOND
    assert second.effects.clear_pending is True
    assert second.effects.clear_history is True


def test_pending_action_cleared_on_cancel(monkeypatch):
    import friday.memory.memory_manager as mm

    monkeypatch.setattr(mm, "forget_memory", lambda *a, **k: (True, "All memories cleared."))
    first = get_core().process_turn("forget all memories", _session())
    pending = first.effects.set_pending

    cancelled = get_core().process_turn("no", _session(pending_action=pending))
    assert cancelled.kind == TurnKind.RESPOND
    assert cancelled.effects.clear_pending is True


def test_farewell_in_voice_mode_terminates():
    outcome = get_core().process_turn(
        "goodbye", _session(voice_active=True), mic_active=True, voice_active=True
    )
    assert outcome.kind == TurnKind.RESPOND
    assert outcome.terminate is True


def test_mode_switch_effect_clears_last_input():
    runtime_mode.set_mode("hybrid")
    outcome = get_core().process_turn("switch to offline mode", _session())
    assert outcome.kind == TurnKind.RESPOND
    assert outcome.effects.set_mode is not None
    assert outcome.effects.clear_last_input is True
    runtime_mode.set_mode("hybrid")
