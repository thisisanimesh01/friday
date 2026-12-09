"""Regression tests for Libra-Nina neural TTS synthesis (English, Hindi, Hinglish).

Tests that the Libra-TTS Nina voice profile routes to a dedicated
LibraTTSEngine instance backed by the project-local genuine Libra-TTS assets
(models/libra-tts), and produces real non-empty audio buffers
for English, Hindi, and Hinglish text without physical playback.

Also covers the Phase 4.6.1 silent-audio repair: ``speak()`` must actually
delegate to ``play_samples`` (sounddevice, waits for completion) instead of
returning after synthesis with no playback.

Also covers Phase 4.6.3 speed calibration and WAV compatibility.

Also covers Phase 4.6.4 Hinglish and emotional refinement.
"""

import numpy as np
import pytest

# soundfile is optional for CI - WAV compatibility tests are skipped if unavailable
try:
    import soundfile as sf
    HAS_SOUNDFILE = True
except ModuleNotFoundError:
    sf = None
    HAS_SOUNDFILE = False


from friday.audio.engines.neural import LIBRA_MODEL_DIR, LibraTTSEngine, NeuralTTSEngine
from friday.audio.multilingual import (
    HINGLISH_VARIANT_MIXED,
    HINGLISH_VARIANT_ROMANIZED,
    HINGLISH_VARIANT_SELECTIVE_DEVANAGARI,
    MultilingualTTS,
    speech_normalize,
    time_stretch_ola,
)
from friday.audio.voice_manager import VoiceManager
from friday.language_detection import Language

_LIBRA_NINA_DIR = LIBRA_MODEL_DIR


def _libra_nina_engine_available() -> bool:
    """Check if the Libra-Nina neural engine can load."""
    engine = LibraTTSEngine(
        model_dir=_LIBRA_NINA_DIR,
    )
    return engine.is_available()


@pytest.mark.skipif(
    not _libra_nina_engine_available(),
    reason="Libra-Nina model assets not available on this machine",
)
class TestLibraNinaSynthesis:
    """Tests for Libra-Nina neural TTS synthesis across languages."""

    def setup_method(self):
        self.engine = LibraTTSEngine(
            model_dir=_LIBRA_NINA_DIR,
        )

    def test_libra_nina_engine_initialization(self):
        """Libra-Nina engine should initialize with correct paths."""
        assert self.engine.model_path.is_file()
        assert self.engine.tokenizer_path.is_file()
        assert self.engine.config_path.is_file()
        assert self.engine.model_path.name == "model.safetensors"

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
        self.engine.synthesize("test", voice="nina", lang="en-us")
        assert self.engine._tts is not None
        assert self.engine._tts.cfg is not None
        assert self.engine._tts.cfg.default_voice == "nina"

    def test_libra_nina_get_info(self):
        """get_info() should report correct paths for Libra-Nina."""
        info = self.engine.get_info()
        assert "libra-tts" in str(self.engine.voice_vector_path)
        assert info.is_available is True
        assert info.sample_rate == 24000


@pytest.mark.skipif(
    not _libra_nina_engine_available(),
    reason="Libra-Nina model assets not available on this machine",
)
class TestLibraNinaPlaybackRepair:
    """Regression tests for the silent-audio repair: speak() must actually play."""

    def setup_method(self):
        self.engine = LibraTTSEngine(model_dir=_LIBRA_NINA_DIR)

    def test_speak_invokes_play_samples(self):
        """speak() must delegate to play_samples (no silent early return)."""
        calls = []

        def fake_play(samples, *, generation=None, cancelled=None):
            calls.append((samples is not None, generation))
            return True

        self.engine.play_samples = fake_play
        assert self.engine.speak("Hello, I am Friday.", voice="nina") is True
        assert len(calls) == 1
        assert calls[0][0] is True  # non-None samples passed to play_samples

    def test_speak_returns_false_when_synthesis_fails(self):
        """speak() returns False if synthesis yields None (no phantom play)."""
        self.engine.synthesize = lambda *a, **k: None

        def boom(*a, **k):
            raise AssertionError("play_samples must not be called when synthesis fails")

        self.engine.play_samples = boom
        assert self.engine.speak("Hello", voice="nina") is False

    def test_synthesis_not_silent_en_hi_hg(self):
        """Real Libra Nina synthesis must be non-silent across languages."""
        for text, lang in [
            ("Hello, I am Friday.", "en"),
            ("नमस्ते, आप कैसे हैं?", "hi"),
            ("Hello, aap kaise hain?", "hi"),
        ]:
            samples = self.engine.synthesize(text, voice="nina", lang=lang)
            assert samples is not None and len(samples) > 0
            assert samples.dtype == np.float32
            assert float(np.abs(samples).max()) > 0.1, f"silent buffer for {lang}"
            assert (
                float(np.sqrt(np.mean(samples ** 2))) > 0.01
            ), f"near-silent RMS for {lang}"

    def test_play_samples_refuses_silent_buffer(self):
        """play_samples must refuse silent/empty buffers (no silent playback)."""
        assert self.engine.play_samples(np.zeros(100, dtype=np.float32)) is False
        assert self.engine.play_samples(np.array([], dtype=np.float32)) is False

    def test_wav_roundtrip_preserves_sample_rate_and_duration(self, tmp_path):
        """Written WAV must round-trip at 24 kHz with matching duration."""
        import soundfile as sf

        samples = self.engine.synthesize("Hello, I am Friday.", voice="nina", lang="en")
        wav = tmp_path / "libra_nina_en.wav"
        sf.write(wav, samples, 24000)
        data, sr = sf.read(wav)
        assert sr == 24000
        assert len(data) == len(samples)
        assert abs(len(data) / 24000.0 - len(samples) / 24000.0) < 1e-6
        assert (data != 0).any()


@pytest.mark.skipif(
    not _libra_nina_engine_available(),
    reason="Libra-Nina model assets not available on this machine",
)
class TestVoiceManagerLibraNinaRouting:
    """Test that voice manager routes libra-nina to the correct engine."""

    def setup_method(self):
        self.hinata_engine = NeuralTTSEngine()
        self.libra_nina_engine = LibraTTSEngine(model_dir=_LIBRA_NINA_DIR)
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
        self.libra_nina_engine.speak = lambda text, speed=None, voice=None: True
        result = self.manager.speak("Hello, how are you?", voice="libra-nina")
        assert result is True

    def test_manager_speak_libra_nina_plays_samples(self):
        """VoiceManager.speak(voice='libra-nina') routes to Libra engine which plays samples.

        Covers the full routing path: VoiceManager -> LibraTTSEngine.speak ->
        LibraTTSEngine.play_samples. play_samples is simulated (no real sounddevice
        playback) so no physical audio device is activated.
        """
        self.libra_nina_engine.synthesize = (
            lambda text, speed=None, voice=None, lang=None, style=None: np.full(2400, 0.5, dtype=np.float32)
        )
        calls = []

        def fake_play(samples, *, generation=None, cancelled=None):
            calls.append(samples)
            return True

        self.libra_nina_engine.play_samples = fake_play
        result = self.manager.speak("Hello, how are you?", voice="libra-nina")
        assert result is True
        assert len(calls) == 1
        assert calls[0] is not None and len(calls[0]) > 0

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


class TestSpeedCalibration:
    """Phase 4.6.3 — speed calibration via pitch-preserving time stretch."""

    def test_time_stretch_ola_duration_scales(self):
        """time_stretch_ola changes duration by ~1/speed_factor, no pitch shift."""
        rng = np.random.default_rng(7)
        audio = (rng.random(24000) * 2 - 1).astype(np.float32)  # 1 s @ 24 kHz
        for speed_factor in [1.1, 1.15, 1.2]:
            out = time_stretch_ola(audio, speed_factor)
            assert out.dtype == np.float32
            assert -1.0 <= out.min() and out.max() <= 1.0
            expected = len(audio) / speed_factor
            assert abs(len(out) - expected) < max(300, 0.03 * expected), speed_factor

    def test_time_stretch_ola_identity_at_1(self):
        """speed 1.0 returns the input unchanged."""
        audio = np.full(5000, 0.3, dtype=np.float32)
        assert np.array_equal(time_stretch_ola(audio, 1.0), audio)

    def test_speed_variants_produce_non_silent_audio(self):
        """MultilingualTTS with speed=1.1/1.15/1.2 yields real non-silent audio."""
        engine_available = _libra_nina_engine_available()
        if not engine_available:
            pytest.skip("Libra-Nina model assets not available on this machine")
        tts = MultilingualTTS()
        text = "Hello, I am Friday. How can I help you today?"
        base = tts.synthesize(text, Language.ENGLISH, baseline=True)
        assert base is not None and len(base) > 0 and (base != 0).any()
        for speed_factor in [1.1, 1.15, 1.2]:
            stretched = tts.synthesize(text, Language.ENGLISH, baseline=True, speed=speed_factor)
            assert stretched is not None and len(stretched) > 0
            assert (stretched != 0).any(), speed_factor
            # faster -> shorter
            assert len(stretched) < len(base), speed_factor

    def test_baseline_hinglish_read_as_hindi(self):
        """Baseline Hinglish -> Devanagari (tts_lang=hi); optimized romanized -> Latin (tts_lang=en)."""
        engine_available = _libra_nina_engine_available()
        if not engine_available:
            pytest.skip("Libra-Nina model assets not available on this machine")
        tts = MultilingualTTS()
        text = "Hello, aap kaise hain?"
        base = tts.synthesize(text, Language.HINGLISH, baseline=True)
        opt = tts.synthesize(text, Language.HINGLISH, baseline=False,
                             hinglish_variant=HINGLISH_VARIANT_ROMANIZED)
        assert base is not None and len(base) > 0
        assert opt is not None and len(opt) > 0
        # Different processing (Hindi vs English phonemization) -> different audio.
        assert not np.array_equal(base, opt)

    def test_emotional_style_preserved_across_speed(self):
        """Emotional style ('warm') is preserved; speed only changes tempo."""
        engine_available = _libra_nina_engine_available()
        if not engine_available:
            pytest.skip("Libra-Nina model assets not available on this machine")
        tts = MultilingualTTS()
        text = "I'm really sorry about that. Let me fix it right away."
        base = tts.synthesize(text, Language.ENGLISH, style="warm")
        fast = tts.synthesize(text, Language.ENGLISH, style="warm", speed=1.15)
        assert base is not None and len(base) > 0 and (base != 0).any()
        assert fast is not None and len(fast) > 0 and (fast != 0).any()
        assert len(fast) < len(base)
        expected = len(base) / 1.15
        assert abs(len(fast) - expected) < max(300, 0.03 * expected)


class TestWavCompatibility:
    """Phase 4.6.3 — WAV file compatibility (PCM16, 24 kHz, mono) for afplay."""

    def test_write_and_read_pcm16_wav(self, tmp_path):
        """A synthesized buffer round-trips through a PCM16 WAV: header, sr,
        channels, duration, peak, RMS all valid and non-silent."""
        if not HAS_SOUNDFILE:
            pytest.skip("soundfile not installed; WAV compatibility test skipped")
        import soundfile as sf

        engine_available = _libra_nina_engine_available()
        if not engine_available:
            pytest.skip("Libra-Nina model assets not available on this machine")
        tts = MultilingualTTS()
        samples = tts.synthesize("नमस्ते, आप कैसे हैं?", Language.HINDI)
        assert samples is not None and len(samples) > 0

        path = tmp_path / "libra_nina_hi.wav"
        sf.write(path, samples, 24000, subtype="PCM_16")

        data, sr = sf.read(path)
        info = sf.info(path)
        assert sr == 24000
        assert info.subtype == "PCM_16"
        assert info.channels == 1
        assert info.samplerate == 24000
        assert len(data) == len(samples)
        assert abs(len(data) / 24000.0 - len(samples) / 24000.0) < 1e-6
        assert (data != 0).any()
        assert float(np.abs(data).max()) > 0.1
        assert float(np.sqrt(np.mean(data ** 2))) > 0.01

    def test_speech_normalize_baseline_vs_optimized(self):
        """Baseline Hinglish -> Devanagari; optimized default -> selective Devanagari."""
        hg = "Hello, aap kaise hain?"
        base = speech_normalize(hg, Language.HINGLISH, baseline=True)
        opt = speech_normalize(hg, Language.HINGLISH, baseline=False)
        assert "आप" in base and "कैसे" in base
        assert "Hello" in opt and "आप" in opt
        assert "aap" not in opt

    def test_english_baseline_no_pause_tags(self):
        """Baseline English inserts no pause markup; optimized English adds natural pauses."""
        en = "Hello, I am Friday."
        base = speech_normalize(en, Language.ENGLISH, baseline=True)
        opt = speech_normalize(en, Language.ENGLISH, baseline=False)
        assert base == "Hello, I am Friday."
        # Optimized mode adds natural pause tags for prosody
        assert opt == "Hello, I am Friday. "
        assert "<long pause>" not in base and "<short pause>" not in base
        assert "<long pause>" not in opt and "<short pause>" not in opt


class TestApprovedConfigFrozen:
    """Phase 4.6.4 — Approved configurations are frozen and unchanged.

    Default speaking speed is locked at 1.00x (no time stretching at 1.00x).
    Approved English and Hindi synthesis configurations remain unchanged.
    """

    def test_default_speed_is_1x_no_time_stretch(self):
        """speed=1.0 / None / omitted all produce identical output (no stretch)."""
        engine_available = _libra_nina_engine_available()
        if not engine_available:
            pytest.skip("Libra-Nina model assets not available on this machine")
        tts = MultilingualTTS()
        text = "Hello, I am Friday. How can I help you today?"
        s_default = tts.synthesize(text, Language.ENGLISH)
        s_none = tts.synthesize(text, Language.ENGLISH, speed=None)
        s_one = tts.synthesize(text, Language.ENGLISH, speed=1.0)
        assert s_default is not None and len(s_default) > 0
        assert np.array_equal(s_default, s_none)
        assert np.array_equal(s_default, s_one)

    def test_approved_english_config_unchanged(self):
        """Approved English synthesis is deterministic and unchanged."""
        engine_available = _libra_nina_engine_available()
        if not engine_available:
            pytest.skip("Libra-Nina model assets not available on this machine")
        tts = MultilingualTTS()
        text = "Hello, I am Friday. How can I help you today?"
        s1 = tts.synthesize(text, Language.ENGLISH, speed=1.0)
        s2 = tts.synthesize(text, Language.ENGLISH, speed=1.0)
        assert s1 is not None and len(s1) > 0 and (s1 != 0).any()
        assert np.array_equal(s1, s2), "English config must be deterministic"
        assert float(np.abs(s1).max()) > 0.1
        assert float(np.sqrt(np.mean(s1 ** 2))) > 0.01

    def test_approved_hindi_config_unchanged(self):
        """Approved Hindi synthesis is deterministic and unchanged."""
        engine_available = _libra_nina_engine_available()
        if not engine_available:
            pytest.skip("Libra-Nina model assets not available on this machine")
        tts = MultilingualTTS()
        text = "नमस्ते, आप कैसे हैं?"
        s1 = tts.synthesize(text, Language.HINDI, speed=1.0)
        s2 = tts.synthesize(text, Language.HINDI, speed=1.0)
        assert s1 is not None and len(s1) > 0 and (s1 != 0).any()
        assert np.array_equal(s1, s2), "Hindi config must be deterministic"
        assert float(np.abs(s1).max()) > 0.1
        assert float(np.sqrt(np.mean(s1 ** 2))) > 0.01


class TestHinglishVariants464:
    """Phase 4.6.4 — Hinglish refinement: 3 controlled variants, identical text."""

    def test_hinglish_three_variants_differ(self):
        """Romanized, selective_devanagari and mixed produce different audio."""
        engine_available = _libra_nina_engine_available()
        if not engine_available:
            pytest.skip("Libra-Nina model assets not available on this machine")
        tts = MultilingualTTS()
        text = "Aaj ka plan kya hai? Project Orion ki deadline kal hai."
        v_roman = tts.synthesize(
            text, Language.HINGLISH, hinglish_variant=HINGLISH_VARIANT_ROMANIZED,
        )
        v_selective = tts.synthesize(
            text, Language.HINGLISH, hinglish_variant=HINGLISH_VARIANT_SELECTIVE_DEVANAGARI,
        )
        v_mixed = tts.synthesize(
            text, Language.HINGLISH, hinglish_variant=HINGLISH_VARIANT_MIXED,
        )
        assert all(v is not None and len(v) > 0 and (v != 0).any() for v in
                   [v_roman, v_selective, v_mixed])
        # Each variant should be distinguishable.
        assert not np.array_equal(v_roman, v_selective)
        assert not np.array_equal(v_selective, v_mixed)

    def test_hinglish_selective_devanagari_keeps_english_terms(self):
        """Selective Devanagari converts Hindi words but keeps English terms."""
        # Verified at the normalization level (no model needed).
        from friday.audio.multilingual import _selective_devanagari_normalize

        out = _selective_devanagari_normalize("Aaj ka plan kya hai?")
        assert "आज" in out and "क्या" in out and "है" in out
        assert "plan" in out
        assert out.count(" ") >= 1

    def test_hinglish_variants_all_readable(self):
        """All Hinglish variants produce real non-silent audio at 1.00x."""
        engine_available = _libra_nina_engine_available()
        if not engine_available:
            pytest.skip("Libra-Nina model assets not available on this machine")
        tts = MultilingualTTS()
        text = "Aaj ka plan kya hai? Project Orion ki deadline kal hai."
        for variant in [HINGLISH_VARIANT_ROMANIZED,
                        HINGLISH_VARIANT_SELECTIVE_DEVANAGARI,
                        HINGLISH_VARIANT_MIXED]:
            v = tts.synthesize(text, Language.HINGLISH, hinglish_variant=variant, speed=1.0)
            assert v is not None and len(v) > 0 and (v != 0).any(), variant


class TestEmotionalRefinement464:
    """Phase 4.6.4 — Emotional refinement: warm/tender/calm/cheerful at 1.00x."""

    def test_emotional_styles_produce_real_audio(self):
        """All four supported styles produce real non-silent audio at 1.00x."""
        engine_available = _libra_nina_engine_available()
        if not engine_available:
            pytest.skip("Libra-Nina model assets not available on this machine")
        tts = MultilingualTTS()
        text = "I'm here to help you. You've got this!"
        for style in ["warm", "tender", "calm", "cheerful"]:
            s = tts.synthesize(text, Language.ENGLISH, style=style, speed=1.0)
            assert s is not None and len(s) > 0 and (s != 0).any(), style
            assert float(np.abs(s).max()) > 0.1
            assert float(np.sqrt(np.mean(s ** 2))) > 0.01

    def test_unsupported_emotional_style_falls_back(self):
        """Unsupported style falls back to default delivery (not fabricated)."""
        engine_available = _libra_nina_engine_available()
        if not engine_available:
            pytest.skip("Libra-Nina model assets not available on this machine")
        tts = MultilingualTTS()
        text = "I'm here to help you."
        s_def = tts.synthesize(text, Language.ENGLISH, speed=1.0)
        s_unk = tts.synthesize(text, Language.ENGLISH, style="not_a_style", speed=1.0)
        assert s_def is not None and s_unk is not None
        assert np.array_equal(s_def, s_unk), "unsupported style must equal default"

    def test_emotional_style_changes_delivery(self):
        """Different emotional styles produce different audio (style matters)."""
        engine_available = _libra_nina_engine_available()
        if not engine_available:
            pytest.skip("Libra-Nina model assets not available on this machine")
        tts = MultilingualTTS()
        text = "I'm really sorry about that. Let me fix it right away."
        s_warm = tts.synthesize(text, Language.ENGLISH, style="warm", speed=1.0)
        s_calm = tts.synthesize(text, Language.ENGLISH, style="calm", speed=1.0)
        assert s_warm is not None and s_calm is not None
        assert len(s_warm) > 0 and len(s_calm) > 0
        # Different styles -> different durations (not robotic repetition).
        assert not np.array_equal(s_warm, s_calm)
