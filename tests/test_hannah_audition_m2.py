"""Phase 2 M2 audition correctness and security recovery tests.

All live-path tests use in-process transport doubles. No test opens a socket,
reads ``.env``, touches protected directories, or performs a real Groq request.
"""

from __future__ import annotations

import socket
import sys
import threading
import wave
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import hannah_audition as ha
from groq import APIConnectionError, APIStatusError

from friday.audio.engines.groq_orpheus import (  # noqa: E401
    ENDPOINT,
    GroqOrpheusTTSEngine,
    ProviderErrorCode,
    RequestBudget,
    classify_provider_error,
    sanitize_error,
)
from friday.privacy import (
    authorize_cloud_operation,
    authorize_provider,
    reset_provider_authorization,
    verify_zero_cost_eligibility,
)


@pytest.fixture(autouse=True)
def _isolate_privacy():
    reset_provider_authorization()
    authorize_provider("groq")
    authorize_cloud_operation("groq", "tts")
    verify_zero_cost_eligibility("groq")
    yield
    reset_provider_authorization()


@pytest.fixture(autouse=True)
def _mocked_dns(monkeypatch):
    """Mocked tests must not perform real DNS/network lookups."""
    import socket

    original = socket.getaddrinfo

    def fake_getaddrinfo(host, port, *args, **kwargs):
        if host == "api.groq.com":
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("1.1.1.1", port))]
        return original(host, port, *args, **kwargs)

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)


@pytest.fixture(autouse=True)
def _online_groq_env(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "synthetic-test-key")
    monkeypatch.setenv("CLOUD_TTS_AUTHORIZED", "true")
    monkeypatch.setenv("TTS_VOICE", "hannah")
    monkeypatch.setenv("FRIDAY_MODE", "online")
    monkeypatch.delenv("FRIDAY_PRIVATE_SESSION", raising=False)
    monkeypatch.delenv("FRIDAY_STRICT_OFFLINE", raising=False)
    monkeypatch.delenv("ALLOW_CLOUD_FALLBACK", raising=False)
    monkeypatch.delenv("GROQ_API", raising=False)


class _ScriptTransport:
    def __init__(self) -> None:
        self.calls = 0
        self.payloads: list[str] = []
        self.started = threading.Event()

    def __call__(self, text: str, api_key, timeout: float, cancel_event: threading.Event) -> bytes:
        self.calls += 1
        self.payloads.append(text)
        self.started.set()
        if "longer segment" in text:
            if cancel_event.wait(timeout=5.0):
                from friday.audio.engines.groq_orpheus import TransportCancelled

                raise TransportCancelled("mock interruption")
            return ha._wav_bytes(0.05)
        return ha._wav_bytes(0.05)


class _RaisingTransport:
    def __init__(self, fail_on_call: int) -> None:
        self.fail_on_call = fail_on_call
        self.calls = 0

    def __call__(self, text: str, api_key, timeout: float, cancel_event: threading.Event) -> bytes:
        self.calls += 1
        if self.calls == self.fail_on_call:
            raise RuntimeError("synthetic transport failure")
        return ha._wav_bytes(0.05)


def _expected_payloads(samples):
    from friday.audio.engines.groq_orpheus import EMOTION_TO_DIRECTION

    out = []
    for sample in samples:
        direction = EMOTION_TO_DIRECTION.get(sample.expression.strip().lower())
        out.append(f"[{direction}] {sample.text}" if direction else sample.text)
    return out


def test_samples_are_typed_and_preserve_dialogue_and_expression():
    assert len(ha.AUDITION_SAMPLES) == 8
    assert len(ha.RESERVED_SAMPLES) == 2
    for sample in [*ha.AUDITION_SAMPLES, *ha.RESERVED_SAMPLES]:
        assert isinstance(sample, ha.Sample)
        assert sample.text and sample.expression
        assert sample.name == sample.name.strip()
    assert ha.AUDITION_SAMPLES[0].text == (
        "Good morning, sir. Everything is ready. What would you like to work on today?"
    )
    assert ha.AUDITION_SAMPLES[2].expression == "happy"
    assert ha.AUDITION_SAMPLES[5].expression == "humorous"
    assert ha.RESERVED_SAMPLES[1].cancel_after_ms == 300


def test_argument_order_reaches_adapter_exactly(tmp_path, monkeypatch):
    monkeypatch.setattr(ha, "OUTPUT_DIR", tmp_path / "out")
    budget = tmp_path / "budget.json"
    transport = _ScriptTransport()
    engine = GroqOrpheusTTSEngine(
        transport=transport,
        request_limit=10,
        per_minute=None,
        budget_state_path=budget,
    )
    result = ha._run_live(
        engine,
        ha.LiveOptions(confirm_free_tier=True, confirm_cloud_tts=True),
        budget,
        ha._security_matrix(tmp_path / "dry"),
    )
    assert result.mandatory_passed is True
    assert transport.calls == 10
    assert transport.payloads == _expected_payloads(
        [*ha.AUDITION_SAMPLES, *ha.RESERVED_SAMPLES]
    )
    assert engine._budget.used == 10
    # The eleventh request must not be sent, even on the same engine.
    assert engine.synthesize("Eleventh request that must never be sent.") is None
    assert transport.calls == 10


def test_persisted_budget_survives_new_process_engine(tmp_path, monkeypatch):
    monkeypatch.setattr(ha, "OUTPUT_DIR", tmp_path / "out")
    budget = tmp_path / "budget.json"
    transport = _ScriptTransport()
    engine = GroqOrpheusTTSEngine(
        transport=transport,
        request_limit=10,
        per_minute=None,
        budget_state_path=budget,
    )
    result = ha._run_live(
        engine,
        ha.LiveOptions(confirm_free_tier=True, confirm_cloud_tts=True),
        budget,
        ha._security_matrix(tmp_path / "dry"),
    )
    assert result.mandatory_passed is True
    # Simulate a new script execution: a fresh engine loading the same persisted
    # budget must refuse immediately without opening a transport.
    reopened = GroqOrpheusTTSEngine(
        transport=transport,
        request_limit=10,
        per_minute=None,
        budget_state_path=budget,
    )
    assert reopened.synthesize("Eleventh request after process restart.") is None
    assert transport.calls == 10
    assert reopened._budget.used == 10


def test_budget_counts_failures_and_every_segment(tmp_path):
    transport = _RaisingTransport(fail_on_call=2)
    engine = GroqOrpheusTTSEngine(
        transport=transport,
        request_limit=3,
        per_minute=None,
        budget_state_path=tmp_path / "failures.json",
    )
    assert engine.synthesize("First.", expression="neutral") is not None
    assert engine.synthesize("Second failing request.", expression="neutral") is None
    assert engine.synthesize("Third after failure.", expression="neutral") is not None
    assert engine._budget.used == 3
    assert transport.calls == 3

    segmented = GroqOrpheusTTSEngine(
        transport=_ScriptTransport(),
        request_limit=2,
        per_minute=None,
        budget_state_path=tmp_path / "segments.json",
    )
    results = list(segmented.synthesize_sentences("One. Two. Three.", expression="neutral"))
    assert [segment for segment, _ in results] == ["One.", "Two.", "Three."]
    assert results[0][1] is not None and results[1][1] is not None
    assert results[2][1] is None
    assert segmented._budget.used == 2


def test_timeout_counts_toward_budget_and_stops_before_exceeding(tmp_path):
    class _TimeoutThenOk:
        def __init__(self) -> None:
            self.calls = 0

        def __call__(self, text, api_key, timeout, cancel_event):
            self.calls += 1
            if self.calls == 1:
                raise TimeoutError("synthetic transport timeout")
            return ha._wav_bytes(0.05)

    transport = _TimeoutThenOk()
    engine = GroqOrpheusTTSEngine(
        transport=transport,
        request_limit=2,
        per_minute=None,
        budget_state_path=tmp_path / "timeout.json",
    )
    assert engine.synthesize("First timed out.", expression="neutral") is None
    assert engine.synthesize("Second allowed after timeout.", expression="neutral") is not None
    assert engine.synthesize("Third must not be sent.", expression="neutral") is None
    assert transport.calls == 2
    assert engine._budget.used == 2


def test_groq_client_disables_implicit_retries_and_redirects(monkeypatch):
    import sys
    import types

    captured = {}
    fake_groq = types.ModuleType("groq")

    class _FakeGroq:
        def __init__(self, **kwargs):
            captured.update(kwargs)

    fake_groq.Groq = _FakeGroq
    monkeypatch.setitem(sys.modules, "groq", fake_groq)
    engine = GroqOrpheusTTSEngine()
    engine._ensure_client()
    assert captured.get("max_retries") == 0
    assert captured.get("base_url") == "https://api.groq.com"
    assert captured.get("http_client") is not None
    assert captured["http_client"].follow_redirects is False


def test_concurrent_budget_acquisition_is_atomic(tmp_path):
    budget = RequestBudget(10, state_path=tmp_path / "concurrent.json")
    results: list[bool] = []
    lock = threading.Lock()

    def worker() -> None:
        acquired = budget.try_acquire()
        with lock:
            results.append(acquired)

    threads = [threading.Thread(target=worker) for _ in range(25)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
    assert sum(results) == 10
    assert budget.used == 10
    assert budget.remaining() == 0


def test_eleventh_request_cannot_be_sent(tmp_path):
    transport = _ScriptTransport()
    engine = GroqOrpheusTTSEngine(
        transport=transport,
        request_limit=10,
        per_minute=None,
        budget_state_path=tmp_path / "eleventh.json",
    )
    for index in range(10):
        assert engine.synthesize(f"Sample {index}.", expression="neutral") is not None
    assert transport.calls == 10
    assert engine.synthesize("Eleventh request that must never be sent.") is None
    assert transport.calls == 10
    assert engine._budget.used == 10


def test_stop_before_transport_does_not_count_or_succeed(tmp_path):
    transport = _ScriptTransport()
    engine = GroqOrpheusTTSEngine(
        transport=transport,
        request_limit=10,
        per_minute=None,
        budget_state_path=tmp_path / "pre_cancel.json",
    )
    engine.stop()
    assert engine.synthesize("Should not be sent.", expression="neutral") is None
    assert engine.last_cancellation.requested is True
    assert engine.last_cancellation.counted is False
    assert engine.last_cancellation.playback_prevented is True
    assert transport.calls == 0
    assert engine._budget.used == 0


def test_late_stop_does_not_mark_successful_synthesis_cancelled(tmp_path):
    transport = _ScriptTransport()
    engine = GroqOrpheusTTSEngine(
        transport=transport,
        request_limit=10,
        per_minute=None,
        budget_state_path=tmp_path / "late.json",
    )
    measure = ha._measure_synthesis(
        engine,
        ha.Sample("late", "This completes before the late cancellation.", "neutral", cancel_after_ms=1000),
        output_dir=tmp_path / "out",
    )
    assert measure.ok is True, measure.error
    assert measure.cancelled is False
    assert measure.response_discarded is False
    assert transport.calls == 1
    # A stop requested after completion must not retroactively mark the
    # successful synthesis as cancelled or discard the valid audio.
    engine.stop()
    assert measure.ok is True
    assert measure.cancelled is False
    assert measure.response_discarded is False


def test_cancellation_during_active_synthesis_is_discarded_not_successful(tmp_path):
    transport = _ScriptTransport()
    engine = GroqOrpheusTTSEngine(
        transport=transport,
        transport_cancellable=True,
        request_limit=10,
        per_minute=None,
        budget_state_path=tmp_path / "cancel.json",
    )
    measure = ha._measure_synthesis(
        engine,
        ha.Sample(
            "cancel",
            "This is a longer segment used only to verify cancellation responsiveness. "
            "It should be stopped part-way through so the remaining audio is never played.",
            "neutral",
            cancel_after_ms=100,
        ),
        output_dir=tmp_path / "out",
    )
    assert measure.ok is False
    assert measure.cancelled is True
    assert measure.cancellation_requested is True
    assert measure.cancellation_interrupted is True
    assert measure.response_discarded is True
    assert measure.playback_prevented is True
    assert measure.transport_cancellation_claimed is True
    assert measure.bytes == 0
    assert not (tmp_path / "out" / "cancel.wav").exists()


def test_non_cancellable_transport_does_not_claim_transport_cancellation(tmp_path):
    class _LateTransport:
        def __init__(self) -> None:
            self.calls = 0

        def __call__(self, text, api_key, timeout, cancel_event):
            self.calls += 1
            cancel_event.wait(timeout=5.0)
            return ha._wav_bytes(0.05)

    transport = _LateTransport()
    engine = GroqOrpheusTTSEngine(
        transport=transport,
        transport_cancellable=False,
        request_limit=10,
        per_minute=None,
        budget_state_path=tmp_path / "late_transport.json",
    )
    measure = ha._measure_synthesis(
        engine,
        ha.Sample("cancel", "Cancellation probe. " * 8, "neutral", cancel_after_ms=100),
        output_dir=tmp_path / "out",
    )
    assert measure.ok is False
    assert measure.cancelled is True
    assert measure.response_discarded is True
    assert measure.playback_prevented is True
    assert measure.cancellation_interrupted is False
    assert measure.transport_cancellation_claimed is False
    assert transport.calls == 1
    assert engine._budget.used == 1


def test_wav_validity_persistence_and_no_silent_failure(tmp_path):
    measure = ha._measure_synthesis(
        GroqOrpheusTTSEngine(
            transport=_ScriptTransport(),
            request_limit=10,
            per_minute=None,
            budget_state_path=tmp_path / "wav.json",
        ),
        ha.Sample("valid", "Valid synthetic dialogue.", "neutral"),
        output_dir=tmp_path / "out",
    )
    assert measure.ok is True, measure.error
    assert measure.persisted is True
    assert measure.wav_valid is True
    assert measure.sample_rate == ha.SAMPLE_RATE
    assert measure.audio_duration_s and measure.audio_duration_s > 0
    path = Path(measure.path)
    assert path.is_file()
    with wave.open(str(path), "rb") as wav:
        assert wav.getframerate() == ha.SAMPLE_RATE
        assert wav.getnframes() > 0

    invalid = ha._measure_synthesis(
        GroqOrpheusTTSEngine(
            transport=lambda text, key, timeout, cancel_event: b"not a wav",
            request_limit=10,
            per_minute=None,
            budget_state_path=tmp_path / "invalid.json",
        ),
        ha.Sample("invalid", "Invalid audio dialogue.", "neutral"),
        output_dir=tmp_path / "out_invalid",
    )
    assert invalid.ok is False
    assert invalid.wav_valid is False
    assert invalid.error is not None
    assert not (tmp_path / "out_invalid" / "invalid.wav").exists()


def test_dry_run_mocked_matrix_passes_and_uses_no_network(tmp_path, monkeypatch):
    def forbidden_socket(*args, **kwargs):
        raise AssertionError("dry run attempted a network socket")

    monkeypatch.setattr(socket, "socket", forbidden_socket)
    result = ha._run_dry_run()
    assert result.mandatory_passed is True
    assert result.requests_attempted == 0
    assert result.budget_used == 0
    assert result.live is False
    names = {check["name"] for check in result.security_checks}
    for required in (
        "argument_order_exact_dialogue",
        "outbound_unauthorized_provider",
        "outbound_missing_consent",
        "outbound_offline_mode",
        "outbound_private_mode",
        "outbound_missing_credentials",
        "wrong_speaker_rejected",
        "budget_exhaustion",
        "budget_persistence",
        "cancellation_active_synthesis",
        "cancellation_no_transport_claim",
        "wav_validity_measured",
        "no_implicit_cloud_stt_or_llm",
    ):
        assert required in names
    assert all(
        check["passed"] for check in result.security_checks if check["mandatory"]
    )


def test_dry_run_nonzero_when_mandatory_check_fails(tmp_path, monkeypatch):
    def broken_matrix(workdir):
        return [
            {
                "name": "intentional_failure",
                "kind": "mocked",
                "mandatory": True,
                "passed": False,
                "detail": "intentional",
            }
        ]

    monkeypatch.setattr(ha, "_security_matrix", broken_matrix)
    monkeypatch.setattr(ha, "OUTPUT_DIR", tmp_path / "out")
    assert ha.main([]) == 1


def test_dry_run_does_not_consume_persistent_budget(tmp_path, monkeypatch):
    budget = tmp_path / ".hannah_budget.json"
    budget.write_text('{"requests": 4, "limit": 10}', encoding="utf-8")
    monkeypatch.setattr(ha, "OUTPUT_DIR", tmp_path / "out")
    result = ha._run_dry_run()
    assert result.mandatory_passed is True
    assert ha._budget_used(budget) == 4


def test_live_requires_explicit_flags_and_consent(tmp_path, monkeypatch):
    monkeypatch.setattr(ha, "OUTPUT_DIR", tmp_path / "out")
    budget = tmp_path / ".hannah_budget.json"
    assert ha.main(["--live"]) == 2
    assert ha.main(["--live", "--confirm-free-tier"]) == 2
    assert ha.main(["--live", "--confirm-cloud-tts"]) == 2
    assert not budget.exists()


def test_live_preflight_rejects_private_offline_missing_consent_credential_and_speaker(tmp_path, monkeypatch):
    budget = tmp_path / ".hannah_budget.json"
    options = ha.LiveOptions(confirm_free_tier=True, confirm_cloud_tts=True)

    def base_env(monkeypatch):
        monkeypatch.setenv("GROQ_API_KEY", "synthetic-key")
        monkeypatch.setenv("CLOUD_TTS_AUTHORIZED", "true")
        monkeypatch.setenv("TTS_VOICE", "hannah")
        monkeypatch.setenv("FRIDAY_MODE", "online")
        monkeypatch.delenv("FRIDAY_PRIVATE_SESSION", raising=False)
        monkeypatch.delenv("FRIDAY_STRICT_OFFLINE", raising=False)
        monkeypatch.delenv("ALLOW_CLOUD_FALLBACK", raising=False)

    base_env(monkeypatch)
    ok, checks = ha._live_preflight(options, budget)
    assert ok is True
    assert all(check["passed"] for check in checks if check["mandatory"])

    monkeypatch.setenv("FRIDAY_PRIVATE_SESSION", "1")
    ok, checks = ha._live_preflight(options, budget)
    assert ok is False
    assert not next(c for c in checks if c["name"] == "reject_active_private_session")["passed"]

    monkeypatch.delenv("FRIDAY_PRIVATE_SESSION")
    monkeypatch.setenv("FRIDAY_MODE", "offline")
    ok, checks = ha._live_preflight(options, budget)
    assert ok is False
    assert not next(c for c in checks if c["name"] == "reject_explicit_offline_restriction")["passed"]

    monkeypatch.setenv("FRIDAY_MODE", "online")
    monkeypatch.delenv("GROQ_API_KEY")
    ok, checks = ha._live_preflight(options, budget)
    assert ok is False
    assert not next(c for c in checks if c["name"] == "require_valid_groq_credential")["passed"]

    monkeypatch.setenv("GROQ_API_KEY", "synthetic-key")
    monkeypatch.setenv("TTS_VOICE", "tara")
    ok, checks = ha._live_preflight(options, budget)
    assert ok is False
    assert not next(c for c in checks if c["name"] == "require_hannah_only_configuration")["passed"]

    monkeypatch.setenv("TTS_VOICE", "hannah")
    monkeypatch.setenv("CLOUD_TTS_AUTHORIZED", "false")
    ok, checks = ha._live_preflight(options, budget)
    assert ok is False
    assert not next(c for c in checks if c["name"] == "require_explicit_cloud_tts_consent")["passed"]

    monkeypatch.setenv("CLOUD_TTS_AUTHORIZED", "true")
    budget.write_text('{"requests": 10, "limit": 10}', encoding="utf-8")
    ok, checks = ha._live_preflight(options, budget)
    assert ok is False
    assert not next(c for c in checks if c["name"] == "budget_remaining_available")["passed"]


def test_live_preflight_accepts_explicit_user_operated_online_session(tmp_path, monkeypatch):
    budget = tmp_path / ".hannah_budget.json"
    monkeypatch.setenv("GROQ_API_KEY", "synthetic-key")
    monkeypatch.setenv("CLOUD_TTS_AUTHORIZED", "true")
    monkeypatch.setenv("TTS_VOICE", "hannah")
    monkeypatch.setenv("FRIDAY_MODE", "online")
    monkeypatch.delenv("FRIDAY_PRIVATE_SESSION", raising=False)
    monkeypatch.delenv("FRIDAY_STRICT_OFFLINE", raising=False)
    monkeypatch.delenv("ALLOW_CLOUD_FALLBACK", raising=False)
    ok, checks = ha._live_preflight(
        ha.LiveOptions(confirm_free_tier=True, confirm_cloud_tts=True), budget
    )
    assert ok is True
    assert all(check["passed"] for check in checks if check["mandatory"])


def test_sanitize_error_redacts_credentials():
    redacted = sanitize_error("failed with token=abcdef1234567890abcdef1234567890")
    assert "abcdef1234567890" not in redacted
    assert "[redacted]" in redacted
    assert sanitize_error("x " * 600).endswith("...")


def test_wav_info_reports_actual_header_and_rejects_invalid():
    data = ha._wav_bytes(0.25)
    info = ha._wav_info(data)
    assert info["valid"] is True
    assert info["sample_rate"] == ha.SAMPLE_RATE
    assert info["channels"] == 1
    assert info["sample_width"] == 2
    assert info["duration_s"] == pytest.approx(0.25, abs=0.001)
    assert ha._wav_info(b"not a wav")["valid"] is False


# ── Provider-error classification ──────────────────────────────────────────

def _make_groq_status_error(status_code: int, code: str, message: str) -> APIStatusError:
    response = httpx.Response(
        status_code,
        request=httpx.Request("POST", ENDPOINT),
        json={"error": {"message": message, "type": "", "code": code}},
    )
    return APIStatusError(message=message, response=response, body=response.json())


class _RaisingGroqTransport:
    def __init__(self, exc: Exception) -> None:
        self.exc = exc
        self.calls = 0

    def __call__(self, text: str, api_key, timeout: float, cancel_event) -> bytes:
        self.calls += 1
        raise self.exc


def test_classify_provider_error_permanent_categories():
    assert classify_provider_error(_make_groq_status_error(400, "bad_request", "bad")).code == ProviderErrorCode.PERMANENT_FAILURE
    assert classify_provider_error(_make_groq_status_error(401, "invalid_api_key", "unauthorized")).code == ProviderErrorCode.PERMANENT_FAILURE
    assert classify_provider_error(_make_groq_status_error(403, "permission_denied", "forbidden")).code == ProviderErrorCode.PERMANENT_FAILURE
    assert classify_provider_error(_make_groq_status_error(404, "model_not_found", "not found")).code == ProviderErrorCode.PERMANENT_FAILURE
    assert classify_provider_error(_make_groq_status_error(429, "rate_limit", "rate limited")).code == ProviderErrorCode.RATE_LIMITED
    body = {"error": {"message": "model_terms_required", "type": "", "code": "model_terms_required"}}
    response = httpx.Response(402, request=httpx.Request("POST", ENDPOINT), json=body)
    terms = APIStatusError(message="model_terms_required", response=response, body=body)
    assert classify_provider_error(terms).code == ProviderErrorCode.MODEL_TERMS_REQUIRED
    assert classify_provider_error(
        APIConnectionError(message="connection failed", request=httpx.Request("POST", ENDPOINT))
    ).code == ProviderErrorCode.TRANSPORT_ERROR
    assert classify_provider_error(RuntimeError("boom")).code == ProviderErrorCode.TRANSPORT_ERROR
    for exc in [
        _make_groq_status_error(401, "x", "m"),
        _make_groq_status_error(429, "x", "m"),
        terms,
    ]:
        classified = classify_provider_error(exc)
        assert classified.retryable is False
        assert classified.code in {
            ProviderErrorCode.PERMANENT_FAILURE,
            ProviderErrorCode.RATE_LIMITED,
            ProviderErrorCode.MODEL_TERMS_REQUIRED,
        }


def test_provider_not_authorized_groq_without_audition_overrides(tmp_path):
    # Normal online runtime with consent and a credential, but NO audition
    # or operator authorization overrides: the gateway must deny
    # provider_not_authorized:groq fail-closed without reaching the transport.
    reset_provider_authorization()
    transport = _ScriptTransport()
    engine = GroqOrpheusTTSEngine(
        transport=transport,
        request_limit=10,
        per_minute=None,
        budget_state_path=tmp_path / "no_authorization.json",
        mode_override="online",
        consent_verified=True,
    )
    assert engine.synthesize("Hello world.") is None
    assert transport.calls == 0
    assert engine._budget.used == 0
    assert engine._diag.last_error is not None
    assert "provider_not_authorized:groq" in engine._diag.last_error
    assert engine.last_error_code == ProviderErrorCode.PERMANENT_FAILURE
    assert engine.last_error_permanent is True


@pytest.mark.parametrize(
    "status,code,expected",
    [
        (400, "bad_request", ProviderErrorCode.PERMANENT_FAILURE),
        (401, "invalid_api_key", ProviderErrorCode.PERMANENT_FAILURE),
        (403, "permission_denied", ProviderErrorCode.PERMANENT_FAILURE),
        (404, "model_not_found", ProviderErrorCode.PERMANENT_FAILURE),
        (429, "rate_limit", ProviderErrorCode.RATE_LIMITED),
    ],
)
def test_permanent_http_errors_consume_budget_once_no_retry(tmp_path, status, code, expected):
    transport = _RaisingGroqTransport(_make_groq_status_error(status, code, "synthetic provider failure"))
    engine = GroqOrpheusTTSEngine(
        transport=transport,
        request_limit=3,
        per_minute=None,
        budget_state_path=tmp_path / f"http_{status}.json",
        mode_override="online",
        consent_verified=True,
    )
    assert engine.synthesize("Hello world.") is None
    # The request reached the transport exactly once: no automatic retries.
    assert transport.calls == 1
    assert engine._budget.used == 1
    assert engine._diag.last_error is not None
    assert engine.last_error_code == expected
    assert engine.last_error_permanent is True


def test_model_terms_required_is_permanent_no_retry(tmp_path):
    body = {"error": {"message": "model_terms_required", "type": "", "code": "model_terms_required"}}
    response = httpx.Response(402, request=httpx.Request("POST", ENDPOINT), json=body)
    transport = _RaisingGroqTransport(APIStatusError(message="model_terms_required", response=response, body=body))
    engine = GroqOrpheusTTSEngine(
        transport=transport,
        request_limit=3,
        per_minute=None,
        budget_state_path=tmp_path / "model_terms.json",
        mode_override="online",
        consent_verified=True,
    )
    assert engine.synthesize("Hello world.") is None
    assert transport.calls == 1
    assert engine._budget.used == 1
    assert engine.last_error_code == ProviderErrorCode.MODEL_TERMS_REQUIRED
    assert engine.last_error_permanent is True


def test_corrupt_budget_state_fails_closed(tmp_path):
    # A corrupt persisted budget file must fail closed and preserve the
    # previous budget as exhausted, not reset it to zero and allow fresh
    # requests beyond the limit.
    budget = tmp_path / "corrupt.json"
    budget.write_text("{not valid json", encoding="utf-8")
    transport = _ScriptTransport()
    engine = GroqOrpheusTTSEngine(
        transport=transport,
        request_limit=10,
        per_minute=None,
        budget_state_path=budget,
        mode_override="online",
        consent_verified=True,
    )
    assert engine.synthesize("Must not be sent.") is None
    assert transport.calls == 0
    assert engine._budget.used == engine._budget.limit


def test_single_request_mode_accidental_rerun_protection(tmp_path):
    budget = tmp_path / "single_request.json"
    transport = _ScriptTransport()
    engine = GroqOrpheusTTSEngine(
        transport=transport,
        request_limit=1,
        per_minute=None,
        budget_state_path=budget,
        single_request=True,
        single_request_state_path=budget,
        mode_override="online",
        consent_verified=True,
    )
    assert engine.synthesize("The single authorized request.", expression="neutral") is not None
    assert transport.calls == 1
    assert engine._budget.used == 1
    # Accidental rerun within the same engine: persisted budget exhausted.
    assert engine.synthesize("Accidental rerun must be refused.") is None
    assert transport.calls == 1
    # A fresh engine loading the same persisted one-request budget also refuses.
    reopened = GroqOrpheusTTSEngine(
        transport=transport,
        request_limit=1,
        per_minute=None,
        budget_state_path=budget,
        single_request=True,
        single_request_state_path=budget,
        mode_override="online",
        consent_verified=True,
    )
    assert reopened.synthesize("Rerun in a new engine.") is None
    assert transport.calls == 1


def test_run_live_stops_batch_on_permanent_failure(tmp_path, monkeypatch):
    monkeypatch.setattr(ha, "OUTPUT_DIR", tmp_path / "out")
    budget = tmp_path / "budget.json"
    attempts = {"n": 0}

    def failing_transport(text, api_key, timeout, cancel_event):
        attempts["n"] += 1
        raise _make_groq_status_error(401, "invalid_api_key", "invalid key")

    engine = GroqOrpheusTTSEngine(
        transport=failing_transport,
        request_limit=10,
        per_minute=None,
        budget_state_path=budget,
        mode_override="online",
        consent_verified=True,
    )
    result = ha._run_live(
        engine,
        ha.LiveOptions(confirm_free_tier=True, confirm_cloud_tts=True),
        budget,
        ha._security_matrix(tmp_path / "dry"),
    )
    # Permanent provider failure stops the batch immediately: one attempt only.
    assert attempts["n"] == 1
    assert result.mandatory_passed is False
    assert len(result.measures) == 1
    assert result.measures[0].permanent_error is True
    assert result.measures[0].error_code == "permanent_failure"
    assert result.measures[0].ok is False


@pytest.mark.parametrize("state", ["{}", '{"requests": -1}', '{"requests": true}', '{"requests": 0.5}', "[]"])
def test_corrupt_persistent_budget_is_not_replaced(tmp_path, state):
    path = tmp_path / "budget.json"
    path.write_text(state, encoding="utf-8")
    budget = RequestBudget(1, state_path=path)
    assert not budget.try_acquire()
    assert path.read_text(encoding="utf-8") == state
