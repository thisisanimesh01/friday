"""FRIDAY H.5 — Spoken farewell shutdown (deterministic).

An unambiguous goodbye addressed to FRIDAY terminates cleanly in English and
Hindi; quoted / explanatory / hypothetical references never terminate.
"""

from __future__ import annotations

from friday import app as _app
from friday.cognition import SessionContext, get_core


def test_farewell_positive():
    for text in ("goodbye", "bye", "goodbye friday", "bye friday", "alvida",
                 "alvida friday", "अलविदा", "अलविदा फ्राइडे",
                 "see you", "later friday", "Goodbye Friday!"):
        assert _app.is_farewell(text) is True, text


def test_social_goodnight_is_not_farewell():
    # "Good night" is a social turn, not an unambiguous goodbye (existing behavior).
    assert _app.is_farewell("good night") is False
    assert _app.is_farewell("Good night!") is False


def test_farewell_negative_quotes_and_explanations():
    for text in ('she said "goodbye"', "what does goodbye mean",
                 "say goodbye in hindi", "goodbye matlab kya hai",
                 "if i say goodbye", "I might say goodbye later",
                 "goodbye to my old phone", "translate alvida to english",
                 "अगर मैं अलविदा कहूँ"):
        assert _app.is_farewell(text) is False, text


def test_core_terminates_on_farewell_when_mic_active():
    session = SessionContext(conversation_history=[], mic_active=True)
    outcome = get_core().process_turn("goodbye friday", session, mic_active=True)
    assert outcome.terminate is True
    assert outcome.response


def test_core_hindi_farewell_localized():
    session = SessionContext(conversation_history=[], mic_active=True)
    outcome = get_core().process_turn("अलविदा फ्राइडे", session, mic_active=True)
    assert outcome.terminate is True
    assert any("\u0900" <= ch <= "\u097F" for ch in outcome.response)


def test_core_quoted_farewell_does_not_terminate():
    session = SessionContext(conversation_history=[], mic_active=True)
    outcome = get_core().process_turn('what does "goodbye" mean', session, mic_active=True)
    assert outcome.terminate is False


def test_core_farewell_without_mic_does_not_terminate():
    session = SessionContext(conversation_history=[], mic_active=False)
    outcome = get_core().process_turn("goodbye", session, mic_active=False)
    assert outcome.terminate is False
