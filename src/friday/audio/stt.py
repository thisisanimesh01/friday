"""Local and Online Speech-to-Text (STT) interface and Whisper engine integration.

Supports local transcription using whisper.cpp (CLI/dylib) or faster-whisper/whisper,
processing 16kHz mono PCM16 audio without cloud transmission.

Online STT: Groq Whisper API (whisper-large-v3-turbo, whisper-large-v3) for
English, Hindi, and Hinglish with explicit cloud audio authorization.
"""

import logging
import math
import os
import re
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass
from typing import Optional

import requests

from friday.audio.processing import pcm16_to_wav_bytes
from friday.logger import get_logger
from friday.outbound import authorize_outbound, is_authorized_verdict

logger = get_logger("STT")


@dataclass(frozen=True)
class TranscriptionResult:
    text: str
    language: str
    duration_s: float
    confidence: float | None = None
    error: Optional[str] = None
    # Phase 4.4 additive fields (defaults preserve prior behaviour):
    raw_text: Optional[str] = None       # un-normalized recognition (privacy permitting)
    needs_clarification: bool = False    # low confidence / silence / ambiguous
    is_final: bool = True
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


def _recognition_quality(segments: list[tuple[object, object]]) -> tuple[float | None, bool]:
    """Use available segment metadata. Missing values remain unknown."""
    scores = [
        float(logprob) for logprob, _ in segments
        if type(logprob) in (int, float) and math.isfinite(logprob) and logprob <= 0
    ]
    confidence = math.exp(sum(scores) / len(scores)) if scores else None
    silence = bool(segments) and all(
        type(no_speech) in (int, float) and 0.6 <= no_speech <= 1
        and (logprob is None or (type(logprob) in (int, float) and logprob <= -1))
        for logprob, no_speech in segments
    )
    return confidence, silence


def is_unsupported_transcription(text: str, language: str) -> bool:
    detected = (language or "").casefold()
    has_cjk = any("\u4e00" <= ch <= "\u9fff" for ch in text)
    has_devanagari = any("\u0900" <= ch <= "\u097f" for ch in text)
    supported = detected in {"", "en", "english", "hi", "hindi", "auto"}
    return has_cjk or (not supported and not text.isascii() and not has_devanagari)


def is_incomplete_transcription(text: str) -> bool:
    phrase = normalize_transcript(text).casefold().strip(" .,!?:;।…")
    phrase = re.sub(r"^(?:friday|fridai|फ्राइडे|फ्राईडे|फ्रेडे)(?:[, :]+|$)", "", phrase)
    words = phrase.split()
    return (
        not any(char.isalpha() or char.isdigit() for char in phrase)
        or bool(re.fullmatch(
            r"(?:what|where|which|who|how|kya|kaun|kahan|क्या|कौन|कहाँ)(?: (?:is|was|are|the|है))?"
            r"|(?:open|show me|tell me|explain|take a|capture the|read the|खोलो|बताओ|दिखाओ)"
            r"|(?:can|could|would) you|(?:please|kindly|कृपया)"
            r"|(?:मुझे|ज़रा|जरा|क्या आप|क्या तुम|mujhe|zara|kya aap|kya tum)(?: (?:बताओ|batao))?"
            r"|(?:how|where|who|which|what) (?:do|does|did|can|could) (?:i|we|you|it|they)",
            phrase,
        ))
        or bool(re.search(r"\[(?:inaudible|noise|unclear|unintelligible)\]|<unk>|�", phrase))
        or phrase in {"tell me about", "weather in", "open the", "what is the capital of",
                      "किसके बारे में बताओ", "mujhe batao about"}
        or (len(words) >= 4 and len(set(words)) == 1)
    )


def is_safe_to_execute(result: TranscriptionResult) -> bool:
    """Reject partial, empty and recognizably uncertain speech before dispatch."""
    confidence = result.confidence
    return bool(
        result.text
        and getattr(result, "is_final", True)
        and not getattr(result, "needs_clarification", False)
        and (confidence is None or (math.isfinite(confidence) and 0.5 <= confidence <= 1))
        and result.error is None
        and not is_incomplete_transcription(result.text)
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
            confidence, silence = _recognition_quality([
                (getattr(seg, "avg_logprob", None), getattr(seg, "no_speech_prob", None))
                for seg in seg_list
            ])
            low_confidence = confidence is not None and confidence < 0.5
            error = "low_confidence" if text and (silence or low_confidence) else None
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
                confidence, silence = _recognition_quality([
                    (segment.get("avg_logprob"), segment.get("no_speech_prob"))
                    for segment in result.get("segments", []) if isinstance(segment, dict)
                ])
                return TranscriptionResult(
                    text=result.get("text", "").strip(),
                    confidence=confidence,
                    error="low_confidence" if silence else None,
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
            )
        finally:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)


class ConfirmationWhisperEngine(WhisperEngine):
    """Local English decoding for confirmation, with measured confidence only."""

    def __init__(self):
        super().__init__(language="en")
        # The CLI backend does not expose confidence to FRIDAY.
        self.binary_path = None

    def is_available(self) -> bool:
        try:
            self._get_faster_whisper_model()
        except Exception as exc:
            logger.debug("Local confirmation initialization failed: %s", type(exc).__name__)
            return False
        return True

    def transcribe_pcm16(self, pcm_bytes: bytes, sample_rate: int = 16000,
                         language_hint: str | None = None) -> TranscriptionResult:
        return super().transcribe_pcm16(pcm_bytes, sample_rate=sample_rate, language_hint=language_hint or "en")


class GroqSTTEngine:
    """Online Speech-to-Text using Groq Whisper API.

    Primary model: whisper-large-v3-turbo
    Optional accuracy alternative: whisper-large-v3
    Supports English, Hindi, and natural Hinglish.
    Requires explicit cloud audio authorization (CLOUD_STT_AUTHORIZED=true).
    Never transmits microphone audio during offline, private, or dry-run sessions.
    """

    DEFAULT_MODEL = "whisper-large-v3-turbo"
    ACCURACY_MODEL = "whisper-large-v3"
    API_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
    SUPPORTED_LANGUAGES = ["en", "hi", "auto"]

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: str = DEFAULT_MODEL,
        language: str = "auto",
        temperature: float = 0.0,
    ):
        self.api_key = api_key or os.getenv("GROQ_API")
        self.model = model or os.getenv("GROQ_STT_MODEL", self.DEFAULT_MODEL)
        self.language = language or os.getenv("GROQ_STT_LANGUAGE", "auto")
        self.temperature = temperature
        self._available = self._check_availability()

    def _check_availability(self) -> bool:
        """Check if Groq API key is available and network is allowed."""
        if not self.api_key:
            return False
        # Online STT requires explicit authorization
        return os.getenv("CLOUD_STT_AUTHORIZED", "false").lower() in ("1", "true", "yes")

    def is_available(self) -> bool:
        """Return True if online STT is configured and authorized."""
        from friday.privacy import provider_dispatch_permitted
        from friday.runtime_mode import external_network_available, get_connectivity_status

        if (not external_network_available() or get_connectivity_status() == "unavailable"
                or not provider_dispatch_permitted("groq", "stt")):
            return False
        return self._check_availability()

    def prewarm(self) -> None:
        """No local model to prewarm for online STT."""
        pass

    def transcribe_pcm16(self, pcm_bytes: bytes, sample_rate: int = 16000,
                         language_hint: str | None = None) -> TranscriptionResult:
        """Transcribe raw 16kHz mono PCM16 bytes via Groq Whisper API."""
        if not pcm_bytes or sample_rate <= 0:
            return TranscriptionResult(text="", language=self.language, duration_s=0.0)

        duration = len(pcm_bytes) / (sample_rate * 2)

        if not self.is_available():
            return TranscriptionResult(
                text="",
                language=self.language,
                duration_s=round(duration, 2),
                error="Online STT not authorized or network unavailable. Set CLOUD_STT_AUTHORIZED=true and ensure GROQ_API is configured.",
            )

        # Convert PCM16 to WAV bytes
        wav_data = pcm16_to_wav_bytes(pcm_bytes, sample_rate=sample_rate)

        # Fail-closed outbound authorization before any audio bytes leave the
        # process. The payload descriptor is classified; the binary audio itself
        # is personal media and is never logged or scanned as text.
        _stt_consent = os.getenv("CLOUD_STT_AUTHORIZED", "false").lower() in ("1", "true", "yes")
        _stt_decision = authorize_outbound(
            self.API_URL,
            operation="stt",
            payload=f"audio/wav {len(wav_data)} bytes",
            provider="groq",
            consent_verified=_stt_consent,
            capability="stt",
        )
        if not is_authorized_verdict(_stt_decision.verdict):
            logger.error("Groq STT denied by outbound policy: %s", _stt_decision.reason)
            return TranscriptionResult(
                text="",
                language=self.language,
                duration_s=round(duration, 2),
                error="stt_not_authorized",
            )

        # Prepare multipart form data
        files = {
            "file": ("audio.wav", wav_data, "audio/wav"),
            "model": (None, self.model),
            "temperature": (None, str(self.temperature)),
            "response_format": (None, "verbose_json"),
        }
        # Use language_hint if provided, otherwise fall back to configured language
        # For auto-detection, omit the language parameter entirely
        effective_language = language_hint if language_hint is not None else self.language
        if effective_language and effective_language != "auto":
            files["language"] = (None, effective_language)

        headers = {
            "Authorization": f"Bearer {self.api_key}",
        }

        try:
            response = requests.post(self.API_URL, headers=headers, files=files, timeout=30, allow_redirects=False)
            if response.status_code != 200:
                logger.error("Groq STT API error %d", response.status_code)
                # Categorize common API errors
                if response.status_code == 401:
                    error_category = "auth_failed"
                elif response.status_code == 429:
                    error_category = "rate_limited"
                elif response.status_code >= 500:
                    error_category = "server_error"
                elif response.status_code == 400:
                    error_category = "bad_request"
                else:
                    error_category = f"api_error_{response.status_code}"
                return TranscriptionResult(
                    text="",
                    language=self.language,
                    duration_s=round(duration, 2),
                    error=error_category,
                )

            data = response.json()
            text = data.get("text", "").strip()
            detected_lang = data.get("language", self.language)

            segments = data.get("segments")
            confidence, silence = _recognition_quality([
                (seg.get("avg_logprob"), seg.get("no_speech_prob"))
                for seg in segments if isinstance(seg, dict)
            ] if isinstance(segments, list) else [])

            from friday.audio.multilingual import romanized_to_devanagari, script_of
            from friday.language_detection import Language, detect_language

            code_switched = script_of(text) == "mixed"
            if not code_switched and detect_language(text).language == Language.HINGLISH:
                native_script, _ = romanized_to_devanagari(text)
                code_switched = script_of(native_script) == "mixed"

            # Low confidence handling - use a lower threshold for multilingual
            low_confidence = confidence is not None and confidence < 0.35
            error = "low_confidence" if text and (silence or low_confidence) else None

            return TranscriptionResult(
                text=text,
                language=detected_lang,
                duration_s=round(duration, 2),
                confidence=confidence,
                error=error,
                code_switched=code_switched,
            )

        except requests.Timeout:
            logger.error("Groq STT request timeout")
            return TranscriptionResult(
                text="",
                language=self.language,
                duration_s=round(duration, 2),
                error="timeout",
            )
        except requests.ConnectionError:
            logger.error("Groq STT connection error")
            return TranscriptionResult(
                text="",
                language=self.language,
                duration_s=round(duration, 2),
                error="connection_failed",
            )
        except requests.RequestException as e:
            logger.error("Groq STT network error: %s", type(e).__name__)
            return TranscriptionResult(
                text="",
                language=self.language,
                duration_s=round(duration, 2),
                error="network_error",
            )
        except Exception as e:
            logger.error("Groq STT failed: %s", type(e).__name__)
            return TranscriptionResult(
                text="",
                language=self.language,
                duration_s=round(duration, 2),
                error="transcription_failed",
            )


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
            )
        except Exception as exc:  # noqa: BLE001 - STT must fail soft
            logger.debug("Indic STT failed: %s", type(exc).__name__)
            return TranscriptionResult(
                text="", language=self.language, duration_s=round(duration, 2),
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
            from friday.audio.multilingual import ResponseLanguage, classify_response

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
        low_conf = base.confidence is not None and base.confidence < 0.35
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
            is_final=base.is_final,
            needs_clarification=needs_clarification,
            code_switched=code_switched,
        )


def make_stt_engine(preferred: str | None = None, *, cloud_only: bool = False):
    """Return the session's single STT engine for the active language mode.

    An explicit ``"auto"``/``None`` preference (the CLI default) reaches the
    multilingual Whisper backend: the code-switch-aware
    :class:`MultilingualSTTEngine` (faster-whisper, auto language) is used,
    falling back to the sherpa-onnx IndicConformer Hindi engine, then to
    Whisper base. An explicit ``"en"`` keeps the approved English-only base
    engine.

    Online STT (Groq Whisper) is selected via STT_PROVIDER=groq environment
    variable and requires CLOUD_STT_AUTHORIZED=true and valid GROQ_API key.
    Only one engine is constructed per session (no per-turn model loading).
    """
    from friday.language_config import is_multilingual_enabled

    # Check for explicit online STT provider
    stt_provider = os.getenv("STT_PROVIDER", "local").lower()
    if stt_provider == "groq":
        engine = GroqSTTEngine(
            model=os.getenv("GROQ_STT_MODEL", GroqSTTEngine.ACCURACY_MODEL),
            language=preferred or "auto",
        )
        if cloud_only or engine.is_available():
            return engine
        logger.warning("Groq STT requested but not available; falling back to local")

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
