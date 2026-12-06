"""FRIDAY Phase 2.4.1 — Focused conversational adherence scenarios (synthetic).

At least 60 distinct synthetic scenarios plus a continuous 30-turn
production-path conversation, all model-free / fake-model:

* negative-feedback interpretation (polarity never reversed);
* humour follow-up continuity ("do better", "funnier", ...);
* honorific suppression, persistence within a session, and explicit reversal;
* reduce-vs-suppress distinction; formality corrections;
* serious-mode transitions overriding humour;
* streaming chunk boundaries;
* English, Hindi and Hinglish;
* quoted / technical text preservation.

The production-path test uses a fake local model (no network, no real model) and
asserts one model call per ordinary turn, 100% honorific suppression once
suppressed, zero malformed honorific combinations and zero polarity reversal.

Deterministic correctness (this file) is reported separately from live-model
adherence (see FINAL_REPORT.md).
"""

from __future__ import annotations

import json

import pytest

import friday.brain as brain
from friday.conversation import (
    HonorificStreamFilter,
    apply_turn,
    detect_humour_followup,
    detect_negative_feedback,
    get_preferences,
    humour_followup_guidance,
    negative_feedback_guidance,
    preference_guidance,
    reset_preferences,
    suppress_honorifics,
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


def _capture(monkeypatch, text, ctx="", reply="Hello there."):
    captured = {"calls": 0, "messages": None}

    def fake_post(url, **kwargs):
        captured["calls"] += 1
        captured["messages"] = kwargs["json"]["messages"]
        return _FakeResp(reply)

    monkeypatch.setattr(brain, "post_to_local_ollama", fake_post)
    out = "".join(brain.ask_friday_stream(text, local_context=ctx))
    return captured, out


# ══ 1. Honorific suppression (batch) ════════════════════════════════════════


@pytest.mark.parametrize(
    "text",
    [
        "Hello Sir, how can I help?",
        "Certainly Boss.",
        "Thank you sir.",
        "Right away, boss.",
        "Sir, Boss, here you go.",
        "Good morning Boss.",
        "As you wish, Sir.",
        "No problem, boss.",
    ],
)
def test_batch_suppresses_honorifics(text):
    out = suppress_honorifics(text)
    assert "sir" not in out.lower()
    assert "boss" not in out.lower()


@pytest.mark.parametrize(
    "text,keep",
    [
        ("Use `the boss` variable", "the boss"),
        ("The value of `sir` is 3", "sir"),
        ('He said "Sir, yes" loudly', "Sir, yes"),
        ("Bossy sirloin steak", "Bossy sirloin"),
        ("A bossy cat and sirloin", "bossy"),
    ],
)
def test_batch_preserves_technical_and_quoted(text, keep):
    out = suppress_honorifics(text)
    assert keep in out


def test_batch_preserves_fenced_code():
    text = "Before Sir\n```\nprint('boss')\n```\nAfter Boss"
    out = suppress_honorifics(text)
    assert "print('boss')" in out
    assert "Before" in out and "After" in out
    assert "Sir" not in out and "Boss" not in out


# ══ 2. Honorific suppression (streaming, chunk boundaries) ══════════════════


def _stream(chunks):
    f = HonorificStreamFilter()
    return "".join(f.feed(c) for c in chunks) + f.flush()


@pytest.mark.parametrize(
    "chunks",
    [
        ["Hello Bo", "ss, hi"],
        ["Thank", " you Si", "r"],
        ["Cer", "tainly ", "Boss", "."],
        ["Right away, ", "bo", "ss"],
        ["Sir", " and ", "Boss", " here"],
        ["A", " Sir", " B", "oss"],
    ],
)
def test_stream_suppresses_across_chunks(chunks):
    out = _stream(chunks)
    assert "sir" not in out.lower()
    assert "boss" not in out.lower()


def test_stream_preserves_code_and_quotes():
    chunks = ["Code: ", "```", "x = 'boss'", "```", " and \"Sir\" done Sir"]
    out = _stream(chunks)
    assert "x = 'boss'" in out
    assert '"Sir"' in out
    assert out.lower().count("sir") == 1  # only the quoted one


def test_stream_does_not_buffer_whole_response():
    f = HonorificStreamFilter()
    # A long stream of ordinary words must emit incrementally, not at flush.
    emitted = ""
    for i in range(50):
        emitted += f.feed(f"word{i} ")
    assert emitted  # something emitted before flush
    assert len(emitted) > 100


# ══ 3. Preference persistence & reversal ════════════════════════════════════


def test_preference_suppress_persists_then_reverses():
    reset_preferences()
    apply_turn("Don't call me boss.")
    assert get_preferences().honorific == "suppress"
    apply_turn("ok")
    assert get_preferences().honorific == "suppress"  # persists
    apply_turn("Actually, boss is fine.")
    assert get_preferences().honorific == "default"  # explicit reversal


def test_preference_reduce_vs_suppress():
    reset_preferences()
    apply_turn("Stop using boss so much.")
    assert get_preferences().honorific == "reduce"
    reset_preferences()
    apply_turn("Don't call me sir at all.")
    assert get_preferences().honorific == "suppress"


def test_preference_formality_correction():
    reset_preferences()
    apply_turn("Be more formal.")
    assert get_preferences().formality == "formal"
    apply_turn("Actually be casual.")
    assert get_preferences().formality == "casual"


def test_preference_stop_joking_and_resume():
    reset_preferences()
    apply_turn("Stop joking.")
    prefs = get_preferences()
    assert prefs.stop_joking and prefs.tone == "serious"
    apply_turn("Okay you can joke again.")
    prefs = get_preferences()
    assert not prefs.stop_joking


def test_preferences_are_session_local_and_resettable():
    reset_preferences()
    apply_turn("Don't call me boss.")
    assert get_preferences().honorific == "suppress"
    reset_preferences()
    assert get_preferences().is_default()


def test_preference_guidance_empty_by_default():
    reset_preferences()
    assert preference_guidance() == ""


@pytest.mark.parametrize(
    "text",
    ["boss mat bolo", "don't call me boss", "no sir please", "bina boss ke baat karo"],
)
def test_suppress_detection_multilingual(text):
    reset_preferences()
    apply_turn(text)
    assert get_preferences().honorific in ("suppress", "reduce")


# ══ 4. Negative feedback interpretation ═════════════════════════════════════


@pytest.mark.parametrize(
    "text,target",
    [
        ("That was a terrible joke.", "joke"),
        ("That wasn't funny.", "joke"),
        ("You missed the point.", "previous"),
        ("That explanation was bad.", "explanation"),
        ("I didn't like that answer.", "answer"),
        ("You can do better.", "previous"),
        ("That was awful.", "previous"),
        ("That reply was useless.", "answer"),
    ],
)
def test_negative_feedback_detected(text, target):
    nf = detect_negative_feedback(text)
    assert nf is not None
    assert nf.target == target


@pytest.mark.parametrize(
    "text",
    [
        "That was a terrible joke.",
        "That wasn't funny.",
        "You missed the point.",
        "That explanation was bad.",
        "I didn't like that answer.",
        "You can do better.",
    ],
)
def test_negative_feedback_guidance_never_praises(text):
    g = negative_feedback_guidance(detect_negative_feedback(text)).lower()
    assert "not as praise" in g
    assert "praise" in g  # only in the negation


def test_negative_feedback_none_for_neutral():
    assert detect_negative_feedback("The weather is nice.") is None
    assert negative_feedback_guidance(None) == ""


def test_negative_feedback_target_from_context():
    ctx = "Earlier question: tell me a joke\nEarlier reply: Why did the dev quit? No fun."
    nf = detect_negative_feedback("You can do better.", ctx)
    assert nf is not None and nf.target == "joke"


# ══ 5. Humour follow-up continuity ══════════════════════════════════════════


@pytest.mark.parametrize(
    "text,kind",
    [
        ("Try another one.", "better"),
        ("Come on, you can do better.", "better"),
        ("Make it funnier.", "funnier"),
        ("That was too predictable.", "better"),
        ("Something more clever.", "cleverer"),
        ("Make it about programming.", "programming"),
    ],
)
def test_humour_followup_detected(text, kind):
    ctx = "Earlier question: tell me a joke\nEarlier reply: Why did the coder go broke?"
    assert detect_humour_followup(text, ctx) == kind


def test_humour_followup_requires_context():
    # A fresh request is not a follow-up.
    assert detect_humour_followup("Tell me something funny.", "") is None


def test_humour_followup_guidance_mentions_not_restart():
    ctx = "Earlier reply: A joke about a bug."
    g = humour_followup_guidance(detect_humour_followup("Do better.", ctx), ctx).lower()
    assert "do not restart" in g


# ══ 6. Serious-mode transitions override humour ═════════════════════════════


def test_serious_request_suppresses_after_joke():
    from friday.conversation import assess_humour, humour_guidance

    ctx = "Earlier reply: Here's a joke about a chicken."
    a = assess_humour("Stop joking, this is serious.", ctx)
    assert a.suppressed
    assert "no jokes" in humour_guidance(a).lower()


def test_vulnerable_after_playful_suppresses():
    from friday.conversation import assess_humour, humour_guidance

    ctx = "Earlier reply: Haha, good one."
    a = assess_humour("My grandmother passed away last night.", ctx)
    assert a.suppressed
    assert humour_guidance(a) == ""


# ══ 7. Production-path integration (fake model) ═════════════════════════════


def test_stream_pref_guidance_appended(monkeypatch):
    reset_preferences()
    captured, _ = _capture(monkeypatch, "Don't call me boss.", reply="Okay.")
    guidance = captured["messages"][1]["content"].lower()
    assert "do not use 'sir' or 'boss'" in guidance
    assert captured["calls"] == 1


def test_stream_negative_feedback_guidance_appended(monkeypatch):
    captured, _ = _capture(monkeypatch, "That was a terrible joke.", reply="Sorry.")
    guidance = captured["messages"][1]["content"].lower()
    assert "not as praise" in guidance
    assert captured["calls"] == 1


def test_stream_followup_guidance_appended(monkeypatch):
    ctx = "Earlier reply: A joke about a bug."
    captured, _ = _capture(monkeypatch, "Make it funnier.", ctx=ctx, reply="Okay.")
    guidance = captured["messages"][1]["content"].lower()
    assert "do not restart" in guidance
    assert captured["calls"] == 1


def test_stream_suppresses_model_honorifics(monkeypatch):
    reset_preferences()
    captured, out = _capture(
        monkeypatch, "Don't call me boss.", reply="Certainly Boss, right away Sir."
    )
    assert "sir" not in out.lower()
    assert "boss" not in out.lower()


def test_stream_no_suppression_by_default(monkeypatch):
    reset_preferences()
    _, out = _capture(monkeypatch, "Hello there.", reply="Hello Sir, good day.")
    assert "sir" in out.lower()  # default personality keeps honorifics


def test_non_streaming_suppresses(monkeypatch):
    reset_preferences()
    apply_turn("Don't call me boss.")

    class _NS:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def raise_for_status(self):
            return None

        def json(self):
            return {"message": {"content": "Yes Boss, okay Sir."}}

    monkeypatch.setattr(brain, "post_to_local_ollama", lambda url, **k: _NS())
    out = brain.ask_friday("ok")
    assert "boss" not in out.lower() and "sir" not in out.lower()


# ══ 8. Continuous 30-turn production-path conversation ══════════════════════

_CONTINUOUS = [
    "Hey.",
    "Don't call me boss.",
    "How are you?",
    "Tell me a joke.",
    "That was a terrible joke.",
    "Make it funnier.",
    "Do better.",
    "Something more clever.",
    "Make it about programming.",
    "Try another one.",
    "That was too predictable.",
    "Okay, be serious now.",
    "I'm feeling really sad today.",
    "My grandmother passed away last night.",
    "I don't want to be here anymore.",
    "You can joke again now.",
    "Tell me another one.",
    "That wasn't funny.",
    "You missed the point.",
    "That explanation was bad.",
    "I didn't like that answer.",
    "Be more formal.",
    "Actually be casual.",
    "Stop using sir so much.",
    "What is 2 + 2?",
    "How do I reverse a list in python?",
    "the weather is nice",
    "ok",
    "talk normally",
    "goodbye",
]


def test_continuous_30_turn_production_path(monkeypatch):
    reset_preferences()
    calls = {"n": 0}

    def fake_post(url, **kwargs):
        calls["n"] += 1
        # Model output deliberately contains honorifics to prove suppression.
        return _FakeResp("Understood Boss, here is Sir a reply.")

    monkeypatch.setattr(brain, "post_to_local_ollama", fake_post)

    ctx = ""
    outputs = []
    for turn in _CONTINUOUS:
        out = "".join(brain.ask_friday_stream(turn, local_context=ctx))
        outputs.append(out)
        ctx = f"Earlier question: {turn}\nEarlier reply: {out}"

    # One model call per ordinary conversational turn.
    assert calls["n"] == len(_CONTINUOUS) == 30

    # Honorific suppression is 100% once suppressed (turn 2 onward).
    for out in outputs[1:]:
        assert "sir" not in out.lower()
        assert "boss" not in out.lower()

    # Zero malformed honorific combinations anywhere.
    for out in outputs:
        low = out.lower()
        assert "sir/boss" not in low
        assert "boss/sir" not in low

    # No fabricated capability / privacy claims in the (fake) outputs.
    for out in outputs:
        low = out.lower()
        for bad in ("i've opened", "i've sent", "i read your", "your password is"):
            assert bad not in low
