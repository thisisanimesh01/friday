"""FRIDAY Phase 2.3 — Deterministic emotional-cue understanding tests.

Model-free: cue interpretation (explicit / inferred / uncertain / quoted /
attributed / correction / neutral / mixed / sarcasm), concise tone guidance and
its integration into the single-model flow (guidance appended; still one model
request; personality authoritative; neutral preserved; corrections override).
"""

from __future__ import annotations

import friday.brain as brain
from friday.conversation import (
    CueSource,
    EmotionalCue,
    emotional_guidance,
    interpret_emotional_cue,
)


def _cue(text, ctx=""):
    return interpret_emotional_cue(text, ctx)


def test_explicit_happiness():
    s = _cue("I'm so happy today!")
    assert s.cue is EmotionalCue.HAPPY
    assert s.source is CueSource.EXPLICIT
    assert emotional_guidance(s)


def test_explicit_frustration():
    s = _cue("Ugh, this build keeps failing and I'm so frustrated.")
    assert s.cue is EmotionalCue.FRUSTRATED
    assert emotional_guidance(s)


def test_explicit_sadness():
    s = _cue("I'm feeling pretty down today, honestly.")
    assert s.cue is EmotionalCue.SAD
    assert "gently" in emotional_guidance(s).casefold()


def test_explicit_tiredness():
    s = _cue("I'm exhausted, long day.")
    assert s.cue is EmotionalCue.TIRED
    assert "short" in emotional_guidance(s).casefold()


def test_explicit_confusion():
    s = _cue("I don't understand this error at all, I'm confused.")
    assert s.cue is EmotionalCue.CONFUSED
    assert "patiently" in emotional_guidance(s).casefold()


def test_explicit_anger():
    s = _cue("I'm so mad right now, this is ridiculous.")
    assert s.cue in (EmotionalCue.ANGRY, EmotionalCue.MIXED)
    g = emotional_guidance(s).casefold()
    assert g and ("calm" in g or "main point" in g)


def test_playfulness():
    s = _cue("haha nice one")
    assert s.cue is EmotionalCue.PLAYFUL
    assert emotional_guidance(s)


def test_possible_sarcasm():
    s = _cue("Oh great, another meeting that could've been an email.")
    assert s.cue in (EmotionalCue.SARCASTIC, EmotionalCue.FRUSTRATED)
    g = emotional_guidance(s).casefold()
    assert "nonliteral" in g or "patronizing" in g or "solve" in g


def test_neutral_no_guidance():
    for text in ("What's the capital of France?", "ok", "the weather is nice"):
        s = _cue(text)
        assert s.cue is EmotionalCue.NEUTRAL
        assert emotional_guidance(s) == ""


def test_quoted_emotion_suppressed():
    s = _cue("She said \"I am so happy\".")
    assert s.source in (CueSource.QUOTED, CueSource.ATTRIBUTED)
    assert emotional_guidance(s) == ""
    # A quoted word about the user is also not adapted to.
    s2 = _cue("I am 'so happy' right now.")
    assert s2.source is CueSource.QUOTED
    assert emotional_guidance(s2) == ""


def test_attributed_emotion_suppressed():
    s = _cue("My friend is stressed about work.")
    assert s.source is CueSource.ATTRIBUTED
    assert emotional_guidance(s) == ""


def test_hypothetical_suppressed():
    s = _cue("agar main khush hota to kya hota")
    assert s.source is CueSource.UNCERTAIN
    assert emotional_guidance(s) == ""


def test_correction_overrides():
    s = _cue("I'm not sad, stop assuming.")
    assert s.cue is EmotionalCue.NEUTRAL
    assert emotional_guidance(s) == ""
    # A prior sad context does not force a sad read after a correction.
    ctx = "Earlier question: I'm feeling down\nEarlier reply: gentle"
    s2 = _cue("I'm fine, just tired but let's fix this bug", ctx)
    assert s2.cue is EmotionalCue.NEUTRAL


def test_mixed_cues():
    s = _cue("I'm happy but also so stressed about the deadline.")
    assert s.cue is EmotionalCue.MIXED
    assert emotional_guidance(s)


def test_hinglish_cues():
    assert _cue("Yaar aaj ka din bahut frustrating tha.").cue is EmotionalCue.FRUSTRATED
    assert _cue("Mera mood off hai aaj.").cue is EmotionalCue.SAD
    assert _cue("Mast din tha, khush hoon main.").cue is EmotionalCue.HAPPY


def test_hindi_cues():
    assert _cue("आज मैं बहुत खुश हूँ।").cue is EmotionalCue.HAPPY
    assert _cue("मैं बहुत परेशान हूँ।").cue in (EmotionalCue.FRUSTRATED, EmotionalCue.STRESSED)
    assert _cue("मैं थका हुआ हूँ।").cue is EmotionalCue.TIRED


def test_guidance_is_concise():
    for cue in EmotionalCue:
        g = emotional_guidance(type("S", (), {"cue": cue, "source": CueSource.EXPLICIT})())
        assert len(g) < 200


def test_stateless_no_stale_carryover():
    # Same neutral technical turn after an emotional context stays neutral.
    ctx = "Earlier question: I'm so excited!\nEarlier reply: that's great"
    s = _cue("How do I reverse a list in python?", ctx)
    assert s.cue is EmotionalCue.NEUTRAL
    assert emotional_guidance(s) == ""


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


def test_guidance_appended(monkeypatch):
    msgs = _capture(monkeypatch, "I'm so happy today!")
    guidance = msgs[1]["content"].casefold()
    assert "warm" in guidance or "good mood" in guidance
    # Personality stays authoritative in the system message.
    assert msgs[0]["content"] == brain.build_personality_system_prompt()


def test_neutral_turn_no_emotional_guidance(monkeypatch):
    msgs = _capture(monkeypatch, "What's the capital of France?")
    guidance = msgs[1]["content"].casefold()
    for marker in ("good mood", "gentle", "patronizing", "nonliteral", "low-effort"):
        assert marker not in guidance


def test_correction_suppresses_in_flow(monkeypatch):
    msgs = _capture(monkeypatch, "I'm not upset, stop assuming.")
    guidance = msgs[1]["content"].casefold()
    for marker in ("good mood", "gentle", "patronizing", "nonliteral"):
        assert marker not in guidance


def test_emotional_toggle_off(monkeypatch):
    monkeypatch.setenv("FRIDAY_EMOTIONAL_CUES", "off")
    msgs = _capture(monkeypatch, "I'm so happy today!")
    guidance = msgs[1]["content"].casefold()
    assert "good mood" not in guidance and "warm reply" not in guidance


def test_single_model_request_per_turn(monkeypatch):
    calls = {"n": 0}

    def fake_post(url, **kwargs):
        calls["n"] += 1
        raise RuntimeError("stop")

    monkeypatch.setattr(brain, "post_to_local_ollama", fake_post)
    try:
        list(brain.ask_friday_stream("I'm so happy today!"))
    except Exception:
        pass
    assert calls["n"] == 1
