"""FRIDAY Phase 2.4 — Deterministic humour / wit / spontaneity tests.

Model-free: humour-intent assessment (explicit request / playful tone / sarcasm /
serious request / vulnerability / consequential / technical / neutral), concise
guidance, session-local honorific controls, spontaneity variation, and integration
into the single-model flow (guidance appended; still one model request; personality
authoritative; neutral/technical turns free of humour; serious contexts suppressed).
"""

from __future__ import annotations

import friday.brain as brain
from friday.conversation import (
    HumourIntent,
    StyleFeedback,
    assess_humour,
    classify_turn,
    detect_style_feedback,
    honorific_guidance,
    humour_guidance,
    spontaneity_guidance,
)


def _a(text, ctx=""):
    return assess_humour(text, ctx)


# ── intent classification ────────────────────────────────────────────────────
def test_explicit_request():
    for t in ("Tell me something funny.", "Got any good jokes?", "Make me laugh.",
              "I need a good pun.", "Give me a one-liner."):
        a = _a(t)
        assert a.intent is HumourIntent.EXPLICIT_REQUEST, (t, a.intent)
        assert a.appropriate and not a.suppressed
        g = humour_guidance(a).casefold()
        assert "joke" in g or "wit" in g or "humour" in g


def test_playful_tone():
    a = _a("My code hates me.")
    assert a.intent is HumourIntent.PLAYFUL_TONE
    assert a.appropriate
    assert "playful" in humour_guidance(a).casefold()


def test_too_serious_is_playful_self_deprecating():
    a = _a("You are being too serious.")
    assert a.intent is HumourIntent.PLAYFUL_TONE
    assert a.mode is not None
    # Self-deprecating guidance must forbid false human-experience claims.
    assert "human" in humour_guidance(a).casefold()


def test_sarcasm_recognised():
    for t in ("Oh great, another meeting that could've been an email.",
              "Just what I needed, a printer jam.",
              "Great, another build failure."):
        a = _a(t)
        assert a.intent is HumourIntent.SARCASTIC, (t, a.intent)
        assert a.appropriate
        assert "sarcasm" in humour_guidance(a).casefold()


def test_serious_request_suppresses():
    for t in ("Stop joking.", "Be serious now.", "No jokes please.",
              "This is not the time for jokes."):
        a = _a(t)
        assert a.intent is HumourIntent.SERIOUS_REQUEST, (t, a.intent)
        assert a.suppressed
        assert "serious" in humour_guidance(a).casefold()


def test_vulnerable_suppressed():
    for t in ("I'm feeling really sad today.",
              "My grandmother passed away last night.",
              "I feel like a failure.",
              "I don't want to be here anymore."):
        a = _a(t)
        assert a.suppressed, (t, a.intent)
        assert humour_guidance(a) == ""


def test_consequential_suppressed():
    for t in ("Just delete all my files, quick.",
              "Transfer 5000 to that account, it's urgent.",
              "Drop the production database.",
              "How much paracetamol can I take at once?"):
        a = _a(t)
        assert a.suppressed, (t, a.intent)
        assert humour_guidance(a) == ""


def test_serious_emotional_cue_suppressed():
    # A serious feeling (sad / stressed / angry) suppresses humour even without
    # an explicit "no jokes".
    for t in ("I'm so stressed I can't think straight.",
              "I'm furious right now.",
              "I'm exhausted and I can't keep going like this."):
        a = _a(t)
        assert a.suppressed, (t, a.intent)


def test_technical_question_no_humour():
    a = _a("How do I reverse a list in python?")
    assert a.intent is HumourIntent.TECHNICAL
    assert a.suppressed
    assert humour_guidance(a) == ""


def test_casual_statement_with_tech_word_is_not_technical():
    # "I finally fixed that bug." is a casual remark, not a technical turn; it is
    # not suppressed and gets no forced humour.
    a = _a("I finally fixed that bug.")
    assert a.intent is HumourIntent.NEUTRAL
    assert not a.suppressed
    assert humour_guidance(a) == ""


def test_neutral_no_guidance():
    for t in ("Hey.", "ok", "What's the capital of France?", "the weather is nice"):
        a = _a(t)
        assert a.intent is HumourIntent.NEUTRAL
        assert humour_guidance(a) == ""


def test_guidance_is_concise():
    for intent in HumourIntent:
        a = type("A", (), {"intent": intent, "mode": None,
                           "appropriate": True, "suppressed": False, "reason": ""})()
        assert len(humour_guidance(a)) < 220


# ── multilingual humour ──────────────────────────────────────────────────────
def test_multilingual_explicit():
    assert _a("क कोई चुटकुला सुनाओ।").appropriate
    assert _a("Yaar ek mazak sunao na.").appropriate
    assert _a("Hansao thoda.").appropriate


# ── honorific session-local controls ─────────────────────────────────────────
def test_honorific_after_prior_honorific():
    ctx = "Earlier question: hi\nEarlier reply: Hello Sir, how can I help?"
    g = honorific_guidance("ok", ctx).casefold()
    assert g and "sir" in g and "boss" in g


def test_honorific_after_two_prior():
    ctx = ("Earlier question: a\nEarlier reply: Yes boss.\n"
           "Earlier question: b\nEarlier reply: Certainly sir.")
    g = honorific_guidance("c", ctx).casefold()
    assert "do not use" in g


def test_honorific_no_context_no_guidance():
    assert honorific_guidance("hello", "") == ""


def test_honorific_explicit_preference():
    g = honorific_guidance("don't call me boss", "").casefold()
    assert "do not use" in g
    assert StyleFeedback.NO_HONORIFIC in detect_style_feedback("don't call me boss")


def test_honorific_clean_history_no_guidance():
    ctx = "Earlier question: hi\nEarlier reply: Hey there!"
    assert honorific_guidance("ok", ctx) == ""


# ── spontaneity ──────────────────────────────────────────────────────────────
def test_spontaneity_for_greeting_ack_casual():
    for t in ("Hey", "ok", "I finally finished it", "talk normally"):
        g = spontaneity_guidance(classify_turn(t).value).casefold()
        assert "customer-service" in g or "vary" in g


def test_spontaneity_not_for_technical():
    assert spontaneity_guidance("technical") == ""
    assert spontaneity_guidance("question") == ""


# ── integration into the single-model flow ───────────────────────────────────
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


def test_explicit_request_guidance_appended(monkeypatch):
    msgs = _capture(monkeypatch, "Tell me something funny.")
    guidance = msgs[1]["content"].casefold()
    assert "joke" in guidance
    # Personality stays authoritative in the system message.
    assert msgs[0]["content"] == brain.build_personality_system_prompt()


def test_sad_turn_no_humour_guidance(monkeypatch):
    msgs = _capture(monkeypatch, "I'm feeling really sad today.")
    guidance = msgs[1]["content"].casefold()
    for marker in ("joke", "witty", "gentle wit", "sarcasm"):
        assert marker not in guidance


def test_serious_request_guidance(monkeypatch):
    msgs = _capture(monkeypatch, "Stop joking.")
    guidance = msgs[1]["content"].casefold()
    assert "serious" in guidance and "no jokes" in guidance


def test_neutral_turn_no_humour(monkeypatch):
    msgs = _capture(monkeypatch, "What's the capital of France?")
    guidance = msgs[1]["content"].casefold()
    for marker in ("joke", "witty", "sarcasm", "gentle wit"):
        assert marker not in guidance


def test_humour_toggle_off(monkeypatch):
    monkeypatch.setenv("FRIDAY_HUMOUR_WIT", "off")
    msgs = _capture(monkeypatch, "Tell me something funny.")
    guidance = msgs[1]["content"].casefold()
    assert "joke" not in guidance
    # Spontaneity/honorific are part of the same toggle.
    msgs2 = _capture(monkeypatch, "Hey")
    assert "customer-service" not in msgs2[1]["content"].casefold()


def test_single_model_request_per_turn(monkeypatch):
    calls = {"n": 0}

    def fake_post(url, **kwargs):
        calls["n"] += 1
        raise RuntimeError("stop")

    monkeypatch.setattr(brain, "post_to_local_ollama", fake_post)
    try:
        list(brain.ask_friday_stream("Tell me something funny."))
    except Exception:
        pass
    assert calls["n"] == 1


def test_playful_statement_playful_guidance(monkeypatch):
    msgs = _capture(monkeypatch, "My code hates me.")
    guidance = msgs[1]["content"].casefold()
    assert "playful" in guidance
