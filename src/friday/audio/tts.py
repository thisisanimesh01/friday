"""Production Hannah speech, legacy adapters, and speech text preparation."""

import logging
import os
import re
import shutil
import subprocess
import threading
from typing import Optional

import numpy as np

from friday.audio.engines.native import NativeTTSEngine, Voice
from friday.audio.engines.neural import LibraTTSEngine, NeuralTTSEngine, PCMPlayer, SarvamTTSEngine
from friday.audio.multilingual import HINGLISH_VARIANT_SELECTIVE_DEVANAGARI
from friday.audio.voice_manager import VoiceManager
from friday.runtime_mode import external_network_allowed

logger = logging.getLogger(__name__)

# Module-level singletons to prevent repeated model loading across the session
_SHARED_NEURAL_ENGINE: Optional[NeuralTTSEngine] = None
_SHARED_LIBRA_ENGINE: Optional[LibraTTSEngine] = None
_SHARED_SARVAM_ENGINE: Optional[SarvamTTSEngine] = None
_SHARED_VOICE_MANAGER: Optional[VoiceManager] = None
_SINGLETON_LOCK = threading.Lock()


def get_shared_neural_engine() -> NeuralTTSEngine:
    global _SHARED_NEURAL_ENGINE
    if _SHARED_NEURAL_ENGINE is None:
        with _SINGLETON_LOCK:
            if _SHARED_NEURAL_ENGINE is None:
                _SHARED_NEURAL_ENGINE = NeuralTTSEngine()
    return _SHARED_NEURAL_ENGINE


def get_shared_libra_engine() -> LibraTTSEngine:
    global _SHARED_LIBRA_ENGINE
    if _SHARED_LIBRA_ENGINE is None:
        with _SINGLETON_LOCK:
            if _SHARED_LIBRA_ENGINE is None:
                _SHARED_LIBRA_ENGINE = LibraTTSEngine()
    return _SHARED_LIBRA_ENGINE


def get_shared_sarvam_engine() -> SarvamTTSEngine:
    global _SHARED_SARVAM_ENGINE
    if _SHARED_SARVAM_ENGINE is None:
        with _SINGLETON_LOCK:
            if _SHARED_SARVAM_ENGINE is None:
                _SHARED_SARVAM_ENGINE = SarvamTTSEngine()
    return _SHARED_SARVAM_ENGINE


def prepare_speech_text(text: str) -> str:
    """Clean markdown, code blocks, URLs, emojis, and excess whitespace for natural speech synthesis."""
    if not text:
        return ""

    # 1. Remove markdown code blocks ``` ... ```
    cleaned = re.sub(r"```[\s\S]*?```", " [code block omitted] ", text)

    # 2. Convert markdown links [label](url) -> label
    cleaned = re.sub(r"\[([^\]]+)\]\(https?://[^)]+\)", r"\1", cleaned)

    # 3. Remove inline code `...`
    cleaned = re.sub(r"`([^`]+)`", r"\1", cleaned)

    # 4. Replace remaining bare URLs with readable placeholder
    cleaned = re.sub(r"https?://\S+", "link", cleaned)

    # 5. Remove markdown headers, blockquotes, bold, italics, bullets
    cleaned = re.sub(r"^#{1,6}\s+", "", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"^\s*>\s?", "", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"[*_~]{1,3}", "", cleaned)
    cleaned = re.sub(r"^\s*[-*+]\s+", "", cleaned, flags=re.MULTILINE)

    # 6. Improve natural spoken cadence (em-dashes -> comma pause)
    cleaned = re.sub(r"\s*[—–]\s*|\s+--\s+", ", ", cleaned)

    # 7. Strip emoji / pictograph symbols so TTS never spells or stumbles on them
    cleaned = re.sub(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]+", " ", cleaned)

    # 8. Collapse excessive whitespace
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


class LegacyTTSEngine:
    """Legacy speech adapter retained for offline development and regression tests."""

    def __init__(
        self,
        voice: Optional[str] = None,
        rate: Optional[int] = None,
        engine_type: Optional[str] = None,
    ):
        # Engine type: neural (local Kokoro), libra (local Libra-TTS), sarvam (online), native
        # Auto-detect engine type from voice name if not explicitly provided
        default_voice = "bf_lily"
        resolved_voice = voice or os.getenv("TTS_VOICE", default_voice)
        voice_lower = resolved_voice.lower()
        if engine_type is None:
            if voice_lower == "bf_lily":
                self.engine_type = "neural"
            elif voice_lower.startswith("sarvam"):
                self.engine_type = "sarvam"
            elif voice_lower in ("libra-nina", "nina"):
                self.engine_type = "libra"
            elif voice_lower in ("samantha", "lekha"):
                self.engine_type = "native"
            else:
                self.engine_type = os.getenv("TTS_ENGINE", "neural")
        else:
            self.engine_type = engine_type
        self.voice = resolved_voice
        configured_rate = os.getenv("TTS_RATE")
        self.rate = int(rate if rate is not None else (configured_rate or "165"))
        self._neural_rate = self.rate if rate is not None or configured_rate else None

        self.native_engine = NativeTTSEngine(voice="Samantha", rate=self.rate)
        self.neural_engine = get_shared_neural_engine()
        self.libra_engine = get_shared_libra_engine()
        self.sarvam_engine = get_shared_sarvam_engine()
        self.voice_manager = VoiceManager(
            neural_engine=self.neural_engine,
            native_engine=self.native_engine,
            allow_native_fallback=False,
        )

        self._say_bin = shutil.which("say")
        self._active_proc: Optional[subprocess.Popen[bytes]] = None
        self._lock = threading.Lock()

    def warm_up(self) -> bool:
        """Pre-warm local neural TTS model if active."""
        if self.engine_type == "neural" and self.neural_engine is not None:
            return self.neural_engine.warm_up(stock_voice=self.voice.lower() == "bf_lily")
        return False

    def is_available(self) -> bool:
        """Return True if speech synthesis backend is available."""
        if self.engine_type == "native" or self.voice.lower() in ("samantha", "lekha"):
            return self.native_engine.is_available()
        if self.engine_type == "libra":
            return self.libra_engine.is_available()
        if self.engine_type == "sarvam":
            # Sarvam requires network access and API key
            if not external_network_allowed():
                return False
            return self.sarvam_engine.is_available()
        if self.voice.lower() == "bf_lily":
            return self.neural_engine.is_available(stock_voice=True)
        return self.neural_engine.is_available()

    def list_voices(self) -> list[Voice]:
        """List available voices across all engines."""
        return self.voice_manager.list_voices()

    def select_voice_for_text(self, text: str) -> str:
        """Auto-select Hindi or English voice based on text script."""
        has_devanagari = any("\u0900" <= ch <= "\u097F" for ch in text)
        if has_devanagari:
            installed = {v.name.lower(): v.name for v in self.list_voices()}
            if "lekha" in installed:
                return installed["lekha"]
        return self.voice

    def speak(self, text: str, voice: Optional[str] = None, rate: Optional[int] = None) -> bool:
        """Synthesize and speak text using the configured backend."""
        cleaned = prepare_speech_text(text)
        if not cleaned:
            return False

        target_voice = voice or self.voice
        target_rate = rate or self.rate
        # If user explicitly requested Samantha or native say, use native
        if target_voice.lower() in ("samantha", "lekha") or self.engine_type == "native":
            return self.native_engine.speak(cleaned, voice=target_voice, rate=target_rate)

        # Sarvam online backend
        if self.engine_type == "sarvam":
            if not external_network_allowed():
                logger.warning("Sarvam TTS requires online mode; network not allowed")
                return False
            # Simran (simran_enhi_customer) is the approved default female voice for all languages.
            # Language changes NEVER switch speakers — one voice across EN/HI/Hinglish.
            speaker = os.getenv("SARVAM_SPEAKER", "simran_enhi_customer")
            lang_map = {"en": "en-IN", "hi": "hi-IN", "hinglish": "en-IN"}
            # Determine language from text
            from friday.audio.multilingual import detect_response_language
            response_lang = detect_response_language(cleaned)
            language_code = lang_map.get(response_lang.value, "en-IN")
            return self.sarvam_engine.speak(cleaned, speaker=speaker, language_code=language_code)

        # Libra local multilingual backend
        if self.engine_type == "libra":
            return self.voice_manager.neural_libra_nina.speak(cleaned, speed=self._neural_rate)

        if target_voice.lower() == "bf_lily":
            samples = self.synthesize_segment(cleaned, voice=target_voice, rate=rate)
            return samples is not None and self.play_segment(samples, threading.Event())

        # Default: local neural (Hinata) via voice manager
        return self.voice_manager.speak(cleaned, voice=target_voice, rate=rate or self._neural_rate)

    def supports_stream_audio(self) -> bool:
        """Whether this engine can overlap neural synthesis with playback."""
        return self.engine_type == "sarvam" or (
            self.engine_type == "neural" and self.voice.lower() == "bf_lily"
        ) or (
            self.engine_type == "neural"
            and self.voice.lower() == "hinata"
            and self.voice_manager.is_neural_ready
            and self.voice_manager.preferred_engine != "native"
        )

    def synthesize_segment(self, text: str, *, voice: str | None = None, rate: int | None = None) -> np.ndarray | None:
        """Synthesize an approved-voice segment without operating the speakers."""
        clean_text = prepare_speech_text(text)
        if not clean_text:
            return None
        if self.engine_type == "sarvam":
            return self.synthesize_sarvam_multilingual(
                clean_text, speaker="simran_enhi_customer",
            )
        speed = round(self._neural_rate / 175.0, 2) if self._neural_rate else None
        if (voice or self.voice).lower() == "bf_lily":
            speed = round(rate / 175.0, 2) if rate else float(os.getenv("TTS_SPEED") or "1.15")
            return self.neural_engine.synthesize(clean_text, speed=speed, lang="en-gb", stock_voice="bf_lily")
        return self.neural_engine.synthesize(clean_text, speed=speed)

    def synthesize_multilingual(
        self, text: str, response_lang=None, *,
        speed: float | None = None, style: Optional[str] = "warm",
        hinglish_variant: str = HINGLISH_VARIANT_SELECTIVE_DEVANAGARI,
    ) -> np.ndarray | None:
        """Synthesize ``text`` for English / Hindi / Hinglish without playback.

        Uses the Libra-TTS MLX backend (Libra Nina voice) shared across English,
        Hindi and Hinglish. Returns ``None`` on unavailability/failure so callers
        fall back to text. The displayed response and stored memory are never
        modified.

        ``style`` selects a supported Libra-TTS emotional delivery (warm,
        tender, calm, cheerful) and defaults to warm for friendly, supportive
        and motivational responses.
        ``hinglish_variant`` controls Hinglish normalization (4.6.4, default
        selective_devanagari).
        """
        from friday.audio.multilingual import MultilingualTTS

        clean_text = prepare_speech_text(text)
        if not clean_text:
            return None
        if response_lang is None:
            from friday.audio.multilingual import detect_response_language

            response_lang = detect_response_language(clean_text)
        return MultilingualTTS().synthesize(
            clean_text, response_lang, speed=speed, style=style,
            hinglish_variant=hinglish_variant,
        )

    def synthesize_sarvam_multilingual(
        self, text: str, response_lang=None, *,
        speaker: str = "ishita_enhi_customer",
        style: Optional[str] = None,
    ) -> np.ndarray | None:
        """Synthesize ``text`` for English / Hindi / Hinglish using Sarvam online TTS.

        Uses the Sarvam Bulbul v4 Flash model with approved female speakers.
        Returns ``None`` on unavailability/failure so callers fall back to text.
        Requires online mode and valid SARVAM_API_KEY.

        ``speaker`` selects the voice (ishita_enhi_customer, simran_enhi_customer, ritu_hi_customer_warm).
        ``style`` is not directly supported by Sarvam API (pace/pitch/loudness used instead).
        """
        if not external_network_allowed():
            logger.warning("Sarvam TTS requires online mode; network not allowed")
            return None

        clean_text = prepare_speech_text(text)
        if not clean_text:
            return None
        if response_lang is None:
            from friday.audio.multilingual import detect_response_language

            response_lang = detect_response_language(clean_text)

        # Apply enhanced speech normalization for natural delivery
        from friday.audio.multilingual import (
            Language,
            expand_abbrev,
            romanized_to_devanagari,
            script_of,
        )

        # Use the improved speech normalization for better prosody
        clean_text = expand_abbrev(clean_text)

        script = script_of(clean_text)
        if response_lang in (Language.HINGLISH, Language.MIXED) and script == "latin":
            # Preserve the ambiguous English words "main" and "mat" in technical
            # text. Replace only the clearer conversational forms here.
            clean_text, _ = romanized_to_devanagari(clean_text, preserve_ambiguous=True)
        language_code = "hi-IN" if (
            response_lang in (Language.HINDI, Language.HINGLISH)
            or script_of(clean_text) in ("mixed", "devanagari")
        ) else "en-IN"

        # Validate speaker
        if not self.sarvam_engine.is_speaker_approved(speaker):
            logger.warning("Speaker '%s' not approved for Sarvam TTS", speaker)
            return None

        self.last_sarvam_language_code = language_code
        on_synthesis_start = getattr(self, "on_synthesis_start", None)
        if on_synthesis_start is not None and self.sarvam_engine.is_available():
            on_synthesis_start()
        return self.sarvam_engine.synthesize(
            clean_text, speaker=speaker, language_code=language_code
        )

    def speak_multilingual(
        self, text: str, response_lang=None, *,
        speed: float | None = None, style: Optional[str] = "warm",
        hinglish_variant: str = HINGLISH_VARIANT_SELECTIVE_DEVANAGARI,
    ) -> bool:
        """Synthesize and play ``text`` with language-aware phonemization.

        Uses the Libra Nina engine (``voice_manager.neural_libra_nina``) for
        playback so the same Libra Nina voice is heard across English, Hindi and
        Hinglish, never the shared Hinata/Kokoro engine.

        ``style`` selects a supported Libra-TTS emotional delivery (warm,
        tender, calm, cheerful) and defaults to warm for friendly, supportive
        and motivational responses. ``hinglish_variant`` controls Hinglish
        normalization (4.6.4, default selective_devanagari).
        """
        samples = self.synthesize_multilingual(
            text, response_lang, speed=speed, style=style,
            hinglish_variant=hinglish_variant,
        )
        if samples is None:
            return False
        return self.voice_manager.neural_libra_nina.play_samples(samples)

    def speak_sarvam_multilingual(
        self, text: str, response_lang=None, *,
        speaker: str = "simran_enhi_customer",
        style: Optional[str] = None,
    ) -> bool:
        """Synthesize and play ``text`` using Sarvam online TTS with approved female voice.

        Uses the same speaker (Simran) across English, Hindi and Hinglish.
        Requires online mode and valid SARVAM_API_KEY.
        """
        samples = self.synthesize_sarvam_multilingual(text, response_lang, speaker=speaker)
        if samples is None:
            return False
        return self.sarvam_engine.play_samples(samples)

    def play_continuous_segments(self, segments, cancelled) -> bool:
        return self.sarvam_engine.play_continuous_segments(
            segments, cancelled, on_audio_start=getattr(self, "on_audio_start", None),
            on_gap=getattr(self, "on_audio_gap", None),
        )

    def play_segment(self, samples: np.ndarray, cancelled: threading.Event) -> bool:
        """Play a prepared segment without changing the selected voice."""
        engine = self.sarvam_engine if self.engine_type == "sarvam" else self.neural_engine
        submit = getattr(self, "on_audio_submit", None)
        if submit is not None:
            submit()
        reference = getattr(self, "on_playback_reference", None)
        finished = getattr(self, "on_playback_finished", None)

        def started():
            callback = getattr(self, "on_audio_start", None)
            if callback is not None:
                callback()
            if reference is not None:
                reference(samples, engine.sample_rate)

        try:
            native_session = getattr(self, "native_voice_session", None)
            if native_session is not None:
                if not native_session.active:
                    return False
                return native_session.play_samples(
                    samples,
                    engine.sample_rate,
                    cancelled=cancelled,
                    on_audio_start=started,
                )
            if self.engine_type == "sarvam" or self.voice.lower() == "bf_lily" or reference is not None:
                return engine.play_samples(samples, cancelled=cancelled, on_audio_start=started)
            return engine.play_samples(samples, cancelled=cancelled)
        finally:
            if finished is not None:
                finished()

    def stop(self) -> None:
        """Immediately cancel active speech synthesis and playback."""
        native_session = getattr(self, "native_voice_session", None)
        if native_session is not None and getattr(native_session, "active", False):
            native_session.cancel()
            return
        self.voice_manager.stop()
        self.sarvam_engine.stop()


class TTSEngine:
    """Production English speech through the authorized Hannah route."""

    voice = "hannah"
    engine_type = "hannah"

    def __init__(
        self,
        voice: str | None = None,
        rate: int | None = None,
        engine_type: str | None = None,
        *,
        hannah_acceptance: bool = False,
        hannah_follow_up: bool = False,
    ):
        from friday.audio.hannah import production_engine

        self.configured_voice = voice or os.getenv("TTS_VOICE") or os.getenv("FRIDAY_TTS_VOICE")
        self.rate = rate
        self.hannah_diagnostic: dict = {}
        self._hannah_lock = threading.Lock()
        self._playback_cancelled = threading.Event()
        self.hannah_engine = production_engine(acceptance=hannah_acceptance, follow_up=hannah_follow_up)
        self._hannah_player = PCMPlayer() if self.hannah_engine is not None else None

    def warm_up(self) -> bool:
        return False

    def is_available(self) -> bool:
        from friday.runtime_mode import get_connectivity_status

        return (
            self.hannah_engine is not None
            and get_connectivity_status() not in {"blocked", "unavailable"}
            and self.hannah_engine.is_available()
        )

    def select_voice_for_text(self, text: str) -> str:
        return self.voice

    def supports_stream_audio(self) -> bool:
        return False

    def speak(self, text: str, voice: str | None = None, rate: int | None = None) -> bool:
        cleaned = prepare_speech_text(text)
        if not cleaned:
            return False
        audio = self.synthesize_hannah(cleaned)
        if audio is None:
            return False
        if not self.play_segment(audio[1], self._playback_cancelled):
            self.hannah_diagnostic["category"] = "playback_failure"
            return False
        return True

    def synthesize_segment(self, text: str, *, voice: str | None = None, rate: int | None = None) -> np.ndarray | None:
        cleaned = prepare_speech_text(text)
        audio = self.synthesize_hannah(cleaned) if cleaned else None
        return audio[1] if audio is not None else None

    def speak_multilingual(self, text: str, response_lang=None, **options) -> bool:
        if response_lang is not None and getattr(response_lang, "value", response_lang) != "en":
            return False
        return self.speak(text)

    def synthesize_hannah(self, text: str) -> tuple[bytes, np.ndarray] | None:
        """Synthesize English and validate the complete PCM WAV before playback."""
        from friday.audio.hannah_wav import decode_wav, normalize_groq_streaming_wav
        from friday.audio.multilingual import detect_response_language
        from friday.runtime_mode import get_connectivity_status, get_mode, is_strict_offline

        self.hannah_diagnostic = {"category": "runtime_restricted", "request_reserved": False}
        if get_mode() != "online" or is_strict_offline():
            return None
        if get_connectivity_status() == "unavailable":
            self.hannah_diagnostic["category"] = "network_unavailable"
            return None
        engine = self.hannah_engine
        if engine is None:
            self.hannah_diagnostic["category"] = "missing_scoped_authorization"
            logger.warning("Hannah requires online mode, cloud TTS consent, and free-tier confirmation.")
            return None
        if (detect_response_language(text).value != "en"
                or any(ch.isalpha() and not ch.isascii() for ch in text)):
            self.hannah_diagnostic["category"] = "unsupported_language"
            return None
        with self._hannah_lock:
            if engine.last_error_permanent:
                self.hannah_diagnostic["category"] = "provider_halted"
                return None
            data = engine.synthesize(text)
            report = engine.last_cancellation
            metadata = dict(engine.response_metadata)
            if engine.last_error_code is not None:
                metadata["provider_error_code"] = engine.last_error_code.value
        category = {
            "consent_required": "missing_consent",
            "client_preparation_failed": "sdk_initialization_failure",
            "outbound_denied:provider_not_authorized:groq": "missing_scoped_authorization",
            "outbound_denied:provider_not_zero_cost_eligible:groq": "zero_cost_eligibility_denied",
        }.get(report.note, report.note)
        self.hannah_diagnostic = {
            "category": category,
            "request_reserved": report.counted,
            "latency_ms": round(report.latency_ms, 2) if report.latency_ms is not None else None,
            **metadata,
        }
        if data is None:
            return None
        data = normalize_groq_streaming_wav(data, self.hannah_diagnostic)
        category, samples = decode_wav(data, self.hannah_diagnostic)
        self.hannah_diagnostic["category"] = category
        return (data, samples) if samples is not None else None

    def play_segment(self, samples: np.ndarray, cancelled: threading.Event) -> bool:
        """Play a prepared segment without changing the selected voice."""
        engine = self._hannah_player
        if engine is None or cancelled.is_set() or self._playback_cancelled.is_set():
            return False
        submit = getattr(self, "on_audio_submit", None)
        if submit is not None:
            submit()
        reference = getattr(self, "on_playback_reference", None)
        finished = getattr(self, "on_playback_finished", None)

        def started():
            callback = getattr(self, "on_audio_start", None)
            if callback is not None:
                callback()
            if reference is not None:
                reference(samples, engine.sample_rate)

        try:
            native_session = getattr(self, "native_voice_session", None)
            if native_session is not None:
                if not native_session.active:
                    return False
                return native_session.play_samples(
                    samples,
                    engine.sample_rate,
                    cancelled=cancelled,
                    on_audio_start=started,
                )
            return engine.play_samples(samples, cancelled=cancelled, on_audio_start=started)
        finally:
            if finished is not None:
                finished()

    def stop(self) -> None:
        self._playback_cancelled.set()
        native_session = getattr(self, "native_voice_session", None)
        if native_session is not None and getattr(native_session, "active", False):
            native_session.cancel()
        if self.hannah_engine is not None:
            self.hannah_engine.stop()
        if self._hannah_player is not None:
            self._hannah_player.stop()
