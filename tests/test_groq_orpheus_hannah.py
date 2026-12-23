import os

from friday.audio.engines.groq_orpheus import (
    EMOTION_TO_DIRECTION,
    MAX_INPUT_CHARS,
    MODEL,
    SPEAKER,
    GroqOrpheusTTSEngine,
    segment_text,
)

os.environ.setdefault("FRIDAY_OFFLINE", "1")


def test_constants():
    assert MODEL == "canopylabs/orpheus-v1-english"
    assert SPEAKER == "hannah"


def test_voice_rejection():
    try:
        GroqOrpheusTTSEngine(voice="tara")
        assert False
    except ValueError:
        pass


def test_segmentation():
    segs = segment_text("Hello world. How are you? Fine.")
    assert len(segs) == 3


def test_input_length():
    e = GroqOrpheusTTSEngine()
    long = "a" * (MAX_INPUT_CHARS + 1)
    assert e.synthesize(long) is None


def test_emotions_keys():
    for k in ["neutral","friendly","professional","empathetic","excited","serious","playful"]:
        assert k in EMOTION_TO_DIRECTION
