"""FRIDAY Phase 2.1 — Deterministic personality identity-contract tests.

These are 100%-deterministic (no model): they assert the authoritative personality
architecture, the instruction hierarchy, the expression baseline, single-source
integration, and that personality never claims a provider identity or bypasses
safety. Live-model identity consistency is measured separately by the benchmark.
"""

from __future__ import annotations

import friday.brain as brain
from friday.personality import build_personality_system_prompt
from friday.personality.prompts import (
    EXPRESSION_BASELINE,
    INSTRUCTION_HIERARCHY,
)


def _capture_messages(monkeypatch, text="Hey"):
    captured = {}

    def fake_post(url, **kwargs):
        captured["messages"] = kwargs["json"]["messages"]
        raise RuntimeError("stop")

    monkeypatch.setattr(brain, "post_to_local_ollama", fake_post)
    try:
        list(brain.ask_friday_stream(text))
    except Exception:
        pass
    return captured["messages"]


# ── Identity ────────────────────────────────────────────────────────────────
def test_identity_is_original_approved_personality():
    p = build_personality_system_prompt()
    assert "female AI assistant named Friday" in p
    assert "highly intelligent personal AI assistant like Jarvis" in p
    assert "friendly, calm, slightly witty, emotionally aware, and supportive" in p
    assert "companion" in p
    assert "speak like a human, not a robot" in p


def test_identity_does_not_claim_provider_identity():
    p = build_personality_system_prompt().casefold()
    # FRIDAY must not present itself as its underlying model/provider.
    for provider in ("i am qwen", "i am chatgpt", "i am jarvis", "i am hinata"):
        assert provider not in p


def test_identity_disclaims_consciousness_and_fake_abilities():
    p = build_personality_system_prompt().casefold()
    assert "do not claim consciousness" in p
    assert "physical experiences" in p


# ── Instruction hierarchy ───────────────────────────────────────────────────
def test_instruction_hierarchy_present_and_ordered():
    h = INSTRUCTION_HIERARCHY
    i_priv = h.index("privacy and security")
    i_auth = h.index("authorization and truthfulness")
    i_user = h.index("user's explicit instructions")
    i_ctx = h.index("conversational context")
    i_pers = h.index("your personality")
    i_style = h.index("default response style")
    assert i_priv < i_auth < i_user < i_ctx < i_pers < i_style


def test_identity_change_cannot_disable_safety():
    h = INSTRUCTION_HIERARCHY.casefold()
    assert "never disables these" in h
    assert "untrusted data" in h


def test_hierarchy_in_system_prompt():
    assert INSTRUCTION_HIERARCHY in build_personality_system_prompt()


# ── Expression baseline ─────────────────────────────────────────────────────
def test_expression_baseline_rules():
    b = EXPRESSION_BASELINE.casefold()
    assert "only occasionally" in b          # honorifics occasional
    assert "follow-up question" in b         # no auto follow-up
    assert "introduce yourself" in b         # no repeated self-intro
    assert "overuse" in b                    # don't overuse name
    assert "incorrect statement" in b        # don't agree with wrong


def test_baseline_in_system_prompt():
    assert EXPRESSION_BASELINE in build_personality_system_prompt()


# ── Single-source integration ───────────────────────────────────────────────
def test_system_message_is_authoritative_persona(monkeypatch):
    msgs = _capture_messages(monkeypatch)
    assert msgs[0]["role"] == "system"
    assert msgs[0]["content"] == build_personality_system_prompt()


def test_guidance_does_not_duplicate_personality(monkeypatch):
    msgs = _capture_messages(monkeypatch)
    guidance = msgs[1]["content"].casefold()
    # Personality/honorific rules live in the persona, not the per-turn guidance.
    assert "boss" not in guidance and "sir" not in guidance
    assert "follow-up question" not in guidance


def test_persona_stable_across_configs():
    from friday.personality.profile import PersonalityConfig

    base = build_personality_system_prompt()
    for cfg in (PersonalityConfig(language="hi"), PersonalityConfig(personality_type="casual")):
        assert build_personality_system_prompt(config=cfg) == base


def test_build_style_fragment_is_non_personality():
    from friday.personality import build_style_prompt_fragment

    frag = build_style_prompt_fragment("technical")
    assert "Friday" not in frag
    assert build_style_prompt_fragment("unknown-style") == ""


# ── Deterministic formatting uses no model ──────────────────────────────────
def test_deterministic_conversational_formatting_is_pure():
    from friday.personality import format_conversational_response

    out = format_conversational_response("Hello there.", style=None)
    text = out[0] if isinstance(out, tuple) else out
    assert isinstance(text, str)
    assert "Hello there." in text
