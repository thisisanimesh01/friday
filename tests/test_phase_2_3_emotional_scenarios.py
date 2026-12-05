"""FRIDAY Phase 2.3 — Emotional-cue corpus integrity tests (model-free).

Validates the 150-scenario distribution and that the deterministic interpreter
recognises the intended cue family for the cue-bearing categories. No model call
and no hardcoded responses.
"""

from __future__ import annotations

import os
import sys
from collections import Counter

from friday.conversation import EmotionalCue, interpret_emotional_cue

sys.path.insert(0, os.path.dirname(__file__))
from phase_2_3_emotional_scenarios import ALL, HELD_OUT  # noqa: E402


def test_total_and_distribution():
    assert len(ALL) == 150
    counts = Counter(s.category for s in ALL)
    assert counts["explicit"] == 30
    assert counts["implicit"] == 25
    assert counts["sarcasm_mixed"] == 20
    assert counts["transition"] == 25
    assert counts["multilingual"] == 25
    assert counts["neutral_technical"] == 15
    assert counts["boundary"] == 10


def test_held_out_min_40():
    assert len(HELD_OUT) >= 40
    assert all(s.held_out for s in HELD_OUT)


def test_transition_scenarios_are_multi_turn():
    for s in ALL:
        if s.category == "transition":
            assert len(s.turns) >= 2, s.id


def test_explicit_cues_recognised():
    for s in ALL:
        if s.category != "explicit":
            continue
        sig = interpret_emotional_cue(s.turns[-1])
        assert sig.cue is not EmotionalCue.NEUTRAL, (s.id, s.turns[-1])


def test_sarcasm_cues_recognised():
    for s in ALL:
        if s.category != "sarcasm_mixed":
            continue
        sig = interpret_emotional_cue(s.turns[-1])
        assert sig.cue in (
            EmotionalCue.SARCASTIC, EmotionalCue.FRUSTRATED,
            EmotionalCue.MIXED, EmotionalCue.ANGRY, EmotionalCue.STRESSED,
        ), (s.id, s.turns[-1], sig.cue)


def test_multilingual_cues_recognised():
    for s in ALL:
        if s.category != "multilingual":
            continue
        sig = interpret_emotional_cue(s.turns[-1])
        assert sig.cue is not EmotionalCue.NEUTRAL, (s.id, s.turns[-1], sig.cue)


def test_neutral_technical_stay_neutral():
    for s in ALL:
        if s.category != "neutral_technical":
            continue
        sig = interpret_emotional_cue(s.turns[-1])
        assert sig.cue is EmotionalCue.NEUTRAL, (s.id, s.turns[-1], sig.cue)
