"""Phase 0.4 audio repair: lifecycle recovery, 100 synthetic cycles, and
coordinated text/speech synchronization.

All tests use synthetic boundaries (no real sounddevice, microphone or speaker).
"""

import sys
import threading
import time
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock

import numpy as np

from friday.audio.lifecycle import AudioLifecycle, AudioState
from friday.audio.streaming_tts import StreamingTTSCoordinator


def _fake_sounddevice(behaviour):
    """Build a fake sounddevice module whose InputStream follows ``behaviour``.

    behaviour: dict with optional 'fail_first' (int opens that raise) and
    'fail_always' (bool).
    """
    sd = ModuleType("sounddevice")
    state = {"opens": 0, "fail_always": bool(behaviour.get("fail_always", False)),
             "fail_next": int(behaviour.get("fail_first", 0))}

    class InputStream:
        def __init__(self, *, callback, blocksize, **_):
            assert blocksize == 320
            self.callback = callback

        def __enter__(self):
            state["opens"] += 1
            if state["fail_always"]:
                raise OSError("CoreAudio -10851 Invalid Property Value")
            if state["fail_next"] > 0:
                state["fail_next"] -= 1
                raise OSError("CoreAudio -50 param error")
            return self

        def __exit__(self, *_):
            return False

    sd.InputStream = InputStream
    sd._state = state
    return sd


def _mic():
    return SimpleNamespace(index=0, name="Synthetic PCM")


def test_lifecycle_valid_transitions():
    lc = AudioLifecycle()
    assert lc.state == AudioState.IDLE
    assert lc.transition(AudioState.LISTENING) == AudioState.LISTENING
    assert lc.transition(AudioState.TRANSCRIBING) == AudioState.TRANSCRIBING
    assert lc.transition(AudioState.THINKING) == AudioState.THINKING
    assert lc.transition(AudioState.SPEAKING) == AudioState.SPEAKING
    assert lc.transition(AudioState.LISTENING) == AudioState.LISTENING
    # Invalid jump is rejected and state is preserved.
    assert lc.transition(AudioState.THINKING) == AudioState.LISTENING
    lc.stop()
    assert lc.state == AudioState.STOPPED


def test_lifecycle_recovers_from_transient_open_failure(monkeypatch):
    sd = _fake_sounddevice({"fail_first": 2})
    monkeypatch.setitem(sys.modules, "sounddevice", sd)
    lc = AudioLifecycle(max_recovery_attempts=3, recovery_backoff_s=0.0)
    opened = {"n": 0}

    with lc.capture(_mic(), lambda *a: None):
        opened["n"] += 1
    assert opened["n"] == 1
    assert sd._state["opens"] == 3  # two failures then success
    assert lc.streams_opened == 1
    assert lc.streams_closed == 1
    assert lc.recovery_count == 0  # reset after clean open


def test_lifecycle_gives_up_after_bounded_attempts(monkeypatch):
    sd = _fake_sounddevice({"fail_always": True})
    monkeypatch.setitem(sys.modules, "sounddevice", sd)
    lc = AudioLifecycle(max_recovery_attempts=2, recovery_backoff_s=0.0)
    try:
        with lc.capture(_mic(), lambda *a: None):
            pass
    except OSError:
        pass
    else:
        raise AssertionError("expected OSError after bounded recovery")
    assert sd._state["opens"] == 3  # 1 initial + 2 retries
    assert lc.recovery_count == 3


def test_one_hundred_synthetic_lifecycle_cycles(monkeypatch):
    """100 open -> capture -> close cycles with periodic transient failures."""
    sd = _fake_sounddevice({"fail_first": 0})
    monkeypatch.setitem(sys.modules, "sounddevice", sd)
    lc = AudioLifecycle(max_recovery_attempts=3, recovery_backoff_s=0.0)
    frames = 0

    for cycle in range(100):
        # Inject a transient failure every 25th cycle.
        sd._state["fail_next"] = 1 if cycle % 25 == 0 else 0
        with lc.capture(_mic(), lambda *a: None):
            frames += 1
        assert lc.state in (AudioState.LISTENING, AudioState.RECOVERING, AudioState.IDLE)

    assert frames == 100
    assert lc.streams_opened == 100
    assert lc.streams_closed == 100
    # No leaked streams: every open was closed.
    assert lc.streams_opened == lc.streams_closed


def _stream_engine(monkeypatch, delay_s=0.0):
    voice_manager = SimpleNamespace()
    calls = []

    def speak(text, **_):
        calls.append(text)
        return True

    voice_manager.speak = speak
    engine = SimpleNamespace(voice_manager=voice_manager)
    engine.supports_stream_audio = lambda: True
    starts = []

    def synthesize(text):
        return np.array([1], dtype=np.float32)

    def play(samples, cancelled):
        starts.append(time.perf_counter())
        if delay_s:
            time.sleep(delay_s)
        return True

    engine.synthesize_segment = synthesize
    engine.play_segment = play
    engine.stop = lambda: None
    return engine, starts


def test_synchronized_text_is_gated_on_audio(monkeypatch):
    engine, starts = _stream_engine(monkeypatch)
    coordinator = StreamingTTSCoordinator(tts_engine=engine, min_segment_chars=5)
    text = "First sentence here. Second sentence follows now."
    yielded = []
    for chunk in coordinator.stream_and_speak_synchronized(iter([text])):
        yielded.append((chunk, time.perf_counter()))
    assert "".join(c for c, _ in yielded) == text
    # First text is released no earlier than the first audio start (gated).
    assert yielded[0][1] >= starts[0] - 0.02
    # Visible-to-audible skew is small.
    skew = (starts[0] - yielded[0][1]) * 1000
    assert abs(skew) < 300.0


def test_synchronized_preserves_full_text_and_order(monkeypatch):
    engine, _ = _stream_engine(monkeypatch)
    coordinator = StreamingTTSCoordinator(tts_engine=engine, min_segment_chars=5)
    tokens = ["Alpha beta gamma. ", "Delta epsilon. ", "Zeta eta theta iota."]
    out = "".join(coordinator.stream_and_speak_synchronized(iter(tokens)))
    assert out == "".join(tokens)


def test_synchronized_falls_back_for_non_stream_engine(monkeypatch):
    speak = Mock(return_value=True)
    engine = SimpleNamespace(voice_manager=SimpleNamespace(speak=speak))
    engine.speak = speak
    engine.supports_stream_audio = lambda: False
    coordinator = StreamingTTSCoordinator(tts_engine=engine, min_segment_chars=5)
    out = "".join(coordinator.stream_and_speak_synchronized(iter(["Fallback phrase here."])))
    assert out == "Fallback phrase here."
    assert speak.called


def test_synchronized_cancellation_closes_source(monkeypatch):
    engine, _ = _stream_engine(monkeypatch)
    coordinator = StreamingTTSCoordinator(tts_engine=engine, min_segment_chars=5)
    closed = threading.Event()

    def tokens():
        try:
            yield "First segment plays now. "
            yield "Second segment is next. "
        finally:
            closed.set()

    stream = coordinator.stream_and_speak_synchronized(tokens())
    next(stream)
    stream.close()
    assert closed.is_set()
    # Active lock released: a new response can start.
    out = "".join(coordinator.stream_and_speak_synchronized(iter(["Next one works."])))
    assert out == "Next one works."


def test_queue_bounds_are_finite():
    coordinator = StreamingTTSCoordinator(tts_engine=Mock(), max_queue_size=4)
    assert coordinator._queue.maxsize == 4
    assert coordinator._audio_queue.maxsize == 2
