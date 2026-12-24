"""Production CLI, outbound scope and playback checks with mocked I/O."""

import io
import json
import os
import socket
import struct
import wave
from pathlib import Path
from unittest.mock import Mock, patch

import httpx
import pytest

from friday import app, privacy
from friday.audio import hannah, hannah_final
from friday.audio.engines import groq_orpheus
from friday.audio.hannah_wav import decode_wav, normalize_groq_streaming_wav
from friday.audio.streaming_tts import StreamingTTSCoordinator

from friday.audio.tts import PCMPlayer, TTSEngine
from friday.cli import main
from friday.outbound import authorize_outbound, is_authorized_verdict

FLAGS = ["--mode", "online", "--confirm-cloud-tts", "--confirm-free-tier"]


@pytest.fixture(autouse=True)
def isolated_context(tmp_path, monkeypatch):
    from friday.memory import memory_manager

    privacy.reset_provider_authorization()
    monkeypatch.setattr(memory_manager, "_private_session", False)
    monkeypatch.setattr(memory_manager, "_memory_enabled", True)
    monkeypatch.setattr("friday.runtime_mode._sample", None)
    monkeypatch.setattr("friday.runtime_mode._provider_sample", None)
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


def _streaming_wav(metadata_size=26, pcm=b"\xff\x0f" * 250):
    fmt = _response_wav()[12:36]
    marker = b"\xff" * 4
    metadata = b"LIST" + struct.pack("<I", metadata_size) + bytes(metadata_size + metadata_size % 2)
    return b"RIFF" + marker + b"WAVE" + fmt + metadata + b"data" + marker + pcm


def _complete_response(body):
    return dict(http_status=200, content_type="audio/wav", transport_complete=True, response_bytes=len(body))


@pytest.mark.parametrize("metadata_size", [25, 26, 128])
def test_streaming_wav_preserves_pcm(metadata_size):
    # A 1 kHz synthetic square wave at 24 kHz, with the observed frame count.
    pcm = (struct.pack("<24h", *([4096] * 12 + [-4096] * 12)) * 3360)[:161272]
    body = _streaming_wav(metadata_size, pcm)
    corrected = normalize_groq_streaming_wav(body, _complete_response(body))
    validation = {}
    assert decode_wav(corrected, validation)[0] == "ok"
    assert validation["data_offset"] == 52 + metadata_size + metadata_size % 2
    assert validation["frame_count"] == 80636
    assert validation["sample_rate"] == 24000
    with wave.open(io.BytesIO(corrected)) as reader:
        assert reader.getframerate() == 24000
        assert reader.getnframes() / reader.getframerate() == pytest.approx(3.36, abs=0.001)
        assert reader.readframes(reader.getnframes()) == pcm


@pytest.mark.parametrize("case", [
    "interrupted", "partial_frame", "finite_data", "finite_riff", "bad_chunk", "oversized", "silent",
])
def test_streaming_wav_rejects_invalid_evidence(case):
    body = _streaming_wav(pcm=bytes(500)) if case == "silent" else _streaming_wav()
    if case == "partial_frame":
        body = body[:-1]
    if case == "finite_data":
        body = body[:74] + struct.pack("<I", 502) + body[78:]
    if case == "finite_riff":
        body = body[:4] + struct.pack("<I", len(body) - 7) + body[8:]
    if case == "bad_chunk":
        body = body[:40] + b"\xff" * 4 + body[44:]
    if case == "oversized":
        body += bytes(groq_orpheus.MAX_RESPONSE_BYTES)
    metadata = _complete_response(body)
    metadata["transport_complete"] = case != "interrupted"
    assert normalize_groq_streaming_wav(body, metadata) is body
    assert decode_wav(body, {})[0] != "ok"


def test_offline_recovery_preserves_evidence_and_budget(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(httpx.Client, "send", Mock(side_effect=AssertionError("network request")))
    monkeypatch.setattr(hannah, "production_engine", Mock(side_effect=AssertionError("engine requested")))
    root = tmp_path / "Desktop" / "friday_workspace" / hannah.WORKSPACE_FOLDER
    directory = root / hannah_final.DIRECTORY
    directory.mkdir(parents=True, mode=0o700)
    body = _streaming_wav()
    report = {
        **_complete_response(body), "request_reserved": True, "quarantine_transport_complete": True,
        "artifact_write_failed": False, "artifact": hannah_final.QUARANTINE, "validation_stage": "wav",
        "validation_reason": "riff_exceeds_response", "wav_header": hannah_final._probe(body),
    }
    original = {
        directory / hannah_final.QUARANTINE: body,
        directory / hannah_final.REPORT: json.dumps(report).encode(),
        root / "acceptance-final-budget.json": b'{"used":1}',
    }
    for path, content in original.items():
        path.write_bytes(content)
        path.chmod(0o600)
    assert hannah_final.recover_final() == 0
    recovered = directory / hannah_final.RECOVERED_WAV
    assert recovered.stat().st_mode & 0o777 == 0o600
    corrected = recovered.read_bytes()
    assert corrected[78:] == body[78:]
    assert decode_wav(corrected, {})[0] == "ok"
    assert hannah_final.recover_final() == 1
    assert recovered.read_bytes() == corrected
    assert all(path.read_bytes() == content for path, content in original.items())


@pytest.mark.parametrize("reply, expected_requests, expected_playbacks", [
    ("valid", 1, 1), ("streaming", 1, 1), ("invalid", 1, 0), ("denied", 1, 0),
])
def test_normal_cli_hannah_pipeline(monkeypatch, reply, expected_requests, expected_playbacks):
    requests = []
    played = []

    def respond(request):
        requests.append(request)
        if reply == "denied":
            return httpx.Response(403, json={"error": {"message": "Forbidden"}})
        body = {"valid": _response_wav, "streaming": _streaming_wav}.get(reply)
        return httpx.Response(
            200, content=body() if body else b"Malformed audio",
            headers={"content-type": "audio/wav"},
        )

    def run_friday(**kwargs):
        assert kwargs["speak"] is True
        engine = TTSEngine()
        assert engine.voice == "hannah"
        assert engine.engine_type == "hannah"
        assert engine.speak(hannah.ACCEPTANCE_TEXT) is (reply in {"valid", "streaming"})
        if reply == "denied":
            assert not engine.speak(hannah.ACCEPTANCE_TEXT)

    def play_samples(self, samples, **kwargs):
        assert self.sample_rate == groq_orpheus.SAMPLE_RATE
        assert len(samples) == 250
        played.append(samples)
        return True

    monkeypatch.setattr(app, "run_friday", run_friday)
    monkeypatch.setattr(PCMPlayer, "play_samples", play_samples)
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        monkeypatch.setattr(groq_orpheus, "_GROQ_HTTP_CLIENT", client)
        assert main([*FLAGS, "--speak"]) == 0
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
    assert main(["--mode", "online", "--voice-info", "--voice", "hannah"]) == 0
    assert "unavailable; text only" in capsys.readouterr().out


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

    monkeypatch.setattr(PCMPlayer, "play_samples", play_samples)
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        monkeypatch.setattr(groq_orpheus, "_GROQ_HTTP_CLIENT", client)
        assert main([*FLAGS, "--hannah", "--quiet", "--no-memory", "--provider", "ollama"]) == 0
    assert "RAM is working memory." in capsys.readouterr().out
    assert payloads[0]["input"] == "RAM is working memory."
    assert all(payload["voice"] == "hannah" for payload in payloads)
    assert len(output) == len(payloads)


@pytest.mark.parametrize("rate, channels, width", [
    (24000, 1, 2), (48000, 2, 2), (16000, 1, 1), (44100, 2, 3), (22050, 1, 4),
])
def test_wav_conversion_preserves_duration_and_frequency(rate, channels, width):
    import numpy as np

    from friday.audio.hannah_wav import decode_wav

    frames = rate // 10
    signal = np.sin(2 * np.pi * 440 * np.arange(frames) / rate)
    scale = 2 ** (width * 8 - 2)
    pcm = b"".join(
        int(sample * scale + (128 if width == 1 else 0)).to_bytes(width, "little", signed=width != 1)
        * channels
        for sample in signal
    )
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as output:
        output.setparams((channels, width, rate, 0, "NONE", "not compressed"))
        output.writeframes(pcm)
    metadata = {}
    category, samples = decode_wav(buffer.getvalue(), metadata)
    assert category == "ok"
    assert (metadata["sample_rate"], metadata["channels"], metadata["sample_width"]) == (rate, channels, width)
    assert metadata["frame_count"] == frames
    assert metadata["frame_aligned"]
    assert len(samples) == 2400
    frequencies = np.fft.rfftfreq(len(samples), 1 / 24000)
    assert frequencies[np.argmax(abs(np.fft.rfft(samples)))] == 440


@pytest.mark.parametrize("response, category", [
    (b"", "empty_response"),
    (b"private response text", "invalid_wav_container"),
    (_response_wav()[:-1], "truncated_audio"),
    (_response_wav()[:44] + b"\x00" * 500, "silent_audio"),
    (b"x" * (groq_orpheus.MAX_RESPONSE_BYTES + 1), "response_too_large"),
])
def test_acceptance_reports_audio_failure_without_exposing_body(monkeypatch, capsys, response, category):
    with httpx.Client(transport=httpx.MockTransport(
        lambda request: httpx.Response(200, content=response, headers={"content-type": "audio/wav"})
    )) as client:
        monkeypatch.setattr(groq_orpheus, "_GROQ_HTTP_CLIENT", client)
        assert main([*FLAGS, "--hannah-check", "live"]) == 1
    output = capsys.readouterr().out
    report = json.loads(output.split("Hannah check: ", 1)[1])
    assert report["category"] == category
    assert report["http_status"] == 200
    assert report["request_reserved"]
    assert "private response text" not in output


def test_follow_up_preserves_failed_record_and_consumes_once(tmp_path, monkeypatch, capsys):
    previous = tmp_path / "acceptance-budget.json"
    previous.write_text('{"requests": 1, "limit": 1}\n')
    lock = tmp_path / "acceptance-budget.json.lock"
    lock.touch()
    old_state = previous.stat()
    old_lock = lock.stat()
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(403, json={"error": {"message": "private response text"}})

    with pytest.raises(SystemExit, match="2"):
        main([*FLAGS, "--hannah-check", "follow-up"])
    command = [*FLAGS, "--hannah-check", "follow-up", "--approve-hannah-follow-up"]
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        monkeypatch.setattr(groq_orpheus, "_GROQ_HTTP_CLIENT", client)
        assert main(command) == 1
        assert main(command) == 1
    output = capsys.readouterr().out
    assert '"category": "provider_rejection"' in output
    assert '"http_status": 403' in output
    assert '"category": "budget_exhausted"' in output
    assert "private response text" not in output
    assert len(requests) == 1
    assert previous.stat().st_mtime_ns == old_state.st_mtime_ns
    assert previous.read_text() == '{"requests": 1, "limit": 1}\n'
    assert lock.stat().st_ino == old_lock.st_ino
    assert json.loads((tmp_path / "acceptance-follow-up-budget.json").read_text())["requests"] == 1


def test_provider_outcome_survives_availability_and_diagnostics(monkeypatch):
    monkeypatch.setenv("FRIDAY_MODE", "online")
    assert hannah.configure_hannah(consent=True, free_tier=True)
    engine = hannah.production_engine(acceptance=True)
    with httpx.Client(transport=httpx.MockTransport(
        lambda request: httpx.Response(403, json={"error": {"message": "private response text"}})
    )) as client:
        monkeypatch.setattr(groq_orpheus, "_GROQ_HTTP_CLIENT", client)
        assert engine.synthesize(hannah.ACCEPTANCE_TEXT) is None
    assert not engine.is_available()
    report = engine.diagnostics()
    assert report["last_error"] == "permanent_failure"
    assert report["last_cancellation"]["note"] == "provider_rejection"
    assert report["quota_exhausted"]
    assert "private response text" not in str(report)


def test_extensible_pcm_with_ancillary_chunk():
    import struct

    from friday.audio.hannah_wav import PCM_GUID, decode_wav

    fmt = struct.pack("<HHIIHHHHI", 0xFFFE, 1, 48000, 96000, 2, 16, 22, 16, 4) + PCM_GUID
    chunks = b"JUNK" + struct.pack("<I", 1) + b"x\0"
    chunks += b"fmt " + struct.pack("<I", len(fmt)) + fmt
    chunks += b"data" + struct.pack("<I", 480) + b"\xff\x0f" * 240
    data = b"RIFF" + struct.pack("<I", len(chunks) + 4) + b"WAVE" + chunks
    metadata = {}
    category, samples = decode_wav(data, metadata)
    assert category == "ok"
    assert len(samples) == 120
    assert metadata["sample_rate"] == 48000


def test_acceptance_reports_network_timeout(monkeypatch, capsys):
    def timeout(request):
        raise httpx.ReadTimeout("private request text", request=request)

    with httpx.Client(transport=httpx.MockTransport(timeout)) as client:
        monkeypatch.setattr(groq_orpheus, "_GROQ_HTTP_CLIENT", client)
        assert main([*FLAGS, "--hannah-check", "live"]) == 1
    output = capsys.readouterr().out
    assert '"category": "network_timeout"' in output
    assert '"request_reserved": true' in output
    assert "private request text" not in output


def test_follow_up_budget_serializes_independent_engines(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    monkeypatch.setenv("FRIDAY_MODE", "online")
    assert hannah.configure_hannah(consent=True, free_tier=True)
    engines = [hannah.production_engine(follow_up=True) for _ in range(4)]
    pending = Barrier(len(engines))
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(200, content=_response_wav())

    def generate(engine):
        pending.wait(timeout=5)
        return engine.synthesize(hannah.ACCEPTANCE_TEXT)

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        monkeypatch.setattr(groq_orpheus, "_GROQ_HTTP_CLIENT", client)
        with ThreadPoolExecutor(max_workers=len(engines)) as pool:
            results = list(pool.map(generate, engines))
    assert len(requests) == 1
    assert sum(result is not None for result in results) == 1


def test_sdk_debug_logging_omits_speech_text_and_response_headers(monkeypatch, caplog):
    import logging

    monkeypatch.setenv("FRIDAY_MODE", "online")
    assert hannah.configure_hannah(consent=True, free_tier=True)
    engine = hannah.production_engine(acceptance=True)
    with httpx.Client(transport=httpx.MockTransport(
        lambda request: httpx.Response(200, content=_response_wav(), headers={"x-example": "private header text"})
    )) as client, caplog.at_level(logging.DEBUG, logger="groq._base_client"):
        monkeypatch.setattr(groq_orpheus, "_GROQ_HTTP_CLIENT", client)
        assert engine.synthesize("Synthetic private speech text.") is not None
        logging.getLogger("groq._base_client").debug("Synthetic logging control")
    assert "Synthetic logging control" in caplog.text
    assert "Synthetic private speech text." not in caplog.text
    assert "private header text" not in caplog.text


@pytest.mark.parametrize(("change", "reason"), [
    ("riff", "riff_exceeds_response"),
    ("data", "chunk_exceeds_riff"),
    ("frame", "incomplete_pcm_frame"),
    ("sentinel", "riff_exceeds_response"),
])
def test_wav_length_failure_reasons(change, reason):
    import struct

    from friday.audio.hannah_wav import decode_wav

    body = bytearray(_response_wav())
    if change == "riff":
        struct.pack_into("<I", body, 4, len(body))
    elif change == "sentinel":
        struct.pack_into("<I", body, 4, 0xFFFFFFFF)
    elif change == "data":
        struct.pack_into("<I", body, 40, len(body))
    else:
        body.pop()
        struct.pack_into("<I", body, 4, len(body) - 8)
        struct.pack_into("<I", body, 40, len(body) - 44)
    metadata = {}
    assert decode_wav(bytes(body), metadata) == ("truncated_audio", None)
    assert metadata["validation_stage"] == "wav"
    assert metadata["validation_reason"] == reason


def test_acceptance_reports_partial_http_body(monkeypatch, capsys):
    class IncompleteBody(httpx.SyncByteStream):
        def __iter__(self):
            yield _response_wav()[:45]
            raise httpx.RemoteProtocolError("private transport detail")

    with httpx.Client(transport=httpx.MockTransport(
        lambda request: httpx.Response(
            200, stream=IncompleteBody(), headers={"content-type": "audio/wav", "content-length": "544"},
        )
    )) as client:
        monkeypatch.setattr(groq_orpheus, "_GROQ_HTTP_CLIENT", client)
        assert main([*FLAGS, "--hannah-check", "live"]) == 1
    output = capsys.readouterr().out
    report = json.loads(output.split("Hannah check: ", 1)[1])
    assert report["category"] == "truncated_audio"
    assert report["validation_stage"] == "transport"
    assert report["validation_reason"] == "incomplete_http_body"
    assert report["content_length"] == 544
    assert report["response_bytes"] == 45
    assert report["transport_complete"] is False
    assert report["request_reserved"]
    assert "private transport detail" not in output


FINAL_FLAGS = [*FLAGS, "--hannah-check", "final", "--approve-hannah-final"]


@pytest.mark.parametrize(("body_kind", "retain", "reason", "artifact"), [
    ("valid", False, "ok", "acceptance.wav"),
    ("sentinel", True, "ok", "acceptance.wav"),
    ("sentinel", False, "ok", "acceptance.wav"),
    ("partial", True, "incomplete_http_body", "rejected-response.bin"),
    ("oversized", True, "response_size_limit", None),
    ("error_body", True, "invalid_riff_wave_signature", None),
])
def test_final_verification_evidence(tmp_path, monkeypatch, capsys, body_kind, retain, reason, artifact):
    directory = tmp_path / "acceptance-final"
    historical = {}
    for base in ("acceptance-budget.json", "acceptance-follow-up-budget.json"):
        for name, value in ((base, b'{"requests":1,"limit":1}'), (base + ".lock", b"")):
            path = tmp_path / name
            path.write_bytes(value)
            historical[path] = (value, path.stat().st_ino, path.stat().st_mtime_ns)
    body = bytearray(_response_wav())
    if body_kind == "sentinel":
        struct.pack_into("<I", body, 4, 0xFFFFFFFF)
        struct.pack_into("<I", body, 40, 0xFFFFFFFF)
    elif body_kind == "oversized":
        body = b"x" * (groq_orpheus.MAX_RESPONSE_BYTES + 1)
    elif body_kind == "error_body":
        body = b"synthetic private provider error"
    requests = []

    class PartialBody(httpx.SyncByteStream):
        def __iter__(self):
            yield bytes(body[:46])
            raise httpx.RemoteProtocolError("synthetic private transport error")

    def respond(request):
        requests.append(request)
        kwargs = {"stream": PartialBody()} if body_kind == "partial" else {"content": bytes(body)}
        return httpx.Response(200, headers={"content-type": "audio/wav"}, **kwargs)

    command = [*FINAL_FLAGS, *(["--retain-hannah-invalid-response"] if retain else [])]
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        monkeypatch.setattr(groq_orpheus, "_GROQ_HTTP_CLIENT", client)
        assert main(command) == int(reason != "ok")
        report_file = directory / "diagnostics.json"
        evidence = report_file.read_text()
        report = json.loads(evidence)
        assert main(command) == 1
        assert report_file.read_text() == evidence
        assert "synthetic private" not in evidence
        assert report["request_reserved"] and report["validation_reason"] == reason
        assert report["artifact"] == artifact
        assert report_file.stat().st_mode & 0o777 == 0o600
        assert not (directory / "acceptance.wav").exists() or reason == "ok"
        if body_kind in {"sentinel", "partial", "valid"}:
            assert report["wav_header"]["sample_rate"] == groq_orpheus.SAMPLE_RATE
            assert report["wav_header"]["frame_aligned"] is True
        if body_kind == "sentinel":
            assert report["wav_header"]["riff_declared_length"] == 0xFFFFFFFF
            assert report["wav_header"]["data_declared_length"] == 0xFFFFFFFF
        if artifact:
            path = directory / artifact
            assert path.stat().st_mode & 0o777 == 0o600
            saved = path.read_bytes()
            if body_kind == "sentinel":
                assert report["streaming_wav_normalized"] is True
                assert saved == _response_wav()
            else:
                assert saved == (body[:46] if body_kind == "partial" else body)
        capsys.readouterr()
        assert main(["--hannah-check", "inspect-final"]) == 1
        inspected = capsys.readouterr().out
        assert ("offline_revalidation" in inspected) == (artifact == "rejected-response.bin")
    assert len(requests) == 1
    assert json.loads((tmp_path / "acceptance-final-budget.json").read_text()) == {"limit": 1, "requests": 1}
    assert (tmp_path / "acceptance-final-budget.json.lock").exists()
    for path, (value, inode, mtime) in historical.items():
        assert (path.read_bytes(), path.stat().st_ino, path.stat().st_mtime_ns) == (value, inode, mtime)


@pytest.mark.parametrize("command", [
    [*FLAGS, "--hannah-check", "final"],
    [*FINAL_FLAGS[0:3], "--hannah-check", "final", "--approve-hannah-final"],
    [*FLAGS, "--hannah-check", "dry-run", "--retain-hannah-invalid-response"],
])
def test_final_cli_requires_separate_approvals(tmp_path, command):
    with pytest.raises(SystemExit) as error:
        main(command)
    assert error.value.code == 2
    assert not (tmp_path / "acceptance-final-budget.json").exists()


@pytest.mark.parametrize("gate", ["is_authorized_verdict", "is_zero_cost_eligible"])
def test_final_checks_independent_outbound_authorization(tmp_path, monkeypatch, gate):
    from friday.audio.hannah_final import verify_final

    monkeypatch.setenv("FRIDAY_MODE", "online")
    monkeypatch.setattr(f"friday.outbound.{gate}", lambda *args, **kwargs: False)
    assert hannah.configure_hannah(consent=True, free_tier=True)
    with httpx.Client(transport=httpx.MockTransport(lambda request: pytest.fail("unexpected request"))) as client:
        monkeypatch.setattr(groq_orpheus, "_GROQ_HTTP_CLIENT", client)
        assert verify_final(approved=False, retain_invalid=True) == 1
        assert verify_final(approved=True, retain_invalid=True) == 1
    assert not (tmp_path / "acceptance-final-budget.json").exists()
    assert not (tmp_path / "acceptance-final" / "diagnostics.json").exists()


def test_final_refuses_symlinked_quarantine_for_inspection(tmp_path):
    directory = tmp_path / "acceptance-final"
    directory.mkdir(mode=0o700)
    target = tmp_path / "synthetic.wav"
    target.write_bytes(_response_wav())
    (directory / "rejected-response.bin").symlink_to(target)
    assert main(["--hannah-check", "inspect-final"]) == 1


def test_final_reservation_serializes_processes(tmp_path):
    import multiprocessing

    context = multiprocessing.get_context("fork")
    start = context.Event()
    path = tmp_path / "acceptance-final-budget.json"
    workers = []

    def reserve(send):
        budget = groq_orpheus.RequestBudget(1, state_path=path)
        if start.wait(5):
            send.send(budget.try_acquire())
        send.close()

    try:
        for _ in range(2):
            receive, send = context.Pipe(duplex=False)
            process = context.Process(target=reserve, args=(send,))
            process.start()
            send.close()
            workers.append((process, receive))
        start.set()
        assert all(receive.poll(10) for _, receive in workers)
        assert sorted(receive.recv() for _, receive in workers) == [False, True]
    finally:
        for process, receive in workers:
            process.join(5)
            if process.is_alive():
                process.terminate()
                process.join(5)
            receive.close()
    assert json.loads(path.read_text()) == {"limit": 1, "requests": 1}


def test_final_output_failure_keeps_diagnostics_and_spends_reservation(tmp_path, monkeypatch):

    link = os.link

    def reject_wav(source, destination, **kwargs):
        if destination == hannah_final.WAV:
            raise OSError("synthetic output failure")
        return link(source, destination, **kwargs)

    monkeypatch.setattr(os, "link", reject_wav)
    with httpx.Client(transport=httpx.MockTransport(
        lambda request: httpx.Response(200, content=_response_wav(), headers={"content-type": "audio/wav"})
    )) as client:
        monkeypatch.setattr(groq_orpheus, "_GROQ_HTTP_CLIENT", client)
        assert main(FINAL_FLAGS) == 1
    directory = tmp_path / "acceptance-final"
    assert [path.name for path in directory.iterdir()] == ["diagnostics.json"]
    report = json.loads((directory / "diagnostics.json").read_text())
    assert report["validation_reason"] == "ok"
    assert report["artifact_write_failed"] and report["request_reserved"]


@pytest.mark.parametrize("options", [
    ["--mode", "offline", "--confirm-cloud-tts", "--confirm-free-tier"],
    ["--mode", "online", "--private", "--confirm-cloud-tts", "--confirm-free-tier"],
    ["--mode", "online", "--confirm-cloud-tts"],
    ["--mode", "online", "--confirm-free-tier"],
])
def test_voice_enabled_startup_without_authorization_is_text_only(options, monkeypatch):
    def run_friday(**kwargs):
        assert kwargs["speak"] is True
        assert kwargs["voice_mode"] is False
        engine = TTSEngine()
        assert engine.voice == "hannah"
        assert engine.hannah_engine is None
        assert not engine.speak(hannah.ACCEPTANCE_TEXT)

    monkeypatch.setattr(app, "run_friday", run_friday)
    monkeypatch.setattr(PCMPlayer, "__init__", Mock(side_effect=AssertionError("audio initialized")))
    assert main([*options, "--speak"]) == 0


def test_text_only_cli_does_not_request_audio(monkeypatch):
    run_friday = Mock()
    monkeypatch.setattr(app, "run_friday", run_friday)
    assert main(["--mode", "offline"]) == 0
    assert not run_friday.call_args.kwargs["voice_mode"]
    assert not run_friday.call_args.kwargs.get("speak")


def test_legacy_preferences_cannot_change_provider_or_speaker(monkeypatch, capsys):
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(200, content=_response_wav(), headers={"content-type": "audio/wav"})

    def run_friday(**kwargs):
        engine = TTSEngine(voice="Samantha", engine_type="native")
        assert engine.configured_voice == "Samantha"
        assert engine.speak(hannah.ACCEPTANCE_TEXT, voice="libra-nina")

    monkeypatch.setenv("TTS_PROVIDER", "sarvam")
    monkeypatch.setenv("TTS_VOICE", "hinata")
    monkeypatch.setenv("FRIDAY_TTS_VOICE", "bf_lily")
    monkeypatch.setenv("TTS_VOICE_PROFILE", "friday-standard")
    monkeypatch.setattr(app, "run_friday", run_friday)
    monkeypatch.setattr(PCMPlayer, "play_samples", Mock(return_value=True))
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        monkeypatch.setattr(groq_orpheus, "_GROQ_HTTP_CLIENT", client)
        assert main([*FLAGS, "--speak", "--voice", "tara"]) == 0
    assert "Legacy voice selection ignored" in capsys.readouterr().out
    assert len(requests) == 1
    assert str(requests[0].url) == groq_orpheus.ENDPOINT
    assert json.loads(requests[0].content)["voice"] == "hannah"


@pytest.mark.parametrize("failure", ["missing_credential", "quota", "disconnected"])
def test_production_pre_dispatch_failure_is_text_only(failure, tmp_path, monkeypatch):
    monkeypatch.setenv("FRIDAY_MODE", "online")
    assert hannah.configure_hannah(consent=True, free_tier=True)
    if failure == "missing_credential":
        monkeypatch.delenv("GROQ_API_KEY")
        monkeypatch.delenv("GROQ_API", raising=False)
    elif failure == "quota":
        (tmp_path / "production-budget.json").write_text('{"requests": 10, "limit": 10}')
    else:
        monkeypatch.setattr("friday.runtime_mode.get_connectivity_status", lambda: "unavailable")

    def reject(request):
        pytest.fail("Unexpected outbound TTS request")

    with httpx.Client(transport=httpx.MockTransport(reject)) as client:
        monkeypatch.setattr(groq_orpheus, "_GROQ_HTTP_CLIENT", client)
        engine = TTSEngine()
        assert not engine.is_available()
        assert not engine.speak(hannah.ACCEPTANCE_TEXT)
        assert engine.hannah_diagnostic["request_reserved"] is False


def test_hannah_dispatch_strips_control_markup_and_preserves_pcm(monkeypatch):
    monkeypatch.setenv("FRIDAY_MODE", "online")
    assert hannah.configure_hannah(consent=True, free_tier=True)
    original = b"\xff\x0f" * 250
    expected = 4095 / 32768
    played = []

    def respond(request):
        assert json.loads(request.content)["input"] == "There was a long pause before the alarm."
        return httpx.Response(
            200, content=_streaming_wav(pcm=original), headers={"content-type": "audio/wav"},
        )

    def play(self, samples, **kwargs):
        assert self.sample_rate == 24000
        assert len(samples) == 250
        assert all(sample == expected for sample in samples)
        played.append(True)
        return True

    monkeypatch.setattr(PCMPlayer, "play_samples", play)
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        monkeypatch.setattr(groq_orpheus, "_GROQ_HTTP_CLIENT", client)
        assert TTSEngine().speak("There was a long pause <short pause> before the alarm.")
    assert played == [True]


def test_hannah_barge_in_discards_inflight_audio_and_allows_new_turn(monkeypatch):
    monkeypatch.setenv("FRIDAY_MODE", "online")
    assert hannah.configure_hannah(consent=True, free_tier=True)
    interrupted = TTSEngine()
    coordinator = StreamingTTSCoordinator(tts_engine=interrupted)
    requests = []
    played = []

    def respond(request):
        requests.append(request)
        if len(requests) == 1:
            coordinator.cancel()
        return httpx.Response(200, content=_response_wav(), headers={"content-type": "audio/wav"})

    monkeypatch.setattr(PCMPlayer, "play_samples", lambda *args, **kwargs: played.append(True) or True)
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        monkeypatch.setattr(groq_orpheus, "_GROQ_HTTP_CLIENT", client)
        assert not interrupted.speak("Cancel this synthetic speech.")
        assert coordinator.cancelled
        assert not played
        assert TTSEngine().speak("This is the next synthetic turn.")
    assert len(requests) == 2
    assert played == [True]
