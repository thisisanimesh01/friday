"""Session-owned microphone capture and playback interruption for the CLI."""

from collections import deque
from contextlib import contextmanager
from queue import Empty, Full, Queue
from threading import Event, Lock, Thread
from time import monotonic

import numpy as np

from friday.audio.turn_interruption import TurnDetector
from friday.audio.vad import calculate_rms_and_peak


class DuplexMicrophone:
    """Route one input stream to capture or a turn-scoped playback monitor."""

    def __init__(self, lifecycle, mic, emit):
        self._lifecycle = lifecycle
        self._mic = mic
        self._emit = emit
        self._frames = Queue(maxsize=100)
        self._dropped = Event()
        self._lock = Lock()
        self._closed = Event()
        self._capture = None
        self._worker = None
        self._sink = None
        self._coordinator = None
        self._playing = False
        self._playback_start = 0.0
        self._reference = None
        self._cancel_complete = Event()
        self._cancel_complete.set()
        self._handoff = False
        self._hold_until = 0.0
        self._candidate = deque(maxlen=6)
        self._pending = deque(maxlen=800)  # 16 seconds at 20 ms per frame.
        self._pending_lost = False
        self._detector = TurnDetector()
        self._last_chunk = None

    def _callback(self, indata, frames, time_info, status):
        if getattr(status, "input_overflow", False):
            self._dropped.set()
        try:
            self._frames.put_nowait((monotonic(), indata.tobytes()))
        except Full:
            self._dropped.set()

    def start(self):
        if self._capture is not None:
            return
        capture = self._lifecycle.capture(self._mic, self._callback)
        capture.__enter__()
        self._capture = capture
        self._worker = Thread(target=self._monitor, name="FridayDuplexMic")
        self._worker.start()
        self._emit("Microphone stream opened")

    def close(self):
        if self._capture is None:
            return
        self._closed.set()
        try:
            self._capture.__exit__(None, None, None)
        finally:
            if self._worker is not None:
                self._worker.join()
            self._capture = None
            self._pending.clear()

    def discard_handoff(self):
        with self._lock:
            self._pending.clear()
            self._pending_lost = False
            self._handoff = False

    @contextmanager
    def listen(self, frames, overflow):
        """Hand off the complete interruption prefix before delivering live frames."""
        with self._lock:
            interrupted = self._handoff and not self._pending_lost
            if self._pending_lost:
                overflow.set()
            elif self._handoff:
                for chunk in self._pending:
                    frames.put_nowait(chunk)
            else:
                # Drain stale queued frames so pre-turn audio cannot trigger repeated greetings.
                while True:
                    try:
                        self._frames.get_nowait()
                    except Empty:
                        break
            self._pending.clear()
            self._pending_lost = False
            self._handoff = False
            self._sink = (frames, overflow)
        try:
            yield interrupted
        finally:
            with self._lock:
                self._sink = None

    @contextmanager
    def speaking(self, coordinator):
        with self._lock:
            self._coordinator = coordinator
        try:
            yield
        finally:
            with self._lock:
                self._coordinator = None
                self._reference = None
                if self._playing:
                    # Give the acoustic tail time to decay after natural completion.
                    self._hold_until = monotonic() + 0.15
                self._playing = False
                self._candidate.clear()
                self._detector = TurnDetector()
            self._cancel_complete.wait()

    def playback_started(self, samples, sample_rate):
        waveform = np.asarray(samples).reshape(-1)
        # Compare at 4 kHz to keep monitoring off the PortAudio callback and
        # bound work while searching plausible speaker-to-mic delays.
        if sample_rate % 4000 == 0:
            reference = waveform[::sample_rate // 4000].astype(float)
        else:
            positions = np.arange(0, waveform.size, sample_rate / 4000)
            reference = np.interp(positions, np.arange(waveform.size), waveform)
        with self._lock:
            if self._coordinator is not None and not self._handoff:
                self._playing = True
                self._hold_until = 0.0
                self._playback_start = monotonic()
                self._reference = reference
                self._candidate.clear()
                self._emit("Playback started")
                self._emit("Concurrent microphone monitoring active")

    def playback_finished(self):
        with self._lock:
            self._playing = False
            self._reference = None
            self._candidate.clear()
            if not self._handoff:
                self._hold_until = monotonic() + 0.15

    def _is_echo(self, timestamp, chunk):
        mic = np.frombuffer(chunk, dtype=np.int16)[::4].astype(float)
        mic -= mic.mean()
        mic_power = float(mic @ mic)
        if mic_power == 0 or self._reference is None:
            return False
        position = int((timestamp - self._playback_start) * 4000)
        window = self._reference[max(0, position - 1600):position + 400]
        if len(window) < len(mic):
            return False
        sums = np.convolve(window, np.ones_like(mic), mode="valid")
        energy = np.convolve(window * window, np.ones_like(mic), mode="valid")
        variance = np.maximum(energy - sums * sums / len(mic), 1e-9)
        similarity = np.abs(np.correlate(window, mic, mode="valid")) / np.sqrt(variance * mic_power)
        return bool(np.any(similarity >= 0.78))

    def _monitor(self):
        while not self._closed.is_set():
            try:
                timestamp, chunk = self._frames.get(timeout=0.02)
            except Empty:
                continue
            cancellation = None
            with self._lock:
                dropped = self._dropped.is_set()
                if dropped:
                    self._dropped.clear()
                    self._candidate.clear()
                if self._handoff:
                    self._pending_lost |= dropped or len(self._pending) == self._pending.maxlen
                    self._pending.append(chunk)
                elif self._playing and timestamp >= self._playback_start:
                    cancellation = self._detect_interruption(timestamp, chunk)
                elif self._sink and timestamp >= self._hold_until:
                    frames, overflow = self._sink
                    if dropped:
                        overflow.set()
                    try:
                        frames.put_nowait(chunk)
                    except Full:
                        overflow.set()
            if cancellation is not None:
                try:
                    self._emit("Interruption detected")
                    cancellation.cancel()
                    self._emit("Playback cancelled")
                except Exception:
                    self._emit("Playback cancellation failed")
                finally:
                    self._cancel_complete.set()

    def _detect_interruption(self, timestamp, chunk):
        # Six consecutive 20 ms frames above the adaptive playback echo margin.
        # This suppresses brief impulses, distant speech, and playback echo.
        rms, _, _ = calculate_rms_and_peak(chunk)
        if rms > self._detector.noise_floor * 1.5 and self._is_echo(timestamp, chunk):
            rms = 0.0
        self._candidate.append((chunk, rms))
        if len(self._candidate) != self._candidate.maxlen:
            return
        event = self._detector.process_frame(
            min(energy for _, energy in self._candidate), timestamp * 1000,
            self_playback_active=True,
        )
        if event != "speech_start":
            return
        self._pending.extend(frame for frame, _ in self._candidate)
        self._handoff = True
        self._playing = False
        self._cancel_complete.clear()
        return self._coordinator
