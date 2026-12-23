"""Exercise the cloud speech gate with the production engines and fake HTTP."""

import json
from types import SimpleNamespace

import pytest
import requests

from friday.audio.engines.neural import SarvamTTSEngine
from friday.audio.stt import GroqSTTEngine
from friday.audio.tts import LegacyTTSEngine
from friday.network.gateway import NetworkGateway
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
    for provider, operation in (("groq", "stt"), ("sarvam", "tts")):
        authorize_provider(provider)
        authorize_cloud_operation(provider, operation)
        verify_zero_cost_eligibility(provider)
    requests_seen = []

    def fake_post(url, **kwargs):
        assert url.endswith("/audio/transcriptions")
        assert kwargs["files"]["model"][1] == "whisper-large-v3"
        assert kwargs["allow_redirects"] is False
        requests_seen.append("recognition")
        return SimpleNamespace(status_code=200, json=lambda: {"text": "Hello", "language": "en"})

    class SyntheticSession:
        def request(self, **kwargs):
            assert kwargs["url"] == SarvamTTSEngine.API_URL
            assert kwargs["allow_redirects"] is False
            payload = json.loads(kwargs["data"])
            assert (payload["model"], payload["speaker"], payload["pace"]) == (
                "bulbul:v4-flash", "simran_enhi_customer", 1.0,
            )
            requests_seen.append("speech")
            return SimpleNamespace(
                status_code=200, is_redirect=False, headers={},
                iter_content=lambda **_: iter([b'{"audios":[]}']),
                close=lambda: None,
            )

        def close(self):
            pass

    gateway = NetworkGateway(allow_private_ips_for_tests=True)
    monkeypatch.setattr("friday.network.gateway.get_network_gateway", lambda: gateway)
    monkeypatch.setattr("friday.outbound.get_network_gateway", lambda: gateway)
    monkeypatch.setattr(requests, "Session", SyntheticSession)
    monkeypatch.setattr(requests, "post", fake_post)
    recognition_engine = GroqSTTEngine(api_key="dummy", model="whisper-large-v3")
    tts = LegacyTTSEngine.__new__(LegacyTTSEngine)
    tts.engine_type = "sarvam"
    tts.sarvam_engine = SarvamTTSEngine(api_key="dummy")
    transcript = recognition_engine.transcribe_pcm16(b"\x01\x00" * 1600)
    assert transcript.text == ("Hello" if "recognition" in expected else "")
    assert tts.synthesize_segment("Hello.") is None
    assert requests_seen == expected
