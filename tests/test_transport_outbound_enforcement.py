"""Phase 1 M4 regression tests for remaining outbound transport enforcement.

Covers: Groq STT (multipart), Gemini/DeepSeek generation (direct HTTP),
Groq SDK generation (llm_router), maps geocoding, GitHub reads, and the
preserved localhost Ollama path. All fixtures are synthetic and mocked; no
live inference, device activation, or paid API calls are made.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

import friday.audio.stt as stt_mod
import friday.maps as maps_mod
import friday.plugins.github_plugin as github_mod
from friday.core.llm_providers import (
    DeepSeekAdapter,
    GeminiAdapter,
    LLMRequest,
)
from friday.network.gateway import NetworkGateway
from friday.outbound import (
    OutboundVerdict,
    send_authorized_request,
)
from friday.privacy import (
    authorize_cloud_operation,
    authorize_provider,
    verify_zero_cost_eligibility,
)


@pytest.fixture
def online_policy(monkeypatch):
    """Permit external network for the duration of the test (no real I/O)."""
    monkeypatch.setattr("friday.outbound.is_offline_mode", lambda: False)
    monkeypatch.setattr("friday.outbound.is_private_mode", lambda: False)
    monkeypatch.setattr("friday.outbound.external_network_available", lambda: True)
    monkeypatch.setattr("friday.runtime_mode.get_connectivity_status", lambda: "connected")
    monkeypatch.setenv("FRIDAY_MODE", "online")
    monkeypatch.setenv("ALLOW_CLOUD_FALLBACK", "1")


@pytest.fixture
def test_gateway(monkeypatch):
    """Test gateway with provider domains allowlisted; no DNS resolution."""
    gw = NetworkGateway(
        allowed_domains=(
            "api.groq.com",
            "generativelanguage.googleapis.com",
            "api.deepseek.com",
            "api.opencagedata.com",
            "ipinfo.io",
            "api.github.com",
        ),
        allow_private_ips_for_tests=True,
    )
    monkeypatch.setattr("friday.outbound.get_network_gateway", lambda: gw)
    return gw


def _authorize_provider(monkeypatch, provider: str, operation: str = "inference"):
    authorize_provider(provider)
    authorize_cloud_operation(provider, operation)
    verify_zero_cost_eligibility(provider)


# ── Groq STT (multipart) ──────────────────────────────────────────────────

def test_groq_stt_authorized_sends(online_policy, test_gateway, monkeypatch):
    _authorize_provider(monkeypatch, "groq", "stt")
    monkeypatch.setenv("CLOUD_STT_AUTHORIZED", "1")
    engine = stt_mod.GroqSTTEngine.__new__(stt_mod.GroqSTTEngine)
    engine.api_key, engine.model, engine.language, engine.temperature = "fix", "whisper-large-v3", "auto", 0.0
    monkeypatch.setattr(engine, "is_available", lambda: True)
    captured = {}
    monkeypatch.setattr(stt_mod.requests, "post", lambda *a, **kw: captured.__setitem__("called", True) or SimpleNamespace(
        status_code=200,
        json=lambda: {"text": "नमस्ते", "language": "hi", "segments": []},
    ))
    result = engine.transcribe_pcm16(bytes(3200), sample_rate=16000)
    assert captured.get("called") is True
    assert result.text == "नमस्ते"


def test_groq_stt_denied_without_consent(online_policy, test_gateway, monkeypatch):
    _authorize_provider(monkeypatch, "groq", "stt")
    monkeypatch.delenv("CLOUD_STT_AUTHORIZED", raising=False)
    engine = stt_mod.GroqSTTEngine.__new__(stt_mod.GroqSTTEngine)
    engine.api_key, engine.model, engine.language, engine.temperature = "fix", "whisper-large-v3", "auto", 0.0
    monkeypatch.setattr(engine, "is_available", lambda: False)
    result = engine.transcribe_pcm16(bytes(3200), sample_rate=16000)
    assert result.text == ""
    assert "not authorized" in (result.error or "").lower()


def test_groq_stt_blocked_in_offline_mode(monkeypatch, test_gateway):
    _authorize_provider(monkeypatch, "groq", "stt")
    monkeypatch.setenv("CLOUD_STT_AUTHORIZED", "1")
    monkeypatch.setattr("friday.outbound.is_offline_mode", lambda: True)
    monkeypatch.setattr("friday.outbound.is_private_mode", lambda: False)
    monkeypatch.setattr("friday.outbound.external_network_available", lambda: False)
    engine = stt_mod.GroqSTTEngine.__new__(stt_mod.GroqSTTEngine)
    engine.api_key, engine.model, engine.language, engine.temperature = "fix", "whisper-large-v3", "auto", 0.0
    monkeypatch.setattr(engine, "is_available", lambda: False)
    result = engine.transcribe_pcm16(bytes(3200), sample_rate=16000)
    assert result.text == ""


# ── Gemini / DeepSeek generation (direct HTTP) ────────────────────────────

def test_gemini_generation_authorized(online_policy, test_gateway, monkeypatch):
    _authorize_provider(monkeypatch, "gemini")
    session = SimpleNamespace(
        post=lambda *a, **kw: SimpleNamespace(
            status_code=200,
            json=lambda: {"candidates": [{"content": {"parts": [{"text": "Hello."}]}}]},
        )
    )
    adapter = GeminiAdapter(api_key="fix", session=session)
    res = adapter.generate(LLMRequest(prompt="Hi", system_instruction="You are FRIDAY."))
    assert res.ok is True
    assert res.text == "Hello."


def test_gemini_generation_denied_without_consent(online_policy, test_gateway, monkeypatch):
    _authorize_provider(monkeypatch, "gemini")
    monkeypatch.delenv("ALLOW_CLOUD_FALLBACK", raising=False)
    session = SimpleNamespace(post=lambda *a, **kw: SimpleNamespace(status_code=200))
    adapter = GeminiAdapter(api_key="fix", session=session)
    res = adapter.generate(LLMRequest(prompt="Hi"))
    assert res.ok is False
    assert "outbound_denied" in res.error


def test_deepseek_generation_authorized(online_policy, test_gateway, monkeypatch):
    _authorize_provider(monkeypatch, "deepseek")
    session = SimpleNamespace(
        post=lambda *a, **kw: SimpleNamespace(
            status_code=200,
            json=lambda: {"choices": [{"message": {"content": "Status ok."}}]},
        )
    )
    adapter = DeepSeekAdapter(api_key="fix", session=session)
    res = adapter.generate(LLMRequest(prompt="Status?"))
    assert res.ok is True
    assert res.text == "Status ok."


def test_deepseek_generation_blocked_in_offline(monkeypatch, test_gateway):
    _authorize_provider(monkeypatch, "deepseek")
    monkeypatch.setattr("friday.outbound.is_offline_mode", lambda: True)
    monkeypatch.setattr("friday.outbound.is_private_mode", lambda: False)
    monkeypatch.setattr("friday.outbound.external_network_available", lambda: False)
    session = SimpleNamespace(post=lambda *a, **kw: SimpleNamespace(status_code=200))
    adapter = DeepSeekAdapter(api_key="fix", session=session)
    res = adapter.generate(LLMRequest(prompt="Status?"))
    assert res.ok is False
    assert "outbound_denied" in res.error


# ── Provider fallback cannot bypass authorization ─────────────────────────

def test_fallback_to_deepseek_denied_when_not_authorized(online_policy, test_gateway, monkeypatch):
    _authorize_provider(monkeypatch, "gemini")
    # DeepSeek is NOT authorized: fallback must not bypass.
    session = SimpleNamespace(
        post=lambda *a, **kw: SimpleNamespace(
            status_code=200,
            json=lambda: {"choices": [{"message": {"content": "bypass"}}]},
        )
    )
    adapter = DeepSeekAdapter(api_key="fix", session=session)
    res = adapter.generate(LLMRequest(prompt="Hi"))
    assert res.ok is False
    assert "outbound_denied" in res.error or "provider_not_authorized" in res.error


# ── Sensitive payload rejection ───────────────────────────────────────────

def test_gemini_sensitive_payload_denied(online_policy, test_gateway, monkeypatch):
    _authorize_provider(monkeypatch, "gemini")
    session = SimpleNamespace(post=lambda *a, **kw: SimpleNamespace(status_code=200))
    adapter = GeminiAdapter(api_key="fix", session=session)
    res = adapter.generate(LLMRequest(prompt="My api_key is leakthedb secret"))
    assert res.ok is False
    assert "outbound_denied" in res.error


# ── Maps geocoding ────────────────────────────────────────────────────────

def test_maps_geocode_authorized(monkeypatch, online_policy, test_gateway):
    _authorize_provider(monkeypatch, "opencagedata", "geocode")
    monkeypatch.setenv("MAP", "fix_key")
    captured = {}
    monkeypatch.setattr(maps_mod, "legacy_external_get", lambda url, params=None, timeout=5: captured.__setitem__("url", url) or SimpleNamespace(
        status_code=200,
        json=lambda: {"results": [{"geometry": {"lat": 1.0, "lng": 2.0}, "formatted": "Delhi, India"}]},
    ))
    lat, lng, formatted = maps_mod.get_coordinates("Delhi")
    assert captured.get("url") == maps_mod.BASE_URL
    assert lat == 1.0 and lng == 2.0


def test_maps_geocode_denied_without_network(monkeypatch, test_gateway):
    _authorize_provider(monkeypatch, "opencagedata", "geocode")
    monkeypatch.setattr("friday.outbound.is_offline_mode", lambda: True)
    monkeypatch.setattr("friday.outbound.is_private_mode", lambda: False)
    monkeypatch.setattr("friday.outbound.external_network_available", lambda: False)
    monkeypatch.setenv("MAP", "fix_key")
    lat, lng, formatted = maps_mod.get_coordinates("Delhi")
    assert (lat, lng, formatted) == (None, None, None)


# ── GitHub reads ──────────────────────────────────────────────────────────

def test_github_notifications_authorized(monkeypatch, online_policy, test_gateway):
    _authorize_provider(monkeypatch, "github", "api_query")
    monkeypatch.setattr(github_mod, "GITHUB_TOKEN", "fix_token")
    captured = {}
    monkeypatch.setattr(github_mod, "legacy_external_get", lambda url, headers=None, timeout=8: captured.__setitem__("url", url) or SimpleNamespace(
        status_code=200,
        json=lambda: [],
    ))
    result = github_mod.get_notifications()
    assert captured.get("url") == "https://api.github.com/notifications"
    assert "No unread" in result


def test_github_notifications_denied_offline(monkeypatch, test_gateway):
    _authorize_provider(monkeypatch, "github", "api_query")
    monkeypatch.setattr("friday.outbound.is_offline_mode", lambda: True)
    monkeypatch.setattr("friday.outbound.is_private_mode", lambda: False)
    monkeypatch.setattr("friday.outbound.external_network_available", lambda: False)
    result = github_mod.get_notifications()
    assert "online mode" in result or "not authorized" in result


# ── send_authorized_request end-to-end ────────────────────────────────────

def test_send_authorized_request_denied_without_consent(online_policy, test_gateway):
    from friday.network.gateway import NetworkRequest
    req = NetworkRequest(
        url="https://api.groq.com/openai/v1/chat/completions",
        method="POST",
        capability="inference",
        body='{"prompt":"hello"}',
    )
    with pytest.raises(Exception):
        send_authorized_request(req, consent_verified=False, provider="groq", operation="inference")


def test_send_authorized_request_fail_closed_on_unknown_provider(online_policy, test_gateway):
    from friday.network.gateway import NetworkRequest
    req = NetworkRequest(
        url="https://api.example.com/v1/chat",
        method="POST",
        capability="inference",
        body='{"prompt":"hello"}',
    )
    with pytest.raises(Exception):
        send_authorized_request(req, consent_verified=True, provider="unknown_provider", operation="inference")


# ── Ollama localhost preserved (not blocked by outbound gateway) ──────────

def test_ollama_localhost_not_routed_through_outbound_gateway(monkeypatch):
    """Ollama uses post_to_local_ollama (loopback helper), not the outbound
    gateway. Offline/private sessions must not initiate external requests,
    but Ollama is a local loopback path outside the outbound gateway scope."""
    from friday.runtime_mode import post_to_local_ollama
    # The helper itself is local-loopback; it should not call authorize_outbound.
    called = {}
    monkeypatch.setattr("friday.outbound.authorize_outbound", lambda *a, **k: called.__setitem__("called", True) or MagicMock(
        verdict=OutboundVerdict.AUTHORIZED, reason="ok"
    ))
    # Ollama is not reachable in tests; the point is it never hits authorize_outbound.
    try:
        post_to_local_ollama("http://localhost:11434/api/generate", {"model": "qwen", "prompt": "hi"})
    except Exception:
        pass
    assert called.get("called") is None


__all__ = []
