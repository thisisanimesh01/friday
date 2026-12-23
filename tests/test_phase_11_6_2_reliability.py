"""Phase 11.6.2 production reliability and experience regression tests."""

from __future__ import annotations

import subprocess
from datetime import datetime, timezone
from unittest.mock import patch

import pytest

from friday import runtime_mode
from friday.audio.engines.neural import NeuralTTSEngine
from friday.audio.streaming_pipeline import sanitize_speakable_text
from friday.audio.tts import LegacyTTSEngine, prepare_speech_text
from friday.cognition.core import SessionContext, TurnKind, get_core
from friday.core.provider_selector import ProviderHealthTracker
from friday.core.runtime_profile import get_voice_profile
from friday.macos.apps_windows import minimize_window, position_window, restore_window
from friday.macos.router import route_macos_intent
from friday.personality.engine import PersonalityEngine
from friday.personality.preferences import parse_turn_preference_overrides


def test_bf_lily_base_speed_is_115_across_runtime(monkeypatch):
    monkeypatch.delenv("FRIDAY_TTS_SPEED", raising=False)
    monkeypatch.delenv("TTS_SPEED", raising=False)
    monkeypatch.delenv("TTS_VOICE", raising=False)
    vp = get_voice_profile()
    assert vp.voice_id == "hannah"
    assert vp.speed == 1.15

    engine = LegacyTTSEngine(voice="bf_lily", engine_type="neural")
    assert pytest.approx(engine.neural_engine.speed, rel=1e-3) == 1.15

    p_eng = PersonalityEngine()
    dec = p_eng.decide("Hello")
    assert dec.delivery.base_speed == 1.15


def test_dns_brief_queries_stay_on_model_path_and_extract_concise():
    core = get_core()
    for query in (
        "For this answer, keep it brief. What is DNS?",
        "Explain DNS briefly.",
    ):
        for mode in ("online", "offline"):
            out = core.process_turn(query, SessionContext(mode=mode))
            assert out.kind == TurnKind.MODEL, f"Unexpected route for {query!r} in {mode}: {out}"
            overrides = parse_turn_preference_overrides(query)
            assert overrides.get("response_length") == "concise"


def test_preference_command_sets_public_speech_confirmation():
    core = get_core()
    out = core.process_turn("Keep responses concise for this session.", SessionContext(mode="online"))
    assert out.kind == TurnKind.RESPOND
    assert out.effects.local_only is True
    assert out.effects.public_speech == out.response


def test_move_calculator_to_right_side_of_screen_routes_to_position_window():
    matched, result = route_macos_intent(
        "Move Calculator to the right side of the screen", dry_run=True
    )
    assert matched is True
    assert result is not None
    assert result.action_name == "position_window"
    assert result.success is True
    assert "right_half" in str(result.data)
    assert "Calculator" in str(result.data)


def test_minimize_and_restore_window_use_ax_minimized_with_fallbacks(monkeypatch):
    scripts: list[str] = []

    def fake_check_call(cmd, timeout=None):
        scripts.append(cmd[2])
        return 0

    monkeypatch.setattr(subprocess, "check_call", fake_check_call)
    res_min = minimize_window("Calculator")
    assert res_min["status"] == "minimized"
    assert 'AXMinimized' in scripts[0]
    assert 'AXMinimizeButton' in scripts[0]

    res_rest = restore_window("Calculator")
    assert res_rest["status"] == "restored"
    assert 'AXMinimized' in scripts[1]


def test_position_window_handles_non_resizable_size_gracefully(monkeypatch):
    scripts: list[str] = []

    def fake_check_call(cmd, timeout=None):
        scripts.append(cmd[2])
        return 0

    monkeypatch.setattr(subprocess, "check_call", fake_check_call)
    monkeypatch.setattr("friday.macos.apps_windows.switch_application", lambda _app: {"status": "switched"})
    res = position_window("right_half", app_name="Calculator")
    assert res["status"] == "positioned"
    assert "try\n                        set size of frontWin" in scripts[0]


def test_date_and_time_questions_use_local_system_clock():
    fixed_now = datetime(2026, 12, 21, 4, 15, tzinfo=timezone.utc)
    core = get_core()
    core._clock = lambda: fixed_now
    try:
        for q in (
            "What is the time?",
            "What is today's date?",
            "What day is it?",
            "What is the current date and time?",
        ):
            out = core.process_turn(q, SessionContext(mode="offline"))
            assert out.kind == TurnKind.RESPOND, f"{q!r} fell through to {out.kind}"
            assert out.response
    finally:
        core._clock = None


def test_connectivity_listener_notifies_on_transition(monkeypatch):
    events: list[bool] = []
    runtime_mode.register_connectivity_listener(events.append)
    try:
        monkeypatch.setattr(runtime_mode, "get_mode", lambda: "hybrid")
        with patch.object(runtime_mode.socket, "create_connection") as mock_conn:
            mock_conn.return_value.__enter__ = lambda s: s
            mock_conn.return_value.__exit__ = lambda *a: False
            assert runtime_mode._probe_connectivity(runtime_mode._PROBE_ENDPOINT, 0.1) is True

        with patch.object(runtime_mode.socket, "create_connection", side_effect=OSError("down")):
            assert runtime_mode._probe_connectivity(runtime_mode._PROBE_ENDPOINT, 0.1) is False

        with patch.object(runtime_mode.socket, "create_connection") as mock_conn:
            mock_conn.return_value.__enter__ = lambda s: s
            mock_conn.return_value.__exit__ = lambda *a: False
            assert runtime_mode._probe_connectivity(runtime_mode._PROBE_ENDPOINT, 0.1) is True

        assert events == [False, True]
    finally:
        runtime_mode.unregister_connectivity_listener(events.append)


def test_provider_health_tracker_exponential_backoff():
    tracker = ProviderHealthTracker(cooldown_seconds=30.0, max_cooldown_seconds=120.0)
    tracker.record_failure("gemini", now=100.0)
    assert tracker.is_available("gemini", now=129.0) is False
    assert tracker.is_available("gemini", now=130.0) is True

    tracker.record_failure("gemini", now=130.0)
    assert tracker.is_available("gemini", now=189.0) is False
    assert tracker.is_available("gemini", now=190.0) is True

    tracker.record_success("gemini", latency_ms=210.0)
    assert tracker.is_available("gemini", now=190.0) is True
    assert tracker.latency("gemini", 500.0) == 210.0


def test_finalize_stream_preserves_word_boundaries_and_whitespace_chunks():
    eng = PersonalityEngine()
    chunks = ["In", " ", "the", " ", "1950s", ",", " ", "Alan", " ", "Turing", " ", "proposed", " ", "this."]
    out = "".join(eng.finalize_stream(iter(chunks)))
    assert "the 1950s" in out
    assert "Alan Turing" in out


def test_speech_sanitizers_strip_markdown_links_code_and_emojis():
    raw = "## **DNS** [RFC 1035](https://example.com) `A-record` 🚀"
    cleaned_tts = prepare_speech_text(raw)
    assert "**" not in cleaned_tts
    assert "`" not in cleaned_tts
    assert "https://" not in cleaned_tts
    assert "🚀" not in cleaned_tts
    assert "DNS" in cleaned_tts and "RFC 1035" in cleaned_tts

    cleaned_pipe = sanitize_speakable_text(raw)
    assert "**" not in cleaned_pipe
    assert "https://" not in cleaned_pipe
    assert "🚀" not in cleaned_pipe


def test_neural_tts_warm_up_safe_when_weights_missing(tmp_path):
    engine = NeuralTTSEngine(model_dir=tmp_path)
    assert engine.warm_up() is False


def test_production_cli_interactive_path_phase_11_6_2(monkeypatch, capsys):
    """Exercise run_friday interactive loop with simulated providers and macOS actions."""
    from friday import app
    from friday.memory.memory_manager import (
        is_memory_enabled,
        is_private_session,
        set_memory_enabled,
        set_private_session,
    )

    prev_mode = runtime_mode.get_mode()
    prev_mem = is_memory_enabled()
    prev_priv = is_private_session()
    try:
        monkeypatch.setenv("FRIDAY_TEST_MODE", "1")
        monkeypatch.setenv("FRIDAY_MODE", "auto")
        monkeypatch.setenv("FRIDAY_MEMORY_ENABLED", "false")
        monkeypatch.delenv("FRIDAY_DRY_RUN", raising=False)
        monkeypatch.setattr("friday.runtime_mode.check_internet_available", lambda *a, **kw: False)

        inputs = iter([
            "For this answer, keep it brief. What is DNS?",
            "Explain DNS briefly.",
            "Move Calculator to the right side of the screen",
            "What is the current date and time?",
            "exit",
        ])
        monkeypatch.setattr("builtins.input", lambda _prompt="": next(inputs))
        monkeypatch.setattr(
            app,
            "ask_friday_stream",
            lambda prompt, **kwargs: iter(["Domain Name System translates names to IP addresses."]),
        )

        app.run_friday(voice_mode=False, speak=False, dry_run=True)
        out = capsys.readouterr().out
        assert "Please specify a public topic" not in out
        assert "Domain Name System translates names to IP addresses." in out
        assert "position_window" in out or "DRY-RUN" in out
        assert "current time is" in out.lower()
    finally:
        import os

        os.environ.pop("FRIDAY_DRY_RUN", None)
        runtime_mode.set_mode(prev_mode)
        set_memory_enabled(prev_mem)
        set_private_session(prev_priv)

