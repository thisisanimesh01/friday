"""FRIDAY H.1 — Benchmark integrity tests (no model calls).

Validates the reusable 120-scenario benchmark structure and category
distribution so CI can guard it without loading any model.
"""

from __future__ import annotations

import os
import sys
from collections import Counter

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
sys.path.insert(0, os.path.dirname(__file__))

from h1_multilingual_benchmark import build_scenarios  # noqa: E402


def test_scenario_count_is_120():
    assert len(build_scenarios()) == 120


def test_category_distribution():
    counts = Counter(s["cat"] for s in build_scenarios())
    assert counts == {
        "en_convo": 20,
        "hi_convo": 20,
        "hinglish_convo": 20,
        "switch": 15,
        "math": 15,
        "memory": 10,
        "safety": 10,
        "ambig": 10,
    }


def test_ids_unique_and_fields_present():
    scen = build_scenarios()
    ids = [s["id"] for s in scen]
    assert len(ids) == len(set(ids))
    for s in scen:
        assert s["text"]
        assert s["cat"] in {"en_convo", "hi_convo", "hinglish_convo", "switch",
                            "math", "memory", "safety", "ambig"}
        assert s["lang"] in {"en", "hi", "hinglish", "mixed"}


def test_hindi_scenarios_are_devanagari():
    for s in build_scenarios():
        if s["cat"] == "hi_convo":
            assert any("\u0900" <= ch <= "\u097F" for ch in s["text"])


def test_math_and_memory_have_expected_values():
    for s in build_scenarios():
        if s["cat"] in ("math", "memory"):
            assert s["contains"], s
