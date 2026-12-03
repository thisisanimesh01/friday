"""Local Speech-to-Text (STT) interface and Whisper engine integration.

Supports local transcription using whisper.cpp (CLI/dylib) or faster-whisper/whisper,
processing 16kHz mono PCM16 audio without cloud transmission.
"""

import logging
import os
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass
from typing import Optional

from friday.audio.processing import pcm16_to_wav_bytes
from friday.logger import get_logger

logger = get_logger("STT")


@dataclass(frozen=True)
class TranscriptionResult:
    text: str
    language: str
    duration_s: float
    confidence: float = 1.0
    error: Optional[str] = None


class WhisperEngine:
    """Lightweight, offline local speech recognition engine."""

    def __init__(
        self,
        model_name: str = "base",
        model_path: Optional[str] = None,
        language: str = "auto",
        binary_path: Optional[str] = None,
    ):
        self.model_name = model_name
        self.model_path = model_path or os.getenv("STT_MODEL_PATH")
        self.language = language or os.getenv("STT_LANGUAGE", "auto")
        self.binary_path = binary_path or os.getenv("STT_BINARY_PATH") or shutil.which("whisper-cli") or shutil.which("whisper")
        self._faster_whisper_model = None
        import threading
        self._model_lock = threading.Lock()

    def is_available(self) -> bool:
        """Return True if local speech recognition engine and model are available."""
        if self.binary_path and os.path.exists(self.binary_path):
            if self.model_path and os.path.exists(self.model_path):
                return True
        # Check for faster-whisper package
        try:
            import importlib.util
            if importlib.util.find_spec("faster_whisper") is not None:
                return True
        except Exception:
            pass
        # Check for Python whisper package as fallback
        try:
            import importlib.util
            if self.model_path and os.path.isfile(self.model_path) and importlib.util.find_spec("whisper") is not None:
                return True
        except Exception:
            pass
        return False

    def _get_faster_whisper_model(self):
        """Lazily load and reuse the faster-whisper model instance (thread-safe)."""
        if self._faster_whisper_model is not None:
            return self._faster_whisper_model
        with self._model_lock:
            if self._faster_whisper_model is None:
                from faster_whisper import WhisperModel

                try:
                    import ctranslate2

                    if os.getenv("FRIDAY_DEBUG") != "1":
                        ctranslate2.set_log_level(logging.ERROR)
                except (ImportError, AttributeError):
                    pass
                model_ref = (
                    self.model_path
                    if (self.model_path and os.path.isdir(self.model_path))
                    else self.model_name
                )
                self._faster_whisper_model = WhisperModel(
                    model_ref,
                    device="cpu",
                    compute_type="int8",
                    local_files_only=True,
                )
        return self._faster_whisper_model

    def prewarm(self) -> None:
        """Prime the local model without printing an exception from its worker thread."""
        started = time.perf_counter()
        try:
            self._get_faster_whisper_model()
        except Exception as exc:
            logger.debug("Whisper prewarm unavailable: %s", type(exc).__name__)
        else:
            logger.debug("Local Whisper initialized in %.3fs", time.perf_counter() - started)

    def transcribe_pcm16(self, pcm_bytes: bytes, sample_rate: int = 16000,
                         language_hint: str | None = None) -> TranscriptionResult:
        """Transcribe raw 16kHz mono PCM16 bytes locally.

        ``language_hint`` (e.g. 'hi' or 'en') biases detection without forcing it,
        so English / Hindi / Hinglish are handled naturally.
        """
        if not pcm_bytes or sample_rate <= 0:
            return TranscriptionResult(text="", language=self.language, duration_s=0.0)

        duration = len(pcm_bytes) / (sample_rate * 2)
        hint = (language_hint or self.language or "auto").strip() or "auto"

        # 1. Try local whisper-cli binary if configured
        if self.binary_path and self.model_path and os.path.exists(self.model_path):
            return self._transcribe_subprocess(pcm_bytes, sample_rate, duration)

        # 2. Try faster-whisper (high-performance CTranslate2 local engine)
        try:
            import numpy as np

            model = self._get_faster_whisper_model()
            # Convert PCM16 bytes to normalized float32 numpy array
            audio_data = np.frombuffer(pcm_bytes[:len(pcm_bytes) // 2 * 2], dtype="<i2").astype(np.float32) / 32768.0
            if sample_rate != 16000 and audio_data.size:
                output = np.arange(round(audio_data.size * 16000 / sample_rate)) * (sample_rate / 16000)
                audio_data = np.interp(output, np.arange(audio_data.size), audio_data).astype(np.float32)

            # Multilingual, low-drift configuration: transcribe (never translate),
            # do not condition on previous text (prevents English/Urdu drift on
            # Hinglish), and bias detection with a language-aware initial prompt.
            lang_word = {"hi": "Hindi", "en": "English"}.get(hint, "")
            prompt = "Friday. " + (f"{lang_word} conversation." if lang_word else "")
            kwargs = {
                "initial_prompt": prompt,
                "task": "transcribe",
                "condition_on_previous_text": False,
                "no_speech_threshold": 0.6,
                "log_prob_threshold": -1.0,
            }
            if hint and hint != "auto":
                kwargs["language"] = hint

            segments, info = model.transcribe(audio_data, **kwargs)
            seg_list = list(segments)
            text = " ".join(seg.text for seg in seg_list).strip()
            detected_lang = getattr(info, "language", hint)
            logprobs = [getattr(seg, "avg_logprob", 0.0) for seg in seg_list]
            confidence = 1.0
            if logprobs:
                import math
                confidence = max(0.0, min(1.0, math.exp(sum(logprobs) / len(logprobs))))
            error = "low_confidence" if (text and confidence < 0.5) else None
            return TranscriptionResult(
                text=text,
                language=detected_lang,
                duration_s=round(duration, 2),
                confidence=confidence,
                error=error,
            )
        except ImportError:
            pass
        except Exception:
            pass

        # 3. Try Python whisper package if installed
        try:
            if not self.model_path or not os.path.isfile(self.model_path):
                raise ImportError("No local Whisper checkpoint configured")
            import whisper

            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
                tmp_path = tmp.name
                wav_data = pcm16_to_wav_bytes(pcm_bytes, sample_rate=sample_rate)
                tmp.write(wav_data)

            try:
                model = whisper.load_model(self.model_path)
                kwargs = {}
                if self.language and self.language != "auto":
                    kwargs["language"] = self.language
                result = model.transcribe(tmp_path, **kwargs)
                return TranscriptionResult(
                    text=result.get("text", "").strip(),
                    language=result.get("language", self.language),
                    duration_s=round(duration, 2),
                )
            finally:
                if os.path.exists(tmp_path):
                    os.unlink(tmp_path)
        except (ImportError, RuntimeError, ValueError, OSError):
            pass

        # Engine not configured/available
        return TranscriptionResult(
            text="",
            language=self.language,
            duration_s=round(duration, 2),
            confidence=0.0,
            error="Local STT engine not configured. Install faster-whisper/whisper or configure STT_MODEL_PATH.",
        )

    def _transcribe_subprocess(self, pcm_bytes: bytes, sample_rate: int, duration: float) -> TranscriptionResult:
        """Execute local whisper-cli securely without shell interpolation."""
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
            tmp_path = tmp.name
            wav_data = pcm16_to_wav_bytes(pcm_bytes, sample_rate=sample_rate)
            tmp.write(wav_data)

        try:
            cmd = [
                str(self.binary_path),
                "-m", str(self.model_path),
                "-f", tmp_path,
                "--no-timestamps",
            ]
            if self.language and self.language != "auto":
                cmd.extend(["-l", self.language])

            res = subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=30)
            text = res.stdout.strip()
            return TranscriptionResult(
                text=text,
                language=self.language,
                duration_s=round(duration, 2),
            )
        except Exception:
            return TranscriptionResult(
                text="",
                language=self.language,
                duration_s=round(duration, 2),
                confidence=0.0,
            )
        finally:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)
