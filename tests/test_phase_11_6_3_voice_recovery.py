"""Phase 11.6.3 production voice recovery and conversational refinement tests."""

from __future__ import annotations

import threading

import numpy as np

from friday import cli
from friday.audio.engines import neural as neural_mod
from friday.audio.engines.neural import NeuralTTSEngine
from friday.audio.streaming_tts import StreamingTTSCoordinator
from friday.audio.tts import LegacyTTSEngine, prepare_speech_text
from friday.personality.engine import PersonalityEngine
from friday.personality.preferences import handle_preference_command


class _FakeKokoro:
    def __init__(self, model_path: str, voices_path: str, *, mode: str = "ok") -> None:
        self.model_path = model_path
        self.voices_path = voices_path
        self.mode = mode
        self.calls: list[dict[str, object]] = []

    def get_voice_style(self, voice: str) -> np.ndarray:
        return np.ones((1, 256), dtype=np.float32) * 0.25

    def create(self, text: str, *, voice, speed: float, lang: str):
        self.calls.append({"text": text, "voice": voice, "speed": speed, "lang": lang})
        if self.mode == "empty":
            return np.array([], dtype=np.float32), 24000
        if self.mode == "silent":
            return np.zeros(1200, dtype=np.float32), 24000
        if self.mode == "nan":
            return np.array([np.nan, 0.2, -0.2], dtype=np.float32), 24000
        if self.mode == "bad_sr":
            return np.ones(1200, dtype=np.float32) * 0.1, 0
        t = np.linspace(0, 0.05, 1200, dtype=np.float32)
        return (0.2 * np.sin(2 * np.pi * 220 * t)).astype(np.float32), 24000


def _make_model_dir(tmp_path):
    (tmp_path / NeuralTTSEngine.MODEL_FILENAME).write_bytes(b"onnx")
    (tmp_path / NeuralTTSEngine.VOICES_FILENAME).write_bytes(b"voices")
    return tmp_path


def test_neural_ensure_loaded_warm_up_and_concurrent_synthesis(tmp_path, monkeypatch):
    model_dir = _make_model_dir(tmp_path)
    monkeypatch.setattr(neural_mod, "KOKORO_AVAILABLE", True)
    created: list[_FakeKokoro] = []

    def fake_kokoro_ctor(mp: str, vp: str):
        inst = _FakeKokoro(mp, vp)
        created.append(inst)
        return inst

    monkeypatch.setattr(neural_mod, "Kokoro", fake_kokoro_ctor, raising=False)
    engine = NeuralTTSEngine(model_dir=model_dir)
    assert engine.warm_up(stock_voice=True) is True
    assert engine._kokoro is not None
    assert engine._lily_style is not None
    assert len(created) == 1

    # Concurrent warm_up + synthesize calls must not fail or double-load Kokoro
    results: list[np.ndarray | None] = []

    def worker():
        results.append(engine.synthesize("Systems online.", speed=1.15, lang="en-gb", stock_voice="bf_lily"))

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert len(created) == 1
    assert len(results) == 4
    for pcm in results:
        assert pcm is not None and len(pcm) == 1200
        assert np.isfinite(pcm).all() and np.any(np.abs(pcm) > 1e-6)


def test_neural_rejects_empty_silent_nan_bad_sr_and_init_error(tmp_path, monkeypatch):
    model_dir = _make_model_dir(tmp_path)
    monkeypatch.setattr(neural_mod, "KOKORO_AVAILABLE", True)

    for mode in ("empty", "silent", "nan", "bad_sr"):
        monkeypatch.setattr(
            neural_mod,
            "Kokoro",
            lambda mp, vp, m=mode: _FakeKokoro(mp, vp, mode=m),
            raising=False,
        )
        engine = NeuralTTSEngine(model_dir=model_dir)
        assert engine.synthesize("Hello", speed=1.15, lang="en-gb", stock_voice="bf_lily") is None

    def failing_ctor(_mp: str, _vp: str):
        raise RuntimeError("corrupt onnx")

    monkeypatch.setattr(neural_mod, "Kokoro", failing_ctor, raising=False)
    bad_engine = NeuralTTSEngine(model_dir=model_dir)
    assert bad_engine._ensure_loaded(stock_voice=True) is False
    assert bad_engine.synthesize("Hello", stock_voice="bf_lily") is None


def test_streaming_coordinator_bounded_recovery_and_real_tts_contract(tmp_path, monkeypatch):
    model_dir = _make_model_dir(tmp_path)
    monkeypatch.setattr(neural_mod, "KOKORO_AVAILABLE", True)
    monkeypatch.setattr(neural_mod, "Kokoro", _FakeKokoro, raising=False)

    tts = LegacyTTSEngine(voice="bf_lily", engine_type="neural")
    tts.neural_engine = NeuralTTSEngine(model_dir=model_dir)

    played: list[np.ndarray] = []
    monkeypatch.setattr(tts, "play_segment", lambda samples, _cancel=None: played.append(samples) or True)

    # First call fails transiently, second succeeds -> bounded recovery without duplicate playback
    real_synth = tts.synthesize_segment
    attempts = {"n": 0}

    def flaky_synth(seg: str):
        attempts["n"] += 1
        if attempts["n"] == 1:
            raise RuntimeError("transient glitch")
        return real_synth(seg)

    monkeypatch.setattr(tts, "synthesize_segment", flaky_synth)

    coord = StreamingTTSCoordinator(tts_engine=tts, min_segment_chars=5)
    out = "".join(coord.stream_and_speak_synchronized(iter(["Hello Boss, systems check. ", "All systems nominal."])))
    assert "Hello Boss, systems check." in out
    assert coord.output_failed is False
    assert coord._recovery_count == 1
    assert len(played) == 2


def test_streaming_coordinator_marks_failure_on_silent_audio_or_playback_error(tmp_path, monkeypatch):
    model_dir = _make_model_dir(tmp_path)
    monkeypatch.setattr(neural_mod, "KOKORO_AVAILABLE", True)
    monkeypatch.setattr(
        neural_mod,
        "Kokoro",
        lambda mp, vp: _FakeKokoro(mp, vp, mode="silent"),
        raising=False,
    )

    tts = LegacyTTSEngine(voice="bf_lily", engine_type="neural")
    tts.neural_engine = NeuralTTSEngine(model_dir=model_dir)
    coord = StreamingTTSCoordinator(tts_engine=tts, min_segment_chars=5)
    list(coord.stream_and_speak_synchronized(iter(["Silent failure test."])))
    assert coord.output_failed is True
    assert coord.output_error is not None

    # Now valid audio, but playback fails
    monkeypatch.setattr(
        neural_mod,
        "Kokoro",
        lambda mp, vp: _FakeKokoro(mp, vp, mode="ok"),
        raising=False,
    )
    tts2 = LegacyTTSEngine(voice="bf_lily", engine_type="neural")
    tts2.neural_engine = NeuralTTSEngine(model_dir=model_dir)
    monkeypatch.setattr(tts2, "play_segment", lambda _samples, _cancel=None: False)
    coord2 = StreamingTTSCoordinator(tts_engine=tts2, min_segment_chars=5)
    list(coord2.stream_and_speak_synchronized(iter(["Playback failure test."])))
    assert coord2.output_failed is True
    assert "playback failed" in (coord2.output_error or "")


def test_conversational_quality_preference_ambiguity_and_voice_info(capsys):
    eng = PersonalityEngine()
    cleaned = eng.finalize_response("Certainly! I'd be happy to help with that. DNS maps domain names to IPs.")
    assert not cleaned.lower().startswith("certainly")
    assert "DNS maps domain names to IPs." in cleaned

    clarify = handle_preference_command("Update my style preferences")
    assert clarify is not None and "Which style preference" in clarify

    speech = prepare_speech_text("Status — nominal. [Guide](https://example.com) 🚀")
    assert "—" not in speech
    assert "🚀" not in speech
    assert "Status, nominal." in speech

    rc = cli.main(["--voice-info"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "Hannah" in out
    assert "text only" in out
