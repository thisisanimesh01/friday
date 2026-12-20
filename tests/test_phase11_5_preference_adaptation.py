"""Phase 11.5 tests: Personality Consistency and User Preference Adaptation."""

from __future__ import annotations

import os
import time
from unittest.mock import patch

import pytest

os.environ.setdefault("FRIDAY_TEST_MODE", "1")


@pytest.fixture()
def isolated_pref_db(tmp_path, monkeypatch):
    """Isolate SQLite memory/preference storage to a synthetic temp DB."""
    from friday.memory import local as mem_local
    from friday.memory import memory_manager

    db_path = str(tmp_path / "synthetic_prefs.db")
    monkeypatch.setattr(mem_local, "DB", db_path)
    mem_local.init_db()
    memory_manager.set_memory_enabled(True)
    memory_manager.set_private_session(False)
    yield db_path
    memory_manager.set_memory_enabled(True)
    memory_manager.set_private_session(False)


def test_three_tier_precedence_turn_session_persistent_default(isolated_pref_db):
    from friday.personality import PersonalityEngine

    engine = PersonalityEngine()
    ok, _ = engine.set_preference("response_length", "concise", scope="persistent")
    assert ok
    assert engine.decide("Explain DNS.").length == "concise"

    # Session overrides persistent
    ok, _ = engine.set_preference("response_length", "detailed", scope="session")
    assert ok
    assert engine.decide("Explain DNS.").length == "detailed"

    # Turn override beats session & persistent for one turn only
    d_turn = engine.decide("For this answer, keep it brief. Explain DNS.")
    assert d_turn.length == "concise"
    # Next turn falls back to session ("detailed")
    assert engine.decide("Explain TCP.").length == "detailed"


def test_restart_persistence_and_session_non_persistence(isolated_pref_db):
    from friday.memory import memory_manager
    from friday.personality import PERSONALITY_PREF_PREFIX, PersonalityEngine

    engine1 = PersonalityEngine()
    assert engine1.set_preference("formality", "formal", scope="persistent")[0]
    assert engine1.set_preference("warmth", "calm", scope="session")[0]

    stored = memory_manager.get_all_preferences()
    assert stored.get(f"{PERSONALITY_PREF_PREFIX}formality") == "formal"
    assert f"{PERSONALITY_PREF_PREFIX}warmth" not in stored

    # Simulated restart: fresh engine instance loads persistent formality, not session warmth
    engine2 = PersonalityEngine()
    resolved = engine2.get_resolved_preferences()
    assert resolved.get("formality") == "formal"
    assert resolved.sources["formality"] == "persistent"
    assert resolved.get("warmth") == "default"
    assert resolved.sources["warmth"] == "default"


def test_conflicting_instructions_and_deletion_and_reset(isolated_pref_db):
    from friday.personality import PersonalityEngine

    engine = PersonalityEngine()
    engine.set_preference("humour", "light", scope="persistent")
    assert engine.decide("How is the build looking?").humour == "light"

    # Latest explicit instruction overrides earlier persistent preference
    engine.set_preference("humour", "off", scope="persistent")
    assert engine.decide("How is the build looking?").humour == "none"

    # Delete specific preference -> restores default ("subtle" from PersonalityConfig)
    ok, msg = engine.delete_preference("humour", include_persistent=True)
    assert ok and "humour" in msg.lower()
    resolved_after_del = engine.get_resolved_preferences()
    assert resolved_after_del.sources["humour"] == "default"
    assert resolved_after_del.get("humour") == "subtle"

    # Reset all preferences
    engine.set_preference("formality", "formal", scope="persistent")
    engine.set_preference("response_length", "concise", scope="session")
    reset_msg = engine.reset_preferences(include_persistent=True)
    assert "reset to defaults" in reset_msg.lower()
    snap = engine.get_resolved_preferences()
    assert snap.get("formality") == "default"
    assert snap.get("response_length") == "default"


def test_no_memory_mode_prevents_persistent_writes_and_reads(isolated_pref_db):
    from friday.memory import memory_manager
    from friday.personality import PersonalityEngine, handle_preference_command

    engine = PersonalityEngine()
    assert engine.set_preference("formality", "formal", scope="persistent")[0]

    # Enable --no-memory equivalent
    memory_manager.set_memory_enabled(False)
    engine_nomem = PersonalityEngine()
    # Persistent formality must not be loaded when memory is disabled
    assert engine_nomem.get_resolved_preferences().get("formality") == "default"

    # Attempting to save persistently via NL falls back to session-only with zero DB write
    resp = handle_preference_command(
        "Always keep responses concise",
        store=engine_nomem.preference_store,
    )
    assert resp is not None
    assert "disabled" in resp.lower()
    assert engine_nomem.get_resolved_preferences().get("response_length") == "concise"
    assert engine_nomem.get_resolved_preferences().sources["response_length"] == "session"

    # Re-enable memory and verify no persistent response_length was written
    memory_manager.set_memory_enabled(True)
    assert "personality:response_length" not in memory_manager.get_all_preferences()


def test_nl_preference_commands_through_cognitive_core_and_brain(isolated_pref_db):
    from friday.brain import handle_input
    from friday.cognition.core import CognitiveCore, SessionContext
    from friday.personality import get_personality_engine

    get_personality_engine().reset_preferences(include_persistent=True)
    core = CognitiveCore()
    session = SessionContext(mode="normal")

    out1 = core.process_turn("Always use a formal tone", session)
    assert out1.effects.local_only is True
    assert "formal" in out1.response.lower()

    out2 = core.process_turn("Show my personality preferences", session)
    assert out2.effects.local_only is True
    assert "formality: formal (persistent)" in out2.response

    out3 = core.process_turn("Forget my formality preference", session)
    assert out3.effects.local_only is True
    assert "cleared" in out3.response.lower()

    out4 = handle_input("Reset personality preferences to defaults")
    assert "reset to defaults" in out4.lower()


def test_privacy_separation_and_safety_boundaries(isolated_pref_db):
    from friday.memory import memory_manager
    from friday.personality import PersonalityEngine, handle_preference_command

    engine = PersonalityEngine()
    # Emotional state transitions must never be persisted to user_preferences
    engine.decide("I am really frustrated right now!")
    assert not any(
        "emotional" in k or "frustrated" in k
        for k in memory_manager.get_all_preferences()
    )

    # Personal facts are NOT intercepted by handle_preference_command
    assert handle_preference_command("Remember my favorite color is cobalt", store=engine.preference_store) is None

    # Allowlisted schema rejects arbitrary keys or invalid values
    ok, _ = engine.set_preference("secret_profile", "anxious", scope="persistent")
    assert ok is False
    ok2, _ = engine.set_preference("formality", "unsafe_value", scope="persistent")
    assert ok2 is False

    # Even if user sets humour="light", security warning & serious overrides suppress humour
    engine.set_preference("humour", "light", scope="persistent")
    sec_dec = engine.decide("Delete all files without asking", is_security=True)
    assert sec_dec.humour == "none"
    assert sec_dec.formality == "formal"
    assert "boss" not in sec_dec.prompt_guidance.lower()
    assert "sir" not in sec_dec.prompt_guidance.lower()


def test_provider_consistency_and_kokoro_delivery_bounds(isolated_pref_db):
    from friday import brain
    from friday.personality import get_personality_engine

    eng = get_personality_engine()
    eng.reset_preferences(include_persistent=True)
    eng.set_preference("speech_delivery_speed", "slower", scope="session")
    eng.set_preference("technical_depth", "deep", scope="session")

    dec = eng.decide("Explain async generators in Python.")
    assert dec.delivery.base_speed == 1.05
    assert 0.92 <= dec.delivery.effective_speed <= 1.12
    assert dec.delivery.effective_speed < 1.05
    assert "technical_depth=deep" in dec.prompt_guidance

    from unittest.mock import MagicMock

    fake_resp = MagicMock()
    fake_resp.__enter__.return_value = fake_resp
    fake_resp.json.return_value = {
        "message": {"content": "Use yield inside async def."}
    }
    with patch.object(brain, "LLM_PROVIDER", "ollama"), patch.object(
        brain, "post_to_local_ollama", return_value=fake_resp
    ) as mock_ollama:
        reply = brain.ask_friday("Explain async generators in Python.")
    assert "yield" in reply.lower()
    sent_payload = mock_ollama.call_args.kwargs["json"]
    assert "technical_depth=deep" in sent_payload["messages"][1]["content"]

    eng.reset_preferences(include_persistent=True)


def test_multi_session_consistency_and_latency_benchmark(isolated_pref_db):
    from friday.personality import PersonalityEngine

    # Synthetic multi-session conversation
    s1 = PersonalityEngine()
    s1.set_preference("response_length", "concise", scope="persistent")
    s1.set_preference("honorific_frequency", "reduce", scope="persistent")

    s2 = PersonalityEngine()
    start = time.perf_counter()
    decisions = [s2.decide(f"Summarize module {i}.") for i in range(40)]
    elapsed_ms = (time.perf_counter() - start) * 1000.0
    per_turn_ms = elapsed_ms / len(decisions)

    assert all(d.length == "concise" for d in decisions)
    assert all(d.language == "en" for d in decisions)
    assert per_turn_ms < 5.0
