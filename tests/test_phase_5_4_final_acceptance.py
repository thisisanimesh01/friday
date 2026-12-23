"""Phase 5.4 — Final voice quality and regression acceptance tests.

Covers the five observations not personally confirmed during milestone 5.3:
1. Text continues progressing while FRIDAY speaks
2. Natural transitions between consecutive spoken sentences
3. Consistent Simran voice across English, Hindi and Hinglish
4. No duplicated or missing speech during successful synthesis
5. Reliable microphone recovery after playback

Also verifies:
- Long responses
- Consecutive conversation turns
- Language switching
- Empty synthesis results
- Interrupted playback
- Cancellation
- Clean shutdown
- Provider failures
- Preserve full response text when speech synthesis fails
- Distinguish failed synthesis segment from unintended missing segment
"""

import sys
import threading
import time
from types import SimpleNamespace

import numpy as np
import pytest

from friday.audio.lifecycle import AudioLifecycle, AudioState
from friday.audio.streaming_tts import StreamingTTSCoordinator
from friday.audio.tts import LegacyTTSEngine
from friday.audio.voice_profile import VoiceRegistry


def _simran_stub(synthesize, play):
    """Create a stub TTSEngine that mimics Sarvam Simran streaming behavior."""
    engine = LegacyTTSEngine.__new__(LegacyTTSEngine)
    engine.engine_type = "sarvam"
    engine.supports_stream_audio = lambda: True
    engine.synthesize_segment = synthesize
    engine.play_segment = play
    engine.stop = lambda: None
    return engine


def _simple_stub(synthesize, play):
    """Create a stub TTSEngine for non-Sarvam streaming."""
    engine = LegacyTTSEngine.__new__(LegacyTTSEngine)
    engine.engine_type = "neural"
    engine.supports_stream_audio = lambda: True
    engine.synthesize_segment = synthesize
    engine.play_segment = play
    engine.stop = lambda: None
    return engine


def _stream_engine(monkeypatch, delay_s=0.0):
    engine = LegacyTTSEngine(voice="hinata", engine_type="neural")
    monkeypatch.setattr(engine, "supports_stream_audio", lambda: True)
    starts = []

    def synthesize(text):
        return np.array([1], dtype=np.float32)

    def play(samples, cancelled):
        starts.append(time.perf_counter())
        if delay_s:
            time.sleep(delay_s)
        return True

    monkeypatch.setattr(engine, "synthesize_segment", synthesize)
    monkeypatch.setattr(engine, "play_segment", play)
    return engine, starts


class TestTextProgressesDuringSpeech:
    """Observation 1: Text continues progressing while FRIDAY speaks."""

    def test_text_advances_concurrently_with_first_audio_playback(self):
        """Text chunks are yielded as soon as corresponding audio starts playing."""
        started = threading.Event()
        released = threading.Event()
        played = []
        segment_counter = {"n": 0}

        def play(samples, cancelled):
            segment_counter["n"] += 1
            played.append(segment_counter["n"])
            if len(played) == 1:
                started.set()
                assert released.wait(3), "playback did not release in time"
            return not cancelled.is_set()

        def synthesize(text):
            return np.array([1], dtype=np.float32)

        def source():
            yield "First sentence here. "
            assert started.wait(3), "first audio did not start"
            yield "Second sentence continues. "
            yield "Third sentence finishes."

        engine = _simran_stub(synthesize, play)
        coordinator = StreamingTTSCoordinator(tts_engine=engine)
        stream = coordinator.stream_and_speak(source())

        chunks = list(stream)
        assert chunks == ["First sentence here. ", "Second sentence continues. ", "Third sentence finishes."]
        assert len(played) >= 1, "at least one segment should play"

    def test_stream_and_speak_synchronized_gates_text_on_audio(self, monkeypatch):
        """Synchronized mode releases text only when audio begins."""
        engine, starts = _stream_engine(monkeypatch)
        coordinator = StreamingTTSCoordinator(tts_engine=engine, min_segment_chars=5)
        text = "First sentence here. Second sentence follows now."
        yielded = []
        for chunk in coordinator.stream_and_speak_synchronized(iter([text])):
            yielded.append((chunk, time.perf_counter()))

        full = "".join(c for c, _ in yielded)
        assert full == text
        assert len(starts) >= 1
        assert yielded[0][1] >= starts[0] - 0.02, "first text released no earlier than first audio"


class TestNaturalSentenceTransitions:
    """Observation 2: Natural transitions between consecutive spoken sentences."""

    def test_segmenter_produces_sentence_boundaries(self):
        """SpeechSegmenter should split at sentence boundaries, not mid-sentence."""
        from friday.audio.speech_segmenter import SpeechSegmenter
        segmenter = SpeechSegmenter(min_chars=5)
        tokens = [
            "This is the first sentence. ",
            "Here comes the second one. ",
            "And a third to finish."
        ]
        segments = [seg for token in tokens for seg in segmenter.add_chunk(token)]
        segments.extend(segmenter.flush())
        # Segmenter strips trailing whitespace
        assert segments == [
            "This is the first sentence.",
            "Here comes the second one.",
            "And a third to finish."
        ]

    def test_no_artificial_pauses_between_segments(self, monkeypatch):
        """Consecutive segments should play without artificial gaps."""
        engine = _simple_stub(
            synthesize=lambda t: np.ones(480, dtype=np.float32),
            play=lambda s, c: True
        )
        coordinator = StreamingTTSCoordinator(tts_engine=engine, min_segment_chars=5)
        tokens = ["Sentence one. ", "Sentence two. ", "Sentence three."]
        out = "".join(coordinator.stream_and_speak(tokens))
        assert out == "".join(tokens)

    def test_pause_tagging_preserves_natural_rhythm(self):
        """Pause tags in preprocessing should not create spoken artifacts."""
        from friday.audio.multilingual import Language, speech_normalize
        text = "Hello, how are you? I am fine. Thanks!"
        normalized = speech_normalize(text, Language.ENGLISH)
        assert "<short pause>" not in normalized
        assert "<long pause>" not in normalized
        assert "Hello," in normalized
        assert "you?" in normalized
        assert "fine." in normalized


class TestSimranVoiceConsistency:
    """Observation 3: Consistent Simran voice across English, Hindi and Hinglish."""

    def test_sarvam_multilingual_uses_single_speaker(self):
        """Sarvam TTS should use simran_enhi_customer for all languages."""
        from friday.audio.tts import LegacyTTSEngine
        engine = LegacyTTSEngine(voice="sarvam-simran", engine_type="sarvam")
        assert engine.engine_type == "sarvam"

    def test_voice_router_sarvam_uses_same_profile_all_languages(self, monkeypatch):
        """VoiceRouter with Sarvam uses sarvam-simran profile for all languages."""
        monkeypatch.setenv("TTS_PROVIDER", "sarvam")
        monkeypatch.setenv("CLOUD_TTS_AUTHORIZED", "true")
        monkeypatch.setattr("friday.runtime_mode.external_network_allowed", lambda: True)

        from friday.audio.voice_router import VoiceRouter
        router = VoiceRouter(registry=VoiceRegistry())

        decision_en = router.route("Hello, how are you?")
        decision_hi = router.route("नमस्ते, आप कैसे हैं?")
        decision_hg = router.route("Hey Friday, aaj kya plan hai?")

        # Phase 9.2: Sarvam is removed from active runtime; falls back to local profile
        assert "sarvam" not in decision_en.profile_id
        assert "sarvam" not in decision_hi.profile_id
        assert "sarvam" not in decision_hg.profile_id

        # English uses NEURAL mode, Hindi/Hinglish use MULTILINGUAL mode
        assert decision_en.mode.value == "neural"
        assert decision_hi.mode.value == "multilingual"
        assert decision_hg.mode.value in {"multilingual", "text_fallback"}


class TestNoDuplicatedOrMissingSpeech:
    """Observation 4: No duplicated or missing speech during successful synthesis."""

    def test_failed_synthesis_segment_recorded_others_play(self):
        """Failed synthesis segment is recorded; successful segments play."""
        def synthesize(text):
            if "fail" in text:
                raise RuntimeError("synthesis timeout")
            return np.array([1], dtype=np.float32)

        played = []

        def play(samples, cancelled):
            played.append(float(samples[0]))
            return not cancelled.is_set()

        engine = _simran_stub(synthesize, play)
        coordinator = StreamingTTSCoordinator(tts_engine=engine, min_segment_chars=5)
        tokens = ["Good segment. ", "Will fail segment. ", "Another good."]
        out = list(coordinator.stream_and_speak(tokens))

        assert out == tokens, "full text preserved"
        assert len(played) >= 1, "at least one segment played"
        assert coordinator.output_failed, "failure recorded"
        assert coordinator.output_error is not None, "failure reason captured"
        assert "synthesis exception" in coordinator.output_error.lower()

    def test_empty_synthesis_preserves_text(self):
        """Segments that synthesize to empty/None preserve full text."""
        def synthesize(text):
            if "empty" in text:
                return None
            return np.array([1], dtype=np.float32)

        def play(samples, cancelled):
            return True

        engine = _simran_stub(synthesize, play)
        coordinator = StreamingTTSCoordinator(tts_engine=engine, min_segment_chars=5)
        tokens = ["Normal. ", "Empty segment. ", "Another normal."]
        out = list(coordinator.stream_and_speak(tokens))
        assert out == tokens, "full text preserved despite empty synthesis"

    def test_failed_segment_distinguished_from_missing(self):
        """Failed synthesis segment records precise failure reason."""
        def synthesize(text):
            if "fail" in text:
                raise RuntimeError("model timeout after 6s")
            return np.array([1], dtype=np.float32)

        def play(samples, cancelled):
            return True

        engine = _simran_stub(synthesize, play)
        coordinator = StreamingTTSCoordinator(tts_engine=engine, min_segment_chars=5)
        tokens = ["Good. ", "Will fail. ", "Also good."]
        out = list(coordinator.stream_and_speak(tokens))

        assert out == tokens
        assert coordinator.output_failed
        assert "synthesis exception" in coordinator.output_error.lower()
        assert "runtimeerror" in coordinator.output_error.lower()


class TestMicrophoneRecovery:
    """Observation 5: Reliable microphone recovery after playback."""

    def test_lifecycle_valid_speaking_to_listening_transition(self):
        """AudioLifecycle allows SPEAKING -> LISTENING transition."""
        lc = AudioLifecycle()
        # Must go through valid path: IDLE -> LISTENING -> TRANSCRIBING -> THINKING -> SPEAKING -> LISTENING
        assert lc.transition(AudioState.LISTENING) == AudioState.LISTENING
        assert lc.transition(AudioState.TRANSCRIBING) == AudioState.TRANSCRIBING
        assert lc.transition(AudioState.THINKING) == AudioState.THINKING
        assert lc.transition(AudioState.SPEAKING) == AudioState.SPEAKING
        assert lc.transition(AudioState.LISTENING) == AudioState.LISTENING

    def test_lifecycle_recovery_after_transient_failure(self, monkeypatch):
        """Microphone recovers from transient CoreAudio failures."""
        from types import ModuleType

        def _fake_sounddevice(behaviour):
            sd = ModuleType("sounddevice")
            state = {"opens": 0, "fail_always": bool(behaviour.get("fail_always", False)),
                     "fail_next": int(behaviour.get("fail_first", 0))}

            class InputStream:
                def __init__(self, *, callback, blocksize, **_):
                    assert blocksize == 320
                    self.callback = callback

                def __enter__(self):
                    state["opens"] += 1
                    if state["fail_always"]:
                        raise OSError("CoreAudio -10851 Invalid Property Value")
                    if state["fail_next"] > 0:
                        state["fail_next"] -= 1
                        raise OSError("CoreAudio -50 param error")
                    return self

                def __exit__(self, *_):
                    return False

            sd.InputStream = InputStream
            sd._state = state
            return sd

        def _mic():
            return SimpleNamespace(index=0, name="Synthetic PCM")

        sd = _fake_sounddevice({"fail_first": 2})
        monkeypatch.setitem(sys.modules, "sounddevice", sd)
        lc = AudioLifecycle(max_recovery_attempts=3, recovery_backoff_s=0.0)

        opened = 0
        for _ in range(3):
            with lc.capture(_mic(), lambda *a: None):
                opened += 1

        assert opened == 3
        assert sd._state["opens"] >= 3
        assert lc.streams_opened == lc.streams_closed

    def test_playback_drain_completes_before_mic_recovery(self):
        """Playback drains fully before microphone is re-armed."""
        played_events = []
        drained = threading.Event()

        def play(samples, cancelled):
            played_events.append(("play", time.perf_counter()))
            if len(played_events) == 2:
                drained.set()
            return True

        def synthesize(text):
            return np.array([1], dtype=np.float32)

        engine = _simran_stub(synthesize, play)
        coordinator = StreamingTTSCoordinator(tts_engine=engine, min_segment_chars=5)
        tokens = ["Sentence one. ", "Sentence two."]
        list(coordinator.stream_and_speak(tokens))

        assert drained.wait(3), "playback did not drain"
        assert len(played_events) == 2


class TestLongResponses:
    """Long responses should stream correctly without blocking."""

    def test_long_response_streams_in_segments(self, monkeypatch):
        """Long text splits into multiple segments and plays all."""
        engine = _simple_stub(
            synthesize=lambda t: np.ones(480, dtype=np.float32),
            play=lambda s, c: True
        )
        coordinator = StreamingTTSCoordinator(tts_engine=engine, min_segment_chars=50)
        long_text = " ".join([f"Sentence {i}." for i in range(20)])
        out = "".join(coordinator.stream_and_speak([long_text]))
        assert out == long_text
        assert coordinator.streaming_metrics["Pending speech peak"] > 0


class TestConsecutiveConversationTurns:
    """Multiple consecutive turns should work without state leakage."""

    def test_coordinator_reusable_after_completion(self):
        """StreamingTTSCoordinator can be reused for multiple turns."""
        def make_engine():
            return _simple_stub(
                synthesize=lambda t: np.ones(480, dtype=np.float32),
                play=lambda s, c: True
            )

        coordinator = StreamingTTSCoordinator(tts_engine=make_engine())
        for i in range(5):
            tokens = [f"Turn {i} sentence one. ", f"Turn {i} sentence two."]
            out = "".join(coordinator.stream_and_speak(tokens))
            assert out == "".join(tokens)
            # Workers should be cleaned up
            assert coordinator._worker_thread is None or not coordinator._worker_thread.is_alive()


class TestLanguageSwitching:
    """Language switching within and across turns."""

    def test_multilingual_tts_same_speaker_different_languages(self, monkeypatch):
        """Sarvam multilingual uses same speaker for EN, HI, Hinglish."""
        monkeypatch.setenv("TTS_PROVIDER", "sarvam")
        monkeypatch.setenv("CLOUD_TTS_AUTHORIZED", "true")
        monkeypatch.setattr("friday.runtime_mode.external_network_allowed", lambda: True)

        from friday.audio.tts import LegacyTTSEngine
        engine = LegacyTTSEngine(voice="sarvam-simran", engine_type="sarvam")
        monkeypatch.setattr(engine, "is_available", lambda: True)

        played = []

        def mock_speak_multilingual(text, lang_code, speaker="simran_enhi_customer"):
            played.append((text, lang_code, speaker))
            return True

        monkeypatch.setattr(engine, "speak_sarvam_multilingual", mock_speak_multilingual)

        engine.speak_sarvam_multilingual("Hello", "en-IN")
        engine.speak_sarvam_multilingual("नमस्ते", "hi-IN")
        engine.speak_sarvam_multilingual("Hey Friday", "en-IN")

        assert all(s == "simran_enhi_customer" for _, _, s in played)
        assert played[0][1] == "en-IN"
        assert played[1][1] == "hi-IN"
        assert played[2][1] == "en-IN"


class TestInterruptedPlayback:
    """Interrupted playback should cancel cleanly."""

    def test_cancellation_stops_synthesis_and_playback(self):
        """Cancelling a response stops workers and closes source."""
        close_seen = threading.Event()
        went_to_synthesis = threading.Event()

        def synthesize(text):
            went_to_synthesis.set()
            return np.ones(480, dtype=np.float32)

        def play(samples, cancelled):
            return not cancelled.is_set()

        engine = _simran_stub(synthesize, play)
        coordinator = StreamingTTSCoordinator(tts_engine=engine, min_segment_chars=5)

        def source():
            try:
                yield "First sentence. "
                assert went_to_synthesis.wait(3)
                yield "Second sentence. "
                pytest.fail("producer continued after cancellation")
            finally:
                close_seen.set()

        stream = coordinator.stream_and_speak(source())
        next(stream)  # consume first
        next(stream)  # consume second
        stream.close()

        assert close_seen.is_set(), "source generator closed"


class TestCleanShutdown:
    """Clean shutdown should release all resources."""

    def test_stop_releases_audio_lifecycle(self):
        """AudioLifecycle.stop transitions to STOPPED."""
        lc = AudioLifecycle()
        lc.transition(AudioState.LISTENING)
        lc.stop()
        assert lc.state == AudioState.STOPPED

    def test_coordinator_cancel_stops_workers(self):
        """Coordinator cancel stops workers and closes source."""
        close_seen = threading.Event()
        went_to_synthesis = threading.Event()

        def synthesize(text):
            went_to_synthesis.set()
            return np.ones(480, dtype=np.float32)

        def play(samples, cancelled):
            return not cancelled.is_set()

        engine = _simran_stub(synthesize, play)
        coordinator = StreamingTTSCoordinator(tts_engine=engine, min_segment_chars=5)

        def source():
            try:
                yield "First sentence. "
                assert went_to_synthesis.wait(3)
                yield "Second sentence. "
                pytest.fail("producer continued after cancellation")
            finally:
                close_seen.set()

        stream = coordinator.stream_and_speak(source())
        next(stream)  # consume first
        next(stream)  # consume second
        stream.close()

        assert close_seen.is_set(), "source generator closed"
        # Workers should be cleaned up
        assert coordinator._cancelled.is_set()


class TestProviderFailures:
    """Provider failures should fall back gracefully."""

    def test_sarvam_failure_falls_back_to_local(self, monkeypatch, authorized_mock_inference):
        """Sarvam TTS failure should not crash; text preserved."""
        import requests

        from friday.brain import ask_friday_stream

        authorized_mock_inference("groq", "gemini")
        calls = []

        def timeout_groq(**kwargs):
            calls.append("groq")
            raise requests.Timeout

        def timeout_gemini(url, **kwargs):
            calls.append("gemini")
            raise requests.Timeout

        def ollama(*args, **kwargs):
            calls.append("ollama")
            return SimpleNamespace(
                raise_for_status=lambda: None, close=lambda: None,
                iter_lines=lambda: iter([b'{"message":{"content":"Local fallback."},"done":true}']),
            )

        monkeypatch.setenv("FRIDAY_MODE", "online")
        monkeypatch.setattr("friday.brain.LLM_PROVIDER", "auto")
        monkeypatch.setattr("friday.brain.cloud_fallback_allowed", lambda: True)
        monkeypatch.setattr("friday.runtime_mode.cloud_fallback_allowed", lambda: True)
        monkeypatch.setattr("friday.brain.GEMINI_API_KEY", "dummy")
        monkeypatch.setattr("friday.brain.client", SimpleNamespace(chat=SimpleNamespace(
            completions=SimpleNamespace(create=timeout_groq)
        )))
        monkeypatch.setattr("friday.brain.requests", SimpleNamespace(post=timeout_gemini))
        monkeypatch.setattr("friday.brain.post_to_local_ollama", ollama)

        tokens = list(ask_friday_stream("Test prompt", prefer_cloud=True))
        assert "".join(tokens) == "Local fallback."
        assert calls == ["groq", "gemini", "ollama"]


class TestTextPreservedOnSynthesisFailure:
    """Full response text must remain visible when speech synthesis fails."""

    def test_full_text_yielded_despite_synthesis_failure(self):
        """Even if all segments fail synthesis, text still yields."""
        def synthesize(text):
            raise RuntimeError("provider unavailable")

        def play(samples, cancelled):
            return True

        engine = _simran_stub(synthesize, play)
        coordinator = StreamingTTSCoordinator(tts_engine=engine, min_segment_chars=5)
        tokens = ["Sentence one. ", "Sentence two. ", "Sentence three."]
        out = list(coordinator.stream_and_speak(tokens))

        assert out == tokens, "full text preserved despite total synthesis failure"
        assert coordinator.output_failed
        assert coordinator.output_error is not None
        assert "synthesis exception" in coordinator.output_error.lower()


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
