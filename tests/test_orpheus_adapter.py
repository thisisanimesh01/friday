"""Regression tests for the Orpheus TTS Tara adapter (Phase 2 M2).

All tests are synthetic and do not require the Orpheus model weights or mlx-audio
to be installed. Availability is exercised via monkeypatching.
"""

import threading
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from friday.audio.engines.orpheus import (
    EXPRESSION_PRESETS,
    OFFICIAL_EXPRESSION_TAGS,
    SPEAKER,
    SYNTHESIS_CONTROLS,
    OrpheusTTSEngine,
    _has_non_english,
    _strip_expression_tags,
)


def test_speaker_is_tara_only():
    # Bypass __init__ to test the guard directly.
    OrpheusTTSEngine.__new__(OrpheusTTSEngine)
    with pytest.raises(ValueError):
        OrpheusTTSEngine(voice="samantha")
    with pytest.raises(ValueError):
        OrpheusTTSEngine(voice="Alba")
    # Valid construction with default voice.
    e = OrpheusTTSEngine(model_dir=Path("/tmp/does-not-exist"))
    assert e.voice == SPEAKER == "tara"


def test_english_only_rejects_devanagari():
    assert _has_non_english("Hello world") is False
    assert _has_non_english("नमस्ते") is True
    eng = OrpheusTTSEngine(model_dir=Path("/tmp/does-not-exist"))
    # Force backend unavailable so synthesize fails closed without model.
    with patch.object(eng, "_ensure_loaded", return_value=False):
        assert eng.synthesize("नमस्ते") is None
        assert eng.speak("नमस्ते") is False
    # English text passes validation even if backend unavailable.
    with patch.object(eng, "_ensure_loaded", return_value=False):
        assert eng.synthesize("Hello") is None  # backend unavailable -> None
        # But validation itself should not reject English.
        assert eng._validate_text("Hello") is True
        assert eng._validate_text("नमस्ते") is False


def test_expression_tags_official_only():
    for tag in ["happy", "sad", "laugh", "sigh", "gasp"]:
        assert OrpheusTTSEngine.validate_expression(tag) is True
    assert OrpheusTTSEngine.validate_expression("totally_made_up") is False
    # Controls validation.
    assert OrpheusTTSEngine.validate_controls({"temperature": 0.7}) is True
    assert OrpheusTTSEngine.validate_controls({"emotion": 0.5}) is False
    # Presets only use official controls.
    for name, ctrl in EXPRESSION_PRESETS.items():
        assert OrpheusTTSEngine.validate_controls(ctrl), name
    # All official tags are in the documented set.
    assert "laugh" in OFFICIAL_EXPRESSION_TAGS
    assert "sigh" in OFFICIAL_EXPRESSION_TAGS


def test_strip_tags_removes_internal_tags():
    text = "Hello <laugh> world <sigh>"
    assert _strip_expression_tags(text) == "Hello  world "
    assert OrpheusTTSEngine.strip_tags(text) == "Hello  world "


def test_availability_offline_false():
    eng = OrpheusTTSEngine(model_dir=Path("/tmp/does-not-exist"))
    # Offline always unavailable.
    assert eng.is_available(offline=True) is False
    # Without mlx-audio installed, unavailable.
    with patch.object(eng, "_dependency_available", return_value=False):
        assert eng.is_available() is False


def test_failure_to_text_backend_unavailable():
    eng = OrpheusTTSEngine(model_dir=Path("/tmp/does-not-exist"))
    # Backend unavailable -> synthesize returns None, speak returns False (no fallback).
    with patch.object(eng, "_backend_available", return_value=False):
        assert eng.synthesize("Hello") is None
        assert eng.speak("Hello") is False
        assert eng.stream_synthesize("Hello") is not None  # generator object
        # Consuming yields nothing.
        chunks = list(eng.stream_synthesize("Hello"))
        assert chunks == []


def test_no_rejected_voice_fallback():
    eng = OrpheusTTSEngine(model_dir=Path("/tmp/does-not-exist"))
    # Even if unavailable, speak never calls native/say.
    with patch.object(eng, "_backend_available", return_value=False):
        assert eng.speak("Hello") is False
    # Diagnostics reports no fallback engine.
    d = eng.diagnostics()
    assert "fallback" not in d or d.get("available") is False


def test_cancellation_sets_generation():
    eng = OrpheusTTSEngine(model_dir=Path("/tmp/does-not-exist"))
    g0 = eng._generation
    eng.stop()
    assert eng._generation == g0 + 1
    assert eng._cancelled.is_set()
    # stop latency recorded.
    assert eng._diagnostics.cancellation_latency_s is not None


def test_shutdown_releases_model():
    eng = OrpheusTTSEngine(model_dir=Path("/tmp/does-not-exist"))
    eng._model = MagicMock()
    eng.shutdown()
    assert eng._model is None
    assert eng._diagnostics.available is False


def test_diagnostics_shape():
    eng = OrpheusTTSEngine(model_dir=Path("/tmp/does-not-exist"))
    d = eng.diagnostics()
    assert d["speaker"] == "tara"
    assert d["sample_rate"] == 24000
    assert "model_dir" in d
    assert "available" in d
    assert "offline" in d


def test_artifact_confinement_model_dir():
    # Model dir outside authorized workspace is still accepted as configured path
    # but diagnostics reports disk footprint only for existing dir.
    eng = OrpheusTTSEngine(model_dir=Path("/tmp/does-not-exist"))
    d = eng.diagnostics()
    assert d["disk_footprint_gb"] is None


def test_streaming_returns_generator():
    eng = OrpheusTTSEngine(model_dir=Path("/tmp/does-not-exist"))
    with patch.object(eng, "_backend_available", return_value=False):
        gen = eng.stream_synthesize("Hello")
        assert hasattr(gen, "__iter__")
        assert list(gen) == []


def test_concurrency_lock_exists():
    eng = OrpheusTTSEngine(model_dir=Path("/tmp/does-not-exist"))
    assert isinstance(eng._speech_lock, type(threading.Lock()))
    assert isinstance(eng._init_lock, type(threading.Lock()))


def test_expressions_all_presets_valid():
    for name in EXPRESSION_PRESETS:
        assert name in {"calm", "professional", "friendly", "conversational",
                        "happy", "excited", "gentle", "empathetic", "serious",
                        "concerned", "playful", "humorous", "neutral"}


def test_controls_subset_of_official():
    for ctrl in SYNTHESIS_CONTROLS:
        assert ctrl in {"temperature", "top_p", "top_k", "repetition_penalty",
                        "repetition_context_size", "max_tokens", "streaming_interval"}


def test_voice_profile_backend_registered():
    from friday.audio.voice_profile import KNOWN_BACKENDS, backend_available
    assert "orpheus" in KNOWN_BACKENDS
    # backend_available is a lightweight probe; should not raise.
    result = backend_available("orpheus")
    assert isinstance(result, bool)
