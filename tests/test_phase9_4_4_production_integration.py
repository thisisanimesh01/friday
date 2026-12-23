"""Phase 9.4.4 end-to-end production integration and synthetic benchmark tests."""

from __future__ import annotations

from types import SimpleNamespace

from friday.audio.realtime_session import RealtimeVoiceSession
from friday.network.gateway import NetworkGateway


def test_realtime_voice_session_uses_production_voice_profile(monkeypatch, authorized_mock_inference) -> None:
    authorized_mock_inference("gemini")
    monkeypatch.setattr("friday.core.llm_providers.is_offline_mode", lambda: False)
    monkeypatch.setattr("friday.outbound.is_offline_mode", lambda: False)
    monkeypatch.setattr("friday.outbound.is_private_mode", lambda: False)
    monkeypatch.setattr("friday.outbound.external_network_available", lambda: True)
    monkeypatch.setenv("FRIDAY_MODE", "online")
    monkeypatch.setenv("ALLOW_CLOUD_FALLBACK", "1")
    monkeypatch.setenv("GEMINI_API", "dummy_gemini_val")
    _gw = NetworkGateway(
        allowed_domains=("generativelanguage.googleapis.com",),
        allow_private_ips_for_tests=True,
    )
    monkeypatch.setattr("friday.outbound.get_network_gateway", lambda: _gw)
    monkeypatch.delenv("FRIDAY_TTS_VOICE", raising=False)
    monkeypatch.delenv("FRIDAY_TTS_SPEED", raising=False)
    monkeypatch.setattr(
        "requests.post",
        lambda *a, **kw: SimpleNamespace(
            status_code=200,
            json=lambda: {"candidates": [{"content": {"parts": [{"text": "Systems nominal, Boss."}]}}]},
        ),
    )

    stopped = []
    session = RealtimeVoiceSession(
        synthesizer=lambda text, profile: f"{profile.voice_id}:{profile.speed}:{text}".encode("utf-8"),
        stop_playback=lambda: stopped.append(True),
    )
    res = session.handle_utterance("Status report", preferred_provider="gemini")
    assert res.ok is True
    assert res.provider == "gemini"
    assert res.audio_chunks == 1
    assert res.first_audio_ms < 50.0

    chunk = session.queue.pop()
    assert chunk is not None
    assert chunk.voice_id == "hannah"
    assert chunk.speed == 1.15

    stop_ms = session.barge_in()
    assert stop_ms < 250.0
    assert stopped == [True]
    assert len(session.queue) == 0
    session.close()
