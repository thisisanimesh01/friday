"""Phase 0.4 English-first foundation stabilization (synthetic only).

Covers:
  * language mode defaults to English-only; multilingual preserved behind flag;
  * STT/conversation language resolve to English in default mode;
  * concise, grounded topic summaries (no full transcripts);
  * harmless initiative for "bored" / "do something interesting".
"""

import importlib

from friday.app import is_do_anything, is_summary_request, summarize_conversation
from friday.language_config import (
    active_conversation_language,
    active_stt_language,
    is_multilingual_enabled,
    language_mode,
)


def test_language_mode_defaults_to_english(monkeypatch):
    monkeypatch.delenv("FRIDAY_LANGUAGE_MODE", raising=False)
    assert language_mode() == "english"
    assert is_multilingual_enabled() is False
    assert active_stt_language("auto") == "en"
    assert active_conversation_language("auto") == "en"


def test_multilingual_mode_is_inactive_by_default_and_gated(monkeypatch):
    monkeypatch.setenv("FRIDAY_LANGUAGE_MODE", "multilingual")
    importlib.reload(importlib.import_module("friday.language_config"))
    import friday.language_config as lc

    assert lc.is_multilingual_enabled() is True
    assert lc.active_stt_language("auto") == "auto"
    monkeypatch.delenv("FRIDAY_LANGUAGE_MODE", raising=False)
    importlib.reload(lc)


def test_summary_is_concise_and_grounded():
    history = [
        ("Hello", "Hi there."),
        ("What is the capital of France?", "Paris."),
        ("Tell me a joke", "Why did the chicken cross the road?"),
    ]
    summary = summarize_conversation(history)
    assert summary.startswith("Here's what we've covered today:")
    # Topic labels present, full bot replies are not reproduced verbatim.
    assert "capital of france" in summary
    assert "Why did the chicken cross the road?" not in summary
    # Concise: no newline-separated full transcript.
    assert "\n" not in summary


def test_summary_empty_history():
    assert "haven't" in summarize_conversation([]).casefold()


def test_bored_and_interesting_route_to_initiative():
    assert is_do_anything("I'm bored") is True
    assert is_do_anything("do something interesting") is True
    assert is_do_anything("What is 2+2?") is False


def test_summary_request_natural_variations():
    for q in [
        "What we have discussed so far?",
        "What have we discussed?",
        "What did we talk about?",
        "Summarise our conversation so far.",
        "Recap today.",
        "Catch me up.",
        "What did we cover?",
    ]:
        assert is_summary_request(q) is True, q


def test_summary_request_does_not_hijack_topic_summaries():
    for q in [
        "Summarise the theory of relativity simply.",
        "What is the capital of France?",
        "Tell me about black holes.",
    ]:
        assert is_summary_request(q) is False, q
