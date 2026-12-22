"""Phase 9.5.3 real production barge-in tests."""

from __future__ import annotations

import time
from types import SimpleNamespace

from friday.audio.realtime_session import RealtimeVoiceSession
from friday.network.gateway import NetworkGateway


def test_concurrent_mic_monitoring_interrupts_playback_within_250ms(monkeypatch, authorized_mock_inference) -> None:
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
    monkeypatch.setattr(
        "requests.post",
        lambda *a, **kw: SimpleNamespace(
            status_code=200,
            json=lambda: {"candidates": [{"content": {"parts": [{"text": "Long explanation. More details."}]}}]},
        ),
    )

    stopped = []
    session = RealtimeVoiceSession(
        synthesizer=lambda text, profile: b"AUDIO:" + text.encode("utf-8"),
        stop_playback=lambda: stopped.append(True),
    )
    res = session.handle_utterance("Explain HTTP/2", preferred_provider="gemini")
    assert res.ok is True
    assert len(session.queue) == 2

    t0 = time.perf_counter()
    # First frame is self-echo (0.04 < 0.02 + 0.05), second is genuine user barge-in (0.10)
    interrupted = session.monitor_playback([(0.04, 100.0), (0.10, 150.0)])
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert interrupted is True
    assert elapsed_ms < 250.0
    assert stopped == [True]
    assert len(session.queue) == 0
