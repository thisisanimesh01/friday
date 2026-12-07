"""Local Text-to-Speech (TTS) synthesis and voice management.

Provides a safe, local, zero-cloud speech synthesis interface supporting:
- Neural TTS (Kokoro-82M ONNX with conditioned Hinata voice) as primary default.
- Native macOS speech synthesis (`say`) as explicit fallback.
- Sanitization, parameter normalization, and text preprocessing.
"""

import logging
import os
import re
import shutil
import subprocess
import threading
from typing import Optional

import numpy as np

from friday.audio.engines.native import NativeTTSEngine, Voice
from friday.audio.engines.neural import NeuralTTSEngine
from friday.audio.multilingual import HINGLISH_VARIANT_SELECTIVE_DEVANAGARI
from friday.audio.voice_manager import VoiceManager

logger = logging.getLogger(__name__)

# Module-level singletons to prevent repeated model loading across the session
_SHARED_NEURAL_ENGINE: Optional[NeuralTTSEngine] = None
_SHARED_VOICE_MANAGER: Optional[VoiceManager] = None
_SINGLETON_LOCK = threading.Lock()


def get_shared_neural_engine() -> NeuralTTSEngine:
    global _SHARED_NEURAL_ENGINE
    if _SHARED_NEURAL_ENGINE is None:
        with _SINGLETON_LOCK:
            if _SHARED_NEURAL_ENGINE is None:
                _SHARED_NEURAL_ENGINE = NeuralTTSEngine()
    return _SHARED_NEURAL_ENGINE


def prepare_speech_text(text: str) -> str:
    """Clean markdown, code blocks, URLs, and excess whitespace for natural speech synthesis."""
    if not text:
        return ""

    # 1. Remove markdown code blocks ``` ... ```
    cleaned = re.sub(r"```[\s\S]*?```", " [code block omitted] ", text)

    # 2. Remove inline code `...`
    cleaned = re.sub(r"`([^`]+)`", r"\1", cleaned)

    # 3. Replace URLs with readable placeholder
    cleaned = re.sub(r"https?://\S+", "link", cleaned)

    # 4. Remove markdown headers, bold, italics, bullets
    cleaned = re.sub(r"^#{1,6}\s+", "", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"[*_~]{1,3}", "", cleaned)
    cleaned = re.sub(r"^\s*[-*+]\s+", "", cleaned, flags=re.MULTILINE)

    # 5. Collapse excessive whitespace
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


class TTSEngine:
    """Pluggable local speech synthesis engine prioritizing Neural Hinata voice."""

    def __init__(
        self,
        voice: Optional[str] = None,
        rate: Optional[int] = None,
        engine_type: Optional[str] = None,
    ):
        self.engine_type = engine_type or os.getenv("TTS_ENGINE", "neural")
        # Default voice is now hinata
        self.voice = voice or os.getenv("TTS_VOICE", "hinata")
        configured_rate = os.getenv("TTS_RATE")
        self.rate = int(rate if rate is not None else (configured_rate or "165"))
        self._neural_rate = self.rate if rate is not None or configured_rate else None

        self.native_engine = NativeTTSEngine(voice="Samantha", rate=self.rate)
        self.neural_engine = get_shared_neural_engine()
        self.voice_manager = VoiceManager(
            neural_engine=self.neural_engine,
            native_engine=self.native_engine,
            allow_native_fallback=False,

        )

        self._say_bin = shutil.which("say")
        self._active_proc: Optional[subprocess.Popen[bytes]] = None
        self._lock = threading.Lock()

    def is_available(self) -> bool:
        """Return True if local speech synthesis backend is available."""
        if self.engine_type == "native" or self.voice.lower() in ("samantha", "lekha"):
            return self.native_engine.is_available()
        return self.neural_engine.is_available()

    def list_voices(self) -> list[Voice]:
        """List available local voices across neural and native engines."""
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
        """Synthesize and speak text locally without cloud requests."""
        cleaned = prepare_speech_text(text)
        if not cleaned:
            return False

        target_voice = voice or self.voice
        target_rate = rate or self.rate

        # If user explicitly requested Samantha or native say, use native
        if target_voice.lower() in ("samantha", "lekha") or self.engine_type == "native":
            return self.native_engine.speak(cleaned, voice=target_voice, rate=target_rate)

        # Keep the selected neural voice if the backend is unavailable.
        return self.voice_manager.speak(cleaned, voice=target_voice, rate=rate or self._neural_rate)

    def supports_stream_audio(self) -> bool:
        """Whether this engine can overlap neural synthesis with playback."""
        return (
            self.engine_type == "neural"
            and self.voice.lower() == "hinata"
            and self.voice_manager.is_neural_ready
            and self.voice_manager.preferred_engine != "native"
        )

    def synthesize_segment(self, text: str) -> np.ndarray | None:
        """Synthesize an approved-voice segment without operating the speakers."""
        clean_text = prepare_speech_text(text)
        if not clean_text:
            return None
        speed = round(self._neural_rate / 175.0, 2) if self._neural_rate else None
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
            from friday.language_detection import detect_response_language

            response_lang = detect_response_language(clean_text)
        return MultilingualTTS().synthesize(
            clean_text, response_lang, speed=speed, style=style,
            hinglish_variant=hinglish_variant,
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

    def play_segment(self, samples: np.ndarray, cancelled: threading.Event) -> bool:
        """Play a prepared segment without changing the selected voice."""
        return self.neural_engine.play_samples(samples, cancelled=cancelled)

    def stop(self) -> None:
        """Immediately cancel active speech synthesis and playback."""
        self.voice_manager.stop()
