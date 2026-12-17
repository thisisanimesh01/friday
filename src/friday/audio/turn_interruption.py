"""Lightweight turn detection, echo rejection, and barge-in interruption controller."""

from __future__ import annotations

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
    ) -> None:
        self._speech_threshold = speech_threshold
        self._silence_ms = silence_ms
        self._echo_margin = echo_margin
        self._in_speech = False
        self._last_speech_ts = 0.0

    def process_frame(
        self,
        rms_energy: float,
        now_ms: float,
        *,
        self_playback_active: bool = False,
    ) -> str:
        """Return 'speech_start', 'speech_continue', 'turn_end', or 'idle'."""
        effective_threshold = self._speech_threshold + (self._echo_margin if self_playback_active else 0.0)
        if rms_energy >= effective_threshold:
            self._last_speech_ts = now_ms
            if not self._in_speech:
                self._in_speech = True
                return "speech_start"
            return "speech_continue"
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
