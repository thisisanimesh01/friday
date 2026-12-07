"""Regression tests for Libra-Nina neural TTS synthesis (English, Hindi, Hinglish).

Tests that the Libra-TTS Nina voice profile routes to a dedicated
NeuralTTSEngine instance and produces real non-empty audio buffers
for English, Hindi, and Hinglish text without physical playback.
"""

from pathlib import Path

import numpy as np
import pytest

from friday.audio.engines.neural import NeuralTTSEngine
from friday.audio.voice_manager import VoiceManager

_LIBRA_NINA_DIR = Path.home() / "Library" / "Application Support" / "Friday" / "voices" / "libra-nina"


def _libra_nina_engine_available() -> bool:
    """Check if the Libra-Nina neural engine can load."""
    engine = NeuralTTSEngine(
        model_dir=_LIBRA_NINA_DIR,
        voice_vector_filename="libra-nina_voice.npy",
    )
    return engine.is_available()


@pytest.mark.skipif(
    not _libra_nina_engine_available(),
    reason="Libra-Nina model assets not available on this machine",
)
class TestLibraNinaSynthesis:
    """Tests for Libra-Nina neural TTS synthesis across languages."""

    def setup_method(self):
        self.engine = NeuralTTSEngine(
            model_dir=_LIBRA_NINA_DIR,
            voice_vector_filename="libra-nina_voice.npy",
        )

    def test_libra_nina_engine_initialization(self):
        """Libra-Nina engine should initialize with correct paths."""
        assert self.engine.model_path.is_file()
        assert self.engine.voices_path.is_file()
        assert self.engine.voice_vector_path.is_file()
        assert self.engine.voice_vector_path.name == "libra-nina_voice.npy"

    def test_libra_nina_synthesizes_english(self):
        """English text should produce non-empty audio buffer."""
        samples = self.engine.synthesize("Hello, how are you today?", lang="en-us")
        assert samples is not None
        assert isinstance(samples, np.ndarray)
        assert len(samples) > 0
        assert samples.dtype == np.float32
        assert (samples != 0).any()

    def test_libra_nina_synthesizes_hindi(self):
        """Hindi (Devanagari) text should produce non-empty audio buffer."""
        samples = self.engine.synthesize("नमस्ते, आप कैसे हैं?", lang="hi")
        assert samples is not None
        assert isinstance(samples, np.ndarray)
        assert len(samples) > 0
        assert samples.dtype == np.float32
        assert (samples != 0).any()

    def test_libra_nina_synthesizes_hinglish(self):
        """Hinglish (Romanized Hindi) text should produce non-empty audio buffer."""
        samples = self.engine.synthesize("Hello, aap kaise hain?", lang="en-us")
        assert samples is not None
        assert isinstance(samples, np.ndarray)
        assert len(samples) > 0
        assert samples.dtype == np.float32
        assert (samples != 0).any()

    def test_libra_nina_voice_vector_loaded(self):
        """The Libra-Nina voice vector should be loaded from the correct file."""
        # Trigger lazy loading by synthesizing
        self.engine.synthesize("test", lang="en-us")
        assert self.engine._voice_vector is not None
        assert isinstance(self.engine._voice_vector, np.ndarray)
        assert self.engine._voice_vector.size > 0

    def test_libra_nina_get_info(self):
        """get_info() should report correct paths for Libra-Nina."""
        info = self.engine.get_info()
        assert "libra-nina" in str(self.engine.voice_vector_path)
        assert info.is_available is True
        assert info.sample_rate == 24000


class TestVoiceManagerLibraNinaRouting:
    """Test that voice manager routes libra-nina to the correct engine."""

    def setup_method(self):
        self.hinata_engine = NeuralTTSEngine()
        self.libra_nina_engine = NeuralTTSEngine(
            model_dir=_LIBRA_NINA_DIR,
            voice_vector_filename="libra-nina_voice.npy",
        )
        self.manager = VoiceManager(
            neural_engine=self.hinata_engine,
            native_engine=None,
        )
        # Override with our Libra-Nina engine
        self.manager._neural_engines["libra-nina"] = self.libra_nina_engine

    def test_libra_nina_engine_selected_for_libra_nina_voice(self):
        """Speaking with voice='libra-nina' should use the Libra-Nina engine."""
        engine = self.manager._neural_engine_for_voice("libra-nina")
        assert engine is self.libra_nina_engine

    def test_hinata_engine_selected_for_hinata_voice(self):
        """Speaking with voice='hinata' should use the Hinata engine."""
        engine = self.manager._neural_engine_for_voice("hinata")
        assert engine is self.hinata_engine

    def test_default_engine_is_hinata(self):
        """Default engine should be Hinata when no voice specified."""
        engine = self.manager._neural_engine_for_voice(None)
        assert engine is self.hinata_engine

    def test_speak_uses_libra_nina_engine(self):
        """speak() with voice='libra-nina' should call Libra-Nina engine."""
        self.libra_nina_engine.speak = lambda text, speed=None: True
        result = self.manager.speak("Hello, how are you?", voice="libra-nina")
        assert result is True

    def test_stop_stops_both_neural_engines(self):
        """stop() should stop both Hinata and Libra-Nina engines."""
        hinata_stopped = False
        libra_nina_stopped = False

        original_hinata_stop = self.hinata_engine.stop
        original_ln_stop = self.libra_nina_engine.stop

        def hinata_stop():
            nonlocal hinata_stopped
            hinata_stopped = True
            original_hinata_stop()

        def ln_stop():
            nonlocal libra_nina_stopped
            libra_nina_stopped = True
            original_ln_stop()

        self.hinata_engine.stop = hinata_stop
        self.libra_nina_engine.stop = ln_stop

        self.manager.stop()
        assert hinata_stopped is True
        assert libra_nina_stopped is True
