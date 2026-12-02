"""Local Speech-to-Text (STT) interface and Whisper engine integration.

Supports local transcription using whisper.cpp (CLI/dylib) or faster-whisper/whisper,
processing 16kHz mono PCM16 audio without cloud transmission.
"""

import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from typing import Optional

from friday.audio.processing import pcm16_to_wav_bytes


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
            if importlib.util.find_spec("whisper") is not None:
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
                model_ref = (
                    self.model_path
                    if (self.model_path and os.path.isdir(self.model_path))
                    else self.model_name
                )
                # Try offline local load first
                try:
                    self._faster_whisper_model = WhisperModel(
                        model_ref,
                        device="cpu",
                        compute_type="int8",
                        local_files_only=True,
                    )
                except Exception:
                    self._faster_whisper_model = WhisperModel(
                        model_ref,
                        device="cpu",
                        compute_type="int8",
                    )
        return self._faster_whisper_model

    def transcribe_pcm16(self, pcm_bytes: bytes, sample_rate: int = 16000) -> TranscriptionResult:
        """Transcribe raw 16kHz mono PCM16 bytes locally."""
        if not pcm_bytes:
            return TranscriptionResult(text="", language=self.language, duration_s=0.0)

        duration = len(pcm_bytes) / (sample_rate * 2)

        # 1. Try local whisper-cli binary if configured
        if self.binary_path and self.model_path and os.path.exists(self.model_path):
            return self._transcribe_subprocess(pcm_bytes, sample_rate, duration)

        # 2. Try faster-whisper (high-performance CTranslate2 local engine)
        try:
            import numpy as np

            model = self._get_faster_whisper_model()
            # Convert PCM16 bytes to normalized float32 numpy array
            audio_data = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32) / 32768.0

            kwargs = {"initial_prompt": "Friday"}
            if self.language and self.language != "auto":
                kwargs["language"] = self.language

            segments, info = model.transcribe(audio_data, **kwargs)
            text = " ".join(seg.text for seg in segments).strip()
            detected_lang = getattr(info, "language", self.language)
            return TranscriptionResult(
                text=text,
                language=detected_lang,
                duration_s=round(duration, 2),
            )
        except ImportError:
            pass
        except Exception:
            pass

        # 3. Try Python whisper package if installed
        try:
            import whisper

            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
                tmp_path = tmp.name
                wav_data = pcm16_to_wav_bytes(pcm_bytes, sample_rate=sample_rate)
                tmp.write(wav_data)

            try:
                model = whisper.load_model(self.model_name)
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
        except ImportError:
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
