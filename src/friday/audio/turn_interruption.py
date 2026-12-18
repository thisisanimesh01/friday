"""Lightweight turn detection, echo rejection, and barge-in interruption controller."""

from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass
from typing import Callable

from friday.audio.streaming_pipeline import BoundedAudioQueue


@dataclass
class CancellationToken:
    """Thread-safe per-turn cancellation token."""

    turn_id: int
    _cancelled: bool = False

    def cancel(self) -> None:
        self._cancelled = True

    @property
    def cancelled(self) -> bool:
        return self._cancelled


class TurnDetector:
    """Lightweight VAD + turn-end silence detector with self-echo rejection."""

    def __init__(
        self,
        speech_threshold: float = 0.02,
        silence_ms: float = 650.0,
        echo_margin: float = 0.05,
        sensitivity: float | None = None,
        min_speech_frames: int = 1,
        hysteresis_ratio: float = 0.7,
    ) -> None:
        self._speech_threshold = speech_threshold
        self._silence_ms = silence_ms
        self._echo_margin = echo_margin
        raw_sens = (
            sensitivity
            if sensitivity is not None
            else float(os.getenv("FRIDAY_MIC_SENSITIVITY", os.getenv("VAD_SENSITIVITY", "0.5")))
        )
        self._sensitivity = max(0.0, min(1.0, float(raw_sens)))
        self._min_speech_frames = max(1, int(min_speech_frames))
        self._hysteresis_ratio = max(0.3, min(1.0, float(hysteresis_ratio)))
        self._noise_floor = 0.005
        self._speech_frames = 0
        self._in_speech = False
        self._last_speech_ts = 0.0

    @property
    def noise_floor(self) -> float:
        return self._noise_floor

    def _effective_threshold(self, *, self_playback_active: bool) -> float:
        # Scale base threshold by sensitivity: 1.0 -> 0.6x, 0.5 -> 1.0x, 0.0 -> 1.6x
        sens_scale = 1.6 - (self._sensitivity * 1.0)
        base = self._speech_threshold * sens_scale
        adaptive = max(base, self._noise_floor * 2.5)
        if self_playback_active:
            adaptive += self._echo_margin
        return adaptive

    def process_frame(
        self,
        rms_energy: float,
        now_ms: float,
        *,
        self_playback_active: bool = False,
    ) -> str:
        """Return 'speech_start', 'speech_continue', 'turn_end', or 'idle'."""
        start_threshold = self._effective_threshold(self_playback_active=self_playback_active)
        active_threshold = start_threshold * self._hysteresis_ratio if self._in_speech else start_threshold

        if rms_energy >= active_threshold:
            self._last_speech_ts = now_ms
            self._speech_frames += 1
            if not self._in_speech:
                if self._speech_frames >= self._min_speech_frames:
                    self._in_speech = True
                    return "speech_start"
                return "idle"
            return "speech_continue"

        self._speech_frames = 0
        if not self._in_speech and not self_playback_active and rms_energy > 0.0:
            # Update adaptive noise floor only on non-speech, non-echo frames.
            self._noise_floor = max(
                0.001,
                min(0.05, self._noise_floor + 0.05 * (rms_energy - self._noise_floor)),
            )
        if self._in_speech and (now_ms - self._last_speech_ts) >= self._silence_ms:
            self._in_speech = False
            return "turn_end"
        return "idle"


class InterruptionController:
    """Coordinates barge-in cancellation, playback stop, and queue cleanup."""

    def __init__(
        self,
        queue: BoundedAudioQueue,
        stop_playback: Callable[[], None] | None = None,
    ) -> None:
        self._queue = queue
        self._stop_playback = stop_playback or (lambda: None)
        self._lock = threading.Lock()
        self._tokens: dict[int, CancellationToken] = {}

    def register_turn(self, turn_id: int) -> CancellationToken:
        with self._lock:
            token = CancellationToken(turn_id=turn_id)
            self._tokens[turn_id] = token
            self._queue.start_turn(turn_id)
            return token

    def interrupt(self, turn_id: int) -> float:
        """Cancel turn_id, clear queued audio, stop playback, and return stop latency in ms."""
        t0 = time.perf_counter()
        with self._lock:
            token = self._tokens.get(turn_id)
            if token is not None:
                token.cancel()
            self._queue.cancel_turn(turn_id)
            self._stop_playback()
        return (time.perf_counter() - t0) * 1000.0
