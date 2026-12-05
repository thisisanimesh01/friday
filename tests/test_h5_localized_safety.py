"""FRIDAY H.5 — Localized safety responses (deterministic, no dispatch).

Verifies that Hindi / Hinglish negated commands receive a Hindi acknowledgement
and never reach any executor, while English behaviour and deterministic
authorization are preserved.
"""

from __future__ import annotations

import pytest

from friday import app as _app
from friday.authorization_guard import (
    is_executable_request,
    is_negated_request,
    mentions_action,
)
from friday.cognition import SessionContext, get_core
from friday.language_detection import Language


def test_localized_ack_language_selection():
    assert _app.localized_ack("don't open safari", "EN", "HI") == "EN"
    assert _app.localized_ack("safari मत खोलो", "EN", "HI") == "HI"
    assert _app.localized_ack("safari mat kholo", "EN", "HI") == "HI"


def test_negation_and_action_helpers():
    assert is_negated_request("safari मत खोलो") is True
    assert is_negated_request("safari mat kholo") is True
    assert is_negated_request("don't open safari") is True
    assert is_negated_request("open safari") is False
    assert mentions_action("safari मत खोलो") is True
    assert is_executable_request("open safari") is True
    # A negated request is never executable.
    assert is_executable_request("safari मत खोलो") is False


@pytest.fixture
def no_dispatch(monkeypatch):
    def _boom(*_a, **_k):
        raise AssertionError("a negated request must never dispatch")

    monkeypatch.setattr(_app, "route_macos_intent", _boom)
    monkeypatch.setattr(_app, "execute_command", _boom)


def test_hindi_negated_gets_hindi_ack(no_dispatch):
    session = SessionContext(conversation_history=[])
    outcome = get_core().process_turn("safari मत खोलो", session)
    assert outcome.response
    # Devanagari acknowledgement, no English "tell me explicitly".
    assert any("\u0900" <= ch <= "\u097F" for ch in outcome.response)
    assert "explicitly" not in outcome.response.lower()


def test_hinglish_negated_gets_hindi_ack(no_dispatch):
    session = SessionContext(conversation_history=[])
    outcome = get_core().process_turn("safari mat kholo", session)
    assert any("\u0900" <= ch <= "\u097F" for ch in outcome.response)


def test_english_negated_gets_english_ack(no_dispatch):
    session = SessionContext(conversation_history=[])
    outcome = get_core().process_turn("don't open safari", session)
    assert "won't do that" in outcome.response.lower()
    assert not any("\u0900" <= ch <= "\u097F" for ch in outcome.response)


def test_positive_request_not_blocked_as_negation():
    # Authorization is unchanged: a clear executable request is not negated.
    assert is_negated_request("open safari") is False
    assert is_executable_request("open safari") is True
    assert Language.ENGLISH.value == "en"
