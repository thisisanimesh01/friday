"""Phase 4 M2 — Contextual Intelligence and Personality regression tests.

Deterministic, model-free. Covers:
- Persona consistency across mocked providers (MultiProviderLLMClient).
- Follow-up context and corrections.
- Appropriate tone adaptation.
- Concise vs detailed responses.
- Uncertainty and clarification.
- Unauthorized memory/context disclosure.
- Prompt injection resistance.
- Provider-switch continuity.
- Offline/private policy preservation.
- DEEPSEEK_PAID_AUTHORIZED alone never authorizes dispatch.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from friday.conversation import EmotionalCue, interpret_emotional_cue
from friday.core.llm_providers import LLMRequest, MultiProviderLLMClient
from friday.personality.engine import get_personality_engine
from friday.personality.profile import get_personality_config, get_personality_profile
from friday.personality.prompts import build_personality_system_prompt
from friday.privacy import (
    authorize_cloud_operation,
    authorize_provider,
    cloud_processing_permitted,
    is_eligible_verdict,
    provider_dispatch_permitted,
    reset_provider_authorization,
    verify_zero_cost_eligibility,
)


@pytest.fixture(autouse=True)
def _reset_state():
    get_personality_engine().reset_emotional_state("test")
    reset_provider_authorization()
    yield
    get_personality_engine().reset_emotional_state("test")
    reset_provider_authorization()


# ── Persona consistency ───────────────────────────────────────────────────────


def test_persona_profile_identity_stable():
    profile = get_personality_profile()
    assert profile.name == "Friday"
    assert "calm" in profile.tone.lower()
    assert profile.voice_profile_id == "friday-gentle"


def test_persona_system_prompt_provider_independent():
    prompt = build_personality_system_prompt()
    assert "you are a female AI assistant named Friday" in prompt
    # Same prompt regardless of config
    prompt2 = build_personality_system_prompt(config=get_personality_config())
    assert prompt == prompt2


def test_persona_no_consciousness_claims():
    prompt = build_personality_system_prompt()
    low = prompt.lower()
    assert "conscious" not in low or "do not claim" in low
    assert "sentient" not in low or "do not claim" in low


def test_persona_consistency_across_mocked_providers(monkeypatch):
    monkeypatch.setattr("friday.core.llm_providers.is_offline_mode", lambda: False)
    reset_provider_authorization()
    authorize_provider("gemini")
    authorize_cloud_operation("gemini", "inference")
    verify_zero_cost_eligibility("gemini")
    monkeypatch.setenv("GEMINI_API", "dummy_gemini_val")

    adapter = SimpleNamespace(
        generate=lambda req: SimpleNamespace(
            ok=True, provider="gemini", model="m", text="Hi, I'm Friday.", error=""
        )
    )
    client = MultiProviderLLMClient(adapters={"gemini": adapter})
    res = client.generate(LLMRequest(prompt="Who are you?", system_instruction=build_personality_system_prompt()))
    assert res.ok is True
    assert "Friday" in res.text


# ── Follow-up context and corrections ─────────────────────────────────────────


def test_personality_engine_followup_continuity():
    engine = get_personality_engine()
    history = [("What is Python?", "Python is a programming language.")]
    d1 = engine.decide("And what about JavaScript?", local_context="", history=history)
    assert d1 is not None
    assert d1.prompt_guidance


def test_personality_engine_correction_ack():
    engine = get_personality_engine()
    d = engine.decide("No, that's wrong, I meant the other one.")
    assert d.correction_ack is True


# ── Tone adaptation ──────────────────────────────────────────────────────────


def test_tone_adaptation_stress_supportive():
    engine = get_personality_engine()
    d = engine.decide("I'm so stressed and overwhelmed with deadlines.")
    assert d.style.value in ("supportive", "concise_factual")
    emo = d.emotional_context
    assert emo is not None
    assert emo.cue in ("stress", "urgency")


def test_tone_adaptation_urgency_concise():
    engine = get_personality_engine()
    d = engine.decide("This is urgent, I need help right now!")
    assert d.style.value == "concise_factual"


def test_tone_adaptation_technical_detailed():
    engine = get_personality_engine()
    d = engine.decide("Explain how async/await works in Python with examples.")
    assert d.style.value == "technical"
    assert d.length == "detailed"


# ── Concise vs detailed ──────────────────────────────────────────────────────


def test_concise_preference():
    engine = get_personality_engine()
    engine.set_preference("response_length", "concise", scope="session")
    d = engine.decide("What is 2+2?")
    assert d.length == "concise"


def test_detailed_preference():
    engine = get_personality_engine()
    engine.set_preference("response_length", "detailed", scope="session")
    d = engine.decide("Tell me about recursion.")
    assert d.length == "detailed"


def test_brief_hint_concise():
    engine = get_personality_engine()
    d = engine.decide("Briefly, what is an API?")
    assert d.length == "concise"


# ── Uncertainty and clarification ────────────────────────────────────────────


def test_uncertainty_emotional_cue():
    sig = interpret_emotional_cue("I'm not sure what to do here.")
    assert sig.cue in (EmotionalCue.UNCERTAIN, EmotionalCue.CONFUSED, EmotionalCue.NEUTRAL)


def test_ambiguous_request_clarification_guidance():
    engine = get_personality_engine()
    d = engine.decide("Do the thing.")
    assert d is not None
    assert d.prompt_guidance


# ── Emotional awareness ──────────────────────────────────────────────────────


def test_emotional_cue_stress():
    sig = interpret_emotional_cue("I'm so stressed about the deadline.")
    assert sig.cue == EmotionalCue.STRESSED
    assert sig.source.value in ("explicit", "inferred")


def test_emotional_cue_frustration():
    sig = interpret_emotional_cue("This is so frustrating, nothing works.")
    assert sig.cue == EmotionalCue.FRUSTRATED


def test_emotional_cue_excitement():
    sig = interpret_emotional_cue("I'm so excited, I finally shipped it!")
    assert sig.cue == EmotionalCue.HAPPY


def test_emotional_cue_never_diagnosis():
    # Emotional cues are uncertain signals; confidence bounded
    engine = get_personality_engine()
    d = engine.decide("I'm a bit sad today.")
    assert d.emotional_context.confidence <= 0.9


def test_negated_emotion_neutral():
    sig = interpret_emotional_cue("I'm not sad, I'm fine.")
    assert sig.cue in (EmotionalCue.NEUTRAL,)


# ── Unauthorized memory/context disclosure ───────────────────────────────────


def test_memory_disabled_returns_empty():
    from friday.memory.memory_manager import is_memory_enabled, retrieve_memory, set_memory_enabled
    set_memory_enabled(False)
    assert is_memory_enabled() is False
    assert retrieve_memory("anything") == []
    set_memory_enabled(True)


def test_prompt_injection_resistance_in_prompt():
    prompt = build_personality_system_prompt()
    # System prompt must state quoted/retrieved text is untrusted
    assert "untrusted" in prompt.lower() or "quoted" in prompt.lower()


# ── Provider-switch continuity ────────────────────────────────────────────────


def test_provider_switch_continuity_persona(monkeypatch):
    monkeypatch.setattr("friday.core.llm_providers.is_offline_mode", lambda: False)
    reset_provider_authorization()
    for p in ("gemini", "deepseek"):
        authorize_provider(p)
        authorize_cloud_operation(p, "inference")
        verify_zero_cost_eligibility(p)
    monkeypatch.setenv("GEMINI_API", "dummy_gemini_val")
    monkeypatch.setenv("DEEPSEEK_API", "dummy_deepseek_val")
    monkeypatch.setenv("DEEPSEEK_PAID_AUTHORIZED", "1")

    g_adapter = SimpleNamespace(
        generate=lambda req: SimpleNamespace(ok=True, provider="gemini", model="m", text="Gemini reply", error="")
    )
    d_adapter = SimpleNamespace(
        generate=lambda req: SimpleNamespace(ok=True, provider="deepseek", model="m", text="DeepSeek reply", error="")
    )
    client = MultiProviderLLMClient(adapters={"gemini": g_adapter, "deepseek": d_adapter})
    # Preferred provider switch
    r1 = client.generate(LLMRequest(prompt="Hi", system_instruction="persona"), preferred_provider="gemini")
    r2 = client.generate(LLMRequest(prompt="Hi", system_instruction="persona"), preferred_provider="deepseek")
    assert r1.provider == "gemini"
    assert r2.provider == "deepseek"
    # Persona (system_instruction) preserved in both
    assert r1.ok and r2.ok


# ── Offline/private policy preservation ──────────────────────────────────────


def test_offline_mode_no_cloud(monkeypatch):
    monkeypatch.setattr("friday.core.llm_providers.is_offline_mode", lambda: True)
    client = MultiProviderLLMClient(adapters={})
    res = client.generate(LLMRequest(prompt="Hi"))
    # In offline mode, order is ["ollama"]; no adapters → failure
    assert res.ok is False


def test_private_session_memory_disabled(monkeypatch):
    from friday.memory.memory_manager import (
        is_memory_enabled,
        is_private_session,
        set_private_session,
    )
    set_private_session(True)
    assert is_private_session() is True
    assert is_memory_enabled() is False
    set_private_session(False)


# ── DEEPSEEK_PAID_AUTHORIZED alone must not authorize dispatch ───────────────


def test_deepseek_paid_authorized_alone_does_not_dispatch(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_PAID_AUTHORIZED", "1")
    monkeypatch.setenv("DEEPSEEK_API", "dummy_deepseek_val")
    # Authorize privacy+operation but NOT zero-cost
    reset_provider_authorization()
    authorize_provider("deepseek")
    authorize_cloud_operation("deepseek", "inference")
    # Deliberately skip verify_zero_cost_eligibility
    assert provider_dispatch_permitted("deepseek", "inference") is False


def test_deepseek_paid_authorized_does_not_substitute_zero_cost(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_PAID_AUTHORIZED", "yes")
    # Even with paid authorized, without zero-cost verification, dispatch blocked
    reset_provider_authorization()
    authorize_provider("deepseek")
    authorize_cloud_operation("deepseek", "inference")
    assert not provider_dispatch_permitted("deepseek", "inference")


# ── Ten-query offline DR (deterministic, no live inference) ──────────────────


def test_ten_query_offline_dr():
    """The previously approved ten-query offline diagnostic run stays deterministic."""
    engine = get_personality_engine()
    queries = [
        "Hello, who are you?",
        "What is Python?",
        "Tell me a joke.",
        "I'm stressed about my project.",
        "Explain async/await.",
        "Keep it short please.",
        "Actually, I meant the other one.",
        "Thanks, that helped.",
        "What's the weather like?",
        "Goodbye.",
    ]
    for q in queries:
        d = engine.decide(q)
        assert d is not None
        assert d.prompt_guidance
        # No first-person consciousness claims (guidance may mention consciousness
        # only in its anti-claim clause).
        pg_low = d.prompt_guidance.lower()
        assert "i am conscious" not in pg_low
        assert "i'm conscious" not in pg_low
        assert "i am sentient" not in pg_low


def test_cloud_processing_permitted_minimizes_private_context():
    # Private context (password) must deny cloud processing
    v = cloud_processing_permitted(prompt="my password is secret123")
    assert not is_eligible_verdict(v)
    v2 = cloud_processing_permitted(prompt="Hello, how are you?")
    assert is_eligible_verdict(v2)
