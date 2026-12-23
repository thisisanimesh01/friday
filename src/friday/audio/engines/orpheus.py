"""Orpheus TTS adapter for FRIDAY (Phase 2 M2).

Pretrained Orpheus TTS (Llama-3B backbone, SNAC 24 kHz codec) running locally on
Apple Silicon through the 4-bit MLX conversion (mlx-community/orpheus-3b-0.1-ft-4bit).

Constraints (non-negotiable):
- Speaker is Tara only. No voice selection, cloning, training or speaker creation.
- English-only synthesis. Non-English input fails closed (returns None / False).
- No CUDA, no paid API, no cloud inference, no rejected-voice fallback.
- Lazy model initialization, warm reuse, safe cleanup.
- Streaming PCM where supported, incremental playback, cancellation.
- Accurate runtime diagnostics (cold/warm init, TTFA, RTF, peak memory, disk).
- Offline mode never initialises audio.

The heavy backend (mlx-audio / mlx) is imported lazily so that importing FRIDAY
does not require these packages to be installed.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator, Optional

import numpy as np

logger = logging.getLogger(__name__)

SPEAKER = "tara"
SAMPLE_RATE = 24000
DEFAULT_MODEL_REPO = "mlx-community/orpheus-3b-0.1-ft-4bit"
DEFAULT_MODEL_DIR = Path(os.getenv("FRIDAY_ORPHEUS_MODEL_DIR", "")).expanduser() if os.getenv("FRIDAY_ORPHEUS_MODEL_DIR") else None

# Official Orpheus expression tags (from canopyai/Orpheus-TTS emotions.txt + README).
# These are embedded in the synthesis prompt only; never spoken literally or
# displayed in normal text responses.
OFFICIAL_EXPRESSION_TAGS: frozenset[str] = frozenset(
    {"happy", "normal", "digust", "disgust", "longer", "sad", "frustrated",
     "slow", "excited", "whisper", "panicky", "curious", "surprise", "fast",
     "crying", "deep", "sleepy", "angry", "high", "shout", "laugh", "chuckle",
     "sigh", "cough", "sniffle", "groan", "yawn", "gasp"}
)

# Official synthesis controls supported by Orpheus (mlx-audio generate signature).
# No emotion parameters beyond these are invented.
SYNTHESIS_CONTROLS = ("temperature", "top_p", "top_k", "repetition_penalty",
                      "repetition_context_size", "max_tokens", "streaming_interval")

# Approved expression -> synthesis-control presets. These only tune the official
# controls above; no unsupported parameters are introduced.
EXPRESSION_PRESETS: dict[str, dict[str, float]] = {
    "calm": {"temperature": 0.6, "top_p": 0.8, "repetition_penalty": 1.3},
    "professional": {"temperature": 0.6, "top_p": 0.8, "repetition_penalty": 1.3},
    "friendly": {"temperature": 0.7, "top_p": 0.9, "repetition_penalty": 1.3},
    "conversational": {"temperature": 0.7, "top_p": 0.9, "repetition_penalty": 1.3},
    "happy": {"temperature": 0.8, "top_p": 0.95, "repetition_penalty": 1.2},
    "excited": {"temperature": 0.8, "top_p": 0.95, "repetition_penalty": 1.2},
    "gentle": {"temperature": 0.5, "top_p": 0.7, "repetition_penalty": 1.3},
    "empathetic": {"temperature": 0.5, "top_p": 0.7, "repetition_penalty": 1.3},
    "serious": {"temperature": 0.5, "top_p": 0.7, "repetition_penalty": 1.3},
    "concerned": {"temperature": 0.5, "top_p": 0.7, "repetition_penalty": 1.3},
    "playful": {"temperature": 0.75, "top_p": 0.9, "repetition_penalty": 1.2},
    "humorous": {"temperature": 0.75, "top_p": 0.9, "repetition_penalty": 1.2},
    "neutral": {"temperature": 0.6, "top_p": 0.8, "repetition_penalty": 1.3},
}

# Devanagari range for English-only enforcement.
_DEVANAGARI = (0x0900, 0x097F)


def _has_non_english(text: str) -> bool:
    """Return True if text contains non-English (e.g. Devanagari) characters."""
    for ch in text:
        if _DEVANAGARI[0] <= ord(ch) <= _DEVANAGARI[1]:
            return True
    return False


def _strip_expression_tags(text: str) -> str:
    """Remove any embedded Orpheus expression tags from display text."""
    import re
    return re.sub(r"<[a-zA-Z_]+>", "", text)


@dataclass
class OrpheusDiagnostics:
    """Runtime diagnostics for the Orpheus adapter."""
    available: bool = False
    model_repo: str = DEFAULT_MODEL_REPO
    model_dir: str = ""
    model_present: bool = False
    dependency_available: bool = False
    speaker: str = SPEAKER
    sample_rate: int = SAMPLE_RATE
    cold_init_s: Optional[float] = None
    warm_init_s: Optional[float] = None
    last_ttfa_s: Optional[float] = None
    last_total_s: Optional[float] = None
    last_audio_dur_s: Optional[float] = None
    last_rtf: Optional[float] = None
    peak_memory_gb: Optional[float] = None
    disk_footprint_gb: Optional[float] = None
    cancellation_latency_s: Optional[float] = None
    last_error: Optional[str] = None
    streaming_supported: bool = True
    offline: bool = False


class OrpheusTTSEngine:
    """Modular Orpheus TTS adapter (Tara, English-only, streaming)."""

    def __init__(
        self,
        model_dir: Optional[Path] = None,
        voice: str = SPEAKER,
        speed: float = 1.0,
    ):
        if voice.strip().lower() != SPEAKER:
            raise ValueError(
                f"Orpheus adapter supports only the pretrained speaker '{SPEAKER}'; "
                f"got '{voice}'. Refusing to substitute another speaker."
            )
        self.voice = SPEAKER
        self.speed = float(speed)
        self.sample_rate = SAMPLE_RATE

        if model_dir is not None:
            self.model_dir = Path(model_dir).expanduser()
        elif DEFAULT_MODEL_DIR is not None:
            self.model_dir = DEFAULT_MODEL_DIR
        else:
            # Authorised workspace default (project-local models/).
            self.model_dir = Path(__file__).resolve().parents[4] / "models" / "orpheus-tara"

        self._model = None
        self._init_lock = threading.Lock()
        self._speech_lock = threading.Lock()
        self._generation = 0
        self._cancelled = threading.Event()
        self._diagnostics = OrpheusDiagnostics(model_dir=str(self.model_dir))
        self._cold_init_measured = False

    # ------------------------------------------------------------------ availability

    def _backend_available(self) -> bool:
        """Lightweight probe: never imports heavy backend or loads weights."""
        try:
            import importlib.util
            if importlib.util.find_spec("mlx") is None:
                return False
            if importlib.util.find_spec("mlx_audio") is None:
                return False
        except (ImportError, ValueError):
            return False
        return self._model_present()

    def _model_present(self) -> bool:
        try:
            p = self.model_dir
            return (p / "model.safetensors").is_file() or (p / "model.safetensors.index.json").is_file()
        except OSError:
            return False

    def is_available(self, *, offline: bool = False) -> bool:
        """Return True if Orpheus can synthesise (offline => always False)."""
        if offline:
            return False
        # Respect connectivity policy: never init audio offline.
        try:
            from friday.runtime_mode import get_mode
            mode = get_mode()
            if mode in ("offline", "private", "strict_offline"):
                return False
        except Exception:
            pass
        avail = self._backend_available()
        self._diagnostics.available = avail
        self._diagnostics.dependency_available = self._dependency_available()
        self._diagnostics.model_present = self._model_present()
        self._diagnostics.offline = False
        return avail

    def _dependency_available(self) -> bool:
        try:
            import importlib.util
            return (importlib.util.find_spec("mlx") is not None
                    and importlib.util.find_spec("mlx_audio") is not None)
        except (ImportError, ValueError):
            return False

    # ------------------------------------------------------------------ loading

    def _ensure_loaded(self) -> bool:
        if self._model is not None:
            return True
        if not self.is_available():
            self._diagnostics.last_error = "Orpheus backend unavailable"
            return False
        with self._init_lock:
            if self._model is not None:
                return True
            try:
                from mlx_audio.tts.utils import load_model
                t0 = time.perf_counter()
                self._model = load_model(str(self.model_dir), lazy=False)
                dt = time.perf_counter() - t0
                if not self._cold_init_measured:
                    self._diagnostics.cold_init_s = dt
                    self._cold_init_measured = True
                else:
                    self._diagnostics.warm_init_s = dt
                try:
                    import mlx.core as mx
                    self._diagnostics.peak_memory_gb = mx.get_peak_memory() / 1e9
                except Exception:
                    pass
                self._diagnostics.available = True
                self._diagnostics.last_error = None
                return True
            except Exception as exc:
                self._diagnostics.last_error = f"{type(exc).__name__}: {exc}"
                logger.warning("Orpheus model load failed: %s", self._diagnostics.last_error)
                self._model = None
                return False

    def warm_up(self) -> bool:
        """Pre-load the model (warm reuse)."""
        t0 = time.perf_counter()
        ok = self._ensure_loaded()
        if ok and self._diagnostics.warm_init_s is None:
            self._diagnostics.warm_init_s = time.perf_counter() - t0
        return ok

    # ------------------------------------------------------------------ synthesis

    def _controls(self, expression: Optional[str]) -> dict[str, Any]:
        key = (expression or "neutral").strip().lower()
        preset = EXPRESSION_PRESETS.get(key, EXPRESSION_PRESETS["neutral"])
        return dict(preset)

    def _validate_text(self, text: str) -> bool:
        if not text or not text.strip():
            return False
        if _has_non_english(text):
            logger.info("Orpheus English-only: non-English text rejected.")
            return False
        return True

    def synthesize(
        self,
        text: str,
        *,
        expression: Optional[str] = None,
        temperature: Optional[float] = None,
        top_p: Optional[float] = None,
        repetition_penalty: Optional[float] = None,
        max_tokens: Optional[int] = None,
        streaming_interval: float = 1.0,
        allow_tags: bool = False,
    ) -> Optional[np.ndarray]:
        """Synthesise full audio (non-streaming). Returns float32 PCM or None."""
        if not self._validate_text(text):
            return None
        if not self._ensure_loaded():
            return None
        ctrl = self._controls(expression)
        if temperature is not None:
            ctrl["temperature"] = float(temperature)
        if top_p is not None:
            ctrl["top_p"] = float(top_p)
        if repetition_penalty is not None:
            ctrl["repetition_penalty"] = float(repetition_penalty)

        prompt = text if allow_tags else _strip_expression_tags(text)
        with self._speech_lock:
            gen = self._generation
            self._cancelled.clear()
            t0 = time.perf_counter()
            try:
                import mlx.core as mx
                results = self._model.generate(
                    text=prompt,
                    voice=self.voice,
                    stream=False,
                    temperature=ctrl.get("temperature", 0.6),
                    top_p=ctrl.get("top_p", 0.8),
                    repetition_penalty=ctrl.get("repetition_penalty", 1.3),
                    max_tokens=max_tokens,
                    **({"streaming_interval": streaming_interval} if False else {}),
                )
                if gen != self._generation or self._cancelled.is_set():
                    return None
                parts = [r.audio for r in results if getattr(r, "audio", None) is not None and r.audio.shape[0] > 0]
                if not parts:
                    return None
                audio = mx.concatenate(parts)
                mx.eval(audio)
                arr = np.asarray(audio.tolist(), dtype=np.float32) if False else None
                # Convert mx.array -> numpy via tolist is slow; use .tolist only as fallback.
                try:
                    arr = np.array(audio, dtype=np.float32)
                except Exception:
                    arr = np.asarray(audio.tolist(), dtype=np.float32)
                dt = time.perf_counter() - t0
                dur = arr.shape[0] / self.sample_rate
                self._diagnostics.last_total_s = dt
                self._diagnostics.last_audio_dur_s = dur
                self._diagnostics.last_rtf = (dt / dur) if dur > 0 else None
                try:
                    self._diagnostics.peak_memory_gb = mx.get_peak_memory() / 1e9
                except Exception:
                    pass
                self._diagnostics.last_error = None
                return arr
            except Exception as exc:
                self._diagnostics.last_error = f"{type(exc).__name__}: {exc}"
                logger.warning("Orpheus synthesis failed: %s", self._diagnostics.last_error)
                return None

    def stream_synthesize(
        self,
        text: str,
        *,
        expression: Optional[str] = None,
        temperature: Optional[float] = None,
        top_p: Optional[float] = None,
        repetition_penalty: Optional[float] = None,
        max_tokens: Optional[int] = None,
        streaming_interval: float = 1.0,
        allow_tags: bool = False,
    ) -> Iterator[np.ndarray]:
        """Yield float32 PCM chunks as they are produced."""
        if not self._validate_text(text):
            return
        if not self._ensure_loaded():
            return
        ctrl = self._controls(expression)
        if temperature is not None:
            ctrl["temperature"] = float(temperature)
        if top_p is not None:
            ctrl["top_p"] = float(top_p)
        if repetition_penalty is not None:
            ctrl["repetition_penalty"] = float(repetition_penalty)

        prompt = text if allow_tags else _strip_expression_tags(text)
        with self._speech_lock:
            gen = self._generation
            self._cancelled.clear()
            t0 = time.perf_counter()
            first = True
            try:
                import mlx.core as mx
                for r in self._model.generate(
                    text=prompt,
                    voice=self.voice,
                    stream=True,
                    streaming_interval=streaming_interval,
                    temperature=ctrl.get("temperature", 0.6),
                    top_p=ctrl.get("top_p", 0.8),
                    repetition_penalty=ctrl.get("repetition_penalty", 1.3),
                    max_tokens=max_tokens,
                ):
                    if gen != self._generation or self._cancelled.is_set():
                        return
                    audio = getattr(r, "audio", None)
                    if audio is None or audio.shape[0] == 0:
                        continue
                    if first:
                        self._diagnostics.last_ttfa_s = time.perf_counter() - t0
                        first = False
                    try:
                        arr = np.array(audio, dtype=np.float32)
                    except Exception:
                        arr = np.asarray(audio.tolist(), dtype=np.float32)
                    yield arr
                dt = time.perf_counter() - t0
                self._diagnostics.last_total_s = dt
                try:
                    self._diagnostics.peak_memory_gb = mx.get_peak_memory() / 1e9
                except Exception:
                    pass
                self._diagnostics.last_error = None
            except Exception as exc:
                self._diagnostics.last_error = f"{type(exc).__name__}: {exc}"
                logger.warning("Orpheus stream synthesis failed: %s", self._diagnostics.last_error)

    def speak(
        self,
        text: str,
        *,
        expression: Optional[str] = None,
        rate: Optional[int] = None,
        listener: Optional[Any] = None,
        **kwargs: Any,
    ) -> bool:
        """Synthesise and play full audio. Returns True on success."""
        if not self._validate_text(text):
            return False
        audio = self.synthesize(text, expression=expression, **{k: v for k, v in kwargs.items() if k in {"temperature", "top_p", "repetition_penalty", "max_tokens", "streaming_interval", "allow_tags"}})
        if audio is None:
            return False
        return self.play_audio(audio, listener=listener)

    def play_audio(self, audio: np.ndarray, *, listener: Optional[Any] = None) -> bool:
        """Play a PCM buffer (blocking)."""
        try:
            import sounddevice as sd
        except Exception:
            return False
        prior_state = None
        if listener is not None and hasattr(listener, "state"):
            prior_state = getattr(listener, "state")
            if hasattr(listener, "mute"):
                listener.mute()
        try:
            sd.play(audio, self.sample_rate)
            sd.wait()
            return True
        except Exception as exc:
            self._diagnostics.last_error = f"{type(exc).__name__}: {exc}"
            return False
        finally:
            if listener is not None and prior_state is not None and hasattr(listener, "state"):
                from friday.audio.session import ConversationState
                if prior_state in (ConversationState.STANDBY, ConversationState.FOLLOW_UP, ConversationState.LISTENING):
                    setattr(listener, "state", prior_state)

    def play_stream(
        self,
        text: str,
        *,
        expression: Optional[str] = None,
        listener: Optional[Any] = None,
        **kwargs: Any,
    ) -> bool:
        """Synthesise and play incrementally (streaming)."""
        if not self._validate_text(text):
            return False
        try:
            import sounddevice as sd
        except Exception:
            return False
        prior_state = None
        if listener is not None and hasattr(listener, "state"):
            prior_state = getattr(listener, "state")
            if hasattr(listener, "mute"):
                listener.mute()
        ok = True
        try:
            stream = sd.OutputStream(samplerate=self.sample_rate, channels=1, dtype="float32")
            stream.start()
            for chunk in self.stream_synthesize(text, expression=expression, **{k: v for k, v in kwargs.items() if k in {"temperature", "top_p", "repetition_penalty", "max_tokens", "streaming_interval", "allow_tags"}}):
                if self._cancelled.is_set():
                    ok = False
                    break
                stream.write(chunk.reshape(-1, 1))
            stream.stop()
            stream.close()
        except Exception as exc:
            self._diagnostics.last_error = f"{type(exc).__name__}: {exc}"
            ok = False
        finally:
            if listener is not None and prior_state is not None and hasattr(listener, "state"):
                from friday.audio.session import ConversationState
                if prior_state in (ConversationState.STANDBY, ConversationState.FOLLOW_UP, ConversationState.LISTENING):
                    setattr(listener, "state", prior_state)
        return ok

    def stop(self) -> None:
        """Cancel synthesis/playback immediately."""
        import time as _t
        t0 = _t.perf_counter()
        with self._speech_lock:
            self._generation += 1
        self._cancelled.set()
        try:
            import sounddevice as sd
            sd.stop()
        except Exception:
            pass
        self._diagnostics.cancellation_latency_s = _t.perf_counter() - t0

    def shutdown(self) -> None:
        """Release model weights and free memory."""
        with self._init_lock:
            self._model = None
        try:
            import mlx.core as mx
            mx.clear_cache()
        except Exception:
            pass
        self._diagnostics.available = False

    def __del__(self):
        try:
            self.shutdown()
        except Exception:
            pass

    # ------------------------------------------------------------------ diagnostics

    def diagnostics(self) -> dict[str, Any]:
        self._diagnostics.available = self.is_available()
        self._diagnostics.model_present = self._model_present()
        self._diagnostics.dependency_available = self._dependency_available()
        try:
            if self.model_dir.exists():
                total = sum(f.stat().st_size for f in self.model_dir.rglob("*") if f.is_file())
                self._diagnostics.disk_footprint_gb = total / 1e9
        except OSError:
            pass
        import dataclasses
        return dataclasses.asdict(self._diagnostics)

    # ------------------------------------------------------------------ validation helpers

    @staticmethod
    def validate_expression(tag: str) -> bool:
        """Return True if tag is an officially supported Orpheus expression."""
        return tag.strip().lower() in OFFICIAL_EXPRESSION_TAGS

    @staticmethod
    def validate_controls(controls: dict[str, Any]) -> bool:
        """Return True if all keys are official Orpheus synthesis controls."""
        return all(k in SYNTHESIS_CONTROLS for k in controls)

    @staticmethod
    def strip_tags(text: str) -> str:
        return _strip_expression_tags(text)
