"""Phase 11.6.2 production reliability and experience regression tests."""

from __future__ import annotations

import sys
from datetime import datetime, timezone
from unittest.mock import patch

import pytest

from friday import runtime_mode
from friday.audio.streaming_pipeline import sanitize_speakable_text
from friday.audio.tts import prepare_speech_text
from friday.cognition.core import SessionContext, TurnKind, get_core
from friday.core.provider_selector import ProviderHealthTracker
from friday.macos.apps_windows import minimize_window, position_window, restore_window
from friday.macos.router import route_macos_intent
from friday.personality.engine import PersonalityEngine
from friday.personality.preferences import parse_turn_preference_overrides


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


def _mock_windows(monkeypatch, *, minimized=False, fullscreen=False):
    """Mock the macOS window adapters and record scripts (no real OS).

    The real ``_window_action`` script builder is exercised; ``_applescript`` is
    faked to record the generated program and to simulate the resulting window
    state, so AXMinimized / AXFullScreen / position scripts can be asserted
    without touching the machine.
    """

    from friday.macos import apps_windows

    scripts: list[str] = []
    state = {
        "window": {
            "window_id": 1,
            "index": 1,
            "title": "Doc",
            "pid": 4242,
            "position": {"x": 100, "y": 100},
            "size": {"width": 800, "height": 600},
            "minimized": minimized,
            "fullscreen": fullscreen,
            "visible": True,
            "state": "normal",
        }
    }
    candidate = apps_windows.AppCandidate(name="Calculator", bundle_id="com.apple.calculator", path="/Applications/Calculator.app", pid=4242)

    def resolve_target(name):
        return candidate, None

    def resolve_application(name, include_running=True):
        return apps_windows.AppResolution(
            status="resolved",
            app_name=name,
            bundle_id=candidate.bundle_id,
            path=candidate.path,
            source="installed",
            candidates=(candidate,),
        )

    def window_records(app, **_kwargs):
        return {"application": app, "pid": 4242, "windows": [dict(state["window"])], "state": "running"}

    def applescript(script, params=(), **kw):
        scripts.append(script)
        parts = list(params)
        if len(parts) >= 10 and parts[4] in {
            "minimize",
            "restore",
            "fullscreen_toggle",
            "fullscreen_on",
            "fullscreen_off",
            "position",
            "zoom",
        }:
            action = parts[4]
            x, y, w, h = (int(parts[i]) for i in (5, 6, 7, 8))
            if action == "minimize":
                state["window"]["minimized"] = True
            elif action == "restore":
                state["window"]["minimized"] = False
            elif action == "fullscreen_on":
                state["window"]["fullscreen"] = True
            elif action == "fullscreen_off":
                state["window"]["fullscreen"] = False
            elif action == "fullscreen_toggle":
                state["window"]["fullscreen"] = not state["window"]["fullscreen"]
            elif action == "position":
                state["window"]["position"] = {"x": x, "y": y}
                state["window"]["size"] = {"width": w, "height": h}
            win = state["window"]
            out = (
                f"{str(bool(win['minimized'])).lower()}\x1f"
                f"{str(bool(win['fullscreen'])).lower()}\x1f"
                f"false\x1f"
                f"{win['position']['x']}\x1f{win['position']['y']}\x1f"
                f"{win['size']['width']}\x1f{win['size']['height']}"
            )
            return out, "", 0
        return "", "", 0

    monkeypatch.setattr(apps_windows, "_resolve_target", resolve_target)
    monkeypatch.setattr(apps_windows, "_resolve_application", resolve_application)
    monkeypatch.setattr(apps_windows, "_window_records", window_records)
    monkeypatch.setattr(apps_windows, "_applescript", applescript)
    monkeypatch.setattr(apps_windows, "_display_bounds", lambda index: ({"x": 0, "y": 0, "width": 1440, "height": 900}, None))
    monkeypatch.setattr(apps_windows, "_wait_until", lambda predicate, *, timeout=6.0: bool(predicate()))
    return scripts, state


def test_minimize_and_restore_window_use_ax_minimized_with_fallbacks(monkeypatch):
    scripts, state = _mock_windows(monkeypatch, minimized=False)
    res_min = minimize_window("Calculator")
    assert res_min["status"] == "minimized"
    assert res_min["verified"] is True
    assert any("AXMinimized" in s for s in scripts), "minimize must drive AXMinimized (with AXMinimizeButton fallback)"

    scripts.clear()
    res_rest = restore_window("Calculator")
    assert res_rest["status"] == "restored"
    assert res_rest["verified"] is True
    assert any("AXMinimized" in s for s in scripts), "restore must clear AXMinimized"


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS app/window control requires a Darwin platform")
def test_position_window_handles_non_resizable_size_gracefully(monkeypatch):
    scripts, state = _mock_windows(monkeypatch, minimized=False)
    res = position_window("right_half", app_name="Calculator")
    assert res["status"] in ("positioned", "positioned_unverified")
    assert "error" not in res
    assert any("set position of (my targetWindow)" in s for s in scripts), "position must set the window position/size"
    assert res.get("verified") in (True, False)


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

