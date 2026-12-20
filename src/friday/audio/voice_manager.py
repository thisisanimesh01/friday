"""Unified Neural TTS and Voice Manager for FRIDAY.

Coordinates:
- Primary Neural TTS backend (Kokoro-82M with Hinata neural voice vector).
- Secondary Neural TTS backend (Libra-TTS MLX with Libra-Nina voice).
- Online Neural TTS backend (Sarvam AI Bulbul v4 Flash).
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
from friday.audio.engines.neural import (
    LIBRA_MODEL_DIR,
    LibraTTSEngine,
    NeuralTTSEngine,
    SarvamTTSEngine,
)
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
        self._injected_neural = neural_engine is not None

        # Kokoro neural engine (default) - prefers project models/kokoro when available
        self.neural_hinata = neural_engine or NeuralTTSEngine()

        # Libra-Nina neural engine (multilingual unified voice) - Libra-TTS MLX.
        # Project-local genuine Libra-TTS assets (models/libra-tts); the voice is
        # selected by name ("nina") inside the model. Never substitutes renamed
        # Kokoro/Hinata assets and never reads the home voices/ directory.
        self.neural_libra_nina = LibraTTSEngine(model_dir=LIBRA_MODEL_DIR)

        # Sarvam online neural engine (female voices for EN/HI/Hinglish)
        # Requires SARVAM_API_KEY and explicit cloud authorization.
        self.neural_sarvam = SarvamTTSEngine()

        self.native = native_engine or NativeTTSEngine()
        self.registry = profile_registry or VoiceRegistry()
        self.allow_native_fallback = allow_native_fallback

        # Engine selection preference: neural unless forced to native
        env_engine = os.getenv("TTS_ENGINE", "neural").lower()
        self.preferred_engine = env_engine

        # Map voice profile IDs to neural engine instances
        self._neural_engines: dict[str, object] = {
            "hinata": self.neural_hinata,
            "libra-nina": self.neural_libra_nina,
            "sarvam": self.neural_sarvam,
        }

        # Default neural engine is hinata (existing behaviour)
        self.neural = self.neural_hinata

    @property
    def is_neural_ready(self) -> bool:
        """Return True if any neural TTS model and weights are ready."""
        return (self.neural_hinata.is_available()
                or self.neural_libra_nina.is_available()
                or self.neural_sarvam.is_available())

    def _neural_engine_for_voice(self, voice: Optional[str]) -> object:
        """Return the neural engine instance for the given voice profile."""
        if voice and voice in self._neural_engines:
            return self._neural_engines[voice]
        return self.neural_hinata

    def get_status(self, profile_id: Optional[str] = None) -> VoiceSystemStatus:
        """Return comprehensive voice status matching active runtime profile."""
        from friday.core.runtime_profile import get_voice_profile, is_english_only_runtime

        explicit_voice = os.getenv("TTS_VOICE", "").strip().lower()
        if (
            not self._injected_neural
            and profile_id is None
            and is_english_only_runtime()
            and explicit_voice not in {"hinata", "libra-nina", "sarvam"}
        ):
            vp = get_voice_profile()
            kokoro_ready = self.neural_hinata.is_available(stock_voice=True)
            is_fallback = not kokoro_ready or self.preferred_engine == "native"
            return VoiceSystemStatus(
                active_engine="native (CoreAudio say)" if is_fallback else f"Kokoro-82M ONNX ({vp.voice_id})",
                active_model="Samantha" if is_fallback else self.neural_hinata.MODEL_FILENAME,
                model_weights_path=str(self.neural_hinata.model_path) if not is_fallback else "N/A (Built-in macOS)",
                reference_audio_status="Not required (stock Kokoro voice: bf_lily)",
                voice_profile=f"Friday English ({vp.voice_id}, {vp.accent}) [Speed: {vp.speed:.2f}x]",
                inference_device="macOS CoreAudio" if is_fallback else "CPU (ONNX Runtime)",
                supported_languages=[vp.language],
                is_fallback_active=is_fallback,
                fallback_engine="native (CoreAudio say)",
                fallback_voice="Samantha",
            )

        profile = self.registry.get_profile(profile_id)
        engine = self._neural_engine_for_voice(profile.primary_voice if profile else None)
        neural_info = engine.get_info()

        is_fallback = not engine.is_available() or self.preferred_engine == "native"
        active_engine = "native (CoreAudio say)" if is_fallback else engine.get_info().engine_name
        active_model = profile.primary_voice if is_fallback else neural_info.model_name

        ref_path = engine.reference_wav_path
        try:
            ref_exists = ref_path.is_file()
        except OSError:
            ref_exists = False
        if ref_exists:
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

        # Fail closed: a specifically requested neural backend that is unavailable
        # must never be silently substituted by another voice or the native
        # fallback. (The default engine, when no voice is named, may still fall
        # back to native per allow_native_fallback.)
        if voice and voice in self._neural_engines and not neural_engine.is_available():
            logger.warning("Requested neural voice '%s' unavailable; failing closed.", voice)
            return False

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
            Voice(
                name="sarvam",
                locale="en_IN",
                example="Hello! I am Friday, speaking with Sarvam AI.",
            ),
        ]
        voices.extend(self.native.list_voices())
        return voices
