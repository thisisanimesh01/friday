"""FRIDAY H.5 — Offline app-launch routing (deterministic, no real launch).

Local installed apps launch regardless of connectivity; internet-dependent
services are separated and answered honestly offline; unknown targets get an
honest clarification. No application is actually opened.
"""

from __future__ import annotations

from friday import app as _app
from friday.cognition import SessionContext, get_core


def test_internet_target_classifier():
    for name in ("maps", "weather", "youtube", "spotify", "browser", "github"):
        assert _app.is_internet_dependent_target(name) is True, name
    for name in ("calculator", "notes", "terminal", "photos", "music", "settings"):
        assert _app.is_internet_dependent_target(name) is False, name


def test_offline_internet_service_is_honest(monkeypatch):
    monkeypatch.setenv("FRIDAY_MODE", "offline")

    def _boom(*_a, **_k):
        raise AssertionError("offline internet service must not attempt a launch")

    monkeypatch.setattr(_app, "route_macos_intent", _boom)
    session = SessionContext(conversation_history=[])
    outcome = get_core().process_turn("open maps", session)
    assert "offline" in outcome.response.lower()


def test_offline_local_app_still_launches(monkeypatch):
    monkeypatch.setenv("FRIDAY_MODE", "offline")
    called = {}

    def _fake_route(text, *, dry_run=False, **_kwargs):
        called["text"] = text
        return True, "RESULT"

    monkeypatch.setattr(_app, "route_macos_intent", _fake_route)
    monkeypatch.setattr(_app, "format_action_result", lambda _r: "LAUNCHED")
    session = SessionContext(conversation_history=[])
    outcome = get_core().process_turn("open calculator", session)
    assert outcome.response == "LAUNCHED"
    assert called["text"] == "open calculator"


def test_unknown_target_clarifies(monkeypatch):
    monkeypatch.setenv("FRIDAY_MODE", "offline")
    monkeypatch.setattr(_app, "route_macos_intent", lambda _t, **_kwargs: (False, None))
    # Unknown target reaches the launcher with no match -> honest clarification.
    msg = get_core()._launch_app("zzzznotanapp")
    assert "which app" in msg.lower() or "किस ऐप" in msg
