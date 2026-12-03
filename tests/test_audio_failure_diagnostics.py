"""Phase 0.4 microphone regression repair.

Root cause under test: the supervised physical harness monkeypatched
``WhisperEngine.transcribe_pcm16`` with a signature that did not accept the
``language_hint`` keyword introduced by the multilingual-STT change. Production
calls ``transcribe_pcm16(..., language_hint=...)``; the stale wrapper raised
``TypeError``, which the voice loop mislabeled as an "Audio device hiccup" and
then abandoned the microphone for keyboard fallback before the first turn.

These tests pin:
  * stage-accurate failure classification (a transcription error is never a
    device hiccup and never consumes the device-recovery budget),
  * truthful diagnostics that surface the CoreAudio/PortAudio error code
    without storing raw audio,
  * the harness wrapper forwarding ``language_hint`` without ``TypeError``.

No real sounddevice, microphone, speaker or network is used.
"""

import builtins
import importlib.util
import os

from friday.app import classify_audio_failure, describe_audio_error
from friday.audio.streaming_tts import StreamingTTSCoordinator
from friday.audio.stt import WhisperEngine
from friday.audio.tts import TTSEngine


def test_describe_audio_error_extracts_portaudio_code():
    class PortAudioError(Exception):
        pass

    detail = describe_audio_error(PortAudioError(-9997, "Invalid sample rate"))
    assert "PortAudioError" in detail
    assert "code=-9997" in detail
    assert "Invalid sample rate" in detail


def test_describe_audio_error_extracts_oserror_errno():
    detail = describe_audio_error(OSError(9999, "Device unavailable"))
    assert "OSError" in detail
    assert "code=9999" in detail


def test_describe_audio_error_plain_exception_has_no_code():
    detail = describe_audio_error(ValueError("bad state"))
    assert detail == "ValueError: bad state"
    assert "code=" not in detail


def test_transcribe_failure_is_not_a_device_hiccup():
    # The core regression: a transcription-stage failure must fall back to
    # typing for the turn and must NOT consume the device-recovery budget,
    # even when device attempts remain.
    assert classify_audio_failure("transcribe", attempt=0, max_attempts=3) == "transcribe_fallback"
    assert classify_audio_failure("transcribe", attempt=2, max_attempts=3) == "transcribe_fallback"


def test_device_failure_retries_then_falls_back():
    assert classify_audio_failure("capture", attempt=0, max_attempts=3) == "device_retry"
    assert classify_audio_failure("capture", attempt=2, max_attempts=3) == "device_retry"
    # Budget exhausted -> truthful per-turn keyboard fallback.
    assert classify_audio_failure("capture", attempt=3, max_attempts=3) == "device_fallback"


def _load_harness():
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "physical_audio_session.py")
    spec = importlib.util.spec_from_file_location("physical_audio_session", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_harness_transcribe_wrapper_forwards_language_hint():
    """The harness monkeypatch must accept ``language_hint`` (regression guard)."""
    from friday.audio.engines import neural

    saved = {
        "transcribe": WhisperEngine.transcribe_pcm16,
        "speak": TTSEngine.speak,
        "sync": StreamingTTSCoordinator.stream_and_speak_synchronized,
        "input": builtins.input,
    }
    had_play = hasattr(neural.NeuralTTSEngine, "play_segment")
    saved_play = getattr(neural.NeuralTTSEngine, "play_segment", None)
    try:
        harness = _load_harness()
        harness._install_hooks()

        class Dummy:
            language = "auto"

        # Empty PCM short-circuits before any model load; the assertion is that
        # the call is accepted (no TypeError about ``language_hint``).
        result = WhisperEngine.transcribe_pcm16(Dummy(), b"", language_hint="hi")
        assert result.text == ""
    finally:
        WhisperEngine.transcribe_pcm16 = saved["transcribe"]
        TTSEngine.speak = saved["speak"]
        StreamingTTSCoordinator.stream_and_speak_synchronized = saved["sync"]
        builtins.input = saved["input"]
        if had_play:
            neural.NeuralTTSEngine.play_segment = saved_play


def test_harness_patches_do_not_leak():
    """Production ``transcribe_pcm16`` keeps its ``language_hint`` parameter."""
    import inspect

    sig = inspect.signature(WhisperEngine.transcribe_pcm16)
    assert "language_hint" in sig.parameters
