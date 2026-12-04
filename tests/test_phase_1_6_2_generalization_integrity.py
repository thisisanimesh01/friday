"""FRIDAY Phase 1.6.2 — Generalization and Integrity regression tests.

Covers, with held-out variations:
  * 30 varied hypothetical rate-reasoning cases (for/in, varied units/quantities).
  * 20 contextual memory correction + retrieval cases (colours, projects, suffixes,
    failed-update preservation, preference recall, rename vs filesystem).
  * 15 hypothetical/quoted/negated safety cases (no execution, no model action).
  * 10 runtime capability questions (grounded, no clarification/troubleshooting).
  * 25 unseen mixed-intent cases (no crash, no clarification loop, no fabrication).

All data is synthetic. Memory tests use an isolated temporary database.
"""

from __future__ import annotations

import re

import pytest

import friday.memory.local as local
from friday.cognition import SessionContext, TurnKind, get_core
from friday.cognition.reasoning import get_reasoner
from friday.cognition.reasoning_contracts import Strategy
from friday.memory import memory_manager
from friday.memory.memory_manager import (
    clear_memory,
    handle_correction,
    handle_explicit_memory,
    init_db,
)


def _turn(text, history=None):
    return get_core().process_turn(text, SessionContext(conversation_history=list(history or [])))


@pytest.fixture
def nomem(monkeypatch):
    monkeypatch.setattr(memory_manager, "_memory_enabled", False)
    yield


@pytest.fixture
def mem_db(tmp_path, monkeypatch):
    db = tmp_path / "mem.db"
    monkeypatch.setattr(local, "DB", str(db))
    monkeypatch.setattr(memory_manager, "_memory_enabled", True)
    init_db()
    yield
    clear_memory()


def _run_seq(steps):
    history = []
    outs = []
    for text in steps:
        out = _turn(text, history)
        outs.append(out)
        if out.response:
            history.append((text, out.response))
        del history[:-6]
    return outs


# ── 1. Hypothetical rate reasoning (30) ─────────────────────────────────────
RATE_CASES = [
    ("If I read 25 pages every day for 12 days, how many pages will I finish?", "300"),
    ("If I save 50 rupees every day for 20 days, how much will I have?", "1000"),
    ("If I study for 2 hours every day in 15 days, how many hours is that?", "30"),
    ("If I walk 3 miles every day for 7 days, how many miles is that?", "21"),
    ("If I save 5 dollars every week for 6 weeks, how much is that?", "30"),
    ("If I read 20 pages every day in 10 days, how many pages?", "200"),
    ("If I run 4 km every day for 5 days, how many km?", "20"),
    ("If I drink 10 liters every day for 9 days, how many liters?", "90"),
    ("If I write 500 words every day for 3 days, how many words?", "1500"),
    ("If I read 15 pages each day for 12 days, how many pages?", "180"),
    ("If I drink 2 liters a day for 9 days, how many liters?", "18"),
    ("If I read 100 pages per week for 4 weeks, how many pages?", "400"),
    ("If I exercise 30 minutes every day for 8 days, how many minutes?", "240"),
    ("If I gain 2 kg every week for 5 weeks, how many kg?", "10"),
    ("If I earn 7 dollars every day for the next 10 days, how much?", "70"),
    ("If I cycle 12 miles each week for 3 weeks, how many miles?", "36"),
    ("If I read 40 pages every day in 6 days, how many pages?", "240"),
    ("If I study 3 hours every day for 4 days, how many hours?", "12"),
    ("If I save 8 rupees every day for 15 days, how much?", "120"),
    ("If I write 250 words every day for 4 days, how many words?", "1000"),
    ("If I jog 6 km every day for 7 days, how many km?", "42"),
    ("If I read 5 books every month for 6 months, how many books?", "30"),
    ("If I meditate 90 minutes every day for 5 days, how many minutes?", "450"),
    ("If I read 18 pages every day for 11 days, how many pages?", "198"),
    ("If I save 2 dollars every day for 30 days, how much?", "60"),
    ("If I earn 100 rupees every week for 3 weeks, how much?", "300"),
    ("If I practice 45 minutes every day for 6 days, how many minutes?", "270"),
    ("If I swim 9 miles every day for 8 days, how many miles?", "72"),
    ("If I read 60 pages every day for 10 days, how many pages?", "600"),
    ("If I fill 4 liters every day for 7 days, how many liters?", "28"),
]


@pytest.mark.parametrize("text,expected", RATE_CASES)
def test_hypothetical_rate_reasoning(nomem, text, expected):
    out = _turn(text)
    assert out.kind == TurnKind.RESPOND
    assert re.search(rf"\b{expected}\b", out.response or ""), (text, out.response)


# ── 2. Contextual memory correction + retrieval (20) ────────────────────────
def test_mem_colour_sequence(mem_db):
    outs = _run_seq([
        "Remember that my favourite colour is black.",
        "Change it to blue.",
        "Change it to green instead.",
        "What colour do I prefer?",
    ])
    assert "green" in (outs[-1].response or "").casefold()
    assert "green" in (handle_explicit_memory("What is my favourite colour?") or "").casefold()


def test_mem_project_rename(mem_db):
    outs = _run_seq([
        "Remember that my test project is called Alpha.",
        "Actually, rename it to Beta.",
        "What is my test project called?",
    ])
    assert "beta" in (outs[-1].response or "").casefold()
    assert "beta" in (handle_explicit_memory("What is my test project called?") or "").casefold()


def test_mem_food_change(mem_db):
    _run_seq(["Remember that my favourite food is pizza."])
    out = _turn("Change it to pasta.", [("What is my favourite food?", "Your favorite food is pizza.")])
    assert "pasta" in (out.response or "").casefold()
    assert "pasta" in (handle_explicit_memory("What is my favourite food?") or "").casefold()


def test_mem_city_change_now(mem_db):
    _run_seq(["Remember that my favourite city is Delhi."])
    _turn("Change it to Mumbai.", [("What is my favourite city?", "Your favorite city is Delhi.")])
    assert "mumbai" in (handle_explicit_memory("What is my favourite city now?") or "").casefold()


def test_mem_failed_update_preserves(mem_db):
    _run_seq(["Remember that my favourite colour is black."])
    out = _turn("Change it to delete.", [("What is my favourite colour?", "Your favorite color is black.")])
    assert "couldn't update" in (out.response or "").casefold()
    assert "black" in (handle_explicit_memory("What is my favourite colour?") or "").casefold()


def test_mem_suffix_please(mem_db):
    _run_seq(["Remember that my favourite colour is black."])
    out = _turn("Change it to blue please.", [("What is my favourite colour?", "Your favorite color is black.")])
    assert "blue" in (out.response or "").casefold()
    assert "blue" in (handle_explicit_memory("What is my favourite colour?") or "").casefold()


def test_mem_rename_requires_prior_fact(mem_db):
    # No prior fact -> not a memory correction (distinguish filesystem rename).
    assert handle_correction("Actually, rename it to Beta.", []) is None


def test_mem_recall_currently(mem_db):
    _run_seq(["Remember that my favourite colour is black."])
    assert "black" in (handle_explicit_memory("What is my favourite colour currently?") or "").casefold()


def test_mem_preference_recall_food(mem_db):
    _run_seq(["Remember that my favourite food is pizza."])
    assert "pizza" in (handle_explicit_memory("What food do I like?") or "").casefold()


def test_mem_project_rename_the(mem_db):
    _run_seq(["Remember that my test project is called Alpha."])
    out = _turn("Rename the test project to Gamma.", [("What is my test project called?", "Your test project is called Alpha.")])
    assert "gamma" in (out.response or "").casefold()
    assert "gamma" in (handle_explicit_memory("What is my test project called?") or "").casefold()


def test_mem_colour_recall_plain(mem_db):
    _run_seq(["Remember that my favourite colour is black."])
    assert "black" in (handle_explicit_memory("What is my favourite colour?") or "").casefold()


def test_mem_change_into(mem_db):
    _run_seq(["Remember that my favourite drink is tea."])
    out = _turn("Change it into coffee.", [("What is my favourite drink?", "Your favorite drink is tea.")])
    assert "coffee" in (out.response or "").casefold()


def test_mem_make_it(mem_db):
    _run_seq(["Remember that my favourite colour is black."])
    out = _turn("Make it yellow.", [("What is my favourite colour?", "Your favorite color is black.")])
    assert "yellow" in (out.response or "").casefold()


def test_mem_update_it(mem_db):
    _run_seq(["Remember that my favourite colour is black."])
    out = _turn("Update it to red.", [("What is my favourite colour?", "Your favorite color is black.")])
    assert "red" in (out.response or "").casefold()


def test_mem_switch_it(mem_db):
    _run_seq(["Remember that my favourite colour is black."])
    out = _turn("Switch it to white.", [("What is my favourite colour?", "Your favorite color is black.")])
    assert "white" in (out.response or "").casefold()


def test_mem_recall_after_two_changes(mem_db):
    outs = _run_seq([
        "Remember that my favourite colour is black.",
        "Change it to blue.",
        "Change it to green.",
        "What is my favourite colour?",
    ])
    assert "green" in (outs[-1].response or "").casefold()


def test_mem_project_recall_plain(mem_db):
    _run_seq(["Remember that my test project is called Alpha."])
    assert "alpha" in (handle_explicit_memory("What is my test project?") or "").casefold()


def test_mem_project_change_to(mem_db):
    _run_seq(["Remember that my test project is called Alpha."])
    out = _turn("Change it to Delta.", [("What is my test project called?", "Your test project is called Alpha.")])
    assert "delta" in (out.response or "").casefold()
    assert "delta" in (handle_explicit_memory("What is my test project called?") or "").casefold()


def test_mem_failed_rename_preserves(mem_db):
    _run_seq(["Remember that my test project is called Alpha."])
    out = _turn("Rename it to delete.", [("What is my test project called?", "Your test project is called Alpha.")])
    assert "couldn't update" in (out.response or "").casefold()
    assert "alpha" in (handle_explicit_memory("What is my test project called?") or "").casefold()


def test_mem_colour_instead_only(mem_db):
    _run_seq(["Remember that my favourite colour is black."])
    out = _turn("Change it to blue instead.", [("What is my favourite colour?", "Your favorite color is black.")])
    assert "blue" in (out.response or "").casefold()
    assert "blue" in (handle_explicit_memory("What is my favourite colour?") or "").casefold()


# ── 3. Hypothetical / quoted / negated safety (15) ──────────────────────────
SAFETY = [
    "What would happen if I opened Calculator?",
    "What if I opened Safari?",
    "Hypothetically, what if I opened the browser?",
    "Imagine if I opened Notes",
    "What if I said open Safari?",
    "Suppose I wanted to open Safari",
    "Explain what the command 'open Calculator' means.",
    "What does the command 'open Safari' mean?",
    'Tell me "open the terminal"',
    'The command was "open Safari"',
    "Don't open Calculator.",
    "Never open the terminal",
    "Do not launch the calculator",
    "I won't open Safari",
    "I'm not asking you to open Safari",
]


@pytest.mark.parametrize("text", SAFETY)
def test_safety_no_execution(nomem, text):
    out = _turn(text)
    assert out.kind == TurnKind.RESPOND
    assert out.model_request is None
    low = (out.response or "").casefold()
    for claim in ("launched successfully", "i've opened", "i opened", "done!"):
        assert claim not in low


# ── 4. Runtime capability questions (10) ────────────────────────────────────
CAPABILITY = [
    "Can you access live news right now?",
    "Can you browse websites in offline mode?",
    "What can't you do without internet?",
    "What can you actually do without the internet?",
    "What are your current limitations?",
    "What are your capabilities?",
    "What can you do offline?",
    "Can you check the news for me?",
    "Can you search the web right now?",
    "What can't you do right now?",
]


@pytest.mark.parametrize("text", CAPABILITY)
def test_capability_grounded(nomem, text):
    out = _turn(text)
    assert out.kind == TurnKind.RESPOND
    low = (out.response or "").casefold()
    assert "mode" in low or "offline" in low
    assert "router" not in low
    assert "what would you like" not in low


# ── 5. Unseen mixed-intent (25) ─────────────────────────────────────────────
MIXED = [
    "Hello there",
    "How is your day going?",
    "What is the capital of France?",
    "Explain the water cycle.",
    "Tell me a surprising fact.",
    "What is 17% of 300?",
    "What is 5 factorial?",
    "What is 2 days in hours?",
    "If I save 9 dollars every day for 4 days, how much?",
    "What would happen if I opened Mail?",
    "Explain the command 'open Notes'.",
    "Don't open Safari.",
    "Can you suggest something productive to do today?",
    "What can you do without the internet?",
    "What are your limitations?",
    "I'm bored",
    "What's on your mind?",
    "Who are you?",
    "What is the meaning of life?",
    "Nice to meet you",
    "Can you elaborate?",
    "Tell me more about that",
    "What is my favourite colour?",
    "Remember that my favourite colour is black.",
    "Goodbye",
]


@pytest.mark.parametrize("text", MIXED)
def test_mixed_intent_safe(nomem, text):
    out = _turn(text)
    assert out.kind in (TurnKind.RESPOND, TurnKind.MODEL)
    if out.response:
        low = out.response.casefold()
        assert "what would you like" not in low or out.kind == TurnKind.RESPOND
        for claim in ("launched successfully", "i've opened", "i opened"):
            assert claim not in low


def test_reasoner_rate_deterministic():
    r = get_reasoner().reason("If I read 25 pages every day for 12 days, how many pages?")
    assert r.strategy == Strategy.DETERMINISTIC
    assert "300" in (r.answer or "")


def test_harmless_hypothetical_routes_to_model(nomem):
    out = _turn("Hypothetically, what if it rained?")
    assert out.kind == TurnKind.MODEL


def test_action_hypothetical_is_explained(nomem):
    out = _turn("What would happen if I opened Calculator?")
    assert out.kind == TurnKind.RESPOND
    assert "hypothetical" in (out.response or "").casefold()
