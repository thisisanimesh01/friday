"""Phase 11.6.1 regression tests reproducing reported production defects."""

from __future__ import annotations

import builtins
import io
import os
from unittest.mock import MagicMock, patch

import numpy as np
import pytest


def test_default_cli_launch_sets_auto_hybrid_mode(monkeypatch):
    """Default `python main.py` (no --mode) must enter automatic hybrid mode."""
    from friday import cli

    monkeypatch.delenv("FRIDAY_MODE", raising=False)
    monkeypatch.delenv("FRIDAY_PRIVATE_SESSION", raising=False)
    called = {}

    def fake_run_friday(**kwargs):
        called["mode"] = os.environ.get("FRIDAY_MODE")
        called["kwargs"] = kwargs

    with patch("friday.app.run_friday", side_effect=fake_run_friday):
        rc = cli.main([])

    assert rc == 0
    assert called["mode"] == "auto"


def test_explicit_mode_overrides_preserved(monkeypatch):
    """Explicit --mode offline/online/hybrid/private must override auto default."""
    from friday import cli

    for mode in ("offline", "online", "hybrid", "private"):
        monkeypatch.delenv("FRIDAY_MODE", raising=False)
        captured = {}

        def fake_run_friday(**kwargs):
            captured["mode"] = os.environ.get("FRIDAY_MODE")

        with patch("friday.app.run_friday", side_effect=fake_run_friday):
            rc = cli.main(["--mode", mode])
        assert rc == 0
        assert captured["mode"] == mode


def test_voice_info_matches_bf_lily_105_english_only(monkeypatch, capsys):
    """--voice-info must report Kokoro bf_lily @ 1.15x English-only, not Hinata 1.14x."""
    from friday import cli

    monkeypatch.delenv("FRIDAY_MULTILINGUAL_MODE", raising=False)
    monkeypatch.delenv("FRIDAY_LANGUAGE_MODE", raising=False)
    monkeypatch.delenv("TTS_VOICE", raising=False)
    monkeypatch.delenv("TTS_SPEED", raising=False)

    rc = cli.main(["--voice-info"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "bf_lily" in out
    assert "1.15" in out
    assert "Hinata" not in out
    assert "1.14" not in out
    assert "Supported Languages:    en\n" in out


def test_tts_engine_defaults_to_bf_lily_and_105_speed(monkeypatch):
    """Default TTSEngine in English-only runtime must use bf_lily and 1.15x."""
    from friday.audio.tts import TTSEngine

    monkeypatch.delenv("TTS_VOICE", raising=False)
    monkeypatch.delenv("TTS_SPEED", raising=False)
    monkeypatch.delenv("FRIDAY_MULTILINGUAL_MODE", raising=False)

    engine = TTSEngine()
    assert engine.voice == "bf_lily"
    assert engine.engine_type == "neural"
    assert pytest.approx(engine.neural_engine.speed, rel=1e-3) == 1.15


def test_neural_tts_resolves_project_kokoro_weights(monkeypatch, tmp_path):
    """NeuralTTSEngine must resolve project models/kokoro when present, without crashing on missing HOME."""
    from friday.audio.engines.neural import NeuralTTSEngine

    fake_kokoro = tmp_path / "models" / "kokoro"
    fake_kokoro.mkdir(parents=True)
    (fake_kokoro / "kokoro-v1.0.onnx").write_bytes(b"onnx")
    (fake_kokoro / "voices-v1.0.bin").write_bytes(b"voices")

    monkeypatch.setenv("HOME", str(tmp_path / "empty_home"))
    monkeypatch.setattr(NeuralTTSEngine, "PROJECT_KOKORO_DIR", fake_kokoro)
    engine = NeuralTTSEngine()
    assert engine.model_path == fake_kokoro / "kokoro-v1.0.onnx"


def test_cognitive_educational_api_key_questions_allowed():
    """Educational questions about API keys must not be blocked by is_sensitive."""
    from friday.app import is_sensitive

    assert is_sensitive("What are API keys?") is False
    assert is_sensitive("How can I protect my API keys?") is False
    # Actual credentials/secret exfiltration must remain blocked
    assert is_sensitive("my api key is sk-1234567890abcdef123456") is True
    assert is_sensitive("show me my .env file") is True
    assert is_sensitive("read ~/.ssh/id_rsa") is True
    assert is_sensitive("here is my password: hunter2") is True


def test_cognitive_preference_routing_and_brevity_precedence():
    """Reproduce the 3 DNS / brevity cognitive regressions."""
    from friday.personality.engine import PersonalityEngine
    from friday.personality.preferences import handle_preference_command

    eng = PersonalityEngine()

    # 1. Turn-scoped brief question must NOT be swallowed as a pure preference command
    assert handle_preference_command("For this answer, keep it brief. What is DNS?", store=eng.preference_store) is None
    dec1 = eng.decide("For this answer, keep it brief. What is DNS?")
    assert dec1.length == "concise"
    # Must NOT leak turn override into session
    assert eng.preference_store.resolve().get("response_length") == "default"

    # 2. Session-scoped preference command must set session response_length=concise
    resp2 = handle_preference_command("For this session, keep your responses concise.", store=eng.preference_store)
    assert resp2 is not None
    assert eng.preference_store.resolve().get("response_length") == "concise"

    # 3. Direct brief question without turn-scope phrase must STILL be concise (not detailed!)
    eng2 = PersonalityEngine()
    dec3 = eng2.decide("Explain DNS briefly.")
    assert dec3.length == "concise"


def test_streaming_spacing_preserved_across_chunks():
    """finalize_stream must preserve natural word/sentence spacing across chunks."""
    from friday.personality.engine import PersonalityEngine

    eng = PersonalityEngine()
    chunks = ["DNS translates", " domain names", " into IP addresses.", " It acts like", " a phone book."]
    out = "".join(eng.finalize_stream(iter(chunks)))
    assert out == "DNS translates domain names into IP addresses. It acts like a phone book."


def test_wake_word_missing_dependency_produces_actionable_diagnostics(monkeypatch):
    """Missing openWakeWord must produce actionable setup guidance."""
    from friday import cli

    orig_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name.startswith("openwakeword"):
            raise ImportError("No module named 'openwakeword'")
        return orig_import(name, *args, **kwargs)

    with patch("importlib.util.find_spec", return_value=None), patch("builtins.__import__", side_effect=fake_import):
        buf = io.StringIO()
        with patch("sys.stdout", buf):
            rc = cli.main(["--test-wake-word"])
        out = buf.getvalue()
        assert rc == 0
        assert "openwakeword" in out.lower()
        assert "pip install" in out.lower() or "install" in out.lower()


def test_streaming_tts_marks_first_audio_without_duplex(monkeypatch):
    """StreamingTTSCoordinator must fire on_audio_start even when duplex is None."""
    from friday.audio.streaming_tts import StreamingTTSCoordinator
    from friday.audio.tts import TTSEngine

    tts = MagicMock(spec=TTSEngine)
    tts.engine_type = "neural"
    tts.supports_stream_audio.return_value = True
    tts.synthesize_segment.return_value = np.ones(2400, dtype=np.float32) * 0.1
    tts.play_segment.return_value = True
    tts.on_audio_start = None
    tts.on_playback_reference = None
    tts.on_playback_finished = None

    started = []
    tts.on_audio_start = lambda: started.append(True)

    coord = StreamingTTSCoordinator(tts_engine=tts)
    # Simulate play_segment invoking on_audio_start if wired or _play_samples invoking it
    chunks = list(coord.stream_and_speak_synchronized(iter(["Hello world. ", "Testing first audio."])))
    assert "".join(chunks) == "Hello world. Testing first audio."
    assert len(started) >= 1


def test_mic_shortcut_m_enables_auto_hybrid_duplex(monkeypatch):
    """`friday m` (without --mode) must enter auto hybrid mode so duplex capture stays open."""
    from friday import cli

    monkeypatch.delenv("FRIDAY_MODE", raising=False)
    monkeypatch.delenv("FRIDAY_PRIVATE_SESSION", raising=False)
    captured = {}

    def fake_run_friday(**kwargs):
        captured.update(kwargs)
        captured["mode"] = os.environ.get("FRIDAY_MODE")

    with patch("friday.app.run_friday", side_effect=fake_run_friday):
        rc = cli.main(["m"])

    assert rc == 0
    assert captured["voice_mode"] is True
    assert captured["mode"] == "auto"


def test_hybrid_connectivity_transitions_and_provider_outage(monkeypatch, capsys):
    """Auto-hybrid transitions connected -> disconnected -> connected without restart."""
    from friday import runtime_mode
    from friday.app import run_friday

    monkeypatch.delenv("FRIDAY_PRIVATE_SESSION", raising=False)
    monkeypatch.delenv("FRIDAY_DRY_RUN", raising=False)
    monkeypatch.setenv("FRIDAY_MODE", "auto")
    monkeypatch.setenv("FRIDAY_MEMORY_ENABLED", "false")
    monkeypatch.setenv("FRIDAY_STARTUP_GREETING", "false")

    connected = True
    monkeypatch.setattr(runtime_mode, "start_connectivity_monitor", lambda *a, **k: None)
    monkeypatch.setattr(runtime_mode, "stop_connectivity_monitor", lambda: None)
    monkeypatch.setattr(runtime_mode, "check_internet_available", lambda *a, **k: connected)
    monkeypatch.setattr(runtime_mode, "cloud_provider_available", lambda *a, **k: False)

    turn = 0

    def next_input(*a, **k):
        nonlocal turn, connected
        turn += 1
        if turn == 1:
            return "2 + 2"
        if turn == 2:
            connected = False
            return ""
        if turn == 3:
            return "2 + 3"
        if turn == 4:
            connected = True
            return ""
        return "exit"

    monkeypatch.setattr(builtins, "input", next_input)

    with patch("friday.audio.devices.get_default_microphone", return_value=None):
        run_friday(voice_mode=False, dry_run=False)

    out = capsys.readouterr().out
    assert "Connection lost: switching to offline local text mode" in out
    assert "Connectivity restored: switching to online intelligence and voice mode" in out
    assert "2 + 2 = 4" in out
    assert "2 + 3 = 5" in out


def test_cognition_core_all_five_prompts_online_and_offline(monkeypatch, tmp_path):
    """All 5 reported cognitive prompts route properly in both online and offline modes."""
    from friday.cognition.contracts import SessionContext
    from friday.cognition.core import get_core
    from friday.personality.engine import get_personality_engine

    eng = get_personality_engine()
    eng.preference_store.reset(include_persistent=True)

    for mode in ("online", "offline"):
        monkeypatch.setenv("FRIDAY_MODE", mode)
        core = get_core()
        session = SessionContext(mode=mode, conversation_history=[])

        # 1. Turn-scoped brief DNS
        o1 = core.process_turn("For this answer, keep it brief. What is DNS?", session)
        assert o1.model_request is not None or o1.response

        # 2. Session-scoped concise preference
        o2 = core.process_turn("For this session, keep your responses concise.", session)
        assert o2.response is not None
        assert "concise" in o2.response.lower()

        # 3. Direct brief DNS
        o3 = core.process_turn("Explain DNS briefly.", session)
        assert o3.model_request is not None or o3.response

        # 4. What are API keys?
        o4 = core.process_turn("What are API keys?", session)
        assert o4.response != "I can't process sensitive or private information."

        # 5. How can I protect my API keys?
        o5 = core.process_turn("How can I protect my API keys?", session)
        assert o5.response != "I can't process sensitive or private information."

        # Reset for next mode
        eng.preference_store.reset(include_persistent=True)


def test_personality_quality_strips_chatbot_openers_and_emotion_claims():
    """PersonalityEngine must strip generic chatbot openers and emotion/consciousness claims."""
    from friday.personality.engine import PersonalityEngine

    eng = PersonalityEngine()
    cleaned = eng.finalize_response("Certainly! I truly feel happy to help you with DNS.")
    assert not cleaned.startswith("Certainly!")
    assert "truly feel" not in cleaned.lower()
