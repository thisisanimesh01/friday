"""Wake-word detection module for FRIDAY.

Provides pluggable local keyword detection for 'Hey Friday', supporting
openWakeWord with explicitly provisioned local ONNX assets.
Standby audio is processed in bounded in-memory frames and never written to disk.
"""

import enum
import importlib.util
import logging
import os
import time
from dataclasses import dataclass
from math import isfinite
from pathlib import Path
from typing import Callable, Optional

logger = logging.getLogger(__name__)


class ListenerState(enum.Enum):
    """Lifecycle states for the wake-word listener."""
    DISABLED = "disabled"
    INITIALIZING = "initializing"
    STANDBY = "standby"
    WAKE_WORD_DETECTED = "wake_word_detected"
    RECORDING_COMMAND = "recording_command"
    TRANSCRIBING = "transcribing"
    PROCESSING = "processing"
    ERROR = "error"
    STOPPING = "stopping"


@dataclass(frozen=True)
class WakeWordEvent:
    """Detection event emitted when the wake phrase is recognized."""
    phrase: str
    confidence: float
    timestamp: float
    engine: str


class WakeWordEngine:
    """Pluggable, local, zero-cloud wake-word detection engine."""

    def __init__(
        self,
        phrase: str = "Hey Friday",
        sensitivity: float = 0.5,
        cooldown: float = 2.0,
        model_path: Optional[str] = None,
        engine_type: Optional[str] = None,
    ):
        self.phrase = phrase or os.getenv("WAKE_WORD_PHRASE", "Hey Friday")
        self.sensitivity = float(sensitivity if sensitivity is not None else os.getenv("WAKE_WORD_SENSITIVITY", "0.5"))
        self.cooldown = float(cooldown if cooldown is not None else os.getenv("WAKE_WORD_COOLDOWN", "2.0"))
        self.model_path = model_path or os.getenv("WAKE_WORD_MODEL_PATH")
        self.engine_type = engine_type or os.getenv("WAKE_WORD_ENGINE", "auto")
        self._last_detection_time: float = 0.0
        self._backend: Optional[object] = None
        self._init_backend()

    def _init_backend(self) -> None:
        """Attempt to initialize the chosen or available local backend."""
        requested_engine = self.engine_type
        self.engine_type = "builtin"
        if requested_engine not in ("auto", "openwakeword") or not self.model_path:
            return
        try:
            from friday.security.privacy_guard import PrivacyViolationError, validate_workspace_path

            try:
                model = validate_workspace_path(self.model_path)
            except (PrivacyViolationError, ValueError):
                return
            if model.suffix != ".onnx" or not model.is_file():
                return
            spec = importlib.util.find_spec("openwakeword")
            if spec is None or not spec.origin:
                return
            resources = Path(spec.origin).parent / "resources" / "models"
            mel = resources / "melspectrogram.onnx"
            embedding = resources / "embedding_model.onnx"
            if not mel.is_file() or not embedding.is_file():
                return
            from openwakeword.model import Model  # type: ignore[import-untyped]

            self._backend = Model(
                wakeword_models=[str(model)],
                inference_framework="onnx",
                melspec_model_path=str(mel),
                embedding_model_path=str(embedding),
            )
            self.engine_type = "openwakeword"
        except Exception as exc:
            logger.debug("Local wake-word initialization failed (%s)", type(exc).__name__)

    def supports_live_detection(self) -> bool:
        """Report a real backend separately from the synthetic detector."""
        return self.engine_type == "openwakeword" and self._backend is not None

    def diagnostic_message(self) -> str:
        if self.supports_live_detection():
            return f"Wake-Word Engine: Available (Backend: {self.engine_type})"
        return (
            "Wake-word detection requires an installed openWakeWord backend with local ONNX assets and an "
            "existing Friday keyword model under the FRIDAY workspace. "
            "Set WAKE_WORD_MODEL_PATH or start FRIDAY in keyboard mode."
        )

    def is_available(self) -> bool:
        """The builtin engine is available for deterministic simulation only."""
        return self.supports_live_detection() or self.engine_type == "builtin"

    def process_frame(self, pcm16_chunk: bytes, sample_rate: int = 16000) -> Optional[WakeWordEvent]:
        """Score exactly 80 ms of 16 kHz mono PCM16 using local assets."""
        if sample_rate != 16000 or len(pcm16_chunk) != 2560 or not self.supports_live_detection():
            return None
        try:
            import numpy as np

            predictions = self._backend.predict(np.frombuffer(pcm16_chunk, dtype="<i2"))
            now = time.monotonic()
            if self._last_detection_time and now - self._last_detection_time < self.cooldown:
                return None
            for score in predictions.values():
                score = float(score)
                if isfinite(score) and self.sensitivity <= score <= 1:
                    self._last_detection_time = now
                    return WakeWordEvent(self.phrase, score, now, self.engine_type)
        except Exception as exc:
            logger.debug("Local wake-word scoring failed (%s)", type(exc).__name__)
        return None

    def simulate_detection(self, confidence: float = 0.95) -> Optional[WakeWordEvent]:
        """Utility for testing and deterministic evaluation."""
        now = time.monotonic()
        if self._last_detection_time and now - self._last_detection_time < self.cooldown:
            return None
        self._last_detection_time = now
        return WakeWordEvent(
            phrase=self.phrase,
            confidence=confidence,
            timestamp=now,
            engine=self.engine_type,
        )

    def reset(self) -> None:
        """Reset internal detection state and cooldown timer."""
        self._last_detection_time = 0.0
        if callable(reset := getattr(self._backend, "reset", None)):
            reset()


class WakeWordListener:
    """Coordinates microphone capture, wake-word detection, and command handoff.

    Manages transitions across ListenerState and prevents audio stream conflicts.
    """

    def __init__(
        self,
        engine: Optional[WakeWordEngine] = None,
        on_wake: Optional[Callable[[WakeWordEvent], None]] = None,
        chime_enabled: bool = False,
    ):
        self.engine = engine or WakeWordEngine()
        self.on_wake = on_wake
        self.chime_enabled = chime_enabled or (os.getenv("WAKE_WORD_CHIME", "0") in ("1", "true", "yes"))
        self.state: ListenerState = ListenerState.DISABLED
        self._running: bool = False

    def start(self) -> None:
        """Start listening for the wake word."""
        self.state = ListenerState.INITIALIZING
        self._running = True
        self.state = ListenerState.STANDBY

    def stop(self) -> None:
        """Stop listening and cleanly release resources."""
        self.state = ListenerState.STOPPING
        self._running = False
        self.state = ListenerState.DISABLED

    def trigger_chime(self) -> None:
        """Trigger a lightweight terminal/audio feedback indicator if enabled."""
        if self.chime_enabled:
            # Emit ASCII bell without third-party audio dependencies
            print("\a", end="", flush=True)

    def handle_audio_frame(self, pcm_chunk: bytes) -> Optional[WakeWordEvent]:
        """Process incoming audio frame during STANDBY state."""
        if not self._running or self.state != ListenerState.STANDBY:
            return None

        event = self.engine.process_frame(pcm_chunk)
        if event is not None:
            self.state = ListenerState.WAKE_WORD_DETECTED
            self.trigger_chime()
            if self.on_wake:
                self.on_wake(event)
            return event
        return None
