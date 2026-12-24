"""Targeted verification for native macOS AVAudioEngine voice processing.

Uses mocked binary transports and synthetic non-private fixtures with
FRIDAY_TEST_MODE=1. Zero microphone capture or audio playback occurs.
"""

from __future__ import annotations

import json
import struct
import threading
from time import monotonic
from types import SimpleNamespace

import numpy as np
import pytest

from friday.audio.acoustic import float32_to_pcm16_bytes
from friday.audio.duplex import DuplexMicrophone, VoiceState
from friday.audio.native_voice import (
    TAG_CANCEL,
    TAG_ERROR,
    TAG_MIC_FRAME,
    TAG_PLAY,
    TAG_PLAY_FINISHED,
    TAG_PLAY_STARTED,
    TAG_QUIT,
    TAG_READY,
    TAG_STOPPED,
    NativeVoiceSession,
    is_native_voice_supported,
)
from friday.audio.tts import TTSEngine
from tests.test_phase958_acoustic_speaker_isolation import _FakeCoordinator, _synth_voice


class _FakePipeWriter:
    """Thread-safe in-memory pipe for simulating helper -> Python frames."""

    def __init__(self) -> None:
        self._buf = bytearray()
        self._cond = threading.Condition()
        self._closed = False

    def push(self, data: bytes) -> None:
        with self._cond:
            self._buf.extend(data)
            self._cond.notify_all()

    def close(self) -> None:
        with self._cond:
            self._closed = True
            self._cond.notify_all()

    def read(self, n: int) -> bytes:
        with self._cond:
            while len(self._buf) < n and not self._closed:
                self._cond.wait(timeout=0.05)
            if not self._buf:
                return b""
            out = bytes(self._buf[:n])
            del self._buf[:n]
            return out


class _CommandCapture:
    """Captures Python -> helper binary commands and optionally responds."""

    def __init__(self, on_command=None) -> None:
        self._on_command = on_command
        self.commands: list[tuple[int, bytes]] = []
        self._buf = bytearray()
        self._lock = threading.Lock()
        self.closed = False

    def write(self, data: bytes) -> int:
        with self._lock:
            self._buf.extend(data)
            while self._buf:
                tag = self._buf[0]
                if tag == TAG_PLAY:
                    if len(self._buf) < 17:
                        break
                    playback_id, sample_rate, pcm_len = struct.unpack_from("<QII", self._buf, 1)
                    total = 17 + pcm_len
                    if len(self._buf) < total:
                        break
                    payload = bytes(self._buf[1:total])
                    del self._buf[:total]
                    self.commands.append((tag, payload))
                    if self._on_command:
                        self._on_command(tag, playback_id, sample_rate, payload[16:])
                elif tag == TAG_CANCEL:
                    if len(self._buf) < 9:
                        break
                    (playback_id,) = struct.unpack_from("<Q", self._buf, 1)
                    payload = bytes(self._buf[1:9])
                    del self._buf[:9]
                    self.commands.append((tag, payload))
                    if self._on_command:
                        self._on_command(tag, playback_id, 0, b"")
                elif tag == TAG_QUIT:
                    if len(self._buf) < 5:
                        break
                    del self._buf[:5]
                    self.commands.append((tag, b""))
                    if self._on_command:
                        self._on_command(tag, 0, 0, b"")
                else:
                    raise AssertionError(f"Unexpected tag {tag:#x}")
        return len(data)

    def flush(self) -> None:
        pass

    def close(self) -> None:
        self.closed = True


def _pack_ready(
    voice_processing: bool = True,
    input_rate: float = 48000.0,
    backend: str = "voice_processing_io",
) -> bytes:
    body = json.dumps(
        {
            "backend": backend,
            "voice_processing": voice_processing,
            "input_sample_rate": input_rate,
            "output_sample_rate": 48000.0,
            "input_channels": 1,
        }
    ).encode("utf-8")
    return struct.pack("<BI", TAG_READY, len(body)) + body


def _pack_error(message: str) -> bytes:
    body = message.encode("utf-8")
    return struct.pack("<BI", TAG_ERROR, len(body)) + body


def _pack_play_started(playback_id: int, render_time: float = 1.0) -> bytes:
    return struct.pack("<BQd", TAG_PLAY_STARTED, playback_id, render_time)


def _pack_play_finished(playback_id: int, cancelled: bool = False) -> bytes:
    return struct.pack("<BQB", TAG_PLAY_FINISHED, playback_id, int(cancelled))


def _pack_stopped() -> bytes:
    return struct.pack("<BI", TAG_STOPPED, 0)


def _make_transport(on_command=None):
    stdout = _FakePipeWriter()
    stdin = _CommandCapture(on_command=on_command)
    return SimpleNamespace(stdin=stdin, stdout=stdout)


def _make_room_noise(name: str, n: int) -> np.ndarray:
    rng = np.random.default_rng(1959)
    t = np.arange(n) / 16000.0
    if name == "silence":
        return np.zeros(n, dtype=np.float32)
    if name == "residual_echo":
        return rng.normal(0, 0.0025, n).astype(np.float32)
    if name == "fan":
        return np.convolve(rng.normal(0, 0.015, n), np.ones(10) / 10, mode="same").astype(np.float32)
    if name == "keyboard":
        return (rng.normal(0, 0.14, n) * (np.arange(n) % 2400 < 80)).astype(np.float32)
    if name == "impact":
        return (rng.normal(0, 0.35, n) * (t < 0.018)).astype(np.float32)
    if name == "notification":
        return (0.04 * np.sin(t * 2 * np.pi * 880) * (t < 0.10)).astype(np.float32)
    raise ValueError(name)


def test_is_native_voice_supported_respects_env(monkeypatch):
    monkeypatch.setenv("FRIDAY_TEST_MODE", "1")
    ok, reason = is_native_voice_supported()
    assert not ok
    assert "FRIDAY_TEST_MODE" in reason

    monkeypatch.delenv("FRIDAY_TEST_MODE", raising=False)
    monkeypatch.setenv("FRIDAY_DISABLE_NATIVE_AEC", "1")
    ok, reason = is_native_voice_supported()
    assert not ok
    assert "FRIDAY_DISABLE_NATIVE_AEC" in reason

    monkeypatch.delenv("FRIDAY_DISABLE_NATIVE_AEC", raising=False)
    monkeypatch.setenv("FRIDAY_AUDIO_BACKEND", "sounddevice")
    ok, reason = is_native_voice_supported()
    assert not ok
    assert "sounddevice" in reason


def test_native_session_fails_closed_when_vp_inactive():
    transport = _make_transport()
    transport.stdout.push(_pack_ready(voice_processing=False))
    session = NativeVoiceSession(transport=transport)
    with pytest.raises(RuntimeError, match="did not activate"):
        session.start()
    assert not session.active


def test_native_session_fails_closed_on_startup_error():
    transport = _make_transport()
    transport.stdout.push(_pack_error("No microphone device"))
    session = NativeVoiceSession(transport=transport)
    with pytest.raises(RuntimeError, match="No microphone device"):
        session.start()
    assert not session.active


@pytest.mark.parametrize("render_time, expected_age", [(10.04, 0.04), (9.0, None), (float("nan"), None)])
def test_native_render_timestamp_uses_capture_clock(monkeypatch, render_time, expected_age):
    from friday.audio import native_voice

    monkeypatch.setattr(native_voice.time, "monotonic", lambda: 1000.0)
    transport = _make_transport()
    transport.stdout.push(_pack_ready())
    session = NativeVoiceSession(transport=transport)

    def respond(tag, playback_id, rate, pcm):
        if tag == TAG_PLAY:
            transport.stdout.push(struct.pack("<BddI", TAG_MIC_FRAME, 0.08, 10.0, 640) + bytes(640))
            transport.stdout.push(_pack_play_started(playback_id, render_time))
            transport.stdout.push(_pack_play_finished(playback_id))

    transport.stdin._on_command = respond
    try:
        session.start()
        assert session.play_samples(np.ones(320, dtype=np.float32), 24000)
        if expected_age is None:
            assert session.render_started_at is None
        else:
            assert session.render_started_at == pytest.approx(1000.0 - expected_age)
    finally:
        session.close()


def test_native_session_play_and_cancel_roundtrip():
    stdout = _FakePipeWriter()

    def on_cmd(tag, playback_id, sample_rate, pcm):
        if tag == TAG_PLAY:
            assert sample_rate == 24000
            assert len(pcm) == 2400 * 4
            stdout.push(_pack_play_started(playback_id))
        elif tag == TAG_CANCEL:
            stdout.push(_pack_play_finished(playback_id, cancelled=True))
        elif tag == TAG_QUIT:
            stdout.push(_pack_stopped())

    transport = SimpleNamespace(stdin=_CommandCapture(on_command=on_cmd), stdout=stdout)
    stdout.push(_pack_ready(voice_processing=True))
    session = NativeVoiceSession(transport=transport)
    meta = session.start()
    assert meta["backend"] == "voice_processing_io"
    assert session.voice_processing_active is True

    started_evt = threading.Event()
    cancelled_evt = threading.Event()
    result_box: list[bool] = []

    def run_play():
        samples = np.zeros(2400, dtype=np.float32)
        result_box.append(
            session.play_samples(
                samples,
                24000,
                cancelled=cancelled_evt,
                on_audio_start=started_evt.set,
            )
        )

    worker = threading.Thread(target=run_play)
    worker.start()
    assert started_evt.wait(timeout=1.0)
    cancelled_evt.set()
    worker.join(timeout=1.0)
    assert result_box == [False]

    session.close()
    assert any(tag == TAG_QUIT for tag, _ in transport.stdin.commands)


def test_native_adc_rejects_stale_duplicate_and_out_of_order():
    transport = _make_transport()
    transport.stdout.push(_pack_ready(voice_processing=True))
    session = NativeVoiceSession(transport=transport)
    session.start()
    mic = DuplexMicrophone(None, None, lambda _: None, confirm=None, native_session=session)
    pcm = bytes(640)
    mic._on_native_frame(pcm, 10.0, 0.01)
    mic._on_native_frame(pcm, 10.0, 0.01)   # duplicate
    mic._on_native_frame(pcm, 9.98, 0.01)   # out of order
    mic._on_native_frame(pcm, 10.02, -0.05) # negative capture age
    mic._on_native_frame(pcm, 10.04, 0.01)  # valid
    assert mic.stale == 3
    assert mic._frames.qsize() == 2
    session.close()


@pytest.mark.parametrize("scene", ["silence", "residual_echo", "fan", "keyboard", "impact", "notification"])
def test_native_aec_does_not_false_trigger_on_noise(scene):
    transport = _make_transport()
    transport.stdout.push(_pack_ready(voice_processing=True))
    session = NativeVoiceSession(transport=transport)
    session.start()
    session.render_started_at = monotonic()
    mic = DuplexMicrophone(None, None, lambda _: None, confirm=None, native_session=session)
    coordinator = _FakeCoordinator()
    reference = _synth_voice(204, (580, 1700, 2800), 0.8, sample_rate=24000, amp=0.36)
    signal = _make_room_noise(scene, int(16000 * 0.8))

    with mic.speaking(coordinator):
        mic.playback_started(reference, 24000)
        for i, frame in enumerate(signal.reshape(-1, 320)):
            res = mic._detect_interruption(mic._playback_start + i * 0.02, float32_to_pcm16_bytes(frame))
            assert res is None, f"Unexpected false trigger for scene={scene}"
    assert mic.confirmed == 0
    session.close()


@pytest.mark.parametrize(
    ("pitch", "level"),
    [(102, 0.25), (138, 0.14), (180, 0.32), (261, 0.28)],
)
def test_native_aec_auto_interrupts_without_enter(pitch, level):
    transport = _make_transport()
    transport.stdout.push(_pack_ready(voice_processing=True))
    session = NativeVoiceSession(transport=transport)
    session.start()
    session.render_started_at = monotonic()
    events: list[str] = []
    mic = DuplexMicrophone(None, None, events.append, confirm=None, native_session=session)
    coordinator = _FakeCoordinator()
    reference = _synth_voice(204, (580, 1700, 2800), 0.8, sample_rate=24000, amp=0.36)
    user_speech = _synth_voice(pitch, (470, 1270, 2480), 0.8, sample_rate=16000, amp=level, seed=77)

    triggered = None
    with mic.speaking(coordinator):
        mic.playback_started(reference, 24000)
        for i, frame in enumerate(user_speech.reshape(-1, 320)):
            res = mic._detect_interruption(mic._playback_start + i * 0.02, float32_to_pcm16_bytes(frame))
            if res is not None:
                triggered = res
                mic._cancel_complete.set()
                break

    assert triggered is coordinator
    assert mic.confirmed == 1
    assert mic.state == VoiceState.INTERRUPTED
    assert len(mic._pending) >= 6
    session.close()


def test_native_missing_reference_does_not_authorize_barge_in():
    transport = _make_transport()
    transport.stdout.push(_pack_ready())
    session = NativeVoiceSession(transport=transport)
    session.start()
    try:
        mic = DuplexMicrophone(None, None, lambda _: None, native_session=session)
        coordinator = _FakeCoordinator()
        samples = _synth_voice(140, (470, 1270, 2480), 0.8, sample_rate=16000, amp=0.35)
        with mic.speaking(coordinator):
            mic.playback_started(samples, 16000)
            for i, frame in enumerate(samples.reshape(-1, 320)):
                timestamp = mic._playback_start + i * 0.02
                assert mic._detect_interruption(timestamp, float32_to_pcm16_bytes(frame)) is None
        assert mic.confirmed == 0
    finally:
        session.close()


def test_tts_engine_routes_and_cancels_via_native_session(monkeypatch):
    from friday.audio.tts import PCMPlayer

    monkeypatch.setattr("friday.audio.hannah.production_engine", lambda **kwargs: None)
    calls: list[tuple] = []

    class _FakeNativeSession:
        active = True
        voice_processing_active = True

        def play_samples(self, samples, sample_rate, *, cancelled=None, on_audio_start=None):
            calls.append(("play", len(samples), sample_rate))
            if on_audio_start is not None:
                on_audio_start()
            return True

        def cancel(self, playback_id=0):
            calls.append(("cancel", playback_id))

    tts = TTSEngine()
    tts._hannah_player = PCMPlayer()
    tts.native_voice_session = _FakeNativeSession()
    cancelled = threading.Event()
    started = threading.Event()
    tts.on_audio_start = started.set

    ok = tts.play_segment(np.zeros(480, dtype=np.float32), cancelled)
    assert ok is True
    assert started.is_set()
    assert calls[0] == ("play", 480, tts._hannah_player.sample_rate)

    tts.stop()
    assert ("cancel", 0) in calls


def test_app_fallback_requires_confirmation_when_native_unavailable():
    """Without native_session, DuplexMicrophone stays in degraded confirm mode."""
    mic = DuplexMicrophone(None, None, lambda _: None, confirm=lambda: False)
    assert not mic.native_aec_active
    coordinator = _FakeCoordinator()
    reference = _synth_voice(204, (580, 1700, 2800), 0.8, sample_rate=24000, amp=0.36)
    user_speech = _synth_voice(140, (470, 1270, 2480), 0.8, sample_rate=16000, amp=0.35, seed=88)

    with mic.speaking(coordinator):
        mic.playback_started(reference, 24000)
        for i, frame in enumerate(user_speech.reshape(-1, 320)):
            assert mic._detect_interruption(mic._playback_start + i * 0.02, float32_to_pcm16_bytes(frame)) is None
    assert mic.confirmed == 0


_PROBE_FORMATS = (b" mic=48000x1 tap=48000x1 mixer=48000x2 out=48000x2"
                  b" same=0 in_hog=-1 out_hog=0")


@pytest.mark.parametrize("failure", ["basic", "vp"])
def test_native_probe_stops_before_full_graph(monkeypatch, capsys, failure):
    from friday import cli
    from friday.audio import native_voice

    calls = []

    def probe(mode):
        calls.append(mode)
        if mode == "direct":
            return 0, b"stage=direct_init code=0"
        if failure == mode:
            if mode == "basic":
                return 1, b"stage=permission code=11 private detail"
            return 1, b"stage=engine_start code=-10875" + _PROBE_FORMATS
        return 0, b"stage=ready code=0" + _PROBE_FORMATS

    monkeypatch.setattr(native_voice, "is_native_voice_supported", lambda: (True, "mock"))
    monkeypatch.setattr(native_voice, "_run_probe", probe)
    assert cli.main(["--diagnose-native-audio"]) == 1
    output = capsys.readouterr().out
    assert "private" not in output and "probe=full" not in output
    assert calls == (["basic"] if failure == "basic" else ["basic", "vp", "direct"])
    if failure == "vp":
        assert "probe=vp stage=engine_start code=-10875" in output
        assert "probe=direct stage=direct_init code=0" in output


def test_native_diagnostic_recovers_via_direct_vpio_when_vp_fails(monkeypatch, capsys):
    from friday import cli
    from friday.audio import native_voice

    transport = _make_transport()
    transport.stdout.push(_pack_ready(backend="voice_processing_io"))
    transport.stdout.push(struct.pack("<BddI", native_voice.TAG_MIC_FRAME, 0, 1, 640) + bytes(640))
    session = NativeVoiceSession(transport=transport)
    calls = []

    def probe(mode):
        calls.append(mode)
        if mode == "vp":
            return 1, b"stage=vp_formats code=13"
        return 0, b"stage=ready code=0" + _PROBE_FORMATS

    monkeypatch.setattr(native_voice, "is_native_voice_supported", lambda: (True, "mock"))
    monkeypatch.setattr(native_voice, "_run_probe", probe)
    monkeypatch.setattr(native_voice, "NativeVoiceSession", lambda: session)
    assert cli.main(["--diagnose-native-audio"]) == 0
    output = capsys.readouterr().out
    assert calls == ["basic", "vp", "direct"]
    assert "probe=vp stage=vp_formats code=13" in output
    assert "probe=direct stage=ready code=0" in output
    assert "backend=voice_processing_io voice_processing=true" in output
    assert not session.active
    assert all(cmd[0] == TAG_QUIT for cmd in transport.stdin.commands)


@pytest.mark.parametrize(
    "stage",
    [
        "direct_init",
        "direct_enable_io",
        "direct_bypass",
        "direct_formats",
        "direct_converter",
        "direct_callbacks",
        "direct_start",
        "direct_input",
    ],
)
def test_safe_failure_allows_direct_vpio_stages_only(stage):
    from friday.audio.native_voice import safe_failure

    msg = f"stage={stage} code=-10875"
    assert safe_failure(msg) == msg
    assert safe_failure(f"stage={stage} code=-10875 extra_private") == "stage=helper"


def test_native_session_rejects_unknown_backend():
    transport = _make_transport()
    transport.stdout.push(_pack_ready(backend="unknown_backend"))
    session = NativeVoiceSession(transport=transport)
    with pytest.raises(RuntimeError, match="Invalid native audio format"):
        session.start()
    assert not session.active


@pytest.mark.parametrize("failure", [None, "stage=enable_vp code=-10875", "unsafe detail", "invalid format"])
def test_native_diagnostic_isolated(monkeypatch, capsys, failure):
    from friday import cli
    from friday.audio import native_voice

    transport = _make_transport()
    if failure == "invalid format":
        transport.stdout.push(_pack_ready(input_rate=0))
    else:
        transport.stdout.push(_pack_error(failure) if failure else _pack_ready())
    if failure is None:
        transport.stdout.push(struct.pack("<BddI", native_voice.TAG_MIC_FRAME, 0, 1, 640) + bytes(640))
    session = NativeVoiceSession(transport=transport)
    monkeypatch.setattr(native_voice, "is_native_voice_supported", lambda: (True, "mock"))
    monkeypatch.setattr(native_voice, "NativeVoiceSession", lambda: session)
    monkeypatch.setattr(native_voice, "_run_probe", lambda mode: (0, b"stage=ready code=0" + _PROBE_FORMATS))
    assert cli.main(["--diagnose-native-audio"]) == int(bool(failure))
    output = capsys.readouterr().out
    assert output.index("probe=basic") < output.index("probe=vp") < output.index("probe=full")
    assert "unsafe detail" not in output
    if failure and failure.startswith("stage"):
        assert failure in output
    if not failure:
        assert "backend=voice_processing_io voice_processing=true" in output
    assert not session.active
    assert all(cmd[0] == TAG_QUIT for cmd in transport.stdin.commands)


def test_single_fallback_candidate_allows_late_keyboard_confirmation():
    entered = False
    mic = DuplexMicrophone(None, None, lambda _: None, confirm=lambda: entered)
    coordinator = _FakeCoordinator()
    speech = float32_to_pcm16_bytes(_synth_voice(140, (470, 1270, 2480), 0.02, amp=0.35))
    with mic.speaking(coordinator):
        mic.playback_started(np.zeros(32000), 16000)
        for index in range(80):
            assert mic._detect_interruption(mic._playback_start + index * 0.02, speech) is None
        assert mic.candidates == mic.rejected == 1
        entered = True
        result = mic._detect_interruption(mic._playback_start + 1.6, speech)
        mic._cancel_complete.set()
        assert result is coordinator


def test_groq_not_found_uses_eligible_gemini_and_cools_down(monkeypatch, authorized_mock_inference):
    from friday import brain
    from friday.core.provider_selector import ProviderSelector

    class NotFoundError(Exception):
        pass

    authorized_mock_inference("groq", "gemini")
    requests = []

    def complete(**kwargs):
        requests.append(kwargs["model"])
        raise NotFoundError("private provider details")

    def post(*args, **kwargs):
        return SimpleNamespace(json=lambda: {"candidates": [{"content": {"parts": [{"text": "reply"}]}}]})

    monkeypatch.setenv("LLM_PROVIDER", "auto")
    monkeypatch.delenv("GROQ_MODEL", raising=False)
    monkeypatch.setattr(brain, "_selector", ProviderSelector())
    monkeypatch.setattr(brain, "_selector_client", None)
    monkeypatch.setattr(brain, "GROQ_API_KEY", None)
    monkeypatch.setattr(brain, "GEMINI_API_KEY", "synthetic")
    monkeypatch.setattr(brain, "cloud_fallback_allowed", lambda: True)
    monkeypatch.setattr(brain, "client", SimpleNamespace(chat=SimpleNamespace(
        completions=SimpleNamespace(create=complete))))
    monkeypatch.setattr(brain.requests, "post", post)
    for _ in range(2):
        assert list(brain._ask_cloud_stream("hello", "system")) == ["reply"]
        assert brain.get_last_llm_provider() == "gemini"
    assert requests == ["openai/gpt-oss-120b"]
    assert not brain._selector.health.is_available("groq")
    assert brain.get_last_llm_fallback_reason() == "groq:NotFoundError"
