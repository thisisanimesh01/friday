"""FRIDAY final release-blocker repair regressions.

Covers the confirmed physical acceptance failures that were reproducible
offline: broken honorific-removal output (dangling separators), the
MAX_INPUT_CHARS=200 interactive Hannah playback path for complete
responses longer than the engine input limit, bounded natural segment
splitting, the SpeechSegmenter input bound, and the same-schema entity
follow-up resolution.
"""

from __future__ import annotations

import threading

import pytest

from friday.audio.engines.groq_orpheus import MAX_INPUT_CHARS, segment_text
from friday.audio.speech_segmenter import SpeechSegmenter
from friday.audio.tts import TTSEngine
from friday.cognition.entity_facts import resolve_entity_followup, resolve_entity_query
from friday.conversation import apply_turn, reset_preferences, suppress_honorifics

# ── Honorific removal must not leave broken separators ──────────────────────


@pytest.mark.parametrize(
    "text,expected",
    [
        ("Sure thing, Sir!", "Sure thing!"),
        ("Sure thing, Boss!", "Sure thing!"),
        ("Certainly Sir.", "Certainly."),
        ("Thank you sir.", "Thank you."),
        ("As you wish, Sir.", "As you wish."),
        ("Hello Sir, how can I help?", "Hello, how can I help?"),
        ("Sir! Hello", "Hello"),
        ("No problem, boss.", "No problem."),
    ],
)
def test_suppress_honorifics_leaves_no_broken_separators(text, expected):
    assert suppress_honorifics(text) == expected


def test_suppress_honorifics_preserves_technical_text():
    text = "A bossy cat and sirloin"
    assert suppress_honorifics(text) == text


# ── Speech segment bounds and order ────────────────────────────────────────


def test_speech_segmenter_default_max_chars_matches_engine_limit():
    assert SpeechSegmenter().max_chars == MAX_INPUT_CHARS


def test_segment_text_bounds_each_segment_and_preserves_order():
    text = "One. " + "word " * 60 + ". Two."
    segs = segment_text(text)
    assert segs[0] == "One."
    assert segs[-1] == "Two."
    assert all(len(seg) <= MAX_INPUT_CHARS for seg in segs)
    assert all(seg for seg in segs)


def test_segment_text_splits_unbounded_segment_naturally():
    text = "word " * 60
    segs = segment_text(text)
    assert len(segs) >= 2
    assert all(len(seg) <= MAX_INPUT_CHARS for seg in segs)
    assert all("word" in seg for seg in segs)


# ── Interactive Hannah playback sends complete responses ───────────────────


class _FakeHannahTTS(TTSEngine):
    def __init__(self):
        self._playback_cancelled = threading.Event()
        self.hannah_engine = None
        self.hannah_diagnostic = {}
        self._hannah_player = None
        self.synthesized: list[str] = []

    def synthesize_hannah(self, text):
        self.synthesized.append(text)
        return (b"wav", None)

    def play_segment(self, samples, cancelled):
        return True


def test_tts_engine_speak_segments_long_response():
    engine = _FakeHannahTTS()
    text = "One. " + "word " * 60 + ". Two."
    assert engine.speak(text) is True
    assert len(engine.synthesized) >= 2
    assert all(len(seg) <= MAX_INPUT_CHARS for seg in engine.synthesized)
    assert engine.synthesized[0] == "One."
    assert engine.synthesized[-1] == "Two."


def test_tts_engine_speak_short_response_single_call():
    engine = _FakeHannahTTS()
    assert engine.speak("Short reply.") is True
    assert engine.synthesized == ["Short reply."]


# ── Same-schema entity follow-up resolution ────────────────────────────────


def test_entity_followup_requires_previous_schema_question():
    history = [("What is the capital of Japan?", "Tokyo.")]
    assert resolve_entity_followup("And what about India?", history) == (
        "The capital of India is New Delhi."
    )
    assert resolve_entity_followup("And what about India?", []) is None
    assert resolve_entity_followup("And what about Mars?", history) is None


def test_entity_query_resolves_known_capital():
    assert resolve_entity_query("What is the capital of Japan?") == (
        "The capital of Japan is Tokyo."
    )
    assert resolve_entity_query("What is the capital of Mars?") is None


def test_preference_suppression_is_applied_to_output_text():
    reset_preferences()
    apply_turn("Don't call me boss.")
    from friday.app import _honorific_filter_for_preferences

    assert "boss" not in _honorific_filter_for_preferences("Sure thing, Boss!").lower()
    reset_preferences()


class _FailingHannahTTS(_FakeHannahTTS):
    def synthesize_hannah(self, text):
        if "word" in text and len(self.synthesized) >= 1:
            return None
        return super().synthesize_hannah(text)


def test_tts_engine_speak_stops_when_segment_synthesis_fails():
    engine = _FailingHannahTTS()
    text = "One. " + "word " * 60 + ". Two."
    assert engine.speak(text) is False
    assert engine.synthesized == ["One."]


class _CancellingHannahTTS(_FakeHannahTTS):
    def __init__(self):
        super().__init__()
        self.played = 0

    def play_segment(self, samples, cancelled):
        self.played += 1
        if self.played > 1:
            return False
        return True


def test_tts_engine_speak_stops_when_playback_is_cancelled():
    engine = _CancellingHannahTTS()
    text = "One. " + "word " * 60 + ". Two."
    assert engine.speak(text) is False
    assert len(engine.synthesized) >= 1
