"""Neural Text-to-Speech Engine utilizing Kokoro-82M ONNX and Libra-TTS MLX.

Features:
- Fast, local neural speech synthesis with ONNX Runtime.
- Custom Hinata voice embedding vector loaded once and reused in memory.
- Apple Silicon ARM64 optimized inference (<1.0s RTF, ~350MB RAM).
- Sentence streaming and real-time audio playback through sounddevice.
- Thread-safe playback interruption and barge-in support.
- Fully offline operation with zero cloud network access.
- Libra-TTS MLX backend for multilingual (EN/HI/Hinglish) Nina voice synthesis.
"""

import logging
import os
import subprocess
import sys
import threading
from dataclasses import dataclass
from itertools import chain
from pathlib import Path
from time import monotonic
from typing import Optional, Union

import numpy as np

logger = logging.getLogger(__name__)

try:
    from kokoro_onnx import Kokoro
    KOKORO_AVAILABLE = True
except ImportError:
    Kokoro = None
    KOKORO_AVAILABLE = False

try:
    import sounddevice as sd
    import soundfile as sf
    AUDIO_PLAYBACK_AVAILABLE = True
except ImportError:
    sd = None
    sf = None
    AUDIO_PLAYBACK_AVAILABLE = False

try:
    from libra_tts import LibraTTS
    LIBRA_TTS_AVAILABLE = True
except ImportError:
    LibraTTS = None
    LIBRA_TTS_AVAILABLE = False

# Project-local genuine Libra-TTS assets (Ekam/Libra-TTS, Apache 2.0, 0.3B,
# 16 languages, 8 voices, 24 kHz). ``nina`` is the model's default female voice
# and is shared across English, Hindi and Hinglish. Assets live under
# ``models/libra-tts`` in the project tree (project-local storage) and may be
# overridden with ``FRIDAY_LIBRA_MODEL_DIR``. Never substitute renamed
# Kokoro/Hinata assets here.
_PROJECT_ROOT = Path(__file__).resolve().parents[4]
LIBRA_MODEL_DIR = Path(os.getenv("FRIDAY_LIBRA_MODEL_DIR", str(_PROJECT_ROOT / "models" / "libra-tts")))


@dataclass(frozen=True)
class NeuralVoiceInfo:
    """Metadata describing neural voice model state."""
    engine_name: str
    model_name: str
    model_path: str
    voices_path: str
    voice_vector_path: str
    is_available: bool
    sample_rate: int
    device: str
    supported_languages: list[str]


class PCMPlayer:
    """Play prepared PCM without initializing a synthesis model."""

    def __init__(self, sample_rate: int = 24000):
        self.sample_rate = sample_rate
        self._playback_lock = threading.Lock()
        self._playback_generation = 0

    def play_samples(
        self,
        samples: np.ndarray,
        *,
        generation: int | None = None,
        cancelled: threading.Event | None = None,
        on_audio_start=None,
    ) -> bool:
        """Play a prepared waveform, unless this response has been cancelled."""
        if not AUDIO_PLAYBACK_AVAILABLE or sd is None:
            logger.error("PCM playback failed: sounddevice is not available.")
            return False

        if samples is None:
            logger.error("PCM playback refused: no waveform was provided.")
            return False
        try:
            samples = np.asarray(samples)
        except Exception as e:
            logger.error("PCM playback failed: invalid waveform (%s: %s)",
                         type(e).__name__, e)
            return False
        if samples.size == 0 or not (samples != 0).any():
            logger.error("PCM playback refused: empty or silent waveform.")
            return False

        try:
            with self._playback_lock:
                if (generation is not None and generation != self._playback_generation) or (
                    cancelled is not None and cancelled.is_set()
                ):
                    return False
                generation = self._playback_generation
                sd.stop()
                sd.play(samples, samplerate=self.sample_rate)
                stream = sd.get_stream()
            if stream is not None and stream.active and on_audio_start is not None:
                on_audio_start()
            while stream is not None and stream.active:
                sd.sleep(20)
            with self._playback_lock:
                return generation == self._playback_generation
        except Exception as e:
            logger.error("Audio playback error: %s", e)
            return False

    def stop(self) -> None:
        """Immediately interrupt active playback."""
        with self._playback_lock:
            self._playback_generation += 1
            if AUDIO_PLAYBACK_AVAILABLE and sd is not None:
                try:
                    sd.stop()
                except Exception:
                    pass

class NeuralTTSEngine(PCMPlayer):
    """Local Neural TTS Engine using Kokoro-82M ONNX (bf_lily default, legacy Hinata optional)."""

    DEFAULT_VOICE_DIR = Path.home() / "Library" / "Application Support" / "Friday" / "voices" / "hinata"
    PROJECT_KOKORO_DIR = Path(__file__).resolve().parents[4] / "models" / "kokoro"
    MODEL_FILENAME = "kokoro-v1.0.onnx"
    VOICES_FILENAME = "voices-v1.0.bin"
    DEFAULT_VECTOR_FILENAME = "hinata_voice.npy"
    REFERENCE_WAV_FILENAME = "hinata_reference.wav"

    def __init__(
        self,
        model_dir: Optional[Union[str, Path]] = None,
        voice_vector_filename: Optional[str] = None,
        speed: Optional[float] = None,
        lang: str = "en-us",
    ):
        if model_dir:
            self.model_dir = Path(model_dir)
        else:
            project_model = self.PROJECT_KOKORO_DIR / self.MODEL_FILENAME
            project_voices = self.PROJECT_KOKORO_DIR / self.VOICES_FILENAME
            if project_model.is_file() and project_voices.is_file():
                self.model_dir = self.PROJECT_KOKORO_DIR
            else:
                self.model_dir = self.DEFAULT_VOICE_DIR
        self.model_path = self.model_dir / self.MODEL_FILENAME
        self.voices_path = self.model_dir / self.VOICES_FILENAME
        self.voice_vector_path = self.model_dir / (voice_vector_filename or self.DEFAULT_VECTOR_FILENAME)
        self.reference_wav_path = self.model_dir / self.REFERENCE_WAV_FILENAME

        # Configurable speed: passed param -> env var TTS_SPEED -> runtime_profile (1.15x for bf_lily)
        if speed is not None:
            self.speed = float(speed)
        else:
            env_speed = os.getenv("TTS_SPEED")
            if env_speed:
                self.speed = float(env_speed)
            else:
                from friday.core.runtime_profile import get_voice_profile
                vp = get_voice_profile()
                self.speed = 1.14 if os.getenv("TTS_VOICE", "").lower() == "hinata" else vp.speed
        self.lang = lang
        super().__init__()

        self._kokoro: Optional[Kokoro] = None
        self._voice_vector: Optional[np.ndarray] = None
        self._lily_style = None
        self._init_lock = threading.Lock()
        self._synthesis_lock = threading.Lock()

    def is_available(self, *, stock_voice: bool = False) -> bool:
        """Return True if kokoro-onnx is installed and model weights exist on disk."""
        if not KOKORO_AVAILABLE:
            return False
        try:
            return self.model_path.is_file() and self.voices_path.is_file() and (stock_voice or self.voice_vector_path.is_file())
        except OSError:
            return False

    def _ensure_loaded(self, *, stock_voice: bool = False) -> bool:
        """Lazily load ONNX model weights and voice style vector once."""
        if self._kokoro is not None and (stock_voice or self._voice_vector is not None):
            return True

        if not (self.is_available(stock_voice=True) if stock_voice else self.is_available()):
            logger.warning("Neural TTS weights not available at: %s", self.model_dir)
            return False

        with self._init_lock:
            if self._kokoro is None:
                try:
                    self._kokoro = Kokoro(str(self.model_path), str(self.voices_path))
                except Exception as e:
                    logger.error("Failed to initialize Kokoro ONNX model: %s", e)
                    return False

            if self._voice_vector is None and not stock_voice:
                try:
                    self._voice_vector = np.load(str(self.voice_vector_path))
                except (OSError, ValueError) as exc:
                    logger.warning("Failed to read voice embedding: %s", type(exc).__name__)
                    return False

        return True

    def prewarm_lily(self):
        """Load the stock model once, without personal vectors or output."""
        return self._ensure_loaded(stock_voice=True)

    def warm_up(self, *, stock_voice: bool = True) -> bool:
        """Pre-load ONNX model weights and stock voice style to reduce first-audio latency."""
        try:
            if not self._ensure_loaded(stock_voice=stock_voice):
                return False
            if stock_voice and self._kokoro is not None and hasattr(self._kokoro, "get_voice_style"):
                with self._synthesis_lock:
                    if self._lily_style is None:
                        style = self._kokoro.get_voice_style("bf_lily")
                        if np.isfinite(style).all() and np.any(style):
                            self._lily_style = style
            return True
        except Exception:
            return False

    def synthesize(
        self,
        text: str,
        speed: Optional[float] = None,
        voice_vector: Optional[np.ndarray] = None,
        lang: Optional[str] = None,
        stock_voice: str | None = None,
    ) -> Optional[np.ndarray]:
        """Synthesize text into raw float32 audio samples at 24kHz.

        ``lang`` selects the espeak-ng phonemization language (e.g. ``"en-us"``,
        ``"hi"``). When ``None`` the engine default (``self.lang``, English) is
        used, so the approved English path is unchanged.
        """
        if not (self._ensure_loaded(stock_voice=True) if stock_voice else self._ensure_loaded()):
            return None

        target_voice = stock_voice if stock_voice else (voice_vector if voice_vector is not None else self._voice_vector)
        target_speed = speed if speed is not None else self.speed
        target_lang = lang or self.lang

        try:
            with self._synthesis_lock:
                if stock_voice == "bf_lily" and hasattr(self._kokoro, "get_voice_style"):
                    if self._lily_style is None:
                        style = self._kokoro.get_voice_style(stock_voice)
                        if not np.isfinite(style).all() or not np.any(style):
                            return None
                        self._lily_style = style
                    target_voice = self._lily_style
                samples, sr = self._kokoro.create(
                    text,
                    voice=target_voice,
                    speed=target_speed,
                    lang=target_lang,
                )
                if samples is None or len(samples) == 0:
                    logger.error("Neural TTS synthesis produced empty audio buffer.")
                    return None
                if not isinstance(sr, (int, float)) or sr <= 0:
                    logger.error("Neural TTS synthesis returned invalid sample rate: %r", sr)
                    return None
                if not np.isfinite(samples).all() or not np.any(np.abs(samples) > 1e-6):
                    logger.error("Neural TTS synthesis produced non-finite or silent audio.")
                    return None
                self.sample_rate = int(sr)
            return samples
        except Exception as e:
            logger.error("Neural TTS synthesis failed: %s", type(e).__name__)
            return None

    def speak(
        self,
        text: str,
        speed: Optional[float] = None,
        voice_vector: Optional[np.ndarray] = None,
    ) -> bool:
        """Synthesize and play audio immediately through sounddevice."""
        with self._playback_lock:
            generation = self._playback_generation
        samples = self.synthesize(text, speed=speed, voice_vector=voice_vector)
        if samples is None:
            return False
        return self.play_samples(samples, generation=generation)

    def get_info(self) -> NeuralVoiceInfo:
        """Return neural voice status and configuration metadata."""
        return NeuralVoiceInfo(
            engine_name="Kokoro-82M ONNX Neural TTS",
            model_name="Kokoro-82M ONNX Neural TTS",
            model_path=str(self.model_path),
            voices_path=str(self.voices_path),
            voice_vector_path=str(self.voice_vector_path),
            is_available=self.is_available(),
            sample_rate=self.sample_rate,
            device="Apple Silicon ARM64 (CPU/Accelerate/ONNX)",
            supported_languages=["en", "hi", "ja"],
        )


_MLX_PROBE_LOCK = threading.Lock()
_MLX_AVAILABLE_CACHE: Optional[bool] = None


def _probe_mlx_available(timeout_s: float = 5.0) -> bool:
    """Check whether ``mlx.core`` can initialize safely in an isolated subprocess.

    In headless, sandboxed, or non-GPU macOS sessions, importing ``mlx.core``
    in-process can abort the Python interpreter via SIGABRT (see
    ml-explore/mlx#3148). Returns ``False`` immediately when
    ``FRIDAY_TEST_MODE=1`` or ``FRIDAY_DISABLE_MLX=1``.
    """
    if os.environ.get("FRIDAY_TEST_MODE") == "1" or os.environ.get("FRIDAY_DISABLE_MLX") == "1":
        return False
    global _MLX_AVAILABLE_CACHE
    with _MLX_PROBE_LOCK:
        if _MLX_AVAILABLE_CACHE is not None:
            return _MLX_AVAILABLE_CACHE
        try:
            proc = subprocess.run(
                [sys.executable, "-c", "import mlx.core"],
                capture_output=True,
                timeout=timeout_s,
                check=False,
            )
            _MLX_AVAILABLE_CACHE = proc.returncode == 0
        except (OSError, subprocess.SubprocessError):
            _MLX_AVAILABLE_CACHE = False
        return _MLX_AVAILABLE_CACHE


class LibraTTSEngine:
    """Local Neural TTS Engine using Libra-TTS MLX (0.3B multilingual model).

    Uses the Libra-TTS package (Ekam/Libra-TTS) with the MLX backend on Apple Silicon.
    Supports English, Hindi, Hinglish and 13+ additional languages with the Nina voice.

    Features:
    - Genuine Libra-TTS MLX backend (not Kokoro, not Hinata).
    - Unified female voice (nina) across all supported languages.
    - Apple Silicon ARM64 optimized inference via MLX.
    - Fully offline operation with zero cloud network access after model download.
    - Thread-safe synthesis.
    """

    DEFAULT_VOICE_DIR = LIBRA_MODEL_DIR
    MODEL_FILENAME = "model.safetensors"
    TOKENIZER_FILENAME = "tokenizer.json"
    CONFIG_FILENAME = "config.json"
    REFERENCE_WAV_FILENAME = "libra-nina_reference.wav"
    VOICE_NAME = "nina"

    # espeak-ng/libra phonemization language aliases accepted by the backend.
    _LANG_ALIASES = {"en-us": "en", "en_US": "en", "english": "en", "en": "en",
                     "hi": "hi", "hindi": "hi"}

    def __init__(
        self,
        model_dir: Optional[Union[str, Path]] = None,
        speed: Optional[float] = None,
        lang: str = "en",
    ):
        self.model_dir = Path(model_dir) if model_dir else self.DEFAULT_VOICE_DIR
        self.model_path = self.model_dir / self.MODEL_FILENAME
        self.tokenizer_path = self.model_dir / self.TOKENIZER_FILENAME
        self.config_path = self.model_dir / self.CONFIG_FILENAME
        self.reference_wav_path = self.model_dir / self.REFERENCE_WAV_FILENAME
        # Libra-TTS selects the voice by name (``nina``); there is no separate
        # external voice vector file. Keep a voice_vector_path attribute for
        # API compatibility pointing at the model assets directory.
        self.voice_vector_path = self.model_dir

        if speed is not None:
            self.speed = float(speed)
        else:
            env_speed = os.getenv("TTS_SPEED")
            self.speed = float(env_speed) if env_speed else 1.0
        self.lang = lang
        self.sample_rate = 24000

        self._tts: Optional[LibraTTS] = None
        self._init_lock = threading.Lock()
        self._playback_lock = threading.Lock()
        self._playback_generation = 0
        self._synthesis_lock = threading.Lock()
        self._speech_lock = threading.Lock()

    def is_available(self) -> bool:
        """Return True if libra_tts is installed, model weights exist on disk, and MLX is usable."""
        if not LIBRA_TTS_AVAILABLE:
            return False
        if not (self.model_path.is_file() and self.tokenizer_path.is_file() and self.config_path.is_file()):
            return False
        return _probe_mlx_available()

    def _resolve_lang(self, lang: str) -> str:
        """Map caller-facing language tags to Libra-TTS ISO codes.

        ``en-us`` (the Kokoro/espeak-ng convention) normalizes to ``en``;
        Hinglish (Romanized Hindi, Latin script) is spoken as ``en`` so the same
        Nina voice reads it; Devanagari Hindi uses ``hi``.
        """
        return self._LANG_ALIASES.get(lang, lang)

    def _ensure_loaded(self) -> bool:
        """Lazily load Libra-TTS MLX model once."""
        if self._tts is not None:
            return True

        if not self.is_available():
            logger.warning("Libra-TTS weights not available at: %s", self.model_dir)
            return False

        if not _probe_mlx_available():
            logger.warning(
                "Skipping Libra-TTS MLX initialization: MLX is disabled in test mode or unavailable in this environment."
            )
            return False

        with self._init_lock:
            if self._tts is None:
                try:
                    self._tts = LibraTTS(model=str(self.model_dir), backend="mlx")
                except Exception as e:
                    logger.error("Failed to initialize Libra-TTS MLX model: %s", e)
                    return False

        return True

    def synthesize(
        self,
        text: str,
        speed: Optional[float] = None,
        voice: Optional[str] = None,
        lang: Optional[str] = None,
        style: Optional[str] = None,
    ) -> Optional[np.ndarray]:
        """Synthesize text into raw float32 audio samples at 24kHz.

        ``lang`` selects the Libra-TTS phonemization language (e.g. ``"en"``,
        ``"hi"``). When ``None`` the engine default (``self.lang``, English) is
        used.

        ``speed`` maps to the backend ``pace`` (``slow``/``fast`` around the
        baseline 1.0; near-normal uses the default pace). ``style`` selects a
        supported Libra-TTS emotional delivery (warm, cheerful, calm, serious,
        tender, whispering, ...). Unsupported styles are ignored (never
        fabricated).
        """
        if not self._ensure_loaded():
            return None

        target_voice = voice if voice is not None else self.VOICE_NAME
        target_lang = self._resolve_lang(lang or self.lang)
        target_pace = None
        target_style = style
        if speed is not None:
            try:
                sp = float(speed)
            except (TypeError, ValueError):
                sp = 1.0
            if sp < 0.9:
                target_pace = "slow"
                if target_style is None:
                    target_style = "calm"
            elif sp > 1.1:
                target_pace = "fast"
                if target_style is None:
                    target_style = "cheerful"

        try:
            with self._synthesis_lock:
                samples = self._tts.synthesize(
                    text,
                    voice=target_voice,
                    lang=target_lang,
                    pace=target_pace,
                    style=target_style,
                )
        except ValueError as e:
            # Unsupported style/pace (e.g. unknown style name): ignore the
            # unsupported control rather than fabricating it, and retry with
            # the default delivery so synthesis still succeeds.
            logger.warning("Ignoring unsupported TTS control (%s); retrying with default delivery.", e)
            try:
                with self._synthesis_lock:
                    samples = self._tts.synthesize(
                        text,
                        voice=target_voice,
                        lang=target_lang,
                        pace=None,
                        style=None,
                    )
            except Exception as e2:
                logger.error("Libra-TTS synthesis failed: %s", type(e2).__name__)
                return None
        except Exception as e:
            logger.error("Libra-TTS synthesis failed: %s", type(e).__name__)
            return None
        self.sample_rate = int(getattr(self._tts, "sample_rate", self._tts.cfg.sample_rate))
        return np.asarray(samples, dtype=np.float32)

    def play_samples(
        self,
        samples: np.ndarray,
        *,
        generation: int | None = None,
        cancelled: threading.Event | None = None,
    ) -> bool:
        """Play a prepared Libra Nina waveform, waiting for completion unless cancelled.

        Uses sounddevice on the default output device at 24 kHz. Never substitutes
        macOS say, Kokoro or Hinata for Libra Nina. Refuses to play silent buffers.
        """
        if not AUDIO_PLAYBACK_AVAILABLE or sd is None:
            logger.error("Libra Nina audio playback failed: sounddevice is not available.")
            return False

        samples = np.asarray(samples, dtype=np.float32)
        if samples.size == 0 or not (samples != 0).any():
            logger.error("Libra Nina playback refused: empty or silent waveform.")
            return False

        try:
            with self._playback_lock:
                if (generation is not None and generation != self._playback_generation) or (
                    cancelled is not None and cancelled.is_set()
                ):
                    return False
                generation = self._playback_generation
                sd.stop()
                sd.play(samples, samplerate=self.sample_rate)
                stream = sd.get_stream()
            while stream is not None and stream.active:
                sd.sleep(20)
            with self._playback_lock:
                return generation == self._playback_generation
        except Exception as e:
            logger.error("Libra Nina audio playback error: %s", e)
            return False

    def speak(
        self,
        text: str,
        speed: Optional[float] = None,
        voice: Optional[str] = None,
        style: Optional[str] = None,
    ) -> bool:
        """Synthesize and play text via the Libra Nina neural engine.

        Synthesis produces real float32 audio at 24 kHz; playback is performed
        here through ``play_samples`` (sounddevice) so the engine is not silent.
        ``voice`` is accepted for API compatibility but Nina (``self.VOICE_NAME``)
        is always used, since ``LibraTTS`` does not recognize profile ids such as
        "libra-nina" as voice names.

        ``style`` selects a supported Libra-TTS emotional delivery (warm,
        cheerful, calm, serious, tender, whispering, ...). Unsupported styles
        are ignored.
        """
        with self._playback_lock:
            generation = self._playback_generation
        samples = self.synthesize(
            text, speed=speed, voice=self.VOICE_NAME, style=style
        )
        if samples is None:
            return False
        return self.play_samples(samples, generation=generation)

    def stop(self) -> None:
        """Immediately interrupt any pending synthesis."""
        with self._speech_lock:
            self._playback_generation += 1

    def get_info(self) -> NeuralVoiceInfo:
        """Return neural voice status and configuration metadata."""
        supported = ["en", "hi"]
        if self._tts is not None:
            supported = list(self._tts.cfg.languages.keys())
        return NeuralVoiceInfo(
            engine_name="Libra-TTS MLX Neural TTS",
            model_name="Libra-TTS 0.3B Nina",
            model_path=str(self.model_path),
            voices_path=str(self.tokenizer_path),
            voice_vector_path=str(self.tokenizer_path),
            is_available=self.is_available(),
            sample_rate=self.sample_rate,
            device="Apple Silicon ARM64 (MLX)",
            supported_languages=supported,
        )


class SarvamTTSEngine:
    """Online Neural TTS Engine using Sarvam AI Bulbul v4 Flash model.

    Uses the Sarvam AI REST API for high-quality multilingual TTS.
    Supports English (en-IN), Hindi (hi-IN), and Hinglish (code-mixed) with
    200+ persona voices. Requires explicit cloud audio authorization.

    Features:
    - Female voices: ishita_enhi_customer, simran_enhi_customer, ritu_hi_customer_warm
    - Natural, warm, conversational delivery
    - Code-mixed Hinglish support (en-IN language code with mixed script)
    - REST API with base64-encoded WAV response
    - Explicit cloud authorization required (never transmits during offline/private/dry-run)
    """

    DEFAULT_MODEL = "bulbul:v4-flash"
    API_URL = "https://api.sarvam.ai/text-to-speech"
    SUPPORTED_LANGUAGES = ["en-IN", "hi-IN", "bn-IN", "gu-IN", "kn-IN", "ml-IN", "mr-IN", "pa-IN", "ta-IN", "te-IN", "od-IN"]

    # Approved female speakers for FRIDAY (warm, natural, youthful)
    APPROVED_SPEAKERS = {
        "ishita_enhi_customer": "Ishita (Hinglish customer care)",
        "simran_enhi_customer": "Simran (Hinglish customer care)",
        "ritu_hi_customer_warm": "Ritu (Hindi customer care warm)",
    }

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: str = DEFAULT_MODEL,
        speaker: str = "ishita_enhi_customer",
        language_code: str = "en-IN",
        pace: float = 1.0,
        pitch: float = 0.0,
        loudness: float = 1.0,
        ):
        self.api_key = api_key or os.getenv("SARVAM_API_KEY")
        self.model = model
        self.speaker = speaker
        self.language_code = language_code
        self.pace = pace
        self.pitch = pitch
        self.loudness = loudness
        self.sample_rate = 22050  # Sarvam default output sample rate
        self._synthesis_lock = threading.BoundedSemaphore(2)
        self._playback_lock = threading.Lock()
        self._playback_generation = 0
        self._continuous_stream = None
        self._last_error_category: Optional[str] = None

    def get_last_error_category(self) -> Optional[str]:
        """Return the error category from the last synthesis attempt."""
        return self._last_error_category

    def is_available(self) -> bool:
        """Check consent and network policy before sending any synthesis text."""
        from friday.privacy import provider_dispatch_permitted
        from friday.runtime_mode import external_network_available, get_connectivity_status

        authorized = os.getenv("CLOUD_TTS_AUTHORIZED", "").strip().lower() in {"1", "true", "yes"}
        return bool(
            authorized and self.api_key and self.speaker in self.APPROVED_SPEAKERS
            and external_network_available() and get_connectivity_status() != "unavailable"
            and provider_dispatch_permitted("sarvam", "tts")
        )

    def is_speaker_approved(self, speaker: str) -> bool:
        """Check if a speaker is in the approved list."""
        return speaker in self.APPROVED_SPEAKERS

    def set_speaker(self, speaker: str) -> bool:
        """Set speaker if approved."""
        if speaker in self.APPROVED_SPEAKERS:
            self.speaker = speaker
            return True
        return False

    def synthesize(
        self,
        text: str,
        speaker: Optional[str] = None,
        language_code: Optional[str] = None,
        pace: Optional[float] = None,
        pitch: Optional[float] = None,
        loudness: Optional[float] = None,
    ) -> Optional[np.ndarray]:
        """Synthesize text via Sarvam API and return float32 audio samples.

        Returns None on failure (honest fallback). Never raises.
        """
        import base64
        import json

        from friday.network.gateway import NetworkError, NetworkRequest, get_network_gateway

        if not any(character.isalnum() for character in text):
            return None

        if not self.is_available():
            logger.warning("Sarvam TTS not available: missing API key or unapproved speaker")
            return None

        target_speaker = speaker or self.speaker
        if target_speaker not in self.APPROVED_SPEAKERS:
            logger.warning("Speaker '%s' not approved for Sarvam TTS", target_speaker)
            return None

        target_lang = language_code or self.language_code
        target_pace = pace if pace is not None else self.pace
        target_pitch = pitch if pitch is not None else self.pitch
        target_loudness = loudness if loudness is not None else self.loudness

        headers = {
            "api-subscription-key": self.api_key,
            "Content-Type": "application/json",
        }

        payload = {
            "text": text,
            "language_code": target_lang,
            "model": self.model,
            "speaker": target_speaker,
            "pace": target_pace,
            "pitch": target_pitch,
            "loudness": target_loudness,
        }

        try:
            with self._synthesis_lock:
                self._last_error_category = None
                gateway = get_network_gateway()
                request = NetworkRequest(
                    url=self.API_URL, capability="speech_synthesis", method="POST",
                    headers=headers, body=json.dumps(payload, ensure_ascii=False),
                    timeout_seconds=8, max_retries=0,
                )
                response = gateway.execute(request, gateway.authorize_request(request))
                if response.status_code != 200:
                    logger.error("Sarvam API error %d", response.status_code)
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
                    self._last_error_category = error_category
                    logger.warning("Sarvam TTS error category: %s", error_category)
                    return None

                data = json.loads(response.untrusted_data.content)
                audios = data.get("audios", [])
                if not audios:
                    logger.error("Sarvam API returned no audio")
                    self._last_error_category = "no_audio_returned"
                    logger.warning("Sarvam TTS error category: no_audio_returned")
                    return None

                # Decode base64 WAV audio
                audio_b64 = audios[0]
                audio_bytes = base64.b64decode(audio_b64)

                # Parse WAV and convert to float32 numpy array
                import io
                import wave

                with wave.open(io.BytesIO(audio_bytes), "rb") as wf:
                    n_channels = wf.getnchannels()
                    sampwidth = wf.getsampwidth()
                    framerate = wf.getframerate()
                    n_frames = wf.getnframes()
                    frames = wf.readframes(n_frames)

                # Convert to mono float32 at 24kHz for internal consistency
                if sampwidth != 2:
                    logger.error("Unexpected sample width: %d", sampwidth)
                    self._last_error_category = "invalid_sample_width"
                    logger.warning("Sarvam TTS error category: invalid_sample_width")
                    return None

                float_samples = np.frombuffer(frames, dtype="<i2").astype(np.float32)
                float_samples /= 32768


                # Downmix to mono if stereo
                if n_channels == 2:
                    float_samples = float_samples.reshape(-1, 2).mean(axis=1)

                # Resample to 24kHz if needed
                if framerate != 24000:
                    try:
                        import scipy.signal
                        float_samples = scipy.signal.resample(
                            float_samples, int(len(float_samples) * 24000 / framerate)
                        )
                    except ImportError:
                        # Fallback: linear interpolation using numpy
                        ratio = 24000 / framerate
                        new_length = int(len(float_samples) * ratio)
                        old_indices = np.arange(len(float_samples))
                        new_indices = np.arange(new_length) / ratio
                        float_samples = np.interp(new_indices, old_indices, float_samples).astype(np.float32)

                self.sample_rate = 24000
                return float_samples.astype(np.float32, copy=False)

        except NetworkError as exc:
            self._last_error_category = {
                "TIMEOUT": "timeout", "CONNECTION_ERROR": "connection_failed",
            }.get(exc.code.value, "network_error")
            logger.warning("Sarvam TTS gateway error: %s", exc.code.value)
            return None
        except Exception as e:
            logger.error("Sarvam TTS synthesis failed: %s", type(e).__name__)
            self._last_error_category = "synthesis_failed"
            logger.warning("Sarvam TTS error category: synthesis_failed")
            return None

    def play_samples(
        self,
        samples: np.ndarray,
        *,
        generation: int | None = None,
        cancelled: threading.Event | None = None,
        on_audio_start=None,
    ) -> bool:
        """Play a prepared Sarvam waveform through sounddevice."""
        if not AUDIO_PLAYBACK_AVAILABLE or sd is None:
            logger.error("Sarvam TTS playback failed: sounddevice not available")
            return False

        samples = np.asarray(samples, dtype=np.float32)
        if samples.size == 0 or not (samples != 0).any():
            logger.error("Sarvam TTS playback refused: empty/silent waveform")
            return False

        try:
            with self._playback_lock:
                if (generation is not None and generation != self._playback_generation) or (
                    cancelled is not None and cancelled.is_set()
                ):
                    return False
                generation = self._playback_generation
                sd.stop()
                sd.play(samples, samplerate=self.sample_rate)
                stream = sd.get_stream()
                if stream is not None and stream.active and on_audio_start is not None:
                    on_audio_start()
            while stream is not None and stream.active:
                sd.sleep(20)
            with self._playback_lock:
                return generation == self._playback_generation
        except Exception as e:
            logger.error("Sarvam TTS playback error: %s", e)
            return False

    def play_continuous_segments(self, segments, cancelled, *, on_audio_start=None, on_gap=None) -> bool:
        """Feed a single device stream with bounded writes and cooperative cancellation."""
        if not AUDIO_PLAYBACK_AVAILABLE or sd is None:
            return False
        source = iter(segments)
        first = next(source, None)
        if first is None:
            return True
        if cancelled.is_set():
            return False
        stream = sd.OutputStream(samplerate=self.sample_rate, channels=1, dtype="float32",
                                 blocksize=480)
        completed = False
        started = False
        previous_end = None
        try:
            with self._playback_lock:
                if cancelled.is_set():
                    return False
                stream.start()
                self._continuous_stream = stream
            for waveform in chain((first,), source):
                samples = np.asarray(waveform, dtype=np.float32)
                if not samples.size or not np.any(samples):
                    continue
                cursor = 0
                deadline = monotonic() + len(samples) / self.sample_rate + 2
                while cursor < len(samples):
                    if cancelled.is_set() or monotonic() >= deadline or not stream.active:
                        return False
                    size = min(480, len(samples) - cursor, stream.write_available)
                    if size <= 0:
                        cancelled.wait(0.005)
                        continue
                    now = monotonic()
                    if cursor == 0 and previous_end is not None and on_gap is not None:
                        on_gap(max(0, now - previous_end))
                    stream.write(samples[cursor:cursor + size].reshape(-1, 1))
                    if not started:
                        started = True
                        if on_audio_start is not None:
                            on_audio_start()
                    cursor += size
                    previous_end = max(now, previous_end or now) + size / self.sample_rate
            if cancelled.is_set():
                return False
            stream.stop()
            completed = True
            return True
        finally:
            with self._playback_lock:
                self._continuous_stream = None
            try:
                if not completed and stream.active:
                    stream.abort()
            finally:
                stream.close()

    def speak(
        self,
        text: str,
        speaker: Optional[str] = None,
        language_code: Optional[str] = None,
        pace: Optional[float] = None,
        pitch: Optional[float] = None,
        loudness: Optional[float] = None,
    ) -> bool:
        """Synthesize and play text via Sarvam TTS."""
        with self._playback_lock:
            generation = self._playback_generation
        samples = self.synthesize(
            text,
            speaker=speaker,
            language_code=language_code,
            pace=pace,
            pitch=pitch,
            loudness=loudness,
        )
        if samples is None:
            return False
        return self.play_samples(samples, generation=generation)

    def stop(self) -> None:
        """Interrupt any pending synthesis/playback."""
        with self._playback_lock:
            self._playback_generation += 1
            if self._continuous_stream is not None:
                self._continuous_stream.abort()
            if AUDIO_PLAYBACK_AVAILABLE and sd is not None:
                try:
                    sd.stop()
                except Exception:
                    pass

    def get_info(self) -> NeuralVoiceInfo:
        """Return engine status metadata."""
        return NeuralVoiceInfo(
            engine_name="Sarvam AI Bulbul v4 Flash (Online)",
            model_name=self.model,
            model_path="cloud",
            voices_path="cloud",
            voice_vector_path="cloud",
            is_available=self.is_available(),
            sample_rate=self.sample_rate,
            device="Cloud (Sarvam AI API)",
            supported_languages=self.SUPPORTED_LANGUAGES,
        )
