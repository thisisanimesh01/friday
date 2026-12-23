"""Operator-authorized production Hannah speech and acceptance checks."""

import io
import json
import os
import socket
import tempfile
import wave
from pathlib import Path

import httpx

from friday.audio.engines import groq_orpheus
from friday.privacy import authorize_scoped_cloud_operation, has_scoped_cloud_consent
from friday.runtime_mode import get_mode, is_strict_offline
from friday.security.privacy_guard import (
    PrivacyViolationError,
    get_workspace_path,
    validate_workspace_path,
)

WORKSPACE_FOLDER = "production_hannah"
PRODUCTION_REQUEST_LIMIT = 10
ACCEPTANCE_TEXT = "Hello. This is the Friday production voice check."


def configure_hannah(*, consent: bool, free_tier: bool) -> bool:
    if get_mode() != "online" or is_strict_offline():
        return False
    return authorize_scoped_cloud_operation(
        "groq", "tts", groq_orpheus.ENDPOINT,
        consent_verified=consent, free_tier_confirmed=free_tier,
    )


def production_engine(*, acceptance: bool = False):
    if not has_scoped_cloud_consent("groq", "tts", groq_orpheus.ENDPOINT):
        return None
    if get_mode() != "online" or is_strict_offline():
        return None
    name = "acceptance-budget.json" if acceptance else "production-budget.json"
    try:
        directory = get_workspace_path(WORKSPACE_FOLDER)
        path = directory / name
        for suffix in ("", ".lock", ".tmp"):
            if validate_workspace_path(name + suffix, WORKSPACE_FOLDER) != directory / (name + suffix):
                return None
    except (OSError, PrivacyViolationError):
        return None
    return groq_orpheus.GroqOrpheusTTSEngine(
        request_limit=1 if acceptance else PRODUCTION_REQUEST_LIMIT,
        budget_state_path=path,
    )


def acceptance_check(*, dry_run: bool) -> int:
    from friday.audio.tts import TTSEngine

    if not dry_run:
        if not (os.getenv("GROQ_API_KEY") or os.getenv("GROQ_API")):
            print("Hannah check requires an existing Groq credential.")
            return 1
        try:
            directory = get_workspace_path(WORKSPACE_FOLDER)
            output = validate_workspace_path("acceptance.wav", WORKSPACE_FOLDER)
            if output != directory / "acceptance.wav" or output.exists():
                print("Hannah acceptance WAV path is unavailable.")
                return 1
            engine = TTSEngine(voice="hannah", hannah_acceptance=True)
            audio = engine.synthesize_hannah(ACCEPTANCE_TEXT)
        except (OSError, PrivacyViolationError):
            print("Hannah check could not access its authorized workspace.")
            return 1
        if audio is None:
            print("Hannah check failed. Check runtime mode, consent, credential, and persistent quota.")
            return 1
        try:
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
            with os.fdopen(os.open(output, flags, 0o600), "wb") as stream:
                stream.write(audio[0])
        except OSError:
            print("Hannah request was consumed, but the acceptance WAV could not be saved.")
            return 1
        print("Hannah check saved verified PCM audio as production_hannah/acceptance.wav.")
        return 0

    from unittest.mock import patch

    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setparams((1, 2, groq_orpheus.SAMPLE_RATE, 0, "NONE", "not compressed"))
        wav.writeframes(b"\x01\x00" * 240)
    requests = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        payload = json.loads(request.content)
        assert request.method == "POST" and str(request.url) == groq_orpheus.ENDPOINT
        assert payload == {
            "model": groq_orpheus.MODEL, "voice": groq_orpheus.SPEAKER,
            "input": ACCEPTANCE_TEXT, "response_format": "wav",
        }
        return httpx.Response(200, content=buffer.getvalue(), headers={"content-type": "audio/wav"})

    def resolve(host, port, *, type):
        if (host, port, type) != ("api.groq.com", 443, socket.SOCK_STREAM):
            raise socket.gaierror("Unexpected destination in Hannah dry run")
        return [(socket.AF_INET, type, 0, "", ("8.8.8.8", port))]

    with tempfile.TemporaryDirectory(prefix="friday-hannah-check-") as root:
        workspace = Path(root)
        with (
            httpx.Client(transport=httpx.MockTransport(respond)) as client,
            patch.object(groq_orpheus, "_GROQ_HTTP_CLIENT", client),
            patch("friday.network.gateway.socket.getaddrinfo", side_effect=resolve),
            patch(f"{__name__}.get_workspace_path", return_value=workspace),
            patch(f"{__name__}.validate_workspace_path", side_effect=lambda name, folder: workspace / name),
            patch.dict(os.environ, {"GROQ_API_KEY": "synthetic-dry-run"}),
        ):
            engine = TTSEngine(voice="hannah", hannah_acceptance=True)
            with patch.object(engine._hannah_player, "play_samples", return_value=True) as playback:
                if not engine.speak(ACCEPTANCE_TEXT) or len(requests) != 1 or playback.call_count != 1:
                    print("Hannah dry run failed.")
                    return 1
    print("Hannah dry run passed. One mocked HTTP request and one mocked playback call.")
    return 0
