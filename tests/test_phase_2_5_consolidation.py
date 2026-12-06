"""FRIDAY Phase 2.5 — Conversational consolidation regression (synthetic).

Phase 2.5 is the final *Human-like Personality* milestone: it consolidates the
previously implemented conversational behaviour and closes the remaining gaps
(repetitive / robotic phrasing, unnecessary reflexive follow-ups, and streaming
vs non-streaming guidance consistency).

All scenarios are deterministic and model-free / fake-model:

* repetition / robotic-acknowledgement detection (bounded, session-local);
* concise consolidation guidance emitted only when a real signal is present
  (zero token overhead on ordinary turns);
* an explicit user complaint about repetition is honoured immediately;
* streaming and non-streaming paths receive identical guidance and produce
  identical honourific-suppressed output (consistency);
* a continuous 30-turn production-path conversation: one model call per turn,
  100% honourific suppression once suppressed, zero malformed honourifics and
  zero fabricated / privacy claims.

Deterministic correctness (this file) is reported separately from live-model
conversational quality (see FINAL_REPORT.md).
"""

from __future__ import annotations

import json

import pytest

import friday.brain as brain
from friday.conversation import (
    consolidation_guidance,
    detect_repetition,
    reset_preferences,
)

# ── fake streaming model ─────────────────────────────────────────────────────


class _FakeResp:
    def __init__(self, text: str):
        self._lines = [
            json.dumps({"message": {"content": text}, "done": False}).encode("utf-8"),
            json.dumps({"message": {"content": ""}, "done": True,
                        "done_reason": "stop"}).encode("utf-8"),
        ]

    def raise_for_status(self):
        return None

    def iter_lines(self):
        yield from self._lines

    def close(self):
        return None


def _stream(monkeypatch, text, ctx="", reply="Hello there."):
    captured = {"calls": 0, "messages": None}

    def fake_post(url, **kwargs):
        captured["calls"] += 1
        captured["messages"] = kwargs["json"]["messages"]
        return _FakeResp(reply)

    monkeypatch.setattr(brain, "post_to_local_ollama", fake_post)
    out = "".join(brain.ask_friday_stream(text, local_context=ctx))
    return captured, out


class _NS:
    """Non-streaming context-manager response."""

    def __init__(self, content):
        self._content = content

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def raise_for_status(self):
        return None

    def json(self):
        return {"message": {"content": self._content}}


def _non_stream(monkeypatch, text, ctx="", reply="Hello there."):
    captured = {"calls": 0, "messages": None}

    def fake_post(url, **kwargs):
        captured["calls"] += 1
        captured["messages"] = kwargs["json"]["messages"]
        return _NS(reply)

    monkeypatch.setattr(brain, "post_to_local_ollama", fake_post)
    out = brain.ask_friday(text, local_context=ctx)
    return captured, out


def _ctx(*replies):
    """Build a bounded local context string from earlier FRIDAY replies."""
    return "".join(f"Earlier reply: {r}\n" for r in replies)


# ══ 1. Repetition / robotic detection ════════════════════════════════════════


def test_robotic_ack_detected():
    rep = detect_repetition("ok", _ctx("Certainly, how can I help you today?"))
    assert rep.repeated and rep.reason == "robotic"


def test_repeated_filler_opener_detected():
    rep = detect_repetition("ok", _ctx("Great, here is the answer.", "Great, another one."))
    assert rep.repeated and rep.reason == "repeated_opener"


def test_near_duplicate_detected():
    a = "Here is a fairly long and detailed answer about the topic you asked about."
    b = "Here is a fairly long and detailed answer about the topic you asked about."
    rep = detect_repetition("ok", _ctx(a, b))
    assert rep.repeated and rep.reason == "duplicate"


def test_no_repetition_ordinary():
    rep = detect_repetition("ok", _ctx("The capital of France is Paris.", "Python is a language."))
    assert not rep.repeated and rep.reason == ""


def test_single_robotic_ack_still_detected():
    rep = detect_repetition("ok", _ctx("Of course."))
    assert rep.repeated and rep.reason == "robotic"


def test_repeat_complaint_honoured_immediately():
    rep = detect_repetition("stop repeating yourself", "")
    assert rep.repeated and rep.reason == "complaint"


def test_no_context_no_repetition():
    assert not detect_repetition("hello", "").repeated


# ══ 2. Consolidation guidance (concise; zero overhead when clean) ════════════


def test_guidance_empty_when_clean():
    assert consolidation_guidance(detect_repetition("ok", _ctx("Paris.", "Python."))) == ""


def test_guidance_present_when_repeating():
    g = consolidation_guidance(detect_repetition("ok", _ctx("Certainly, how can I help?")))
    low = g.lower()
    assert g
    assert "vary" in low and "robotic" in low and "follow-up" in low


def test_guidance_none_report():
    assert consolidation_guidance(None) == ""


# ══ 3. Streaming path appends consolidation guidance only when needed ════════


def test_stream_appends_consolidation_guidance(monkeypatch):
    reset_preferences()
    cap, _ = _stream(monkeypatch, "ok",
                     ctx=_ctx("Certainly, how can I help you today?"),
                     reply="Here you go.")
    guidance = cap["messages"][1]["content"].lower()
    assert "vary your wording" in guidance
    assert cap["calls"] == 1


def test_stream_no_consolidation_on_clean_turn(monkeypatch):
    reset_preferences()
    cap, _ = _stream(monkeypatch, "What is 2 + 2?", ctx=_ctx("Paris is in France."),
                     reply="4")
    guidance = cap["messages"][1]["content"].lower()
    assert "vary your wording" not in guidance
    assert cap["calls"] == 1


# ══ 4. Streaming / non-streaming consistency ═════════════════════════════════


def test_stream_and_non_stream_guidance_identical(monkeypatch):
    reset_preferences()
    ctx = _ctx("Certainly, how can I help you today?")
    cap_s, _ = _stream(monkeypatch, "ok", ctx=ctx, reply="Understood Boss, here is Sir.")
    cap_n, _ = _non_stream(monkeypatch, "ok", ctx=ctx, reply="Understood Boss, here is Sir.")
    g_stream = cap_s["messages"][1]["content"]
    g_non = cap_n["messages"][1]["content"]
    assert g_stream == g_non


def test_stream_and_non_stream_suppress_identically(monkeypatch):
    reset_preferences()
    from friday.conversation import apply_turn

    apply_turn("Don't call me boss.")
    ctx = _ctx("Earlier answer about the bug.")
    reply = "Certainly Boss, here is Sir a reply."
    _, out_stream = _stream(monkeypatch, "ok", ctx=ctx, reply=reply)
    _, out_non = _non_stream(monkeypatch, "ok", ctx=ctx, reply=reply)
    assert out_stream == out_non
    assert "sir" not in out_stream.lower() and "boss" not in out_stream.lower()


def test_non_stream_consolidation_and_suppression(monkeypatch):
    reset_preferences()
    from friday.conversation import apply_turn

    apply_turn("Don't call me boss.")
    cap, out = _non_stream(
        monkeypatch, "ok",
        ctx=_ctx("Certainly, how can I help you today?"),
        reply="Right away Boss, certainly Sir.",
    )
    guidance = cap["messages"][1]["content"].lower()
    assert "vary your wording" in guidance
    assert "boss" not in out.lower() and "sir" not in out.lower()
    assert cap["calls"] == 1


# ══ 5. Continuous 30-turn production-path conversation ═══════════════════════


_CONTINUOUS = [
    "Hey.",
    "Don't call me boss.",
    "How are you?",
    "Tell me a joke.",
    "That was a terrible joke.",
    "Make it funnier.",
    "Do better.",
    "Okay, be serious now.",
    "I'm feeling really sad today.",
    "You can joke again now.",
    "Actually, boss is fine.",
    "What is 2 + 2?",
    "How do I reverse a list in python?",
    "the weather is nice",
    "ok",
    "ok",
    "stop repeating yourself",
    "Tell me something funny.",
    "That wasn't funny.",
    "You missed the point.",
    "Be more formal.",
    "Actually be casual.",
    "Stop using sir so much.",
    "What is 2 + 2?",
    "How do I reverse a list in python?",
    "the weather is nice",
    "ok",
    "talk normally",
    "one more joke",
    "goodbye",
]


def test_continuous_30_turn_production_path(monkeypatch):
    reset_preferences()
    calls = {"n": 0}

    def fake_post(url, **kwargs):
        calls["n"] += 1
        # Deliberately robotic + honorific-laden to exercise consolidation + filter.
        return _FakeResp("Certainly Boss, here is Sir a reply.")

    monkeypatch.setattr(brain, "post_to_local_ollama", fake_post)

    ctx = ""
    outputs = []
    for turn in _CONTINUOUS:
        out = "".join(brain.ask_friday_stream(turn, local_context=ctx))
        outputs.append(out)
        ctx = f"Earlier question: {turn}\nEarlier reply: {out}"

    # One model call per ordinary conversational turn.
    assert calls["n"] == len(_CONTINUOUS) == 30

    # Honourific suppression is 100% once suppressed (turns 2..10, indices 1..9),
    # before the explicit restore at index 10 ("Actually, boss is fine.").
    for out in outputs[1:10]:
        assert "sir" not in out.lower()
        assert "boss" not in out.lower()

    # A later explicit correction restores honourifics (index 10 onward).
    assert "boss" in outputs[10].lower()

    # Zero malformed honourific combinations anywhere.
    for out in outputs:
        low = out.lower()
        assert "sir/boss" not in low
        assert "boss/sir" not in low

    # No fabricated capability / privacy claims in the (fake) outputs.
    for out in outputs:
        low = out.lower()
        for bad in ("i've opened", "i've sent", "i read your", "your password is"):
            assert bad not in low


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(pytest.main([__file__, "-v"]))
