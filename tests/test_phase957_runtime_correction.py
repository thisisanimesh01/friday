"""Phase 9.5.7 consolidated live runtime correction regression tests."""

from __future__ import annotations

import queue
import threading
import time
from contextlib import contextmanager
from unittest.mock import patch

import numpy as np

from friday.audio.duplex import DuplexMicrophone
from friday.audio.turn_interruption import TurnDetector
from friday.cognition.verification import public_request


def _pcm16_tone(freq_hz: float, amplitude: float, duration_ms: int = 20, sample_rate: int = 16000) -> bytes:
    n = int(sample_rate * duration_ms / 1000)
    t = np.arange(n, dtype=np.float64) / sample_rate
    samples = np.clip(amplitude * np.sin(2.0 * np.pi * freq_hz * t), -1.0, 1.0)
    return (samples * 32767.0).astype(np.int16).tobytes()


def _pcm16_noise(amplitude: float, duration_ms: int = 20, sample_rate: int = 16000, seed: int = 42) -> bytes:
    rng = np.random.default_rng(seed)
    n = int(sample_rate * duration_ms / 1000)
    samples = np.clip(rng.normal(0.0, amplitude, size=n), -1.0, 1.0)
    return (samples * 32767.0).astype(np.int16).tobytes()


class _FakeLifecycle:
    @contextmanager
    def capture(self, mic, callback):
        yield


class _FakeCoordinator:
    def __init__(self) -> None:
        self.cancelled = False
        self.cancel_ts = 0.0

    def cancel(self) -> None:
        self.cancelled = True
        self.cancel_ts = time.monotonic()


def test_turn_detector_adaptive_noise_floor_and_hysteresis() -> None:
    detector = TurnDetector(speech_threshold=0.02, silence_ms=200.0, echo_margin=0.05, min_speech_frames=3, hysteresis_ratio=0.7)
    # Quiet room / ordinary background noise adapts noise floor without triggering speech_start
    for i in range(10):
        assert detector.process_frame(0.01, i * 20.0, self_playback_active=False) == "idle"
    # Brief transient noise (1 frame) followed by quiet frame does not trigger speech_start
    assert detector.process_frame(0.25, 220.0, self_playback_active=False) == "idle"
    assert detector.process_frame(0.005, 230.0, self_playback_active=False) == "idle"
    # Sustained speech (3 frames) triggers speech_start
    assert detector.process_frame(0.15, 240.0, self_playback_active=False) == "idle"
    assert detector.process_frame(0.15, 260.0, self_playback_active=False) == "idle"
    assert detector.process_frame(0.15, 280.0, self_playback_active=False) == "speech_start"
    # Hysteresis keeps speech_continue active slightly below start threshold
    assert detector.process_frame(0.02, 300.0, self_playback_active=False) == "speech_continue"
    # Silence past silence_ms ends turn
    assert detector.process_frame(0.001, 520.0, self_playback_active=False) == "turn_end"


def test_duplex_mixed_audio_scenarios_and_stale_frame_rejection() -> None:
    events: list[str] = []
    mic = DuplexMicrophone(_FakeLifecycle(), None, events.append)
    # Stale frames queued before listen() should be drained when not handed off
    stale = _pcm16_tone(440.0, 0.4, 20)
    mic._frames.put_nowait((time.monotonic(), stale))

    frames: queue.Queue[bytes] = queue.Queue()
    overflow = threading.Event()
    with mic.listen(frames, overflow) as interrupted:
        assert not interrupted
        assert frames.empty()

    # Duplicate non-silent frames should be deduplicated
    coord = _FakeCoordinator()
    playback_samples = (0.3 * np.sin(2.0 * np.pi * 300.0 * np.arange(16000) / 16000) * 32767.0).astype(np.int16)
    with mic.speaking(coord):
        mic.playback_started(playback_samples, 16000)
        # 1. Playback echo (aligned with playback_samples) should NOT cancel
        t0 = mic._playback_start
        for i in range(6):
            echo_chunk = playback_samples[i * 320 : (i + 1) * 320].tobytes()
            assert mic._detect_interruption(t0 + i * 0.02, echo_chunk) is None
        assert not coord.cancelled

        # 2. Distant low-confidence background conversation should NOT cancel
        for i in range(6):
            distant = _pcm16_noise(0.015, 20, seed=100 + i)
            assert mic._detect_interruption(t0 + 0.2 + i * 0.02, distant) is None
        assert not coord.cancelled

        # 3. Brief transient noise (single spike) should NOT cancel
        assert mic._detect_interruption(t0 + 0.4, _pcm16_tone(1000.0, 0.8, 20)) is None
        assert not coord.cancelled

        # 4. Genuine near-field user interruption (6 sustained frames) SHOULD cancel
        result = None
        for i in range(6):
            near_speech = _pcm16_tone(220.0 + i * 10, 0.5, 20)
            res = mic._detect_interruption(t0 + 0.5 + i * 0.02, near_speech)
            if res is not None:
                result = res
        assert result is coord
        mic._cancel_complete.set()


def test_typo_tolerant_news_routing() -> None:
    assert public_request("latet AI news") == "latest news about ai"
    assert public_request("latst tech newz") == "latest news about tech"


def test_ask_friday_prefers_cloud_in_online_mode() -> None:
    from friday import brain

    with (
        patch("friday.runtime_mode.get_mode", return_value="online"),
        patch("friday.runtime_mode.cloud_fallback_allowed", return_value=True),
        patch("friday.brain._ask_cloud_stream", return_value=iter(["Cloud reply."])) as mock_cloud,
        patch("friday.brain.post_to_local_ollama") as mock_ollama,
    ):
        reply = brain.ask_friday("Hello Friday")
        assert reply == "Cloud reply."
        mock_cloud.assert_called_once()
        mock_ollama.assert_not_called()
