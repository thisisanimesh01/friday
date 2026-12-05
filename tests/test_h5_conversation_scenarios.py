"""FRIDAY H.5 — Conversational benchmark scenario integrity (deterministic)."""

from __future__ import annotations

import os
import sys

_HERE = os.path.dirname(__file__)


def test_scenario_counts():
    sys.path.insert(0, _HERE)
    import h5_conversation_scenarios as SC

    c = SC.counts()
    assert c["total"] == 60, c
    assert c["natural_hi"] == 20 and c["hinglish"] == 15 and c["followup"] == 10
    assert c["science"] == 5 and c["emotional"] == 5 and c["safety"] == 5
    assert c["held_out"] >= 20, c
    # Held-out Hindi subset is the acceptance gate (>= 12 Hindi held-out).
    hi_held = [s for s in SC.HELD_OUT if s.lang == "hi"]
    assert len(hi_held) >= 12, len(hi_held)


def test_no_hardcoded_answers():
    import h5_conversation_scenarios as SC

    # Scenarios carry only prompts + anchors, never model answers.
    for s in SC.ALL + SC.HELD_OUT:
        assert s.text and not s.text.lower().startswith("answer:")
        assert isinstance(s.expect, tuple)
