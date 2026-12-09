"""Exercise the cloud speech gate with the production engines and fake HTTP."""

from types import SimpleNamespace

import pytest
import requests

from friday.audio.engines.neural import SarvamTTSEngine
from friday.audio.stt import GroqSTTEngine
from friday.audio.tts import TTSEngine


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
    requests_seen = []

    def fake_post(url, **kwargs):
        if url.endswith("/audio/transcriptions"):
            assert kwargs["files"]["model"][1] == "whisper-large-v3"
            requests_seen.append("recognition")
            return SimpleNamespace(status_code=200, json=lambda: {"text": "Hello", "language": "en"})
        assert url == SarvamTTSEngine.API_URL
        payload = kwargs["json"]
        assert (payload["model"], payload["speaker"], payload["pace"]) == (
            "bulbul:v4-flash", "simran_enhi_customer", 1.0,
        )
        requests_seen.append("speech")
        return SimpleNamespace(status_code=200, json=lambda: {"audios": []})

    monkeypatch.setattr(requests, "post", fake_post)
    recognition_engine = GroqSTTEngine(api_key="dummy", model="whisper-large-v3")
    tts = TTSEngine.__new__(TTSEngine)
    tts.engine_type = "sarvam"
    tts.sarvam_engine = SarvamTTSEngine(api_key="dummy")
    transcript = recognition_engine.transcribe_pcm16(b"\x01\x00" * 1600)
    assert transcript.text == ("Hello" if "recognition" in expected else "")
    assert tts.synthesize_segment("Hello.") is None
    assert requests_seen == expected
