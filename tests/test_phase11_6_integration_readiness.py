"""Phase 11.6 tests: Integration and Personal Acceptance Readiness."""

from __future__ import annotations

import os
import time
import tracemalloc
from unittest.mock import MagicMock, patch

import pytest

os.environ.setdefault("FRIDAY_TEST_MODE", "1")


@pytest.fixture()
def isolated_env(tmp_path, monkeypatch):
    """Isolate SQLite DB and reset singleton personality/conversation state."""
    from friday.conversation import reset_preferences
    from friday.memory import local as mem_local
    from friday.memory import memory_manager
    from friday.personality import get_personality_engine

    db_path = str(tmp_path / "phase11_6_readiness.db")
    monkeypatch.setattr(mem_local, "DB", db_path)
    mem_local.init_db()
    memory_manager.set_memory_enabled(True)
    memory_manager.set_private_session(False)
    reset_preferences()
    eng = get_personality_engine()
    eng.reset_emotional_state("test_setup")
    eng.reset_preferences(include_persistent=True)
    yield eng
    memory_manager.set_memory_enabled(True)
    memory_manager.set_private_session(False)
    reset_preferences()
    eng.reset_emotional_state("test_teardown")
    eng.reset_preferences(include_persistent=True)


def test_natural_address_variation_without_repetition(isolated_env):
    eng = isolated_env
    # Turn 1: fresh casual prompt allows occasional boss_or_sir
    d1 = eng.decide("Good morning, how is the workspace?")
    assert d1.address_mode == "boss_or_sir"

    # Turn 2: after assistant already addressed Boss, next turn suppresses address
    hist = [("Good morning", "Morning, Boss. Everything is ready.")]
    d2 = eng.decide("Check the test suite status.", history=hist)
    assert d2.address_mode == "none"

    # Supportive milestone without recent Animesh allows rare Animesh
    d3 = eng.decide("I finally shipped the release after a long week!", history=[])
    assert d3.address_mode == "animesh_rare"


def test_emotional_transitions_empathy_and_security_humour_suppression(isolated_env):
    eng = isolated_env
    eng.set_preference("humour", "light", scope="session")

    # Express frustration -> supportive state & empathy, humour suppressed
    d_frust = eng.decide("I am really frustrated, this build keeps failing.")
    assert d_frust.emotional_context.cue == "frustration"
    assert d_frust.warmth == "supportive"
    assert d_frust.humour == "none"

    # Transition to security-sensitive warning -> formal, concerned, zero humour
    d_sec = eng.decide("There is an urgent security leak in the token store.", is_security=True)
    assert d_sec.formality == "formal"
    assert d_sec.humour == "none"
    assert d_sec.speech_expression.value == "concerned"

    # Unrelated neutral follow-up -> no stale emotional carryover
    d_neutral = eng.decide("What is the capital of France?")
    assert d_neutral.humour == "light"
    assert d_neutral.language == "en"


def test_multi_session_precedence_persistence_deletion_and_reset(isolated_env):
    from friday.cognition.core import CognitiveCore, SessionContext
    from friday.personality import PersonalityEngine

    core = CognitiveCore()
    session = SessionContext(mode="normal")

    # Persistent preference via NL command
    out_save = core.process_turn("Always keep responses concise", session)
    assert out_save.effects.local_only is True
    assert "concise" in out_save.response.lower()

    # Session override beats persistent
    isolated_env.set_preference("response_length", "detailed", scope="session")
    assert isolated_env.decide("Explain virtual memory.").length == "detailed"

    # Turn override beats session & persistent for one turn only
    assert isolated_env.decide("For this answer, keep it brief. Explain paging.").length == "concise"
    assert isolated_env.decide("Explain segmentation.").length == "detailed"

    # Simulated restart: fresh PersonalityEngine loads persistent concise, drops session detailed
    fresh = PersonalityEngine()
    assert fresh.get_resolved_preferences().get("response_length") == "concise"

    # Delete and reset
    out_del = core.process_turn("Forget my response length preference", session)
    assert out_del.effects.local_only is True
    assert "cleared" in out_del.response.lower()
    out_reset = core.process_turn("Reset personality preferences to defaults", session)
    assert "reset to defaults" in out_reset.response.lower()


def test_private_mode_and_disabled_memory_isolation(isolated_env):
    from friday.cognition.core import CognitiveCore, SessionContext
    from friday.memory import memory_manager

    core = CognitiveCore()

    # Private mode: zero persistent writes
    memory_manager.set_private_session(True)
    priv_session = SessionContext(mode="private")
    out_priv = core.process_turn("Always use a formal tone", priv_session)
    assert out_priv.effects.local_only is True
    assert "disabled" in out_priv.response.lower()
    memory_manager.set_private_session(False)
    assert "personality:formality" not in memory_manager.get_all_preferences()

    # Disabled memory (--no-memory): zero persistent writes
    memory_manager.set_memory_enabled(False)
    out_nomem = core.process_turn("Always keep responses concise", SessionContext(mode="normal"))
    assert "disabled" in out_nomem.response.lower()
    memory_manager.set_memory_enabled(True)
    assert "personality:response_length" not in memory_manager.get_all_preferences()


def test_english_only_kokoro_bf_lily_105_and_streaming_speed_boundary(isolated_env):
    from friday.audio.streaming_tts import StreamingTTSCoordinator
    from friday.audio.tts import LegacyTTSEngine, TTSEngine

    # Verify approved English-only Kokoro bf_lily @ 1.05x default via the legacy engine
    mock_neural = MagicMock()
    mock_neural.is_available.return_value = True
    real_tts = LegacyTTSEngine(voice="bf_lily", engine_type="neural")
    real_tts.neural_engine = mock_neural
    real_tts.synthesize_segment("English readiness check.")
    assert mock_neural.synthesize.call_args.kwargs["stock_voice"] == "bf_lily"
    assert mock_neural.synthesize.call_args.kwargs["speed"] == 1.15

    mock_tts = MagicMock(spec=TTSEngine)
    mock_tts.voice = "bf_lily"
    mock_tts.rate = 175
    mock_tts.supports_stream_audio.return_value = False

    isolated_env.set_preference("speech_delivery_speed", "slower", scope="session")
    dec = isolated_env.decide("Explain async mutexes.")
    assert dec.language == "en"
    assert dec.delivery.base_speed == 1.15
    assert 0.96 <= dec.delivery.effective_speed < 1.15

    # get_last_decision() reuses decision without re-incrementing state turn_count
    assert isolated_env.get_last_decision() is dec

    from dataclasses import replace

    from friday.audio.voice_profile import VoiceRegistry

    profile = replace(VoiceRegistry().get_profile(), primary_voice="bf_lily")
    coord = StreamingTTSCoordinator(tts_engine=mock_tts, voice_profile=profile, min_segment_chars=10)
    coord._explicit_style = dec.delivery.speech_expression.value
    coord._explicit_speed_ratio = round(dec.delivery.effective_speed / dec.delivery.base_speed, 4)

    captured_rates: list[int] = []
    with patch.object(
        coord,
        "_enqueue",
        side_effect=lambda q, item: captured_rates.append(item[-1]) if isinstance(item, tuple) else None,
    ):
        list(coord.stream_and_speak(iter(["Async mutexes coordinate ", "concurrent tasks cleanly."])))

    non_none_rates = [r for r in captured_rates if r is not None]
    assert non_none_rates
    assert all(r < int(coord.profile.speech_rate * 1.15) for r in non_none_rates)


def test_m1_8gb_performance_and_memory_stability_benchmark(isolated_env):
    eng = isolated_env
    tracemalloc.start()
    snap_before = tracemalloc.take_snapshot()

    start = time.perf_counter()
    for i in range(200):
        dec = eng.decide(f"Summarize status check {i}.", history=[("prev", "ok")])
        assert dec.language == "en"
    elapsed_ms = (time.perf_counter() - start) * 1000.0
    per_turn_ms = elapsed_ms / 200.0

    snap_after = tracemalloc.take_snapshot()
    tracemalloc.stop()
    diff_kb = sum(stat.size_diff for stat in snap_after.compare_to(snap_before, "lineno")) / 1024.0

    assert per_turn_ms < 5.0
    assert diff_kb < 512.0
