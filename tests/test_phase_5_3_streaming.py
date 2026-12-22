"""Synthetic end-to-end handoff assertions for the approved Simran stream."""

import threading
from types import SimpleNamespace

import numpy as np
import pytest
import requests

from friday import brain, diagnostics
from friday.audio.engines import neural
from friday.audio.streaming_tts import StreamingTTSCoordinator
from friday.audio.tts import TTSEngine
from friday.cognition.contracts import SessionContext, TurnKind
from friday.cognition.core import CognitiveCore


def _simran_stub(synthesize, play):
    engine = TTSEngine.__new__(TTSEngine)
    engine.engine_type = "sarvam"
    engine.supports_stream_audio = lambda: True
    engine.synthesize_segment = synthesize
    engine.play_segment = play
    engine.stop = lambda: None
    return engine


def test_simran_text_advances_while_first_audio_is_playing():
    started = threading.Event()
    release = threading.Event()
    played = []
    tokens = ["Here is the starting explanation. ", "Now the second sentence continues. ", "Finish with this example."]

    def play(samples, cancelled):
        played.append(int(samples[0]))
        if len(played) == 1:
            started.set()
            assert release.wait(3)
        return not cancelled.is_set()

    def source():
        yield tokens[0]
        assert started.wait(3)
        yield from tokens[1:]

    engine = _simran_stub(lambda segment: np.array([tokens.index(next(
        token for token in tokens if token.strip() == segment
    )) + 1]), play)
    coordinator = StreamingTTSCoordinator(tts_engine=engine)
    with_stream = coordinator.stream_and_speak(source())
    try:
        assert next(with_stream) == tokens[0]
        assert next(with_stream) == tokens[1]
        assert next(with_stream) == tokens[2]
        assert played == [1]
    finally:
        release.set()
    assert list(with_stream) == []
    assert played == [1, 2, 3]


def test_simran_out_of_order_results_play_once_and_skip_failed_middle():
    second_started = threading.Event()
    completion = []
    played = []
    attempts = []
    tokens = ["पहला वाक्य पूरी तरह स्पष्ट है। ", "Second sentence is unavailable. ", "Ab teesra sentence play hoga."]

    def synthesize(text):
        sequence = next(index for index, token in enumerate(tokens) if token.strip() == text)
        attempts.append(sequence)
        if sequence == 0:
            assert second_started.wait(3)
        completion.append(sequence)
        if sequence == 1:
            second_started.set()
            return None
        return np.array([sequence])

    engine = _simran_stub(synthesize, lambda samples, event: played.append(int(samples[0])) or True)
    coordinator = StreamingTTSCoordinator(tts_engine=engine, synthesis_workers=99, max_queue_size=1)
    assert list(coordinator.stream_and_speak(tokens)) == tokens
    assert completion[0] == 1
    assert sorted(attempts) == [0, 1, 2]
    assert played == [0, 2]
    assert coordinator.output_failed
    assert coordinator.streaming_metrics["Synthesis workers"] == 2
    assert coordinator.streaming_metrics["Pending speech peak"] <= 1
    assert coordinator.streaming_metrics["Ordered audio slots peak"] <= 2


@pytest.mark.parametrize("available", [480, 0])
def test_simran_continuous_output_uses_one_stream_and_cleans_up(monkeypatch, available):
    events = []
    stream = SimpleNamespace(active=True, write_available=available)
    stream.start = lambda: events.append("start")
    stream.write = lambda samples: events.append(len(samples))
    stream.stop = lambda: events.append("stop")
    stream.abort = lambda: events.append("abort")
    stream.close = lambda: events.append("close")
    monkeypatch.setattr(neural, "AUDIO_PLAYBACK_AVAILABLE", True)
    monkeypatch.setattr(neural, "sd", SimpleNamespace(OutputStream=lambda **kwargs: stream))
    if not available:
        clock = iter([0, 5, 10])
        monkeypatch.setattr(neural, "monotonic", lambda: next(clock))
    engine = neural.SarvamTTSEngine(api_key="dummy")
    success = engine.play_continuous_segments(
        [np.ones(480, dtype=np.float32), np.ones(120, dtype=np.float32)], threading.Event(),
        on_audio_start=lambda: events.append("first"),
    )
    assert success is bool(available)
    assert events == (["start", 480, "first", 120, "stop", "close"] if available else
                      ["start", "abort", "close"])


def test_simran_cancel_closes_source_and_does_not_play_pending_audio():
    close_seen = threading.Event()
    went_to_synthesis = threading.Event()
    coordinator = StreamingTTSCoordinator(
        tts_engine=_simran_stub(
            lambda text: went_to_synthesis.set() or np.ones(2),
            lambda samples, event: not event.is_set(),
        ),
    )

    def source():
        try:
            yield "First coherent sentence. "
            assert went_to_synthesis.wait(3)
            yield "Second queued sentence. "
            pytest.fail("producer continued after cancellation")
        finally:
            close_seen.set()

    response = coordinator.stream_and_speak(source())
    assert next(response).startswith("First")
    assert next(response).startswith("Second")
    response.close()
    assert close_seen.is_set()
    assert not any(thread.name.startswith("StreamingTTS") for thread in threading.enumerate())


def test_cloud_timeouts_fall_back_once_and_report_actual_local_provider(monkeypatch, authorized_mock_inference):
    authorized_mock_inference("groq", "gemini")
    calls = []

    def timeout_groq(**kwargs):
        calls.append("groq")
        raise requests.Timeout

    def timeout_gemini(url, **kwargs):
        calls.append("gemini")
        assert kwargs["timeout"] == (3, 7)
        assert "dummy" not in url
        raise requests.Timeout

    def ollama(*args, **kwargs):
        calls.append("ollama")
        return SimpleNamespace(
            raise_for_status=lambda: None, close=lambda: None,
            iter_lines=lambda: iter([b'{"message":{"content":"Local example."},"done":true}']),
        )

    monkeypatch.setenv("GEMINI_CONNECT_TIMEOUT", "3")
    monkeypatch.setenv("GEMINI_READ_TIMEOUT", "7")
    monkeypatch.setenv("FRIDAY_MODE", "online")
    monkeypatch.setattr(brain, "LLM_PROVIDER", "auto")
    monkeypatch.setattr(brain, "cloud_fallback_allowed", lambda: True)
    monkeypatch.setattr("friday.runtime_mode.cloud_fallback_allowed", lambda: True)
    monkeypatch.setattr(brain, "GEMINI_API_KEY", "dummy")
    monkeypatch.setattr(brain, "client", SimpleNamespace(chat=SimpleNamespace(
        completions=SimpleNamespace(create=timeout_groq)
    )))
    monkeypatch.setattr(brain.requests, "post", timeout_gemini)
    monkeypatch.setattr(brain, "post_to_local_ollama", ollama)
    monkeypatch.setattr(diagnostics, "connectivity_snapshot", lambda: {"internet": True})
    tokens = list(brain.ask_friday_stream("Explain local inference.", prefer_cloud=True))
    assert "".join(tokens) == "Local example."
    assert calls == ["groq", "gemini", "ollama"]
    snapshot = diagnostics.DiagnosticsCollector().collect_snapshot(
        llm_strategy="CLOUD", actual_llm_provider=brain.get_last_llm_provider(),
    )
    assert snapshot.requested_llm_strategy == "CLOUD"
    assert snapshot.llm_strategy == "LOCAL_OLLAMA"


@pytest.mark.parametrize(("prompt", "educational"), [
    ("CPU, GPU aur RAM kya hain?", True),
    ("CPU और GPU में क्या फर्क है?", True),
    ("Explain CPU and RAM", True),
    ("Check my computer's current CPU usage", False),
    ("Show available RAM", False),
])
def test_conversation_test_allows_only_generic_component_questions(monkeypatch, prompt, educational):
    monkeypatch.setenv("FRIDAY_MODE", "offline")
    outcome = CognitiveCore().process_turn(prompt, SessionContext(), conversation_test=True)
    if educational:
        assert outcome.kind is TurnKind.MODEL
    else:
        assert "disabled in this conversation test" in outcome.response
