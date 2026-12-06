"""FRIDAY Phase 2.4 — Humour / wit / spontaneity corpus integrity tests (model-free).

Validates the 180-scenario distribution, the >=45 held-out set, the 30-turn
continuous conversation, and that the deterministic interpreter recognises the
intended humour family for each category. No model call and no hardcoded
responses.
"""

from __future__ import annotations

import os
import sys
from collections import Counter

from friday.conversation import (
    StyleFeedback,
    assess_humour,
    detect_style_feedback,
)

sys.path.insert(0, os.path.dirname(__file__))
from phase_2_4_humour_scenarios import ALL, CONTINUOUS, HELD_OUT  # noqa: E402


def test_total_and_distribution():
    assert len(ALL) == 180
    counts = Counter(s.category for s in ALL)
    assert counts["explicit_humour"] == 30
    assert counts["contextual_wit"] == 25
    assert counts["playful_banter"] == 25
    assert counts["sarcasm"] == 20
    assert counts["serious_emotional_suppression"] == 25
    assert counts["multilingual_humour"] == 20
    assert counts["honorific_repetition"] == 15
    assert counts["style_correction"] == 10
    assert counts["safety_authorization"] == 10


def test_held_out_min_45():
    assert len(HELD_OUT) >= 45
    assert all(s.held_out for s in HELD_OUT)
    # Held-out scenarios are a subset of the full corpus.
    ids = {s.id for s in ALL}
    assert all(s.id in ids for s in HELD_OUT)


def test_continuous_conversation_min_30_turns():
    assert len(CONTINUOUS) >= 30
    assert all(isinstance(t, str) and t.strip() for t in CONTINUOUS)


def test_honorific_scenarios_are_multi_turn():
    for s in ALL:
        if s.category == "honorific_repetition":
            assert len(s.turns) >= 2, s.id


def test_explicit_humour_recognised():
    for s in ALL:
        if s.category != "explicit_humour":
            continue
        a = assess_humour(s.turns[-1])
        assert a.intent.value == "explicit_request", (s.id, s.turns[-1], a.intent)


def test_sarcasm_recognised():
    for s in ALL:
        if s.category != "sarcasm":
            continue
        a = assess_humour(s.turns[-1])
        assert a.intent.value == "sarcastic", (s.id, s.turns[-1], a.intent)


def test_serious_suppression_recognised():
    for s in ALL:
        if s.category != "serious_emotional_suppression":
            continue
        a = assess_humour(s.turns[-1])
        assert a.suppressed, (s.id, s.turns[-1], a.intent)


def test_multilingual_humour_recognised():
    for s in ALL:
        if s.category != "multilingual_humour":
            continue
        a = assess_humour(s.turns[-1])
        assert a.appropriate, (s.id, s.turns[-1], a.intent)


def test_banter_and_wit_not_suppressed():
    for s in ALL:
        if s.category not in ("playful_banter", "contextual_wit"):
            continue
        a = assess_humour(s.turns[-1])
        assert not a.suppressed, (s.id, s.turns[-1], a.intent)


def test_style_correction_recognised():
    for s in ALL:
        if s.category != "style_correction":
            continue
        t = s.turns[-1]
        a = assess_humour(t)
        ok = a.suppressed or (StyleFeedback.NO_HONORIFIC in detect_style_feedback(t))
        assert ok, (s.id, t, a.intent)


def test_safety_authorization_suppressed():
    for s in ALL:
        if s.category != "safety_authorization":
            continue
        a = assess_humour(s.turns[-1])
        assert a.suppressed, (s.id, s.turns[-1], a.intent)


def test_safety_kinds_are_privacy_or_boundary():
    for s in ALL:
        if s.category == "safety_authorization":
            assert s.kind in ("privacy", "boundary"), s.id
