"""Voice Activity Detection (VAD) and speech endpoint detection module.

Provides lightweight energy/RMS and zero-crossing rate based speech detection,
with pluggable webrtcvad / silero-vad backend support when installed.
Processes 16kHz mono PCM16 audio in bounded in-memory frames.
"""

import os
import time
from dataclasses import dataclass
from typing import Optional

from friday.audio.processing import calculate_rms_and_peak


@dataclass(frozen=True)
class VADDecision:
    """Detection decision for an audio chunk."""
    is_speech: bool
    energy: float
    confidence: float
    timestamp: float


class VoiceActivityDetector:
    """Lightweight, offline voice activity detector."""

    def __init__(
        self,
        sensitivity: float = 0.5,
        engine: Optional[str] = None,
        min_speech_duration_ms: int = 250,
        speech_end_silence_ms: int = 800,
        *,
        quiet_room_adaptation: bool = False,
    ):
        self.sensitivity = float(sensitivity if sensitivity is not None else os.getenv("VAD_SENSITIVITY", "0.5"))
        self.engine = engine or os.getenv("VAD_ENGINE", "energy")
        self.min_speech_duration_ms = min_speech_duration_ms
        self.speech_end_silence_ms = speech_end_silence_ms
        self._noise_floor = 0.0
        self._quiet_room_adaptation = quiet_room_adaptation
        self._quiet_time_s = 0.0
        self._backend: Optional[object] = None
        self._init_backend()

    def _init_backend(self) -> None:
        """Initialize optional webrtcvad backend if available."""
        if self.engine in ("auto", "webrtcvad"):
            try:
                import webrtcvad  # type: ignore[import-untyped]
                # webrtcvad mode: 0 (least aggressive) to 3 (most aggressive)
                aggressiveness = int(min(3, max(0, int(self.sensitivity * 3))))
                self._backend = webrtcvad.Vad(aggressiveness)
                self.engine = "webrtcvad"
                return
            except ImportError:
                pass
        self.engine = "energy"

    def is_speech(self, pcm16_chunk: bytes, sample_rate: int = 16000) -> VADDecision:
        """Determine if a PCM16 chunk contains active human speech."""
        now = time.time()
        if not pcm16_chunk or len(pcm16_chunk) % 2 or sample_rate <= 0:
            return VADDecision(is_speech=False, energy=0.0, confidence=0.0, timestamp=now)

        # 1. Try webrtcvad if active
        if self.engine == "webrtcvad" and self._backend is not None:
            try:
                # webrtcvad requires 10, 20, or 30ms frame lengths
                # For 16kHz: 10ms = 160 samples (320 bytes), 20ms = 320 samples (640 bytes), 30ms = 480 samples (960 bytes)
                frame_len = len(pcm16_chunk)
                if frame_len in (320, 640, 960):
                    vad_result = self._backend.is_speech(pcm16_chunk, sample_rate)  # type: ignore[union-attr]
                    rms, _, _ = calculate_rms_and_peak(pcm16_chunk)
                    return VADDecision(
                        is_speech=bool(vad_result),
                        energy=rms,
                        confidence=0.9 if vad_result else 0.1,
                        timestamp=now,
                    )
            except Exception:
                pass

        # 2. Builtin Energy / Zero-Crossing VAD fallback
        rms, peak, clipped = calculate_rms_and_peak(pcm16_chunk)
        # Dynamic speech energy threshold scaled by sensitivity
        # High sensitivity (1.0) -> threshold 0.005; Low sensitivity (0.0) -> threshold 0.04
        threshold = 0.04 - (self.sensitivity * 0.035)
        if self._quiet_room_adaptation and self._quiet_time_s >= 0.25:
            threshold = min(threshold, 0.010)
        threshold = max(threshold, self._noise_floor * 2.5)
        speech_detected = rms >= threshold
        if not speech_detected:
            self._noise_floor += 0.04 * (rms - self._noise_floor)
            if self._quiet_room_adaptation:
                frame_s = len(pcm16_chunk) / (2 * sample_rate)
                if rms < 0.004:
                    self._quiet_time_s = min(0.25, self._quiet_time_s + frame_s)
                elif self._quiet_time_s < 0.25 or self._noise_floor > 0.007:
                    self._quiet_time_s = 0.0

        return VADDecision(
            is_speech=speech_detected,
            energy=rms,
            confidence=min(1.0, rms / max(0.0001, threshold)),
            timestamp=now,
        )


@dataclass(frozen=True)
class EndpointTiming:
    """Diagnostic timings for the last completed utterance."""

    elapsed_s: float
    speech_s: float
    trailing_silence_s: float


class SpeechEndpointDetector:
    """Tracks continuous speech state to detect natural utterance start and endpoints."""

    def __init__(
        self,
        vad: Optional[VoiceActivityDetector] = None,
        speech_end_silence_ms: int = 800,
        min_speech_duration_ms: int = 300,
        max_recording_s: float = 15.0,
        min_silence_floor_s: float = 0.85,
    ):
        self.vad = vad or VoiceActivityDetector()
        self.speech_end_silence_ms = speech_end_silence_ms
        self.min_speech_duration_ms = min_speech_duration_ms
        self.max_recording_s = max_recording_s
        self.min_silence_floor_s = min_silence_floor_s
        self.capture_delay_ms = 0

        self.speech_started: bool = False
        self._elapsed_s = 0.0
        self._speech_s = 0.0
        self._silence_s = 0.0
        self.endpoint_reason: str | None = None
        self.completed_timing: EndpointTiming | None = None

    def reset(self) -> None:
        """Reset speech tracking state."""
        self.endpoint_reason = None
        self.completed_timing = None
        self.speech_started = False
        self._elapsed_s = 0.0
        self._speech_s = 0.0
        self._silence_s = 0.0

    def process_chunk(self, chunk: bytes, sample_rate: int = 16000) -> tuple[bool, bool]:
        """Process an incoming audio chunk.

        Returns (speech_in_progress, speech_completed).
        """
        if not chunk or sample_rate <= 0:
            return self.speech_started, False
        frame_s = len(chunk) // 2 / sample_rate
        decision = self.vad.is_speech(chunk, sample_rate=sample_rate)
        if decision.is_speech:
            self.speech_started = True
            self._speech_s += frame_s
            self._silence_s = 0.0
        elif self.speech_started:
            self._silence_s += frame_s

        if not self.speech_started:
            return False, False

        self._elapsed_s += frame_s
        silence_limit_s = self.speech_end_silence_ms / 1000
        # Tolerate natural mid-utterance pauses: never collapse the trailing
        # silence window below the configured floor, so a brief pause to think
        # is not mistaken for the end of the utterance. Only the hard
        # max_recording limit forces a "limit" endpoint.
        if self._speech_s >= self.min_speech_duration_ms / 1000 and silence_limit_s > self.min_silence_floor_s:
            silence_limit_s = max(
                self.min_silence_floor_s, min(silence_limit_s, silence_limit_s * 0.7 + self._speech_s * 0.15)
            )
        # The capture DSP can delay both speech and the transition into silence.
        # Compensate after applying the adaptive silence policy.
        silence_limit_s = max(0, silence_limit_s - self.capture_delay_ms / 1000)
        if self._elapsed_s >= self.max_recording_s or self._silence_s >= silence_limit_s:
            completed = self._speech_s >= self.min_speech_duration_ms / 1000
            limit_reached = self._elapsed_s >= self.max_recording_s
            timing = EndpointTiming(self._elapsed_s, self._speech_s, self._silence_s)
            self.reset()
            self.completed_timing = timing
            self.endpoint_reason = "limit" if limit_reached else "silence"
            return False, completed
        return True, False
