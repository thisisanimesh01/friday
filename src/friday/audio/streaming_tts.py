"""Play completed response segments in order while text generation continues."""

import logging
import os
import queue
import threading
from collections.abc import Generator, Iterable
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from time import monotonic
from typing import Optional

import numpy as np

from friday.audio.expression import select_expression_for_context
from friday.audio.playback import PlaybackManager
from friday.audio.speech_segmenter import SpeechSegmenter
from friday.audio.tts import TTSEngine
from friday.audio.voice_profile import VoiceProfile, VoiceRegistry

logger = logging.getLogger(__name__)


def _exception_detail(exc: BaseException) -> str:
    """Compact, precise description of an exception for failure notes."""
    name = type(exc).__name__
    message = str(exc).strip()
    if not message:
        return name
    return f"{name}: {message}"


_END_OF_STREAM = object()


class StreamingTTSCoordinator:
    """A bounded, single-response producer and ordered playback worker."""

    def __init__(
        self,
        playback_manager: PlaybackManager | None = None,
        tts_engine: TTSEngine | None = None,
        voice_profile: VoiceProfile | None = None,
        min_segment_chars: int = 25,
        max_queue_size: int | None = None,
        synthesis_workers: int | None = None,
        on_stage=None,
    ):
        self.tts = tts_engine or TTSEngine()
        self.playback = playback_manager or PlaybackManager(tts_engine=self.tts)
        self.profile = voice_profile or VoiceRegistry().get_profile()
        simran = getattr(self.tts, "engine_type", None) == "sarvam"
        configured = os.getenv("FRIDAY_SARVAM_SYNTHESIS_WORKERS", "1")
        requested = synthesis_workers if synthesis_workers is not None else (2 if configured == "2" else 1)
        self._synthesis_workers = min(2, max(1, requested)) if simran else 1
        self._simran = simran
        self._on_stage = on_stage
        self.segmenter = SpeechSegmenter(
            min_chars=min_segment_chars,
            first_min_chars=12,
        )
        self._cancelled = threading.Event()
        self._enqueue_lock = threading.Lock()
        self._input_done = threading.Event()
        self._synthesis_done = threading.Event()
        self._output_failed = threading.Event()
        self._output_error: Optional[str] = None
        self._active = threading.Lock()
        self._single_use = False
        self._queue: queue.Queue[tuple[str, int | None]] = queue.Queue(maxsize=max(1, max_queue_size if max_queue_size is not None else (64 if simran else 10)))
        self._audio_queue: queue.Queue[np.ndarray] = queue.Queue(maxsize=2)
        self._worker_thread: threading.Thread | None = None
        self._speech_queue_peak = 0
        self._audio_queue_peak = 0
        self._recovery_count = 0
        self._drain_timed_out = False

    @property
    def streaming_metrics(self) -> dict[str, int]:
        return {
            "Pending speech peak": self._speech_queue_peak,
            "Ordered audio slots peak": self._audio_queue_peak,
            "Synthesis workers": self._synthesis_workers,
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
        """Precise reason recorded for the first output failure, if any."""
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
        """Record the first precise output-failure reason (idempotent)."""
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
        """Wake the single consumer without waiting for a free queue slot."""
        done.set()
        try:
            target.put_nowait(_END_OF_STREAM)
        except queue.Full:
            # The consumer already has work and will see done after draining.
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

    def _tts_worker(self, listener: object | None) -> None:
        for segment, rate in self._items(self._queue, self._input_done):
            try:
                if listener is not None:
                    success = self.playback.speak(segment, listener=listener, rate=rate)
                elif rate is None:
                    success = self.tts.speak(segment)
                else:
                    success = self.tts.speak(segment, rate=rate)
                if success is False:
                    self._record_output_failure(
                        "segment playback failed"
                    )
            except Exception as exc:
                self._record_output_failure(
                    "playback exception: " + _exception_detail(exc)
                )
                logger.debug("Streaming speech playback failed.", exc_info=True)

    def _synthesize_worker(self) -> None:
        try:
            for segment, _ in self._items(self._queue, self._input_done):
                samples = self._synthesize_segment(segment)
                if samples is not None:
                    self._enqueue(self._audio_queue, samples)
        finally:
            self._finish(self._audio_queue, self._synthesis_done)

    def _queue_simran_audio(self) -> None:
        # A single scheduler publishes futures in sequence order. The bounded
        # handoff also bounds submissions to the executor ahead of playback.
        executor = ThreadPoolExecutor(self._synthesis_workers, thread_name_prefix="FridaySimran")
        try:
            for sequence, (segment, _) in enumerate(self._items(self._queue, self._input_done)):
                future = executor.submit(self._synthesize_segment, segment)
                self._enqueue(self._audio_queue, (sequence, future))
        finally:
            executor.shutdown(wait=False, cancel_futures=self._cancelled.is_set())
            self._finish(self._audio_queue, self._synthesis_done)

    def _ordered_simran_audio(self):
        for _, future in self._items(self._audio_queue, self._synthesis_done):
            deadline = monotonic() + 15
            while not self._cancelled.is_set():
                try:
                    samples = future.result(timeout=0.05)
                    break
                except TimeoutError:
                    if monotonic() >= deadline:
                        future.cancel()
                        self._record_output_failure("speech synthesis timed out")
                        self._recovery_count += 1
                        samples = None
                        break
            else:
                return
            if samples is not None:
                yield samples

    def _play_simran_audio(self) -> None:
        try:
            audio = self._ordered_simran_audio()
            # Production opens a single audio stream per turn. The fallback is
            # for injected/test adapters that implement only segment playback.
            player = getattr(self.tts, "play_continuous_segments", None)
            if player is not None and hasattr(self.tts, "sarvam_engine"):
                if not player(audio, self._cancelled):
                    self._record_output_failure("streaming playback failed")
            else:
                for samples in audio:
                    self._play_samples(samples)
        except Exception as exc:
            self._record_output_failure("playback exception: " + type(exc).__name__)
        finally:
            # A terminal playback failure must not leave synthesis blocked on
            # its results queue. Drain results while text continues.
            for _, future in self._items(self._audio_queue, self._synthesis_done):
                future.cancel()

    @staticmethod
    def _is_valid_audio(samples: object) -> bool:
        if samples is None:
            return False
        try:
            if len(samples) == 0:  # type: ignore[arg-type]
                return False
        except TypeError:
            return False
        if isinstance(samples, np.ndarray):
            return bool(np.isfinite(samples).all() and np.any(np.abs(samples) > 1e-6))
        return True

    def _synthesize_segment(self, segment: str) -> np.ndarray | None:
        if not any(character.isalnum() for character in segment):
            return None
        last_error: str | None = None
        max_attempts = 1 if self._simran else 2
        for attempt in range(max_attempts):
            if self._cancelled.is_set():
                return None
            try:
                if attempt == 0:
                    self._stage("Synthesis started")
                samples = self.tts.synthesize_segment(segment)
            except Exception as exc:
                last_error = "synthesis exception: " + type(exc).__name__
                self._recovery_count += 1
                continue
            if samples is None or len(samples) == 0:
                last_error = "segment synthesis returned no audio"
                self._recovery_count += 1
                continue
            if not self._simran and not self._is_valid_audio(samples):
                last_error = "segment synthesis returned silent or non-finite audio"
                self._recovery_count += 1
                continue
            self._stage("First synthesized audio")
            return samples
        self._record_output_failure(last_error or "segment synthesis failed")
        return None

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
            except Exception as exc:
                self._record_output_failure(
                    "playback exception: " + _exception_detail(exc)
                )
                logger.debug("Streaming speech playback failed.", exc_info=True)

    def _play_samples(self, samples) -> None:
        try:
            self._stage("Output submission")
            cb = getattr(self.tts, "on_audio_start", None)
            if cb is not None:
                cb()
            if self.tts.play_segment(samples, self._cancelled) is False:
                self._record_output_failure("playback failed for audio segment")
        except Exception as exc:
            self._record_output_failure(
                "playback exception: " + _exception_detail(exc)
            )
            logger.debug("Streaming speech playback failed.", exc_info=True)

    def stream_and_speak_synchronized(
        self,
        token_stream: Iterable[str],
        explicit_style: str | None = None,
        *,
        interruptible: bool = False,
    ) -> Generator[str, None, None]:
        """Yield raw text *gated on audible playback* so text and speech advance together.

        The visible text for a segment is released only when that segment's audio
        begins playing, keeping first visible-to-audible skew small without
        delaying the audio itself. Falls back to :meth:`stream_and_speak` when the
        engine cannot overlap synthesis with playback (native / non-stream voice).
        """
        if not (isinstance(self.tts, TTSEngine) and self.tts.supports_stream_audio()):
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

        segment_queue: queue.Queue[tuple[str, int, int | None]] = queue.Queue(
            maxsize=max(1, self._queue.maxsize)
        )
        audio_queue: queue.Queue[tuple[object, int]] = queue.Queue(maxsize=2)
        raw_parts: list[str] = []
        rate: int | None = None
        style_probe = ""
        finished = False
        producer_errors: list[BaseException] = []

        def producer() -> None:
            nonlocal rate, style_probe
            try:
                while not self.cancelled:
                    chunk = next(source, None)
                    if chunk is None or self.cancelled:
                        break
                    raw_parts.append(chunk)
                    if self.profile.primary_voice != "hinata" and len(style_probe) < 20:
                        style_probe += chunk[: 20 - len(style_probe)]
                        if len(style_probe) >= 20:
                            expression = select_expression_for_context(
                                style_probe, explicit_style=explicit_style or getattr(self, "_explicit_style", None)
                            )
                            speed_ratio = max(0.85, min(1.15, float(getattr(self, "_explicit_speed_ratio", 1.0))))
                            rate = int(self.profile.speech_rate * expression.rate_multiplier * speed_ratio)
                    for segment in self.segmenter.add_chunk(chunk):
                        self._enqueue(segment_queue, (segment, self._raw_len(raw_parts), rate))
                if not self._cancelled.is_set():
                    for segment in self.segmenter.flush():
                        self._enqueue(segment_queue, (segment, self._raw_len(raw_parts), rate))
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
                for segment, raw_len, _ in self._items(segment_queue, self._input_done):
                    self._stage("First speech segment available")
                    samples = self._synthesize_segment(segment)
                    if samples is not None:
                        self._enqueue(audio_queue, (samples, raw_len))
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
                    # A provider blocked in I/O or ONNX may return only later.
                    # Its single-use coordinator keeps its cancellation and queues.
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
                if not interruptible and (not finished or self._cancelled.is_set()):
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
        listener: object | None = None,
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
        rate = None
        style_probe = ""
        finished = False
        workers = []
        try:
            if listener is None and isinstance(self.tts, TTSEngine) and self.tts.supports_stream_audio():
                self._worker_thread = threading.Thread(
                    target=self._play_simran_audio if self._simran else self._play_audio_worker,
                    daemon=True, name="StreamingTTSPlayback",
                )
                workers.append(threading.Thread(
                    target=self._queue_simran_audio if self._simran else self._synthesize_worker,
                    daemon=True, name="StreamingTTSSynthesis",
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
                if self.profile.primary_voice != "hinata" and len(style_probe) < 20:
                    style_probe += chunk[: 20 - len(style_probe)]
                    if len(style_probe) >= 20:
                        expression = select_expression_for_context(
                            style_probe, explicit_style=explicit_style or getattr(self, "_explicit_style", None)
                        )
                        speed_ratio = max(0.85, min(1.15, float(getattr(self, "_explicit_speed_ratio", 1.0))))
                        rate = int(self.profile.speech_rate * expression.rate_multiplier * speed_ratio)
                for segment in self.segmenter.add_chunk(chunk):
                    self._stage("First speech segment available")
                    self._enqueue(self._queue, (segment, rate))

            self._stage("Final text")
            if not self._cancelled.is_set():
                for segment in self.segmenter.flush():
                    self._stage("First speech segment available")
                    self._enqueue(self._queue, (segment, rate))
            finished = True
            self._finish(self._queue, self._input_done)
            # A long answer may take time to speak, but a stalled backend must
            # not hold the session indefinitely after the final text.
            deadline = monotonic() + 180
            for worker in workers:
                while worker.is_alive() and not self._cancelled.is_set():
                    if monotonic() >= deadline:
                        self._drain_timed_out = True
                        self._record_output_failure("speech drain timed out")
                        self.cancel()
                        break
                    worker.join(timeout=0.05)
            self._stage("Final audio")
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
                if not finished or self._cancelled.is_set():
                    close = getattr(source, "close", None)
                    if close is not None:
                        close()
            finally:
                self._active.release()
