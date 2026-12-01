"""Streaming Text-to-Speech coordinator.

Consumes streaming text generators (e.g. from Ollama or brain.ask_friday_stream),
segments text at natural sentence boundaries, and synthesizes completed segments
progressively while applying context-aware expression tuning and half-duplex mic gating.
"""

import logging
import queue
import threading
from collections.abc import Generator, Iterable
from typing import Optional

from friday.audio.expression import ExpressionTuning, select_expression_for_context
from friday.audio.playback import PlaybackManager
from friday.audio.speech_segmenter import SpeechSegmenter
from friday.audio.tts import TTSEngine
from friday.audio.voice_profile import VoiceProfile, VoiceRegistry

logger = logging.getLogger(__name__)


class StreamingTTSCoordinator:
    """Coordinates incremental speech synthesis and concurrent ordered playback for streaming responses."""

    def __init__(
        self,
        playback_manager: Optional[PlaybackManager] = None,
        tts_engine: Optional[TTSEngine] = None,
        voice_profile: Optional[VoiceProfile] = None,
        min_segment_chars: int = 25,
        max_queue_size: int = 10,
    ):
        self.tts = tts_engine or TTSEngine()
        self.playback = playback_manager or PlaybackManager(tts_engine=self.tts)
        self.profile = voice_profile or VoiceRegistry().get_profile()
        self.segmenter = SpeechSegmenter(min_chars=min_segment_chars)

        self._cancelled: bool = False
        self._lock = threading.Lock()
        self._queue: queue.Queue = queue.Queue(maxsize=max_queue_size)
        self._worker_thread: Optional[threading.Thread] = None

    def cancel(self) -> None:
        """Immediately cancel active synthesis and playback."""
        with self._lock:
            self._cancelled = True
        # Drain queue
        while not self._queue.empty():
            try:
                self._queue.get_nowait()
                self._queue.task_done()
            except Exception:
                break
        self.playback.stop()
        self.segmenter.reset()

    def _tts_worker(self, listener: Optional[object] = None) -> None:
        """Background worker consuming completed segments and speaking them in strict FIFO order."""
        while True:
            try:
                item = self._queue.get()
            except Exception:
                break

            if item is None:  # Sentinel to terminate worker
                self._queue.task_done()
                break

            with self._lock:
                cancelled = self._cancelled

            if not cancelled:
                seg, rate = item
                try:
                    if listener and hasattr(listener, "mute"):
                        self.playback.speak(seg, listener=listener)
                    else:
                        self.tts.speak(seg, rate=rate)
                except Exception as e:
                    logger.debug("Async TTS playback error: %s", e)

            self._queue.task_done()

    def stream_and_speak(
        self,
        token_stream: Iterable[str],
        listener: Optional[object] = None,
        explicit_style: Optional[str] = None,
    ) -> Generator[str, None, None]:
        """Process streaming tokens: yields tokens immediately to caller while asynchronously speaking segments concurrently."""
        with self._lock:
            self._cancelled = False
        self.segmenter.reset()

        # Start background async TTS worker
        self._worker_thread = threading.Thread(
            target=self._tts_worker,
            args=(listener,),
            daemon=True,
            name="StreamingTTSWorker",
        )
        self._worker_thread.start()

        accumulated_text = ""
        expression: Optional[ExpressionTuning] = None

        try:
            for chunk in token_stream:
                with self._lock:
                    if self._cancelled:
                        break

                accumulated_text += chunk
                yield chunk

                # Lazy expression detection once sufficient context is available
                if expression is None and len(accumulated_text) >= 20:
                    expression = select_expression_for_context(
                        accumulated_text,
                        explicit_style=explicit_style,
                    )

                # Check for completed speakable segments
                new_segments = self.segmenter.add_chunk(chunk)
                for seg in new_segments:
                    with self._lock:
                        if self._cancelled:
                            break
                    effective_rate = int(self.profile.speech_rate * (expression.rate_multiplier if expression else 1.0))
                    try:
                        self._queue.put((seg, effective_rate), timeout=5.0)
                    except queue.Full:
                        logger.warning("TTS queue full; dropping segment to prevent unbounded memory growth")

            # Flush final remaining sentence segment
            final_segments = self.segmenter.flush()
            for seg in final_segments:
                with self._lock:
                    if self._cancelled:
                        break
                effective_rate = int(self.profile.speech_rate * (expression.rate_multiplier if expression else 1.0))
                try:
                    self._queue.put((seg, effective_rate), timeout=5.0)
                except queue.Full:
                    pass
        finally:
            # Signal worker termination and wait for playback to finish (bounded)
            try:
                self._queue.put(None, timeout=2.0)
            except queue.Full:
                pass
            if self._worker_thread and self._worker_thread.is_alive():
                self._worker_thread.join(timeout=15.0)
