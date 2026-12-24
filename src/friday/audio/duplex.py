"""Session-owned microphone capture and playback interruption for the CLI."""

import os
from collections import deque
from contextlib import contextmanager
from enum import Enum
from math import isfinite
from queue import Empty, Full, Queue
from threading import Event, Lock, Thread
from time import monotonic

import numpy as np

from friday.audio.acoustic import AcousticProcessor, resample_audio
from friday.audio.noise import FRAME_BYTES
from friday.audio.turn_interruption import TurnDetector


class VoiceState(str, Enum):
    LISTENING = "LISTENING"
    CAPTURING = "CAPTURING"
    TRANSCRIBING = "TRANSCRIBING"
    THINKING = "THINKING"
    SPEAKING = "SPEAKING"
    INTERRUPTION_CANDIDATE = "INTERRUPTION_CANDIDATE"
    INTERRUPTED = "INTERRUPTED"
    RECOVERING = "RECOVERING"
    STOPPED = "STOPPED"


class DuplexMicrophone:
    """Route one input stream to capture or a turn-scoped playback monitor."""

    def __init__(self, lifecycle, mic, emit, *, speaker_verifier=None, confirm=None, native_session=None):
        self._lifecycle = lifecycle
        self._mic = mic
        self._emit = emit
        self._speaker_verifier = speaker_verifier
        self._confirm = confirm
        self._last_candidate_log = -1.0
        self._debug = os.getenv("FRIDAY_DEBUG") == "1"
        self._native_session = native_session
        self._render = None
        self._cancel_complete = Event()
        self._cancel_complete.set()
        self._last_adc = None
        self._last_frame = 0.0
        self._handoff_start = 0.0
        self.turn = self.playback = 0
        self.state = VoiceState.STOPPED
        self.dropped_frames = 0
        self.stale = self.echoes = self.candidates = self.confirmed = self.rejected = 0
        self.age = 0.0
        self._frames = Queue(maxsize=12)  # 240 ms of 20 ms capture blocks
        self._dropped = Event()
        self._lock = Lock()
        self._ownership = Lock()
        self._closed = Event()
        self._capture = None
        self._worker = None
        self._sink = None
        self._coordinator = None
        self._thinking_event = None
        self._playing = False
        self._playback_start = 0.0
        self._hold_until = 0.0
        self._listen_epoch = 0.0
        self._candidate = deque(maxlen=40)  # up to 800 ms of near-end onset
        self._pending = deque(maxlen=800)  # 16 seconds at 20 ms per frame.
        self._pending_lost = False
        self._handoff = False
        self._detector = TurnDetector(echo_margin=0.0)
        self._acoustic = AcousticProcessor(sample_rate=16000, sensitivity=self._detector._sensitivity)

    @property
    def native_session(self):
        return self._native_session

    @property
    def native_aec_active(self) -> bool:
        return bool(
            self._native_session is not None
            and getattr(self._native_session, "voice_processing_active", False)
        )

    def _on_native_frame(self, pcm_bytes: bytes, adc_time: float, capture_age_s: float) -> None:
        if self._closed.is_set():
            return
        if not isfinite(adc_time) or not isfinite(capture_age_s) or capture_age_s < 0.0:
            self.stale += 1
            return
        if self._last_adc is not None:
            delta = adc_time - self._last_adc
            if delta <= 0:
                self.stale += 1
                return
            if delta > 0.030:
                self.dropped_frames += max(1, round(delta / 0.020) - 1)
                self._dropped.set()
        self._last_adc = adc_time
        if len(pcm_bytes) != FRAME_BYTES:
            self.dropped_frames += 1
            self._dropped.set()
            return
        timestamp = monotonic() - capture_age_s
        try:
            self._frames.put_nowait((timestamp, pcm_bytes))
        except Full:
            self.dropped_frames += 1
            self._dropped.set()

    def _callback(self, indata, frames, time_info, status):
        if getattr(status, "input_overflow", False):
            self.dropped_frames += 1
            self._dropped.set()
        if self._closed.is_set():
            return
        now = monotonic()
        # Convert PortAudio stream time by delta. Never mix absolute clock epochs.
        adc = getattr(time_info, "inputBufferAdcTime", None)
        current = getattr(time_info, "currentTime", None)
        if adc is not None and current is not None and (adc or current):
            if (not isfinite(adc) or not isfinite(current) or adc > current
                    or (self._last_adc is not None and adc <= self._last_adc)):
                self.stale += 1
                return
            self._last_adc = adc
            now -= current - adc
        try:
            self._frames.put_nowait((now, indata.tobytes()))
        except Full:
            self.dropped_frames += 1
            self._dropped.set()

    def start(self):
        with self._ownership:
            if self._closed.is_set():
                raise RuntimeError("Microphone session is closed")
            if self._capture is not None:
                return
            if self._native_session is not None:
                self._native_session.set_mic_callback(self._on_native_frame)
                self._stream = self._native_session
                self._capture = self._native_session
                self._worker = Thread(target=self._monitor, name="FridayDuplexMic")
                self._worker.start()
                self._emit("Microphone stream opened (native voice processing enabled, acoustic performance unverified)")
                return
            capture = self._lifecycle.capture(self._mic, self._callback)
            self._stream = capture.__enter__()
            self._capture = capture
            self._worker = Thread(target=self._monitor, name="FridayDuplexMic")
            self._worker.start()
            self._emit("Microphone stream opened")

    def check_stream(self):
        if getattr(self._stream, "active", True) is False or not self._worker.is_alive():
            self.transition(VoiceState.RECOVERING)
            raise OSError("Microphone stopped")

    def transition(self, state):
        previous = self.state
        self.state = VoiceState(state)
        if not self._debug and (self.state == VoiceState.INTERRUPTION_CANDIDATE
                               or (previous == VoiceState.INTERRUPTION_CANDIDATE and self.state == VoiceState.SPEAKING)):
            now = monotonic()
            if now - self._last_candidate_log < 1.0:
                return
            self._last_candidate_log = now
        self._emit(f"state={self.state.value} turn={self.turn} playback={self.playback} "
                   f"age_ms={self.age * 1000:.1f} depth={self._frames.qsize()} stale={self.stale} "
                   f"dropped_frames={self.dropped_frames} echo={self.echoes} candidates={self.candidates} confirmed={self.confirmed} "
                   f"rejected={self.rejected}")

    def close(self):
        with self._ownership:
            if self._capture is None:
                return
            self._closed.set()
            try:
                if self._native_session is not None and self._capture is self._native_session:
                    self._native_session.set_mic_callback(None)
                    self._native_session.close()
                else:
                    self._capture.__exit__(None, None, None)
            finally:
                if self._worker is not None and self._worker.ident is not None:
                    self._worker.join()
                self._capture = None
                self.discard_handoff()
                self._candidate.clear()
                while not self._frames.empty():
                    self._frames.get_nowait()
                self.transition(VoiceState.STOPPED)

    def discard_handoff(self):
        with self._lock:
            self._pending.clear()
            self._pending_lost = False
            self._handoff = False

    @contextmanager
    def listen(self, frames, overflow):
        """Hand off the complete interruption prefix before delivering live frames."""
        with self._lock:
            if self._sink is not None:
                raise RuntimeError("Microphone capture already has a listener")
            self.turn += 1
            self.transition(VoiceState.LISTENING)
            if self._handoff and (monotonic() - self._last_frame > 0.25 or monotonic() - self._handoff_start > 1.0):
                self._pending_lost = True
            interrupted = self._handoff and not self._pending_lost
            if self._pending_lost:
                overflow.set()
            elif self._handoff:
                for chunk in self._pending:
                    try:
                        frames.put_nowait(chunk)
                    except Full:
                        overflow.set()
                        interrupted = False
                        break
            else:
                # Drain stale queued frames so pre-turn audio cannot trigger repeated greetings.
                while True:
                    try:
                        self._frames.get_nowait()
                    except Empty:
                        break
                self._listen_epoch = monotonic()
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
    def thinking(self):
        """Keep one bounded interruption handoff while the model produces text."""
        interrupted = Event()
        with self._lock:
            if self._sink is not None or self._coordinator is not None or self._thinking_event is not None:
                raise RuntimeError("Microphone already belongs to an active turn stage")
            self._thinking_event = interrupted
            self._candidate.clear()
            self._detector = TurnDetector(echo_margin=0.0)
        try:
            yield interrupted
        finally:
            with self._lock:
                self._thinking_event = None
                self._candidate.clear()

    @contextmanager
    def speaking(self, coordinator):
        with self._lock:
            self._coordinator = coordinator
        try:
            yield
        finally:
            with self._lock:
                self._coordinator = None
                self._render = None
                self._acoustic.clear_playback_reference()
                if self._playing:
                    # Give the acoustic tail time to decay after natural completion.
                    self._hold_until = monotonic() + 0.15
                self._playing = False
                self._candidate.clear()
                self._detector = TurnDetector(echo_margin=0.0)
            self._cancel_complete.wait(timeout=1.0)

    def playback_started(self, samples, sample_rate):
        started = monotonic()
        waveform = np.asarray(samples).reshape(-1)
        if np.issubdtype(waveform.dtype, np.integer):
            waveform = waveform.astype(np.float32) / 32768.0
        else:
            waveform = waveform.astype(np.float32)
        with self._lock:
            if self._coordinator is not None and not self._handoff and not self._coordinator.cancelled:
                self.playback += 1
                self._playing = True
                self.transition(VoiceState.SPEAKING)
                self._hold_until = 0.0
                self._playback_start = started
                if self.native_aec_active:
                    render_start = getattr(self._native_session, "render_started_at", started)
                    if render_start is None or sample_rate <= 0 or not np.isfinite(waveform).all():
                        self._render = None
                        self._emit("Native render reference unavailable. Use Enter to interrupt.")
                    else:
                        self._playback_start = render_start
                        self._render = resample_audio(waveform, sample_rate, 16000)
                else:
                    self._acoustic.set_playback_reference(waveform, sample_rate, self._playback_start)
                self._candidate.clear()
                self._detector = TurnDetector(echo_margin=0.0)
                self._emit("Playback started")
                self._emit("Concurrent microphone monitoring active")

    def playback_finished(self):
        with self._lock:
            self._playing = False
            self._candidate.clear()
            if not self._handoff:
                self._hold_until = monotonic() + 0.15

    def _is_echo(self, timestamp, chunk):
        res = self._acoustic.process_frame(timestamp, chunk, playback_active=True)
        return res.is_echo and not res.double_talk

    def _monitor(self):
        while not self._closed.is_set():
            try:
                timestamp, chunk = self._frames.get(timeout=0.02)
            except Empty:
                continue
            cancellation = None
            with self._lock:
                self.age = monotonic() - timestamp
                if self.age > 0.25 or timestamp <= self._last_frame:
                    self.stale += 1
                    self._candidate.clear()
                    continue
                if timestamp - self._last_frame > 0.25:
                    self._candidate.clear()
                self._last_frame = timestamp
                dropped = self._dropped.is_set()
                if dropped:
                    self._dropped.clear()
                    self._candidate.clear()
                if self._handoff:
                    res = self._acoustic.process_frame(timestamp, chunk, playback_active=False)
                    out_chunk = res.cleaned_pcm16 if (res.is_echo and res.cleaned_pcm16) else chunk
                    self._pending_lost |= dropped or len(self._pending) == self._pending.maxlen
                    self._pending.append(out_chunk)
                elif self._playing and timestamp >= self._playback_start:
                    cancellation = self._detect_interruption(timestamp, chunk)
                elif timestamp >= self._hold_until:
                    if self._thinking_event is not None:
                        self._detect_interruption(timestamp, chunk, thinking=True)
                        if self._handoff:
                            self._thinking_event.set()
                            self._cancel_complete.set()
                    elif self._coordinator is not None and not self._playing:
                        cancellation = self._detect_interruption(timestamp, chunk, thinking=True)
                    elif self._sink and timestamp >= self._listen_epoch:
                        frames, overflow = self._sink
                        if dropped:
                            overflow.set()
                        res = self._acoustic.process_frame(timestamp, chunk, playback_active=False)
                        out_chunk = res.cleaned_pcm16 if (res.is_echo and res.cleaned_pcm16) else chunk
                        try:
                            frames.put_nowait(out_chunk)
                        except Full:
                            overflow.set()
            if cancellation is not None:
                try:
                    self._emit("Interruption detected")
                    started = monotonic()
                    cancellation.cancel()
                    self._emit(f"Cancellation latency {(monotonic() - started) * 1000:.1f} ms")
                    self._emit("Playback stop requested")
                except Exception:
                    self._emit("Playback cancellation failed")
                finally:
                    self._cancel_complete.set()

    def _render_match(self, timestamp, chunk):
        # Veto a nearly identical copy surviving VP, without fitting another
        # adaptive filter to the already processed near-end speech.
        offset = round((timestamp - self._playback_start) * 16000)
        reference = self._render[max(0, offset - 7200):offset + 2240]
        samples = np.frombuffer(chunk, dtype="<i2").astype(np.float32)
        n = samples.size
        if reference.size < n or not n:
            return False
        samples -= samples.mean()
        dots = np.correlate(reference, samples, mode="valid")
        sums = np.concatenate(([0.0], np.cumsum(reference * reference, dtype=np.float64)))
        power = (sums[n:] - sums[:-n]) * float(samples @ samples)
        return bool(np.any((power > 0) & (dots * dots > 0.90 ** 2 * power)))

    def _detect_interruption(self, timestamp, chunk, *, thinking=False):
        if (self._handoff or (not thinking and (not self._playing or timestamp < self._playback_start))
                or (self._native_session is not None and not self.native_aec_active)):
            self.stale += 1
            return None
        self._last_frame = timestamp
        if thinking or self.native_aec_active:
            # CoreAudio has processed this input against its render stream.
            # Check speech-band energy and veto a matching render residual
            # without applying a second echo cancellation filter.
            res = self._acoustic.process_frame(timestamp, chunk, playback_active=False)
            echo = not thinking and res.is_speech and self._render is not None and self._render_match(timestamp, chunk)
            self.echoes += int(echo)
            energy = res.speech_rms if res.is_speech and not echo else 0.0
            out_chunk = bytes(len(chunk)) if echo else chunk
        else:
            # Process through software AEC + Noise Suppression + Speech-Band VAD.
            res = self._acoustic.process_frame(timestamp, chunk, playback_active=True)
            echo = res.is_echo and not res.double_talk
            self.echoes += int(echo)
            # Shared harmonics can correlate even with a completely different voice.
            # A strong voiced residual may request manual confirmation, but cannot
            # independently authorize a cancellation.
            energy = res.speech_rms if res.is_speech and (not echo or self._confirm is not None) else 0.0
            out_chunk = res.cleaned_pcm16 if (res.is_echo and res.cleaned_pcm16) else chunk
        # Unverified render timing cannot authorize a spoken interruption.
        requires_confirmation = not thinking and (not self.native_aec_active or self._render is None)
        if requires_confirmation and self.native_aec_active and self._confirm is None:
            return None
        self._candidate.append((out_chunk, energy))
        min_frames = 8 if (self._speaker_verifier is not None and self._speaker_verifier.enabled and self._speaker_verifier.is_enrolled) else 6
        if len(self._candidate) < min_frames:
            return None
        recent = list(self._candidate)[-min_frames:]
        energies = sorted(e for _, e in recent)
        gate_energy = energies[1] if len(energies) >= 6 else energies[0]
        if (thinking or self.native_aec_active) and energy <= 0.0:
            gate_energy = 0.0
        event = self._detector.process_frame(
            gate_energy, timestamp * 1000,
            self_playback_active=not thinking,
        )
        if event == "speech_start":
            self.candidates += 1
            self.transition(VoiceState.INTERRUPTION_CANDIDATE)
        elif event != "speech_continue" or not requires_confirmation or self._confirm is None:
            return None

        # Poll for independent intent throughout one speech episode. Resetting
        # TurnDetector on rejection counted each 20 ms frame as a fresh start.
        if requires_confirmation and self._confirm is not None and not self._confirm():
            if event == "speech_start":
                self.rejected += 1
                self.transition(VoiceState.SPEAKING)
            return None

        # Optional owner-only speaker verification BEFORE playback cancellation.
        if self._speaker_verifier is not None and self._speaker_verifier.enabled:
            candidate_audio = b"".join(frame for frame, _ in recent)
            v_res = self._speaker_verifier.verify(candidate_audio, sample_rate=16000)
            if not v_res.accepted:
                self.rejected += 1
                self.transition(VoiceState.SPEAKING)
                self._emit("Speaker rejected before cancellation")
                self._candidate.clear()
                self._detector = TurnDetector(echo_margin=0.0)
                return None

        self.confirmed += 1
        self.transition(VoiceState.INTERRUPTED)
        self._handoff_start = monotonic()
        # Retain contiguous voiced onset before the confirmation window.
        prefix = list(self._candidate)[:-min_frames]
        first = len(prefix)
        while first and prefix[first - 1][1] > 0:
            first -= 1
        self._pending.extend(frame for frame, _ in prefix[first:] + recent)
        self._handoff = True
        self._playing = False
        self._cancel_complete.clear()
        return self._coordinator
