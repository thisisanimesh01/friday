"""Single authoritative audio lifecycle for FRIDAY voice sessions.

This module owns the *state* of the audio pipeline and the *stream ownership* of
the microphone capture device. It does not replace the existing components
(``WhisperEngine``, ``StreamingTTSCoordinator``, ``PlaybackManager``); it
coordinates them so that capture and playback never conflict, streams are never
leaked, and transient CoreAudio/PortAudio errors are recovered with bounded
retries instead of silently abandoning microphone mode.

States:
    IDLE -> LISTENING -> TRANSCRIBING -> THINKING -> SPEAKING -> LISTENING ...
    any active state -> RECOVERING -> LISTENING (on transient device error)
    any state -> STOPPED (shutdown)
"""

import contextlib
import logging
import threading
import time
from enum import Enum
from typing import Callable, Iterator

logger = logging.getLogger(__name__)


class AudioState(str, Enum):
    """Lifecycle states for the authoritative audio pipeline."""

    IDLE = "idle"
    STANDBY = "standby"
    INTERRUPTED = "interrupted"
    LISTENING = "listening"
    TRANSCRIBING = "transcribing"
    THINKING = "thinking"
    SPEAKING = "speaking"
    RECOVERING = "recovering"
    STOPPED = "stopped"


# Allowed transitions. Any transition not listed is rejected (and logged) so an
# invalid ordering can never leave the pipeline in an inconsistent state.
_VALID_TRANSITIONS: dict[AudioState, frozenset[AudioState]] = {
    AudioState.IDLE: frozenset({AudioState.STANDBY, AudioState.LISTENING, AudioState.THINKING, AudioState.STOPPED}),
    AudioState.STANDBY: frozenset(
        {AudioState.LISTENING, AudioState.THINKING, AudioState.RECOVERING, AudioState.IDLE, AudioState.STOPPED}
    ),
    AudioState.INTERRUPTED: frozenset(
        {AudioState.LISTENING, AudioState.THINKING, AudioState.IDLE, AudioState.RECOVERING, AudioState.STOPPED}
    ),
    AudioState.LISTENING: frozenset(
        {AudioState.TRANSCRIBING, AudioState.RECOVERING, AudioState.STOPPED, AudioState.IDLE, AudioState.STANDBY}
    ),
    AudioState.TRANSCRIBING: frozenset(
        {AudioState.THINKING, AudioState.RECOVERING, AudioState.LISTENING, AudioState.STOPPED}
    ),
    AudioState.THINKING: frozenset(
        {AudioState.SPEAKING, AudioState.INTERRUPTED, AudioState.LISTENING, AudioState.RECOVERING, AudioState.STOPPED}
    ),
    AudioState.SPEAKING: frozenset(
        {AudioState.LISTENING, AudioState.INTERRUPTED, AudioState.RECOVERING, AudioState.STOPPED, AudioState.IDLE}
    ),
    AudioState.RECOVERING: frozenset(
        {AudioState.LISTENING, AudioState.STOPPED, AudioState.IDLE}
    ),
    AudioState.STOPPED: frozenset({AudioState.IDLE}),
}


class AudioLifecycle:
    """Coordinates audio state, stream ownership and bounded device recovery."""

    def __init__(
        self,
        *,
        max_recovery_attempts: int = 3,
        recovery_backoff_s: float = 0.2,
        samplerate: int = 16000,
        blocksize: int = 320,
        channels: int = 1,
        dtype: str = "int16",
    ):
        self.max_recovery_attempts = max(0, int(max_recovery_attempts))
        self.recovery_backoff_s = max(0.0, float(recovery_backoff_s))
        self.samplerate = samplerate
        self.blocksize = blocksize
        self.channels = channels
        self.dtype = dtype

        self._state = AudioState.IDLE
        self._lock = threading.Lock()
        self._capture_owner = threading.Lock()
        self._recovery_count = 0
        self._streams_opened = 0
        self._streams_closed = 0
        self._observers: list[Callable[[AudioState], None]] = []

    @property
    def state(self) -> AudioState:
        return self._state

    @property
    def recovery_count(self) -> int:
        return self._recovery_count

    @property
    def streams_opened(self) -> int:
        return self._streams_opened

    @property
    def streams_closed(self) -> int:
        return self._streams_closed

    def transition(self, new_state: AudioState) -> AudioState:
        """Move to ``new_state`` if the transition is valid; otherwise keep state."""
        with self._lock:
            current = self._state
            if new_state == current:
                return current
            allowed = _VALID_TRANSITIONS.get(current, frozenset())
            if new_state not in allowed:
                logger.debug(
                    "Rejected audio transition %s -> %s", current.value, new_state.value
                )
                return current
            self._state = new_state
            observers = list(self._observers)
        for observer in observers:
            try:
                observer(new_state)
            except Exception:  # observer failures never break the pipeline
                logger.debug("Audio state observer failed", exc_info=True)
        return new_state

    def add_observer(self, observer: Callable[[AudioState], None]) -> None:
        """Register a callback invoked whenever the lifecycle state changes."""
        with self._lock:
            if observer not in self._observers:
                self._observers.append(observer)

    def remove_observer(self, observer: Callable[[AudioState], None]) -> None:
        """Unregister a previously registered state observer."""
        with self._lock:
            if observer in self._observers:
                self._observers.remove(observer)

    def reset_recovery(self) -> None:
        """Clear the per-session recovery counter after a clean capture."""
        with self._lock:
            self._recovery_count = 0

    def _open_stream(self, mic, callback: Callable):
        """Open a sounddevice InputStream, retrying transient failures."""
        import sounddevice as sd  # local import: optional dependency

        last_error: Exception | None = None
        attempts = self.max_recovery_attempts + 1
        for attempt in range(attempts):
            stream = None
            try:
                stream = sd.InputStream(
                    samplerate=self.samplerate,
                    blocksize=self.blocksize,
                    channels=self.channels,
                    dtype=self.dtype,
                    device=getattr(mic, "index", None),
                    callback=callback,
                )
                stream.__enter__()
                with self._lock:
                    self._streams_opened += 1
                    self._recovery_count = 0
                return stream
            except Exception as exc:  # noqa: BLE001 - CoreAudio/PortAudio raise broadly
                last_error = exc
                if callable(close := getattr(stream, "close", None)):
                    try:
                        close()
                    except Exception:
                        logger.debug("Failed to release the partially opened input stream.", exc_info=True)
                with self._lock:
                    self._recovery_count += 1
                    self._state = AudioState.RECOVERING
                code = None
                if exc.args and isinstance(exc.args[0], int):
                    code = exc.args[0]
                elif isinstance(getattr(exc, "errno", None), int):
                    code = exc.errno
                logger.warning(
                    "Audio input open failed (attempt %d/%d): %s%s",
                    attempt + 1,
                    attempts,
                    type(exc).__name__,
                    f"(code={code})" if code is not None else "",
                    exc_info=True,
                )
                logger.debug("Audio input open error detail: %s", exc)
                if attempt < attempts - 1:
                    time.sleep(self.recovery_backoff_s * (attempt + 1))
        assert last_error is not None
        raise last_error

    @contextlib.contextmanager
    def capture(self, mic, callback: Callable) -> Iterator[object]:
        """Own the microphone stream for one utterance with guaranteed teardown."""
        if not self._capture_owner.acquire(blocking=False):
            raise RuntimeError("Audio input stream is already open")
        try:
            stream = self._open_stream(mic, callback)
            try:
                yield stream
            finally:
                try:
                    stream.__exit__(None, None, None)
                except Exception:  # noqa: BLE001 - teardown must never raise
                    logger.debug("Audio input close raised; ignoring.", exc_info=True)
                with self._lock:
                    self._streams_closed += 1
        finally:
            self._capture_owner.release()

    def stop(self) -> None:
        """Terminate the pipeline and release any logical ownership."""
        with self._lock:
            self._state = AudioState.STOPPED
