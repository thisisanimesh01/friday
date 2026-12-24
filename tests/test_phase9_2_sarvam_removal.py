"""Phase 9.2 Sarvam removal and Hannah-exclusive voice backend verification.

Verifies that no Sarvam or legacy voice backend can be selected in the
Hannah-exclusive route, and that the network gateway blocks the Sarvam endpoint.
"""

from __future__ import annotations

import time

import pytest

from friday.audio.voice_profile import VoiceRegistry
from friday.network.gateway import NetworkError, NetworkErrorCode, NetworkGateway, NetworkRequest


def test_hannah_registry_never_selects_sarvam(monkeypatch) -> None:
    monkeypatch.setenv("TTS_PROVIDER", "sarvam")
    monkeypatch.setenv("CLOUD_TTS_AUTHORIZED", "true")
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    registry = VoiceRegistry()
    profile = registry.get_profile("hannah")
    assert "sarvam" not in profile.profile_id.lower()
    assert "sarvam" not in profile.engine.lower()
    assert profile.primary_voice == "hannah"
    assert "sarvam" not in registry  # no alternate sarvam profile


def test_gateway_blocks_unapproved_sarvam_endpoint(monkeypatch) -> None:
    monkeypatch.setenv("FRIDAY_MODE", "online")
    monkeypatch.delenv("FRIDAY_STRICT_OFFLINE", raising=False)
    gateway = NetworkGateway()
    request = NetworkRequest("https://api.sarvam.ai/text-to-speech")
    grant = gateway.authorize_request(request)
    monkeypatch.setattr("requests.Session", lambda: pytest.fail("Gateway opened outbound transport"))
    with pytest.raises(NetworkError) as exc:
        gateway.execute(request, grant)
    assert exc.value.code == NetworkErrorCode.UNAUTHORIZED


def test_voice_registry_synthetic_init_overhead() -> None:
    t0 = time.perf_counter()
    registry = VoiceRegistry()
    _ = registry.get_profile("hannah")
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert elapsed_ms < 200.0
