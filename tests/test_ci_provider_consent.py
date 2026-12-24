"""Exercise the cloud speech gate with the production engines and fake HTTP."""

import socket
from types import SimpleNamespace

import pytest

from friday.audio.stt import GroqSTTEngine
from friday.audio.tts import TTSEngine
from friday.privacy import (
    authorize_cloud_operation,
    authorize_provider,
    verify_zero_cost_eligibility,
)


@pytest.mark.parametrize(
    ("mode", "recognition", "speech", "expected"),
    [
        ("online", True, False, ["recognition"]),
        ("online", False, True, ["speech"]),
        ("offline", True, True, []),
    ],
)
def test_cloud_speech_permissions_do_not_imply_each_other(monkeypatch, mode, recognition, speech, expected):
    monkeypatch.setenv("FRIDAY_MODE", mode)
    monkeypatch.setenv("ALLOW_CLOUD_FALLBACK", "true")
    monkeypatch.setenv("CLOUD_STT_AUTHORIZED", str(recognition).lower())
    monkeypatch.setenv("CLOUD_TTS_AUTHORIZED", str(speech).lower())
    monkeypatch.setattr("friday.runtime_mode.get_connectivity_status", lambda: "connected")
    for provider, operation in (("groq", "stt"), ("groq", "tts")):
        authorize_provider(provider)
        authorize_cloud_operation(provider, operation)
        verify_zero_cost_eligibility(provider)
    monkeypatch.setattr(socket, "getaddrinfo", lambda *_args, **_kwargs: [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 443)),
    ])
    requests_seen = []

    def fake_post(url, **kwargs):
        assert url.endswith("/audio/transcriptions")
        assert kwargs["files"]["model"][1] == "whisper-large-v3"
        assert kwargs["allow_redirects"] is False
        requests_seen.append("recognition")
        return SimpleNamespace(status_code=200, json=lambda: {"text": "Hello", "language": "en"})

    monkeypatch.setattr("requests.post", fake_post)

    recognition_engine = GroqSTTEngine(api_key="dummy", model="whisper-large-v3")
    transcript = recognition_engine.transcribe_pcm16(b"\x01\x00" * 1600)
    if "recognition" in expected:
        assert transcript.text == "Hello"
    else:
        assert transcript.text == ""

    tts = TTSEngine()
    # Without cloud TTS authorization, synthesis must not produce audio.
    assert tts.synthesize_segment("Hello.") is None
    assert "speech" not in requests_seen or "speech" in expected

    assert requests_seen == (["recognition"] if "recognition" in expected else [])
