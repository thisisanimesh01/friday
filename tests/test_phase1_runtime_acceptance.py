"""Phase 1 acceptance against synthetic hardware and transport boundaries."""

import pytest

from friday import app
from friday.cognition import SessionContext, get_core
from friday.diagnostics import DiagnosticsCollector
from friday.macos.registry import ActionResult
from friday.macos.system_settings import get_battery_status
from friday.network.gateway import NetworkError, NetworkGateway, NetworkRequest


@pytest.mark.parametrize(("query", "expected"), [
    ("What is my OS version?", "macOS fixture-version"),
    ("What is my machine architecture?", "arm64"),
    ("Show my CPU model", "Synthetic CPU"),
    ("Show my system status", "Synthetic CPU"),
    ("How much RAM do I have?", "16"),
    ("How much disk space is free?", "32"),
    ("How much battery is left?", "72"),
])
def test_system_information_uses_registry(monkeypatch, query, expected):
    readings = {
        "get_hardware_metrics": {
            "os_name": "macOS", "os_version": "fixture-version",
            "architecture": "arm64", "processor": "Synthetic CPU",
            "ram_total_gb": 16, "disk_free_gb": 32, "disk_percent": 50,
        },
        "get_battery": {"percentage": 72, "is_charging": False},
    }

    def read(name, **kwargs):
        return ActionResult(success=True, action_name=name, data=readings[name])

    monkeypatch.setattr(app.default_registry, "execute", read)
    outcome = get_core().process_turn(query, SessionContext())
    assert expected in outcome.response


def test_battery_failure_has_no_fabricated_reading(monkeypatch):
    def unavailable(*args, **kwargs):
        raise OSError("synthetic missing pmset")

    monkeypatch.setattr("friday.macos.system_settings.subprocess.run", unavailable)
    assert get_battery_status()["percentage"] is None


def test_diagnostics_distinguish_configuration_and_activity(monkeypatch):
    monkeypatch.setenv("FRIDAY_MODE", "private")
    monkeypatch.setenv("STT_PROVIDER", "groq")
    monkeypatch.setenv("TTS_PROVIDER", "sarvam")
    snapshot = DiagnosticsCollector().collect_snapshot()
    assert (snapshot.configured_stt_provider, snapshot.stt_status) == ("groq", "inactive")
    assert (snapshot.configured_tts_provider, snapshot.tts_status) == ("sarvam", "inactive")
    assert snapshot.llm_status == "inactive"
    assert snapshot.tts_provider == snapshot.stt_provider == "N/A"


def test_allowlist_does_not_authorize_preview(monkeypatch):
    monkeypatch.setenv("FRIDAY_MODE", "online")
    preview = NetworkGateway().preview_request(NetworkRequest("https://example.com"))
    assert preview["domain_allowed"] and preview["capability_allowed"]
    assert preview["authorized"] is False
    assert preview["authorization_reason"] == "UNAUTHORIZED"


@pytest.mark.parametrize("mode", ["offline", "private", "online"])
def test_unapproved_sarvam_payload_does_not_reach_transport(monkeypatch, mode):
    monkeypatch.setenv("FRIDAY_MODE", mode)
    monkeypatch.setenv("CLOUD_TTS_AUTHORIZED", "true")
    gateway = NetworkGateway()
    request = NetworkRequest(
        "https://api.sarvam.ai/text-to-speech", method="POST",
        capability="speech_synthesis", body='{"text":"Synthetic public text."}',
    )
    grant = gateway.authorize_request(request)
    monkeypatch.setattr("requests.Session", lambda: pytest.fail("outbound transport initialized"))
    with pytest.raises(NetworkError) as exc:
        gateway.execute(request, grant)
    assert exc.value.code.value == ("UNAUTHORIZED" if mode == "online" else "OFFLINE_MODE")


def test_workspace_has_one_canonical_root(monkeypatch, tmp_path):
    from friday.security import privacy_guard

    canonical = tmp_path / "friday_workspace"
    monkeypatch.setattr(privacy_guard, "WORKSPACE_ROOT", canonical)
    assert privacy_guard.get_workspace_path("exports") == canonical / "exports"
    assert privacy_guard.validate_workspace_path("sample.txt", "exports") == canonical / "exports" / "sample.txt"
    with pytest.raises(privacy_guard.PrivacyViolationError):
        privacy_guard.validate_workspace_path("../outside.txt")


def test_authorized_speech_still_applies_payload_privacy(monkeypatch):
    from friday.privacy import (
        authorize_cloud_operation,
        authorize_provider,
        verify_zero_cost_eligibility,
    )

    monkeypatch.setenv("FRIDAY_MODE", "online")
    monkeypatch.setenv("CLOUD_TTS_AUTHORIZED", "true")
    authorize_provider("sarvam")
    authorize_cloud_operation("sarvam", "tts")
    verify_zero_cost_eligibility("sarvam")
    gateway = NetworkGateway(allow_private_ips_for_tests=True)
    request = NetworkRequest(
        "https://api.sarvam.ai/text-to-speech", method="POST",
        capability="speech_synthesis", body='{"text":"My password is fixture-only."}',
    )
    grant = gateway.authorize_request(request)
    monkeypatch.setattr("requests.Session", lambda: pytest.fail("outbound transport initialized"))
    with pytest.raises(NetworkError) as exc:
        gateway.execute(request, grant)
    assert exc.value.code.value == "PRIVACY_VIOLATION"


def test_diagnostics_requested_audio_without_engines_is_unavailable(monkeypatch):
    monkeypatch.setenv("FRIDAY_MODE", "offline")
    snapshot = DiagnosticsCollector().collect_snapshot(audio_input_requested=True, audio_output_requested=True)
    assert snapshot.stt_status == snapshot.tts_status == "unavailable"
    assert snapshot.stt_provider == snapshot.tts_provider == "N/A"


@pytest.mark.parametrize("mode", ["offline", "private", "online"])
def test_text_session_does_not_initialize_audio(monkeypatch, mode):
    def unexpected(*args, **kwargs):
        pytest.fail("text session initialized audio")

    monkeypatch.setenv("FRIDAY_MODE", mode)
    monkeypatch.setattr("friday.runtime_mode.start_connectivity_monitor", lambda: None)
    monkeypatch.setattr(app, "startup_connectivity_assessment", lambda: app.ConnectivityStatus.AVAILABLE)
    monkeypatch.setattr("friday.audio.devices.get_default_microphone", unexpected)
    monkeypatch.setattr("friday.audio.stt.make_stt_engine", unexpected)
    monkeypatch.setattr("friday.audio.tts.TTSEngine", unexpected)
    monkeypatch.setattr("builtins.input", lambda _: "exit")
    app.run_friday()


def test_processor_fallback_keeps_architecture_separate():
    from friday.macos.router import format_resource_result

    assert format_resource_result({"architecture": "fixture-arch"}, "processor") == (
        "Processor model unavailable. Host architecture: fixture-arch."
    )
    assert format_resource_result({}, "processor") == "Processor model unavailable."
