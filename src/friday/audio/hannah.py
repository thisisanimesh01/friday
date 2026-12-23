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


def production_engine(*, acceptance: bool = False, follow_up: bool = False, final: bool = False):
    if not has_scoped_cloud_consent("groq", "tts", groq_orpheus.ENDPOINT):
        return None
    if get_mode() != "online" or is_strict_offline():
        return None
    name = "acceptance-budget.json" if acceptance else "production-budget.json"
    if final:
        name = "acceptance-final-budget.json"
    elif follow_up:
        name = "acceptance-follow-up-budget.json"
    try:
        directory = get_workspace_path(WORKSPACE_FOLDER)
        path = directory / name
        for suffix in ("", ".lock", ".tmp"):
            if validate_workspace_path(name + suffix, WORKSPACE_FOLDER) != directory / (name + suffix):
                return None
    except (OSError, PrivacyViolationError):
        return None
    return groq_orpheus.GroqOrpheusTTSEngine(
        request_limit=1 if acceptance or follow_up or final else PRODUCTION_REQUEST_LIMIT,
        budget_state_path=path,
    )


def acceptance_check(*, dry_run: bool, follow_up: bool = False) -> int:
    from friday.audio.tts import TTSEngine

    if not dry_run:
        if not (os.getenv("GROQ_API_KEY") or os.getenv("GROQ_API")):
            print('Hannah check: {"category": "missing_credential", "request_reserved": false}')
            return 1
        try:
            directory = get_workspace_path(WORKSPACE_FOLDER)
            if follow_up:
                previous = validate_workspace_path("acceptance-budget.json", WORKSPACE_FOLDER)
                if previous != directory / "acceptance-budget.json" or not previous.is_file():
                    print("Hannah follow-up requires the original consumed acceptance record.")
                    return 1
                flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
                with os.fdopen(os.open(previous, flags), "rb") as stream:
                    record = json.loads(stream.read(1024))
                    if (record != {"requests": 1, "limit": 1}
                            or any(type(value) is not int for value in record.values())):
                        print("Hannah follow-up requires the original consumed acceptance record.")
                        return 1
            filename = "acceptance-follow-up.wav" if follow_up else "acceptance.wav"
            output = validate_workspace_path(filename, WORKSPACE_FOLDER)
            if output != directory / filename or output.exists():
                print("Hannah acceptance WAV path is unavailable.")
                return 1
            engine = TTSEngine(voice="hannah", hannah_acceptance=True, hannah_follow_up=follow_up)
            audio = engine.synthesize_hannah(ACCEPTANCE_TEXT)
        except (OSError, PrivacyViolationError, ValueError):
            print('Hannah check: {"category": "workspace_unavailable"}')
            return 1
        if audio is None:
            print("Hannah check: " + json.dumps(engine.hannah_diagnostic, sort_keys=True))
            return 1
        try:
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
            with os.fdopen(os.open(output, flags, 0o600), "wb") as stream:
                stream.write(audio[0])
        except OSError:
            engine.hannah_diagnostic["category"] = "workspace_write_failure"
            print("Hannah check: " + json.dumps(engine.hannah_diagnostic, sort_keys=True))
            return 1
        print("Hannah check: " + json.dumps(engine.hannah_diagnostic, sort_keys=True))
        print(f"Hannah check saved verified PCM audio as production_hannah/{filename}.")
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
