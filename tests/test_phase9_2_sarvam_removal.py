"""Phase 9.2 Sarvam removal and voice backend decoupling acceptance tests."""

from __future__ import annotations

import time

import pytest

from friday.audio.voice_router import ResponseLanguage, VoiceRouter
from friday.network.gateway import NetworkError, NetworkErrorCode, NetworkGateway


def test_voice_router_never_selects_sarvam(monkeypatch) -> None:
    monkeypatch.setenv("TTS_PROVIDER", "sarvam")
    monkeypatch.setenv("CLOUD_TTS_AUTHORIZED", "true")
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    router = VoiceRouter()
    profile = router._map[ResponseLanguage.ENGLISH]
    assert "sarvam" not in profile.lower()


def test_gateway_blocks_sarvam_endpoint() -> None:
    gateway = NetworkGateway()
    with pytest.raises(NetworkError) as exc:
        gateway.validate_destination("https://api.sarvam.ai/text-to-speech")
    assert exc.value.code == NetworkErrorCode.DOMAIN_NOT_ALLOWED


def test_voice_router_synthetic_init_overhead() -> None:
    t0 = time.perf_counter()
    router = VoiceRouter()
    _ = router._map[ResponseLanguage.ENGLISH]
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert elapsed_ms < 200.0
