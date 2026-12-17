"""End-to-end native real-time voice session wiring for FRIDAY v1.0."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Iterable

from friday import llm_router
from friday.audio.streaming_pipeline import BoundedAudioQueue, NativeStreamingSpeechPipeline
from friday.audio.turn_interruption import InterruptionController, TurnDetector
from friday.core.runtime_profile import VoiceProfile


@dataclass(frozen=True)
class SessionTurnResult:
    """Result of one end-to-end real-time voice turn."""

    turn_id: int
    ok: bool
    provider: str
    text: str
    audio_chunks: int
    first_audio_ms: float
    cancelled: bool = False


class RealtimeVoiceSession:
    """Wires TurnDetector, InterruptionController, llm_router, and NativeStreamingSpeechPipeline.

    Note: Uses energy-based RMS VAD with an echo margin rather than full acoustic echo cancellation (AEC).
    """

    def __init__(
        self,
        synthesizer: Callable[[str, VoiceProfile], bytes],
        stop_playback: Callable[[], None] | None = None,
    ) -> None:
        self.queue = BoundedAudioQueue(max_size=16)
        self.vad = TurnDetector()
        self.interruption = InterruptionController(queue=self.queue, stop_playback=stop_playback)
        self.pipeline = NativeStreamingSpeechPipeline(synthesizer=synthesizer, queue=self.queue)
        self._turn_counter = 0

    def handle_utterance(
        self,
        transcript: str,
        *,
        preferred_provider: str | None = None,
    ) -> SessionTurnResult:
        self._turn_counter += 1
        turn_id = self._turn_counter
        token = self.interruption.register_turn(turn_id)
        ok, text, provider = llm_router.generate_with_provider(
            transcript,
            preferred_provider=preferred_provider,
        )
        if not ok or token.cancelled:
            return SessionTurnResult(turn_id, False, provider, text, 0, 0.0, cancelled=token.cancelled)
        chunks, first_ms = self.pipeline.process_stream(turn_id, [text])
        return SessionTurnResult(turn_id, True, provider, text, chunks, first_ms, cancelled=token.cancelled)

    def barge_in(self) -> float:
        """Interrupt the active turn and return synthetic stop latency in ms."""
        if self._turn_counter == 0:
            return 0.0
        return self.interruption.interrupt(self._turn_counter)

    def monitor_playback(self, mic_frames: Iterable[tuple[float, float]]) -> bool:
        """Monitor concurrent microphone frames during active playback; return True if interrupted."""
        for rms_energy, now_ms in mic_frames:
            event = self.vad.process_frame(rms_energy, now_ms, self_playback_active=True)
            if event == "speech_start":
                self.barge_in()
                return True
        return False

    def close(self) -> None:
        if self._turn_counter > 0:
            self.interruption.interrupt(self._turn_counter)
