"""Network-isolated conversation checks with simulated capture and playback."""

import queue
import statistics
import struct
import sys
import threading
from pathlib import Path
from time import monotonic
from types import ModuleType, SimpleNamespace

import numpy as np
import pytest

from friday.audio import native_voice, wake_word
from friday.audio.acoustic import float32_to_pcm16_bytes
from friday.audio.duplex import DuplexMicrophone
from friday.audio.lifecycle import AudioLifecycle, AudioState
from friday.audio.native_voice import TAG_MIC_FRAME, TAG_PLAY, NativeVoiceSession
from tests.test_phase958_acoustic_speaker_isolation import _synth_voice
from tests.test_phase959_native_voice import (
    _make_transport,
    _pack_play_finished,
    _pack_play_started,
    _pack_ready,
)


def test_wake_requires_explicit_local_assets(monkeypatch):
    calls = []
    package = ModuleType("openwakeword")
    model_module = ModuleType("openwakeword.model")

    class Model:
        def __init__(self, **kwargs):
            calls.append(kwargs)

        def predict(self, frame):
            assert frame.shape == (1280,)
            return {"hey_friday": 0.9 if frame.any() else 0.0}

    model_module.Model = Model
    monkeypatch.setitem(sys.modules, "openwakeword", package)
    monkeypatch.setitem(sys.modules, "openwakeword.model", model_module)
    monkeypatch.setattr(wake_word.importlib.util, "find_spec", lambda _: SimpleNamespace(origin="/test/oww/__init__.py"))
    monkeypatch.setattr("friday.security.privacy_guard.validate_workspace_path", lambda name: Path(name))
    monkeypatch.delenv("WAKE_WORD_MODEL_PATH", raising=False)
    available = set()
    monkeypatch.setattr(Path, "is_file", lambda path: path in available)

    assert not wake_word.WakeWordEngine().supports_live_detection()
    assert not wake_word.WakeWordEngine(model_path="wake/hey_friday.onnx").supports_live_detection()
    assert not calls
    available.update(map(Path, (
        "wake/hey_friday.onnx", "/test/oww/resources/models/melspectrogram.onnx",
        "/test/oww/resources/models/embedding_model.onnx",
    )))
    engine = wake_word.WakeWordEngine(model_path="wake/hey_friday.onnx")
    assert engine.supports_live_detection()
    assert calls[0]["wakeword_models"] == ["wake/hey_friday.onnx"]
    assert engine.process_frame(bytes(2560)) is None
    assert engine.process_frame(b"invalid") is None
    voiced = np.ones(1280, dtype="<i2").tobytes()
    assert engine.process_frame(voiced).phrase == "Hey Friday"
    assert engine.process_frame(voiced) is None


def test_inactive_wake_starts_keyboard_only(monkeypatch):
    from friday import app, cli

    launched = []
    monkeypatch.delenv("WAKE_WORD_MODEL_PATH", raising=False)
    monkeypatch.setattr(app, "run_friday", lambda **options: launched.append(options))
    assert cli.main(["--wake-word", "--mode", "offline"]) == 0
    assert len(launched) == 1 and not launched[0].get("voice_mode")


def test_conversation_lifecycle_rejects_overlap_and_stale_transitions():
    lifecycle = AudioLifecycle()
    for state in (
        AudioState.STANDBY, AudioState.LISTENING, AudioState.TRANSCRIBING,
        AudioState.THINKING, AudioState.INTERRUPTED, AudioState.LISTENING, AudioState.STANDBY,
    ):
        assert lifecycle.transition(state) == state
    mic = DuplexMicrophone(lifecycle, None, lambda _: None)
    with mic.listen(queue.Queue(2), threading.Event()):
        with pytest.raises(RuntimeError, match="already has a listener"), mic.listen(queue.Queue(2), threading.Event()):
            pytest.fail("Duplicate listener was opened")
        with pytest.raises(RuntimeError, match="active turn stage"), mic.thinking():
            pytest.fail("Duplicate listener was opened while thinking")
    lifecycle.stop()
    assert lifecycle.transition(AudioState.SPEAKING) == AudioState.STOPPED


def test_cancelled_native_play_never_enters_the_transport(monkeypatch):
    cancellation = threading.Event()
    encode = native_voice.encode_play_command

    def cancel_while_preparing(*args):
        cancellation.set()
        return encode(*args)

    monkeypatch.setattr(native_voice, "encode_play_command", cancel_while_preparing)
    transport = _make_transport()
    transport.stdout.push(_pack_ready())
    session = NativeVoiceSession(transport=transport)
    try:
        session.start()
        assert not session.play_samples(np.ones(480), 24000, cancelled=cancellation)
        assert not any(command[0] == TAG_PLAY for command in transport.stdin.commands)
    finally:
        session.close()


def test_operator_speech_interrupts_generation_and_preserves_handoff():
    transport = _make_transport()
    transport.stdout.push(_pack_ready())
    session = NativeVoiceSession(transport=transport)
    session.start()
    microphone = DuplexMicrophone(None, None, lambda _: None, native_session=session)
    microphone.start()
    speech = _synth_voice(140, (470, 1270, 2480), 0.8, sample_rate=16000, amp=0.35)
    pcm_frames = [float32_to_pcm16_bytes(frame) for frame in speech.reshape(-1, 320)]
    try:
        with microphone.thinking() as interrupted:
            for index, frame in enumerate(pcm_frames):
                microphone._frames.put((monotonic(), frame), timeout=1)
                if index >= 5 and interrupted.wait(0.01):
                    break
            assert interrupted.wait(0.5)
        frames = queue.Queue(40)
        with microphone.listen(frames, threading.Event()) as handoff:
            assert handoff and frames.qsize() >= 6
    finally:
        microphone.close()
    assert not microphone._worker.is_alive()


def test_mocked_native_stop_latency_and_cleanup():
    """Benchmark acknowledgement on the existing native pipe contract."""
    times = []
    initial_threads = len(threading.enumerate())
    for _ in range(30):
        transport = _make_transport()
        transport.stdout.push(_pack_ready())
        session = NativeVoiceSession(transport=transport)
        session.start()
        backend_started = threading.Event()
        request_cancel = threading.Event()
        stopped = threading.Event()

        def respond(tag, playback_id, rate, pcm):
            if tag == TAG_PLAY:
                transport.stdout.push(struct.pack("<BddI", TAG_MIC_FRAME, 0.02, 10.0, 640) + bytes(640))
                transport.stdout.push(_pack_play_started(playback_id, 10.0))
            else:
                transport.stdout.push(_pack_play_finished(1, cancelled=True))
                stopped.set()

        transport.stdin._on_command = respond
        worker = threading.Thread(
            target=session.play_samples,
            args=(np.ones(480), 24000),
            kwargs={"cancelled": request_cancel, "on_audio_start": backend_started.set},
        )
        worker.start()
        try:
            assert backend_started.wait(1)
            start = monotonic()
            request_cancel.set()
            assert stopped.wait(1)
            worker.join(1)
            assert not worker.is_alive()
            times.append(1000 * (monotonic() - start))
        finally:
            session.close()
            worker.join(1)
    p95 = statistics.quantiles(times, n=20)[18]
    print(f"Mocked native playback cancel rounds={len(times)}, p95_ms={p95:.3f}")
    assert p95 < 300
    assert len(threading.enumerate()) == initial_threads
