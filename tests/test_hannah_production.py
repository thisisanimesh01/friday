"""Production CLI, outbound scope and playback checks with mocked I/O."""

import io
import json
import os
import socket
import wave
from unittest.mock import Mock, patch

import httpx
import pytest

from friday import app, privacy
from friday.audio import hannah
from friday.audio.engines import groq_orpheus
from friday.audio.engines.neural import NeuralTTSEngine
from friday.audio.tts import TTSEngine
from friday.cli import main
from friday.outbound import authorize_outbound, is_authorized_verdict

FLAGS = ["--mode", "online", "--confirm-cloud-tts", "--confirm-free-tier"]


@pytest.fixture(autouse=True)
def isolated_context(tmp_path, monkeypatch):
    privacy.reset_provider_authorization()
    monkeypatch.delenv("FRIDAY_MODE", raising=False)
    monkeypatch.delenv("FRIDAY_STRICT_OFFLINE", raising=False)
    monkeypatch.delenv("FRIDAY_PRIVATE_SESSION", raising=False)
    monkeypatch.setenv("GROQ_API_KEY", "synthetic-production-test")
    monkeypatch.setattr(hannah, "get_workspace_path", lambda name: tmp_path)
    monkeypatch.setattr(hannah, "validate_workspace_path", lambda name, folder: tmp_path / name)
    monkeypatch.setattr(
        socket, "getaddrinfo",
        lambda host, port, **kwargs: [(socket.AF_INET, socket.SOCK_STREAM, 0, "", ("8.8.8.8", port))],
    )
    # The CLI configures environment variables for the lifetime of its process.
    # Restore them here because tests invoke main repeatedly in one process.
    with patch.dict(os.environ):
        yield
    privacy.reset_provider_authorization()


def _response_wav():
    data = io.BytesIO()
    with wave.open(data, "wb") as writer:
        writer.setparams((1, 2, groq_orpheus.SAMPLE_RATE, 0, "NONE", "not compressed"))
        writer.writeframes(b"\xff\x0f" * 250)
    return data.getvalue()


@pytest.mark.parametrize("reply, expected_requests, expected_playbacks", [
    ("valid", 1, 1), ("invalid", 1, 0), ("denied", 1, 0),
])
def test_normal_cli_hannah_pipeline(monkeypatch, reply, expected_requests, expected_playbacks):
    requests = []
    played = []

    def respond(request):
        requests.append(request)
        if reply == "denied":
            return httpx.Response(403, json={"error": {"message": "Forbidden"}})
        return httpx.Response(
            200, content=_response_wav() if reply == "valid" else b"Malformed audio",
            headers={"content-type": "audio/wav"},
        )

    def run_friday(**kwargs):
        assert kwargs["speak"] is True
        engine = TTSEngine()
        assert engine.voice == "hannah"
        assert engine.engine_type == "hannah"
        assert engine.speak(hannah.ACCEPTANCE_TEXT) is (reply == "valid")
        if reply == "denied":
            assert not engine.speak(hannah.ACCEPTANCE_TEXT)

    def play_samples(self, samples, **kwargs):
        assert self.sample_rate == groq_orpheus.SAMPLE_RATE
        assert len(samples) == 250
        played.append(samples)
        return True

    monkeypatch.setattr(app, "run_friday", run_friday)
    monkeypatch.setattr(NeuralTTSEngine, "play_samples", play_samples)
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        monkeypatch.setattr(groq_orpheus, "_GROQ_HTTP_CLIENT", client)
        assert main([*FLAGS, "--hannah"]) == 0
    assert len(requests) == expected_requests
    assert len(played) == expected_playbacks
    assert str(requests[0].url) == groq_orpheus.ENDPOINT
    assert json.loads(requests[0].content) == {
        "model": "canopylabs/orpheus-v1-english",
        "voice": "hannah",
        "input": hannah.ACCEPTANCE_TEXT,
        "response_format": "wav",
    }


def test_production_scope_and_independent_cost_gate(monkeypatch):
    assert main([*FLAGS, "--hannah-check", "dry-run"]) == 0
    assert not privacy.is_provider_authorized("groq")
    assert not privacy.is_zero_cost_eligible("groq")
    for operation, url in (
        ("inference", groq_orpheus.ENDPOINT),
        ("stt", groq_orpheus.ENDPOINT),
        ("tts", "https://api.groq.com/openai/v1/audio/transcriptions"),
    ):
        decision = authorize_outbound(url, operation=operation, provider="groq", consent_verified=True)
        assert not is_authorized_verdict(decision.verdict)
    monkeypatch.setattr("friday.outbound.is_zero_cost_eligible", lambda *args, **kwargs: False)
    decision = authorize_outbound(
        groq_orpheus.ENDPOINT, operation="tts", provider="groq",
        consent_verified=True, payload=hannah.ACCEPTANCE_TEXT,
    )
    assert decision.reason == "provider_not_zero_cost_eligible:groq"


@pytest.mark.parametrize("restriction", ["offline", "private", "strict"])
def test_cli_rejects_restricted_runtime(monkeypatch, restriction):
    if restriction == "strict":
        monkeypatch.setenv("FRIDAY_STRICT_OFFLINE", "1")
    else:
        monkeypatch.setenv("FRIDAY_MODE", restriction)
    with pytest.raises(SystemExit, match="2"):
        main([*FLAGS, "--hannah-check", "dry-run"])
    assert not privacy.has_scoped_cloud_consent("groq", "tts", groq_orpheus.ENDPOINT)


def test_missing_authorization_produces_actionable_error(monkeypatch, capsys):
    monkeypatch.setenv("FRIDAY_MODE", "online")
    monkeypatch.setenv("CLOUD_TTS_AUTHORIZED", "true")
    engine = TTSEngine(voice="hannah")
    assert not engine.speak(hannah.ACCEPTANCE_TEXT)
    with pytest.raises(SystemExit, match="2"):
        main(["--mode", "online", "--voice", "hannah"])
    assert "--hannah --confirm-cloud-tts --confirm-free-tier" in capsys.readouterr().err


def test_mocked_acceptance_rerun_is_denied(tmp_path, monkeypatch):
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(200, content=_response_wav(), headers={"content-type": "audio/wav"})

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        monkeypatch.setattr(groq_orpheus, "_GROQ_HTTP_CLIENT", client)
        assert main([*FLAGS, "--hannah-check", "live"]) == 0
        (tmp_path / "acceptance.wav").unlink()
        privacy.reset_provider_authorization()
        assert main([*FLAGS, "--hannah-check", "live"]) == 1
    assert len(requests) == 1


def test_interactive_response_reaches_hannah_playback(monkeypatch, capsys):
    from friday import model_residency, runtime_mode
    from friday.memory import memory_manager

    monkeypatch.setattr(memory_manager, "_memory_enabled", False)

    monkeypatch.setattr(app, "startup_connectivity_assessment", lambda: app.ConnectivityStatus.AVAILABLE)
    monkeypatch.setattr(runtime_mode, "start_connectivity_monitor", lambda: None)
    monkeypatch.setattr(runtime_mode, "stop_connectivity_monitor", lambda: None)
    monkeypatch.setattr(model_residency, "get_residency_manager", lambda: Mock())
    monkeypatch.setattr(app, "ask_friday_stream", lambda *args, **kwargs: iter(["RAM is ", "working memory."]))
    turns = iter(["Explain RAM usage", "exit"])
    monkeypatch.setattr("builtins.input", lambda prompt: next(turns))
    payloads = []
    output = []

    def respond(request):
        assert str(request.url) == groq_orpheus.ENDPOINT
        payloads.append(json.loads(request.content))
        return httpx.Response(200, content=_response_wav(), headers={"content-type": "audio/wav"})

    def play_samples(self, samples, **kwargs):
        output.append(samples)
        return True

    monkeypatch.setattr(NeuralTTSEngine, "play_samples", play_samples)
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        monkeypatch.setattr(groq_orpheus, "_GROQ_HTTP_CLIENT", client)
        assert main([*FLAGS, "--hannah", "--quiet", "--no-memory", "--provider", "ollama"]) == 0
    assert "RAM is working memory." in capsys.readouterr().out
    assert payloads[0]["input"] == "RAM is working memory."
    assert all(payload["voice"] == "hannah" for payload in payloads)
    assert len(output) == len(payloads)
