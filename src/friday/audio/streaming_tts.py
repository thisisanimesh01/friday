"""Ordered streaming speech coordination for the Hannah-exclusive route.

Coordinates streaming text generation with PCM playback so that text and audio
advance together, without reviving any legacy synthesis engine or alternative
voice.

The coordinator is backend-agnostic: it drives the retained :class:`~friday.audio.tts.TTSEngine`
(Hannah) through ``synthesize_segment`` / ``play_segment`` when the engine
reports streaming audio support, and falls back to ``speak`` otherwise. No
Sarvam, Hinata, Libra, Kokoro, or native ``say`` path is referenced here.
"""

from __future__ import annotations

import logging
import queue
import threading
from collections.abc import Generator, Iterable
from time import monotonic
from typing import Optional

import numpy as np

from friday.audio.playback import PlaybackManager
from friday.audio.speech_segmenter import SpeechSegmenter
from friday.audio.tts import TTSEngine

logger = logging.getLogger(__name__)


_END_OF_STREAM = object()


class StreamingTTSCoordinator:
    """A bounded, single-response producer and ordered playback worker."""

    def __init__(
        self,
        tts_engine: Optional[TTSEngine] = None,
        playback_manager: Optional[PlaybackManager] = None,
        voice_profile: Optional[object] = None,
        min_segment_chars: int = 25,
        max_queue_size: Optional[int] = None,
        synthesis_workers: Optional[int] = None,
        on_stage=None,
    ):
        self.tts = tts_engine or TTSEngine()
        self.playback = playback_manager or PlaybackManager(tts_engine=self.tts)
        self.profile = voice_profile
        self._on_stage = on_stage
        self.segmenter = SpeechSegmenter(
            min_chars=min_segment_chars,
            first_min_chars=min(12, min_segment_chars),
        )
        self._cancelled = threading.Event()
        self._enqueue_lock = threading.Lock()
        self._input_done = threading.Event()
        self._synthesis_done = threading.Event()
        self._output_failed = threading.Event()
        self._output_error: Optional[str] = None
        self._active = threading.Lock()
        self._single_use = False
        self._worker_thread: Optional[threading.Thread] = None
        self._queue: queue.Queue = queue.Queue(maxsize=max(1, max_queue_size or 10))
        self._audio_queue: queue.Queue = queue.Queue(maxsize=2)
        self._speech_queue_peak = 0
        self._audio_queue_peak = 0
        self._recovery_count = 0
        self._drain_timed_out = False

    @property
    def streaming_metrics(self) -> dict:
        return {
            "Pending speech peak": self._speech_queue_peak,
            "Ordered audio slots peak": self._audio_queue_peak,
            "Synthesis workers": 1,
            "Speech recovery count": self._recovery_count,
        }

    def _stage(self, name: str) -> None:
        if self._on_stage is not None and not self.cancelled:
            self._on_stage(name)

    @property
    def output_failed(self) -> bool:
        return self._output_failed.is_set() and (self._drain_timed_out or not self._cancelled.is_set())

    @property
    def output_error(self) -> Optional[str]:
        return self._output_error

    @property
    def cancelled(self) -> bool:
        return self._cancelled.is_set()

    def cancel(self) -> None:
        """Discard pending speech and ask the backend to stop current playback."""
        with self._enqueue_lock:
            if self.cancelled:
                return
            self._cancelled.set()
        self.playback.stop()

    def _record_output_failure(self, reason: str) -> None:
        if not self._output_error:
            self._output_error = reason
        self._output_failed.set()

    def _enqueue(self, target: queue.Queue, item) -> None:
        while True:
            with self._enqueue_lock:
                if self.cancelled:
                    return
                try:
                    target.put_nowait(item)
                except queue.Full:
                    pass
                else:
                    if target is self._queue:
                        self._speech_queue_peak = max(self._speech_queue_peak, target.qsize())
                    elif target is self._audio_queue:
                        self._audio_queue_peak = max(self._audio_queue_peak, target.qsize())
                    return
            self._cancelled.wait(0.01)

    @staticmethod
    def _finish(target: queue.Queue, done: threading.Event) -> None:
        done.set()
        try:
            target.put_nowait(_END_OF_STREAM)
        except queue.Full:
            return

    def _items(self, source: queue.Queue, done: threading.Event):
        while not self._cancelled.is_set():
            if done.is_set() and source.empty():
                return
            try:
                item = source.get(timeout=0.05)
            except queue.Empty:
                continue
            try:
                if item is _END_OF_STREAM:
                    return
                if not self._cancelled.is_set():
                    yield item
            finally:
                source.task_done()

    def _synthesize_segment(self, segment: str):
        if not any(character.isalnum() for character in segment):
            return None
        try:
            samples = self.tts.synthesize_segment(segment)
        except Exception as exc:  # noqa: BLE001 - synthesis must fail soft
            logger.debug("Segment synthesis failed: %s", type(exc).__name__)
            self._recovery_count += 1
            return None
        if samples is None:
            return None
        try:
            arr = np.asarray(samples, dtype=np.float32)
        except Exception:
            return None
        if arr.size == 0 or not bool(np.isfinite(arr).all()) or not bool((np.abs(arr) > 1e-6).any()):
            return None
        return arr

    def _tts_worker(self, listener: Optional[object]) -> None:
        for segment, _rate in self._items(self._queue, self._input_done):
            try:
                if listener is not None:
                    success = self.playback.speak(segment, listener=listener)
                else:
                    success = self.tts.speak(segment)
                if success is False:
                    self._record_output_failure("segment playback failed")
            except Exception as exc:  # noqa: BLE001
                self._record_output_failure("playback exception: " + type(exc).__name__)
                logger.debug("Streaming speech playback failed.", exc_info=True)

    def _synthesize_worker(self) -> None:
        try:
            for segment, _rate in self._items(self._queue, self._input_done):
                samples = self._synthesize_segment(segment)
                if samples is not None:
                    self._enqueue(self._audio_queue, samples)
                elif any(character.isalnum() for character in segment):
                    self._record_output_failure("segment synthesis returned no audio")
        finally:
            self._finish(self._audio_queue, self._synthesis_done)

    def _play_audio_worker(self) -> None:
        first_played = False
        for samples in self._items(self._audio_queue, self._synthesis_done):
            try:
                if not first_played:
                    cb = getattr(self.tts, "on_audio_start", None)
                    if cb is not None:
                        cb()
                    first_played = True
                if self.tts.play_segment(samples, self._cancelled) is False:
                    self._record_output_failure("playback failed for audio segment")
            except Exception as exc:  # noqa: BLE001
                self._record_output_failure("playback exception: " + type(exc).__name__)
                logger.debug("Streaming speech playback failed.", exc_info=True)

    def _play_samples(self, samples) -> None:
        try:
            cb = getattr(self.tts, "on_audio_start", None)
            if cb is not None:
                cb()
            if self.tts.play_segment(samples, self._cancelled) is False:
                self._record_output_failure("playback failed for audio segment")
        except Exception as exc:  # noqa: BLE001
            self._record_output_failure("playback exception: " + type(exc).__name__)
            logger.debug("Streaming speech playback failed.", exc_info=True)

    def stream_and_speak_synchronized(
        self,
        token_stream: Iterable[str],
        explicit_style: str | None = None,
        *,
        interruptible: bool = False,
    ) -> Generator[str, None, None]:
        """Yield text gated on audible playback (streaming path when supported)."""
        if getattr(self.tts, "supports_stream_audio", lambda: False)() is not True:
            yield from self.stream_and_speak(token_stream, explicit_style=explicit_style)
            return

        source = iter(token_stream)
        if not self._active.acquire(blocking=False):
            raise RuntimeError("A speech response is already active.")
        if self._single_use:
            self._active.release()
            raise RuntimeError("An interruptible coordinator owns a single response.")
        self._cancelled.clear()
        self._single_use = interruptible
        self._input_done.clear()
        self._synthesis_done.clear()
        self._output_failed.clear()
        self._output_error = None
        self.segmenter.reset()

        segment_queue: queue.Queue = queue.Queue(maxsize=max(1, self._queue.maxsize))
        audio_queue: queue.Queue = queue.Queue(maxsize=2)
        raw_parts: list[str] = []
        finished = False
        producer_errors: list = []

        def producer() -> None:
            try:
                while not self.cancelled:
                    chunk = next(source, None)
                    if chunk is None or self.cancelled:
                        break
                    raw_parts.append(chunk)
                    for segment in self.segmenter.add_chunk(chunk):
                        self._enqueue(segment_queue, (segment, self._raw_len(raw_parts)))
                if not self._cancelled.is_set():
                    for segment in self.segmenter.flush():
                        self._enqueue(segment_queue, (segment, self._raw_len(raw_parts)))
            except BaseException as exc:
                producer_errors.append(exc)
            finally:
                try:
                    close = getattr(source, "close", None)
                    if interruptible and close is not None:
                        close()
                finally:
                    self._finish(segment_queue, self._input_done)

        def synthesizer() -> None:
            try:
                for segment, raw_len in self._items(segment_queue, self._input_done):
                    self._stage("First speech segment available")
                    samples = self._synthesize_segment(segment)
                    if samples is not None:
                        self._enqueue(audio_queue, (samples, raw_len))
                    elif any(character.isalnum() for character in segment):
                        self._record_output_failure("segment synthesis returned no audio")
            finally:
                self._finish(audio_queue, self._synthesis_done)

        workers = [
            threading.Thread(target=producer, daemon=True, name="StreamingTTSProducer"),
            threading.Thread(target=synthesizer, daemon=True, name="StreamingTTSSynthesis"),
        ]
        for worker in workers:
            worker.start()
        emitted = 0
        playback = None
        try:
            for samples, raw_len in self._items(audio_queue, self._synthesis_done):
                if self._cancelled.is_set():
                    break
                playback = threading.Thread(
                    target=self._play_samples, args=(samples,), daemon=True,
                    name="StreamingTTSPlayback",
                )
                playback.start()
                text = self._raw_text(raw_parts)[emitted:raw_len]
                emitted = raw_len
                if text:
                    yield text
                while playback.is_alive():
                    playback.join(timeout=0.05)
            if not self._cancelled.is_set():
                remaining = self._raw_text(raw_parts)[emitted:]
                if remaining:
                    yield remaining
            if producer_errors and not self._cancelled.is_set():
                raise producer_errors[0]
            finished = True
        finally:
            self._input_done.set()
            try:
                if (not finished or any(worker.is_alive() for worker in workers)) and not self.cancelled:
                    self.cancel()
                if playback is not None:
                    playback.join()
                for worker in workers:
                    if interruptible and self.cancelled:
                        continue
                    while worker.is_alive():
                        worker.join(timeout=0.05)
                for pending in (segment_queue, audio_queue):
                    while True:
                        try:
                            pending.get_nowait()
                        except queue.Empty:
                            break
                        pending.task_done()
                if not interruptible and not finished:
                    close = getattr(source, "close", None)
                    if close is not None:
                        close()
            finally:
                self._active.release()

    @staticmethod
    def _raw_len(parts: list[str]) -> int:
        return sum(len(part) for part in parts)

    @staticmethod
    def _raw_text(parts: list[str]) -> str:
        return "".join(parts)

    def stream_and_speak(
        self,
        token_stream: Iterable[str],
        listener: Optional[object] = None,
        explicit_style: str | None = None,
    ) -> Generator[str, None, None]:
        """Yield text as generated, preserving every segment unless cancelled."""
        source = iter(token_stream)
        if not self._active.acquire(blocking=False):
            raise RuntimeError("A speech response is already active.")
        if self._single_use:
            self._active.release()
            raise RuntimeError("An interruptible coordinator owns a single response.")
        self._cancelled.clear()
        self._input_done.clear()
        self._synthesis_done.clear()
        self._output_failed.clear()
        self._output_error = None
        self.segmenter.reset()
        self._speech_queue_peak = self._audio_queue_peak = self._recovery_count = 0
        self._drain_timed_out = False
        rate: Optional[int] = None
        finished = False
        workers = []
        try:
            use_stream = getattr(self.tts, "supports_stream_audio", lambda: False)() is True
            if listener is None and use_stream:
                self._worker_thread = threading.Thread(
                    target=self._play_audio_worker, daemon=True, name="StreamingTTSPlayback",
                )
                workers.append(self._worker_thread)
                workers.append(threading.Thread(
                    target=self._synthesize_worker, daemon=True, name="StreamingTTSSynthesis",
                ))
            else:
                self._worker_thread = threading.Thread(
                    target=self._tts_worker, args=(listener,), daemon=True, name="StreamingTTSWorker",
                )
                workers.append(self._worker_thread)
            for worker in workers:
                worker.start()
            for chunk in source:
                if self._cancelled.is_set():
                    break
                yield chunk
                for segment in self.segmenter.add_chunk(chunk):
                    self._stage("First speech segment available")
                    self._enqueue(self._queue, (segment, rate))
            if not self._cancelled.is_set():
                for segment in self.segmenter.flush():
                    self._stage("First speech segment available")
                    self._enqueue(self._queue, (segment, rate))
            finished = True
            self._finish(self._queue, self._input_done)
            deadline = monotonic() + 180
            for worker in workers:
                while worker.is_alive() and not self._cancelled.is_set():
                    if monotonic() >= deadline:
                        self._drain_timed_out = True
                        self._record_output_failure("speech drain timed out")
                        self.cancel()
                        break
                    worker.join(timeout=0.05)
        finally:
            self._input_done.set()
            try:
                if not finished or any(worker.is_alive() for worker in workers):
                    self.cancel()
                deadline = monotonic() + 2
                for worker in workers:
                    if worker.is_alive():
                        worker.join(timeout=max(0, deadline - monotonic()))
                if any(worker.is_alive() for worker in workers):
                    self._record_output_failure("speech worker did not stop before the cleanup deadline")
                for pending in (self._queue, self._audio_queue):
                    while True:
                        try:
                            pending.get_nowait()
                        except queue.Empty:
                            break
                        pending.task_done()
            finally:
                self._active.release()
