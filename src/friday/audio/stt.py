"""Local Speech-to-Text (STT) interface and Whisper engine integration.

Supports local transcription using whisper.cpp (CLI/dylib) or faster-whisper/whisper,
processing 16kHz mono PCM16 audio without cloud transmission.
"""

import logging
import os
import re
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
    # Phase 4.4 additive fields (defaults preserve prior behaviour):
    raw_text: Optional[str] = None       # un-normalized recognition (privacy permitting)
    needs_clarification: bool = False    # low confidence / silence / ambiguous
    code_switched: bool = False          # intra-sentence language switch detected

    @property
    def is_empty(self) -> bool:
        return not (self.text or "").strip()


# Filler/hesitation tokens stripped only from the *normalized* display text;
# the raw recognition is always preserved separately.
_FILLERS = frozenset(
    {"um", "uh", "erm", "ah", "hmm", "matlab", "yaani", "yaan", "matlabki", "like", "you know"}
)


def normalize_transcript(raw: str) -> str:
    """Light, meaning-preserving normalization for display/routing.

    Collapses whitespace and drops leading filler/hesitation tokens. Technical
    terms, names, numbers and application names are preserved verbatim (no
    transliteration or substitution).
    """
    text = re.sub(r"\s+", " ", (raw or "")).strip()
    words = text.split(" ")
    while words and words[0].lower().strip(".,!?") in _FILLERS:
        words.pop(0)
    return " ".join(words).strip()


def is_safe_to_execute(result: TranscriptionResult) -> bool:
    """Return True only for confident, non-empty, non-clarification transcripts.

    Ambiguous or low-confidence recognition must never be silently converted into
    an executable command.
    """
    return bool(
        result.text
        and result.text.strip()
        and not result.needs_clarification
        and result.confidence >= 0.5
        and result.error is None
    )


class WhisperEngine:
    """Lightweight, offline local speech recognition engine."""

    # Decoding defaults (English path unchanged: no VAD, greedy).
    vad_filter: bool = False
    beam_size: int = 1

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
                "vad_filter": self.vad_filter,
                "beam_size": self.beam_size,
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


class SherpaSTTEngine:
    """Hindi/Indic speech recognition via sherpa-onnx (AI4Bharat IndicConformer).

    A single lightweight ONNX model (~190 MB int8, MIT source) runs fully offline
    on Apple Silicon with no Python-side model code. It emits Devanagari Hindi and
    is used as the **multilingual** STT engine; English sessions keep
    ``WhisperEngine`` (base) unchanged. Only one engine is created per session.

    Model files default to ``~/.cache/friday/models/indicconformer`` and can be
    overridden with ``FRIDAY_INDIC_MODEL_DIR``. The engine is lazy: nothing is
    loaded until the first transcription (or ``prewarm``).
    """

    DEFAULT_MODEL_DIR = os.path.expanduser(
        os.getenv("FRIDAY_INDIC_MODEL_DIR", "~/.cache/friday/models/indicconformer")
    )

    def __init__(self, model_dir: str | None = None, language: str = "hi"):
        self.model_dir = model_dir or self.DEFAULT_MODEL_DIR
        self.language = language
        self._recognizer = None
        import threading

        self._lock = threading.Lock()

    def _paths(self):
        return (
            os.path.join(self.model_dir, "model.int8.onnx"),
            os.path.join(self.model_dir, "tokens.txt"),
        )

    def is_available(self) -> bool:
        try:
            import importlib.util

            if importlib.util.find_spec("sherpa_onnx") is None:
                return False
        except Exception:
            return False
        model, tokens = self._paths()
        return os.path.isfile(model) and os.path.isfile(tokens)

    def _get_recognizer(self):
        if self._recognizer is not None:
            return self._recognizer
        with self._lock:
            if self._recognizer is None:
                import sherpa_onnx

                model, tokens = self._paths()
                self._recognizer = sherpa_onnx.OfflineRecognizer.from_nemo_ctc(
                    model=model, tokens=tokens, num_threads=2,
                    decoding_method="greedy_search",
                )
        return self._recognizer

    def prewarm(self) -> None:
        started = time.perf_counter()
        try:
            self._get_recognizer()
        except Exception as exc:  # noqa: BLE001 - prewarm must not raise
            logger.debug("Indic STT prewarm unavailable: %s", type(exc).__name__)
        else:
            logger.debug("Indic STT initialized in %.3fs", time.perf_counter() - started)

    def transcribe_pcm16(self, pcm_bytes: bytes, sample_rate: int = 16000,
                         language_hint: str | None = None) -> TranscriptionResult:
        if not pcm_bytes or sample_rate <= 0:
            return TranscriptionResult(text="", language=self.language, duration_s=0.0)
        duration = len(pcm_bytes) / (sample_rate * 2)
        try:
            import numpy as np

            recognizer = self._get_recognizer()
            audio = np.frombuffer(pcm_bytes[: len(pcm_bytes) // 2 * 2],
                                  dtype="<i2").astype(np.float32) / 32768.0
            if sample_rate != 16000 and audio.size:
                idx = np.arange(round(audio.size * 16000 / sample_rate)) * (sample_rate / 16000)
                audio = np.interp(idx, np.arange(audio.size), audio).astype(np.float32)
            stream = recognizer.create_stream()
            stream.accept_waveform(16000, audio)
            recognizer.decode_stream(stream)
            text = (stream.result.text or "").strip()
            return TranscriptionResult(
                text=text, language=self.language,
                duration_s=round(duration, 2),
                confidence=1.0 if text else 0.0,
                error="low_confidence" if (text and not text.strip()) else None,
            )
        except Exception as exc:  # noqa: BLE001 - STT must fail soft
            logger.debug("Indic STT failed: %s", type(exc).__name__)
            return TranscriptionResult(
                text="", language=self.language, duration_s=round(duration, 2),
                confidence=0.0,
            )


class MultilingualSTTEngine(WhisperEngine):
    """Multilingual, code-switch-aware STT (faster-whisper, auto language).

    Subclasses :class:`WhisperEngine` (so existing ``isinstance`` checks keep
    working) and adds Phase 4.4 behaviour: automatic language detection with
    intra-sentence code-switching (English / Hindi / Roman Hindi / Hinglish),
    raw-vs-normalized separation, confidence-aware ``needs_clarification``, and a
    silence/low-confidence hallucination guard. Runs fully offline on CPU int8.
    """

    # Accuracy-oriented decoding for multilingual/code-switch audio.
    vad_filter = True
    beam_size = 5
    # Context prompt helps disambiguate code-switched Hinglish without forcing a language.
    # "Friday." is the session prefix; adding genre tokens biases the decoder without
    # excluding any language. See: https://github.com/vadimkantorov/faster-whisper/discussions/341
    initial_prompt: str = "Friday. Hindi English conversation."

    def __init__(self, model_name: str = "small", language: str = "auto"):
        super().__init__(model_name=model_name, language=language)

    def transcribe_pcm16(self, pcm_bytes: bytes, sample_rate: int = 16000,
                         language_hint: str | None = None) -> TranscriptionResult:
        # Always use auto language detection to preserve code-switching.
        # The initial_prompt biases the decoder without forcing a single language.
        base = super().transcribe_pcm16(pcm_bytes, sample_rate, language_hint="auto")
        raw = base.text or ""
        normalized = normalize_transcript(raw)

        # Code-switch detection: Hinglish classification, or Devanagari + Latin in
        # one utterance (pure Hindi/English is not a switch).
        try:
            from friday.audio.voice_router import ResponseLanguage, classify_response

            has_dev = bool(re.search(r"[\u0900-\u097F]", raw))
            has_lat = bool(re.search(r"[A-Za-z]", raw))
            code_switched = bool(
                classify_response(raw) is ResponseLanguage.HINGLISH or (has_dev and has_lat)
            )
        except Exception:  # noqa: BLE001
            code_switched = False

        # Hallucination / silence guard: blank text on empty or very low
        # confidence. A recognized transcript (even with a modest confidence,
        # common for real Hindi/Hinglish audio) is kept: flagging it as
        # uncertain would make the multilingual backend unusable for Hindi and
        # Hinglish.
        silent = not raw.strip()
        low_conf = base.confidence < 0.35
        needs_clarification = bool(
            silent or low_conf or (not raw.strip() and base.error is not None)
        )
        text = "" if (silent or low_conf) else normalized

        return TranscriptionResult(
            text=text,
            language=base.language,
            duration_s=base.duration_s,
            confidence=base.confidence,
            error=base.error,
            raw_text=raw,
            needs_clarification=needs_clarification,
            code_switched=code_switched,
        )


def make_stt_engine(preferred: str | None = None):
    """Return the session's single STT engine for the active language mode.

    An explicit ``"auto"``/``None`` preference (the CLI default) reaches the
    multilingual Whisper backend: the code-switch-aware
    :class:`MultilingualSTTEngine` (faster-whisper, auto language) is used,
    falling back to the sherpa-onnx IndicConformer Hindi engine, then to
    Whisper base. An explicit ``"en"`` keeps the approved English-only base
    engine. Only one engine is constructed per session (no per-turn model
    loading).
    """
    from friday.language_config import is_multilingual_enabled

    pref = (preferred or "auto").strip()
    if pref in ("", "auto") or is_multilingual_enabled():
        engine = MultilingualSTTEngine()
        if engine.is_available():
            return engine
        sherpa = SherpaSTTEngine()
        if sherpa.is_available():
            return sherpa
        # Fall back to Whisper base if neither multilingual engine is installed.
        if pref in ("", "auto"):
            return WhisperEngine(language="auto")
    return WhisperEngine(language=(pref if pref in ("en", "hi") else "en"))
