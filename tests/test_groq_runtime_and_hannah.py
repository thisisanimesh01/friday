"""Offline regression tests for Phase 2 M2: Groq Orpheus (Hannah) TTS.

All fixtures are synthetic and mocked; no live inference, network, or paid API
calls are made. Provider authorization and runtime-mode state are reset around
every test by ``tests/conftest.py``.
"""

from __future__ import annotations

import json
import sys
from typing import Any

import httpx
import pytest

from friday.audio.engines.groq_orpheus import (
    ENDPOINT,
    MAX_INPUT_CHARS,
    MODEL,
    SAMPLE_RATE,
    SPEAKER,
    GroqOrpheusTTSEngine,
    segment_text,
)
from friday.outbound import (
    OutboundDecision,
    OutboundVerdict,
)
from friday.runtime_mode import (
    cloud_tts_diagnostic_reason,
    get_mode,
    is_offline_mode,
    is_private_mode,
)

GROQ_KEY = "groq-test-synthetic-key-0123456789abcd"


def _online_groq_env(monkeypatch, credential_name="GROQ_API_KEY"):
    """Configure an online session with Groq + Hannah and one credential."""
    monkeypatch.delenv("FRIDAY_PRIVATE_SESSION", raising=False)
    monkeypatch.delenv("FRIDAY_MODE", raising=False)
    monkeypatch.setenv("CLOUD_TTS_AUTHORIZED", "true")
    monkeypatch.setenv(credential_name, GROQ_KEY)
    monkeypatch.setenv("TTS_VOICE", SPEAKER)
    monkeypatch.delenv("GEMINI_API", raising=False)
    monkeypatch.delenv("DEEPSEEK_API", raising=False)
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    monkeypatch.delenv("ALLOW_CLOUD_FALLBACK", raising=False)


def _authorize_outbound(monkeypatch, verdict=OutboundVerdict.AUTHORIZED, reason="outbound_authorized"):
    def fake(destination, *, operation="tts", payload="", provider=None, consent_verified=False, **_):
        return OutboundDecision(verdict, reason, destination, operation, provider=provider)
    monkeypatch.setattr("friday.outbound.authorize_outbound", fake)


def _synthesize_client(monkeypatch, audio=b"synthetic-wav-bytes"):
    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        assert payload["model"] == MODEL
        assert payload["voice"] == SPEAKER
        assert payload["response_format"] == "wav"
        return httpx.Response(200, content=audio)

    client = _grove_speech_client(handler)
    monkeypatch.setattr(
        GroqOrpheusTTSEngine, "_ensure_client", lambda self: client,
    )


# ── TTS mode detection ──────────────────────────────────────────────

def test_authorized_groq_tts_mode_detection_groq_api_key(monkeypatch):
    _online_groq_env(monkeypatch, "GROQ_API_KEY")
    assert get_mode() == "online"
    assert is_offline_mode() is False
    assert is_private_mode() is False


def test_authorized_groq_tts_mode_detection_groq_api(monkeypatch):
    _online_groq_env(monkeypatch, "GROQ_API")
    assert get_mode() == "online"


def test_missing_cloud_consent_is_not_online(monkeypatch):
    """Credential presence alone is never consent."""
    monkeypatch.delenv("FRIDAY_PRIVATE_SESSION", raising=False)
    monkeypatch.delenv("FRIDAY_MODE", raising=False)
    monkeypatch.delenv("CLOUD_TTS_AUTHORIZED", raising=False)
    monkeypatch.setenv("GROQ_API_KEY", GROQ_KEY)
    monkeypatch.setenv("TTS_VOICE", SPEAKER)
    assert get_mode() == "offline"
    assert cloud_tts_diagnostic_reason() == "missing_cloud_consent"


def test_missing_credentials_is_not_online(monkeypatch):
    monkeypatch.delenv("FRIDAY_PRIVATE_SESSION", raising=False)
    monkeypatch.delenv("FRIDAY_MODE", raising=False)
    monkeypatch.setenv("CLOUD_TTS_AUTHORIZED", "true")
    monkeypatch.setenv("TTS_VOICE", SPEAKER)
    assert get_mode() == "offline"
    assert cloud_tts_diagnostic_reason() == "missing_credentials"


def test_explicit_offline_precedence(monkeypatch):
    monkeypatch.setenv("FRIDAY_MODE", "offline")
    monkeypatch.setenv("CLOUD_TTS_AUTHORIZED", "true")
    monkeypatch.setenv("GROQ_API_KEY", GROQ_KEY)
    monkeypatch.setenv("TTS_VOICE", SPEAKER)
    assert get_mode() == "offline"
    assert cloud_tts_diagnostic_reason() == "offline_mode"


def test_private_session_precedence(monkeypatch):
    monkeypatch.setenv("FRIDAY_PRIVATE_SESSION", "1")
    monkeypatch.setenv("FRIDAY_MODE", "online")
    monkeypatch.setenv("CLOUD_TTS_AUTHORIZED", "true")
    monkeypatch.setenv("GROQ_API_KEY", GROQ_KEY)
    monkeypatch.setenv("TTS_VOICE", SPEAKER)
    assert get_mode() == "private"
    assert cloud_tts_diagnostic_reason() == "private_mode"


def test_hannah_only_speaker_enforcement(monkeypatch):
    monkeypatch.delenv("FRIDAY_PRIVATE_SESSION", raising=False)
    monkeypatch.delenv("FRIDAY_MODE", raising=False)
    monkeypatch.setenv("CLOUD_TTS_AUTHORIZED", "true")
    monkeypatch.setenv("GROQ_API_KEY", GROQ_KEY)
    monkeypatch.setenv("TTS_VOICE", "tara")
    assert get_mode() == "offline"
    assert cloud_tts_diagnostic_reason() == "speaker_not_authorized"


def test_no_implicit_stt_authorization(monkeypatch):
    """GROQ_API must not implicitly enable cloud STT or flip TTS online."""
    monkeypatch.delenv("FRIDAY_PRIVATE_SESSION", raising=False)
    monkeypatch.delenv("FRIDAY_MODE", raising=False)
    monkeypatch.delenv("CLOUD_TTS_AUTHORIZED", raising=False)
    monkeypatch.setenv("GROQ_API", GROQ_KEY)
    monkeypatch.delenv("TTS_VOICE", raising=False)
    assert get_mode() == "offline"
    assert cloud_tts_diagnostic_reason() == "missing_cloud_consent"


def test_no_implicit_llm_authorization(monkeypatch):
    """The pure-TTS credential GROQ_API_KEY must not implicitly enable cloud LLM."""
    monkeypatch.delenv("FRIDAY_PRIVATE_SESSION", raising=False)
    monkeypatch.delenv("FRIDAY_MODE", raising=False)
    monkeypatch.delenv("CLOUD_TTS_AUTHORIZED", raising=False)
    monkeypatch.setenv("GROQ_API_KEY", GROQ_KEY)
    monkeypatch.setenv("ALLOW_CLOUD_FALLBACK", "true")
    monkeypatch.delenv("GEMINI_API", raising=False)
    monkeypatch.delenv("DEEPSEEK_API", raising=False)
    monkeypatch.delenv("TTS_VOICE", raising=False)
    assert get_mode() == "offline"


def test_provider_unavailable_diagnostic(monkeypatch):
    _online_groq_env(monkeypatch, "GROQ_API_KEY")
    monkeypatch.setattr(
        "friday.runtime_mode.cloud_provider_available", lambda *a, **k: False,
    )
    assert get_mode() == "online"  # mode is policy, never a connectivity proof
    assert cloud_tts_diagnostic_reason() == "provider_unavailable"


def test_diagnostic_reasons_available(monkeypatch):
    _online_groq_env(monkeypatch, "GROQ_API_KEY")
    monkeypatch.setattr(
        "friday.runtime_mode.cloud_provider_available", lambda *a, **k: True,
    )
    assert cloud_tts_diagnostic_reason() == "available"


# ── Engine: Hannah-only speaker ─────────────────────────────────────

def test_engine_rejects_alternative_speaker():
    with pytest.raises(ValueError):
        GroqOrpheusTTSEngine(voice="tara")
    engine = GroqOrpheusTTSEngine()
    assert engine.voice == SPEAKER
    assert engine.sample_rate == 24000


def test_no_tara_mlx_or_gguf_initialization(monkeypatch):
    """The adapter must not initialize Tara MLX/GGUF weights or download models."""
    _online_groq_env(monkeypatch, "GROQ_API_KEY")
    engine = GroqOrpheusTTSEngine()
    assert engine.voice == SPEAKER
    assert engine._client is None


# ── Engine: ordered sentence synthesis ──────────────────────────────

def test_segment_text_preserves_order():
    text = "Good morning. Everything is ready. What would you like to work on today?"
    assert segment_text(text) == [
        "Good morning.",
        "Everything is ready.",
        "What would you like to work on today?",
    ]


def test_synthesize_sentences_yields_in_order(monkeypatch):
    _online_groq_env(monkeypatch, "GROQ_API_KEY")
    monkeypatch.setattr(
        "friday.runtime_mode.cloud_provider_available", lambda *a, **k: True,
    )
    _authorize_outbound(monkeypatch)
    captured = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(json.loads(request.content)["input"])
        return httpx.Response(200, content=b"synthetic-wav-bytes")

    monkeypatch.setattr(
        GroqOrpheusTTSEngine, "_ensure_client",
        lambda self: _grove_speech_client(handler),
    )
    engine = GroqOrpheusTTSEngine()
    results = list(engine.synthesize_sentences(
        "First sentence. Second sentence. Third.", expression="happy",
    ))
    assert [seg for seg, _ in results] == [
        "First sentence.", "Second sentence.", "Third.",
    ]
    assert all(audio is not None for _, audio in results)
    assert all(p.startswith("[cheerful] ") for p in captured)


# ── Engine: cancellation ────────────────────────────────────────────

def test_stop_cancels_engine(monkeypatch):
    _online_groq_env(monkeypatch, "GROQ_API_KEY")
    engine = GroqOrpheusTTSEngine()
    assert engine._client is None
    engine.stop()  # must not raise on a fresh engine
    assert engine._client is None


# ── Engine: outbound authorization gate ─────────────────────────────

def test_outbound_authorization_denied_blocks_synthesis(monkeypatch):
    _online_groq_env(monkeypatch, "GROQ_API_KEY")
    monkeypatch.setattr(
        "friday.runtime_mode.cloud_provider_available", lambda *a, **k: True,
    )
    engine = GroqOrpheusTTSEngine()

    def denied(destination, *, operation="tts", payload="", provider=None, consent_verified=False, **_):
        return OutboundDecision(
            OutboundVerdict.DENIED, "provider_not_authorized:groq",
            destination, operation, provider=provider,
        )
    monkeypatch.setattr("friday.outbound.authorize_outbound", denied)
    assert engine.synthesize("Hello world.") is None
    assert engine._diag.last_error is not None
    assert "denied" in engine._diag.last_error


def test_outbound_authorization_consent_required(monkeypatch):
    _online_groq_env(monkeypatch, "GROQ_API_KEY")
    monkeypatch.setattr(
        "friday.runtime_mode.cloud_provider_available", lambda *a, **k: True,
    )
    engine = GroqOrpheusTTSEngine()

    def no_consent(destination, *, operation="tts", payload="", provider=None, consent_verified=False, **_):
        return OutboundDecision(
            OutboundVerdict.DENIED, "consent_required",
            destination, operation, provider=provider,
        )
    monkeypatch.setattr("friday.outbound.authorize_outbound", no_consent)
    assert engine.synthesize("Hello world.") is None


# ── Engine: quota exhaustion ────────────────────────────────────────

def test_quota_exhaustion_blocks_synthesis(monkeypatch):
    _online_groq_env(monkeypatch, "GROQ_API_KEY")
    monkeypatch.setattr(
        "friday.runtime_mode.cloud_provider_available", lambda *a, **k: True,
    )
    engine = GroqOrpheusTTSEngine()
    engine._diag.requests_today = engine._diag.quota_daily
    assert engine.is_available() is False
    assert engine.synthesize("Hello world.") is None
    diag = engine.diagnostics()
    assert diag["quota_exhausted"] is True
    assert "quota exhausted" in (engine._diag.last_error or "")


def test_quota_reports_limits(monkeypatch):
    _online_groq_env(monkeypatch, "GROQ_API_KEY")
    engine = GroqOrpheusTTSEngine()
    diag = engine.diagnostics()
    assert diag["quota_daily"] > 0
    assert diag["quota_per_minute"] > 0
    assert diag["speaker"] == SPEAKER
    assert diag["model"] == MODEL


# ── Engine: input validation and failure-to-text ────────────────────

def test_empty_input_returns_none(monkeypatch):
    _online_groq_env(monkeypatch, "GROQ_API_KEY")
    engine = GroqOrpheusTTSEngine()
    assert engine.synthesize("") is None
    assert engine.synthesize("   ") is None


def test_input_too_long_returns_none(monkeypatch):
    _online_groq_env(monkeypatch, "GROQ_API_KEY")
    monkeypatch.setattr(
        "friday.runtime_mode.cloud_provider_available", lambda *a, **k: True,
    )
    _authorize_outbound(monkeypatch)
    _synthesize_client(monkeypatch)
    engine = GroqOrpheusTTSEngine()
    assert engine.synthesize("x" * (MAX_INPUT_CHARS + 1)) is None
    assert engine.synthesize("x" * MAX_INPUT_CHARS) is not None


# ── Canonical import ────────────────────────────────────────────────

def test_canonical_import_resolves():
    from friday.audio.engines.groq_orpheus import GroqOrpheusTTSEngine as Canonical  # noqa: F401
    assert Canonical is GroqOrpheusTTSEngine


# ── Engine: Groq SDK transport with mocked HTTP (real SDK, no network) ──


def _grove_speech_client(handler) -> Any:
    """Build a real Groq client whose HTTP calls are captured by a mock transport."""
    from groq import Groq

    return Groq(
        base_url="https://api.groq.com",
        api_key=GROQ_KEY,
        timeout=30.0,
        max_retries=0,
        http_client=httpx.Client(
            transport=httpx.MockTransport(handler), follow_redirects=False
        ),
    )


def _wav_payload() -> bytes:
    import io
    import wave

    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes(b"\x00\x00" * 2400)
    return buffer.getvalue()


def test_speech_request_exact_destination_and_payload(monkeypatch):
    _online_groq_env(monkeypatch, "GROQ_API_KEY")
    monkeypatch.setattr(
        "friday.runtime_mode.cloud_provider_available", lambda *a, **k: True,
    )
    _authorize_outbound(monkeypatch)

    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200, content=_wav_payload())

    monkeypatch.setattr(
        GroqOrpheusTTSEngine,
        "_ensure_client",
        lambda self: _grove_speech_client(handler),
    )
    engine = GroqOrpheusTTSEngine()
    audio = engine.synthesize("Good morning, Hannah.", expression="neutral")
    assert audio is not None
    assert len(captured) == 1
    request = captured[0]
    assert str(request.url) == ENDPOINT
    assert request.method == "POST"
    body = json.loads(request.content)
    assert body["model"] == MODEL
    assert body["voice"] == SPEAKER
    assert body["input"] == "Good morning, Hannah."
    assert body["response_format"] == "wav"
    # Every actual dispatch consumes budget exactly once.
    assert engine._budget.used == 1
    report = engine.last_cancellation
    assert report.attempted is True
    assert report.counted is True
    assert report.response_discarded is False


def test_missing_groq_sdk_consumes_zero_budget(monkeypatch):
    _online_groq_env(monkeypatch, "GROQ_API_KEY")
    monkeypatch.setattr(
        "friday.runtime_mode.cloud_provider_available", lambda *a, **k: True,
    )
    _authorize_outbound(monkeypatch)
    monkeypatch.setitem(sys.modules, "groq", None)
    engine = GroqOrpheusTTSEngine()
    assert engine.synthesize("Hello world.") is None
    assert engine._budget.used == 0
    assert engine._diag.last_error is not None
    assert engine.last_cancellation.note == "client_preparation_failed"
    # Never claim successful audio or cancellation when no audio was produced.
    report = engine.last_cancellation
    assert report.attempted is False
    assert report.counted is False


def test_client_preparation_failure_consumes_zero_budget(monkeypatch):
    _online_groq_env(monkeypatch, "GROQ_API_KEY")
    monkeypatch.setattr(
        "friday.runtime_mode.cloud_provider_available", lambda *a, **k: True,
    )
    _authorize_outbound(monkeypatch)
    monkeypatch.setattr(
        GroqOrpheusTTSEngine,
        "_ensure_client",
        lambda self: (_ for _ in ()).throw(RuntimeError("synthetic client failure")),
    )
    engine = GroqOrpheusTTSEngine()
    assert engine.synthesize("Hello world.") is None
    assert engine._budget.used == 0
    assert engine._diag.last_error is not None
    assert "synthetic client failure" not in engine._diag.last_error
    assert engine.last_cancellation.note == "client_preparation_failed"


def test_transport_failure_consumes_budget_without_retry(monkeypatch):
    _online_groq_env(monkeypatch, "GROQ_API_KEY")
    monkeypatch.setattr(
        "friday.runtime_mode.cloud_provider_available", lambda *a, **k: True,
    )
    _authorize_outbound(monkeypatch)

    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        raise RuntimeError("synthetic transport failure")

    monkeypatch.setattr(
        GroqOrpheusTTSEngine,
        "_ensure_client",
        lambda self: _grove_speech_client(handler),
    )
    engine = GroqOrpheusTTSEngine()
    assert engine.synthesize("Hello world.") is None
    assert calls == 1
    assert engine._budget.used == 1
    assert engine._diag.last_error is not None
    # The SDK wraps transport errors into APIConnectionError; no retry occurs.
    assert engine.last_cancellation.note == "transport_error"
    assert "synthetic transport failure" not in engine._diag.last_error
    report = engine.last_cancellation
    assert report.attempted is True
    assert report.counted is True
    assert report.response_discarded is False
