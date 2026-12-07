"""Unified Neural TTS and Voice Manager for FRIDAY.

Coordinates:
- Primary Neural TTS backend (Kokoro-82M with Hinata neural voice vector).
- Secondary Neural TTS backend (Kokoro-82M with Libra-Nina neural voice vector).
- Native macOS fallback backend (explicitly logged when active, never silent).
- Voice enumeration, switching, and configuration inspection.
- Audio synthesis with custom voice vector conditioning and emotional tuning.
"""

import logging
import os
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from friday.audio.engines.native import NativeTTSEngine, Voice
from friday.audio.engines.neural import NeuralTTSEngine
from friday.audio.voice_profile import VoiceRegistry

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class VoiceSystemStatus:
    """Consolidated voice system information for CLI and diagnosis."""
    active_engine: str
    active_model: str
    model_weights_path: str
    reference_audio_status: str
    voice_profile: str
    inference_device: str
    supported_languages: list[str]
    is_fallback_active: bool
    fallback_engine: str
    fallback_voice: str


class VoiceManager:
    """Manages neural voice synthesis, profiles, and explicit native fallback."""

    VOICES_DIR = Path.home() / "Library" / "Application Support" / "Friday" / "voices"

    def __init__(
        self,
        neural_engine: Optional[NeuralTTSEngine] = None,
        native_engine: Optional[NativeTTSEngine] = None,
        profile_registry: Optional[VoiceRegistry] = None,
        *,
        allow_native_fallback: bool = True,
    ):
        self._speech_lock = threading.Lock()
        self._speech_generation = 0
        voices_dir = self.VOICES_DIR

        # Hinata neural engine (default)
        hinata_dir = voices_dir / "hinata"
        self.neural_hinata = neural_engine or NeuralTTSEngine(model_dir=hinata_dir)

        # Libra-Nina neural engine (multilingual unified voice)
        libra_nina_dir = voices_dir / "libra-nina"
        self.neural_libra_nina = NeuralTTSEngine(
            model_dir=libra_nina_dir,
            voice_vector_filename="libra-nina_voice.npy",
        )

        self.native = native_engine or NativeTTSEngine()
        self.registry = profile_registry or VoiceRegistry()
        self.allow_native_fallback = allow_native_fallback

        # Engine selection preference: neural unless forced to native
        env_engine = os.getenv("TTS_ENGINE", "neural").lower()
        self.preferred_engine = env_engine

        # Map voice profile IDs to neural engine instances
        self._neural_engines: dict[str, NeuralTTSEngine] = {
            "hinata": self.neural_hinata,
            "libra-nina": self.neural_libra_nina,
        }

        # Default neural engine is hinata (existing behaviour)
        self.neural = self.neural_hinata

    @property
    def is_neural_ready(self) -> bool:
        """Return True if any neural TTS model and weights are ready."""
        return self.neural_hinata.is_available() or self.neural_libra_nina.is_available()

    def _neural_engine_for_voice(self, voice: Optional[str]) -> NeuralTTSEngine:
        """Return the neural engine instance for the given voice profile."""
        if voice and voice in self._neural_engines:
            return self._neural_engines[voice]
        return self.neural_hinata

    def get_status(self, profile_id: Optional[str] = None) -> VoiceSystemStatus:
        """Return comprehensive voice status matching milestone requirements."""
        profile = self.registry.get_profile(profile_id)
        engine = self._neural_engine_for_voice(profile.primary_voice if profile else None)
        neural_info = engine.get_info()

        is_fallback = not engine.is_available() or self.preferred_engine == "native"
        active_engine = "native (CoreAudio say)" if is_fallback else "neural (Kokoro-82M ONNX)"
        active_model = profile.primary_voice if is_fallback else neural_info.model_name

        ref_path = engine.reference_wav_path
        if ref_path.is_file():
            ref_status = f"Available ({ref_path})"
        else:
            ref_status = "Not found (using default style vector)"

        speed_str = f" [Speed: {engine.speed:.2f}x]" if hasattr(engine, "speed") and engine.speed is not None else ""
        return VoiceSystemStatus(
            active_engine=active_engine,
            active_model=active_model,
            model_weights_path=str(engine.model_path) if not is_fallback else "N/A (Built-in macOS)",
            reference_audio_status=ref_status,
            voice_profile=f"{profile.display_name} ({profile.profile_id}){speed_str}",
            inference_device=neural_info.device if not is_fallback else "macOS CoreAudio",
            supported_languages=neural_info.supported_languages if not is_fallback else ["en", "hi"],
            is_fallback_active=is_fallback,
            fallback_engine="native (CoreAudio say)",
            fallback_voice=profile.fallback_voice if hasattr(profile, "fallback_voice") else "Samantha",
        )

    def speak(
        self,
        text: str,
        voice: Optional[str] = None,
        rate: Optional[int] = None,
        speed: Optional[float] = None,
        force_native: bool = False,
    ) -> bool:
        """Synthesize and speak text, prioritizing neural voice with explicit fallback."""
        if not text:
            return False

        # If forced or preferred native, or if neural is unavailable, explicitly use native
        if force_native or self.preferred_engine == "native":
            return self.native.speak(text, voice=voice, rate=rate)

        # Select the neural engine for this voice profile
        neural_engine = self._neural_engine_for_voice(voice)

        if not neural_engine.is_available():
            if not self.allow_native_fallback:
                return False
            logger.warning(
                "NOTICE: Neural TTS weights unavailable at %s. Falling back to native %s voice.",
                neural_engine.model_path,
                self.native.voice,
            )
            return self.native.speak(text, voice=voice, rate=rate)

        # Primary neural synthesis
        target_speed = speed
        if target_speed is None:
            if rate:
                # 200 wpm corresponds to 1.14 (+20% speed)
                target_speed = round(rate / 175.0, 2)
            else:
                target_speed = neural_engine.speed

        with self._speech_lock:
            generation = self._speech_generation
        success = neural_engine.speak(text, speed=target_speed)
        if not success:
            with self._speech_lock:
                if generation != self._speech_generation:
                    return False
            if not self.allow_native_fallback:
                return False
            logger.warning("Neural speech synthesis failed. Falling back to native macOS voice.")
            return self.native.speak(text, voice=voice, rate=rate)

        return True

    def stop(self) -> None:
        """Stop playback across both engines immediately."""
        with self._speech_lock:
            self._speech_generation += 1
        for engine in self._neural_engines.values():
            engine.stop()
        self.native.stop()

    def list_voices(self) -> list[Voice]:
        """List available voices from both neural and native backends."""
        voices = [
            Voice(
                name="hinata",
                locale="en_US",
                example="Hello! I am Friday, your personal AI assistant.",
            ),
            Voice(
                name="libra-nina",
                locale="en_US",
                example="Hello! I am Friday, your unified multilingual assistant.",
            ),
        ]
        voices.extend(self.native.list_voices())
        return voices
