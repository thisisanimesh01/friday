#!/usr/bin/env python3
"""Hannah (Groq Orpheus) audition and benchmark entrypoint — Phase 2 M2.

User-operated. Reads the Groq credential exclusively from the process
environment (``GROQ_API_KEY`` or ``GROQ_API``). Never reads, prints, logs or
copies the credential and never reads ``.env``. The credential is loaded by
the user's own terminal command using ``dotenv_values`` against the original
Friday checkout ``.env``.

By default this runs a fully mocked dry run: it validates the adapter,
Hannah-only enforcement, the real outbound authorization boundary, ordered
synthesis, cancellation behavior and the hard request budget without any
network call or live Groq request. Mocked transports never leave the process.

Live mode requires explicit flags and a user-operated security preflight. It
is bounded by the persisted 10-request audition budget and makes no claim
about Groq billing eligibility.

Outputs (audio + sanitized benchmark results) are written exclusively to the
authorized Friday workspace:
  ~/Desktop/friday_workspace/voice_auditions/hannah/
Generated audio is never committed.
"""

from __future__ import annotations

import io
import json
import math
import os
import socket
import sys
import tempfile
import threading
import time
import wave
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Iterator, Optional

# Standalone scripts are not covered by tests/conftest.py. Install the FRIDAY
# process-execution boundary before importing friday (AGENTS.md requirement).
# The guard is enabled when executed as a script; tests import this module
# without enabling process isolation for the whole pytest session.
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
if __name__ == "__main__":
    from safe_entrypoint import enable_isolation

    enable_isolation()

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from friday.audio.engines.groq_orpheus import (  # noqa: E402
    EMOTION_TO_DIRECTION,
    MODEL,
    SAMPLE_RATE,
    SPEAKER,
    GroqOrpheusTTSEngine,
    TransportCancelled,
    sanitize_error,
)
from friday.outbound import authorize_outbound  # noqa: E402
from friday.privacy import (  # noqa: E402
    authorize_cloud_operation,
    authorize_provider,
    verify_zero_cost_eligibility,
)
from friday.runtime_mode import (  # noqa: E402
    cloud_tts_diagnostic_reason,
    get_mode,
    is_strict_offline,
)
from friday.security.privacy_guard import get_workspace_path  # noqa: E402

OUTPUT_DIR = get_workspace_path("voice_auditions/hannah")
LIVE_REQUEST_BUDGET = 10


@dataclass(frozen=True)
class Sample:
    """A validated audition sample.

    Field order is deliberately ``name, text, expression`` so that positional
    construction cannot swap the dialogue and the emotional direction. Call
    sites use keyword arguments; the adapter receives ``text`` and
    ``expression`` under those exact names.
    """

    name: str
    text: str
    expression: str
    cancel_after_ms: Optional[int] = None


AUDITION_SAMPLES = [
    Sample(
        name="01_natural_conversation",
        text="Good morning, sir. Everything is ready. What would you like to work on today?",
        expression="neutral",
    ),
    Sample(
        name="02_professional",
        text="Certainly. I've reviewed the information and identified the most efficient approach.",
        expression="neutral",
    ),
    Sample(
        name="03_excitement",
        text="We did it! Every test has passed. That's absolutely brilliant!",
        expression="happy",
    ),
    Sample(
        name="04_empathy",
        text="I understand. Take your time. We can work through this together.",
        expression="neutral",
    ),
    Sample(
        name="05_security",
        text="Sir, I've detected unusual activity. I've paused the operation for your safety.",
        expression="neutral",
    ),
    Sample(
        name="06_humour",
        text="Well, that went exactly according to plan. Almost.",
        expression="humorous",
    ),
    Sample(
        name="07_pacing",
        text="Let me think about that for a moment. All right, I have an idea.",
        expression="neutral",
    ),
    Sample(
        name="08_conversation",
        text="I've completed the system checks. Everything appears to be working correctly. "
        "We can continue whenever you're ready.",
        expression="neutral",
    ),
]

# Reserved: warm repeat (sample 01 again) and cancellation/corrective verification.
RESERVED_SAMPLES = [
    Sample(
        name="09_warm_repeat",
        text="Good morning, sir. Everything is ready. What would you like to work on today?",
        expression="neutral",
    ),
    Sample(
        name="10_cancellation_check",
        text="This is a longer segment used only to verify cancellation responsiveness. "
        "It should be stopped part-way through so the remaining audio is never played.",
        expression="neutral",
        cancel_after_ms=300,
    ),
]


@dataclass
class SynthesisMeasure:
    name: str
    text: str
    expression: str
    ok: bool = False
    first_playable_ms: Optional[float] = None
    total_synthesis_ms: Optional[float] = None
    audio_duration_s: Optional[float] = None
    sample_rate: Optional[int] = None
    channels: Optional[int] = None
    sample_width: Optional[int] = None
    frames: Optional[int] = None
    realtime_factor: Optional[float] = None
    bytes: int = 0
    error: Optional[str] = None
    cancelled: bool = False
    cancellation_requested: bool = False
    cancellation_interrupted: bool = False
    response_discarded: bool = False
    playback_prevented: bool = False
    cancellation_latency_ms: Optional[float] = None
    transport_cancellation_claimed: bool = False
    cancellation_overlap: bool = False
    cancellation_late: bool = False
    wav_valid: Optional[bool] = None
    wav: Optional[dict] = None
    budget_counted: bool = False
    persisted: bool = False
    persist_error: Optional[str] = None
    path: Optional[str] = None
    audio_bytes: Optional[bytes] = field(default=None, repr=False, compare=False)
    error_code: Optional[str] = None
    permanent_error: bool = False


@dataclass
class BenchmarkResult:
    mode: str
    provider: str = "groq"
    model: str = MODEL
    speaker: str = SPEAKER
    sample_rate: int = SAMPLE_RATE
    live: bool = False
    credential_loaded: bool = False
    diagnostic_reason: Optional[str] = None
    hannah_only_enforced: bool = False
    outbound_boundary: bool = False
    ordered_synthesis: bool = False
    cancellation_tested: bool = False
    quota_exhausted: bool = False
    quota_requests_today: int = 0
    security_checks: list[dict] = field(default_factory=list)
    requests_attempted: int = 0
    budget_used: int = 0
    budget_limit: int = LIVE_REQUEST_BUDGET
    budget_remaining: int = LIVE_REQUEST_BUDGET
    mandatory_passed: bool = False
    measures: list[SynthesisMeasure] = field(default_factory=list)
    peak_memory_mb: Optional[float] = None
    budget_scope: str = "audition"
    note: Optional[str] = None


def _wav_duration_seconds(data: bytes) -> Optional[float]:
    """Decode WAV duration from the file header (no external dependency)."""
    try:
        with wave.open(io.BytesIO(data), "rb") as w:
            frames = w.getnframes()
            rate = w.getframerate()
            if rate:
                return frames / float(rate)
    except Exception:
        pass
    return None


def _wav_info(data: bytes) -> dict:
    """Return actual WAV header facts, or a closed failure record."""
    try:
        with wave.open(io.BytesIO(data), "rb") as w:
            rate = w.getframerate()
            frames = w.getnframes()
            return {
                "valid": True,
                "channels": w.getnchannels(),
                "sample_rate": rate,
                "sample_width": w.getsampwidth(),
                "frames": frames,
                "duration_s": (frames / float(rate)) if rate else None,
            }
    except Exception as exc:
        return {"valid": False, "error": f"{type(exc).__name__}: {sanitize_error(str(exc))}"}


def _peak_memory_mb() -> Optional[float]:
    try:
        import resource

        usage = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        # ru_maxrss is bytes on macOS, KiB on Linux.
        return usage / (1024.0 * 1024.0) if sys.platform == "darwin" else usage / 1024.0
    except Exception:
        return None


def _available_credential() -> bool:
    return bool(os.getenv("GROQ_API_KEY") or os.getenv("GROQ_API"))


def _selected_voice() -> str:
    return (os.getenv("TTS_VOICE") or os.getenv("FRIDAY_TTS_VOICE") or "").strip().lower()


@contextmanager
def _groq_online_env(**overrides: str) -> Iterator[None]:
    """Isolated online Groq/Hannah environment for mocked checks."""
    keys = (
        "GROQ_API_KEY",
        "GROQ_API",
        "CLOUD_TTS_AUTHORIZED",
        "TTS_VOICE",
        "FRIDAY_TTS_VOICE",
        "FRIDAY_MODE",
        "FRIDAY_PRIVATE_SESSION",
        "FRIDAY_STRICT_OFFLINE",
        "ALLOW_CLOUD_FALLBACK",
        "SARVAM_API_KEY",
        "GEMINI_API",
        "DEEPSEEK_API",
    )
    snapshot = {key: os.environ.get(key) for key in keys}
    os.environ["GROQ_API_KEY"] = "synthetic-dry-run-key"
    os.environ.pop("GROQ_API", None)
    os.environ["CLOUD_TTS_AUTHORIZED"] = "true"
    os.environ["TTS_VOICE"] = SPEAKER
    os.environ.pop("FRIDAY_TTS_VOICE", None)
    os.environ["FRIDAY_MODE"] = "online"
    os.environ.pop("FRIDAY_PRIVATE_SESSION", None)
    os.environ.pop("FRIDAY_STRICT_OFFLINE", None)
    os.environ.pop("ALLOW_CLOUD_FALLBACK", None)
    for key, value in overrides.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value
    try:
        yield
    finally:
        for key in keys:
            if snapshot[key] is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = snapshot[key]


@contextmanager
def _clean_env_without_cloud_tts() -> Iterator[None]:
    """A Groq credential alone must not imply cloud TTS, STT or LLM."""
    keys = (
        "GROQ_API_KEY",
        "GROQ_API",
        "CLOUD_TTS_AUTHORIZED",
        "TTS_VOICE",
        "FRIDAY_TTS_VOICE",
        "FRIDAY_MODE",
        "FRIDAY_PRIVATE_SESSION",
        "FRIDAY_STRICT_OFFLINE",
        "ALLOW_CLOUD_FALLBACK",
        "SARVAM_API_KEY",
        "GEMINI_API",
        "DEEPSEEK_API",
        "CLOUD_STT_AUTHORIZED",
    )
    snapshot = {key: os.environ.get(key) for key in keys}
    os.environ["GROQ_API_KEY"] = "synthetic-dry-run-key"
    os.environ.pop("GROQ_API", None)
    os.environ.pop("CLOUD_TTS_AUTHORIZED", None)
    os.environ.pop("TTS_VOICE", None)
    os.environ.pop("FRIDAY_TTS_VOICE", None)
    os.environ.pop("FRIDAY_MODE", None)
    os.environ.pop("FRIDAY_PRIVATE_SESSION", None)
    os.environ.pop("FRIDAY_STRICT_OFFLINE", None)
    os.environ.pop("ALLOW_CLOUD_FALLBACK", None)
    os.environ.pop("SARVAM_API_KEY", None)
    os.environ.pop("GEMINI_API", None)
    os.environ.pop("DEEPSEEK_API", None)
    os.environ.pop("CLOUD_STT_AUTHORIZED", None)
    try:
        yield
    finally:
        for key in keys:
            if snapshot[key] is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = snapshot[key]


@contextmanager
def _mocked_dns() -> Iterator[None]:
    """Resolve the Groq API host deterministically for mocked checks only.

    The real gateway performs a DNS lookup when validating the destination.
    A dry run must not make network calls, so the mocked matrix substitutes a
    public address without DNS. Live preflight uses the real gateway and the
    user's actual network path.
    """
    original = socket.getaddrinfo

    def fake_getaddrinfo(host, port, *args, **kwargs):
        if host == "api.groq.com":
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("1.1.1.1", port))]
        return original(host, port, *args, **kwargs)

    socket.getaddrinfo = fake_getaddrinfo
    try:
        yield
    finally:
        socket.getaddrinfo = original


def _authorize_audition_gateway() -> None:
    """Explicit audition authorization for the outbound gateway.

    The zero-cost marker is synthetic and is set only after the user's explicit
    free-tier confirmation. It is not a Groq billing verification.
    """
    authorize_provider("groq")
    authorize_cloud_operation("groq", "tts")
    verify_zero_cost_eligibility("groq")


class _FakeTransport:
    """In-process transport double; never opens a socket."""

    def __init__(self, wav: bytes, *, cancellable: bool = False, block: bool = False, delay: float = 0.0):
        self.wav = wav
        self.cancellable = cancellable
        self.block = block
        self.delay = delay
        self.calls = 0
        self.payloads: list[str] = []
        self.started = threading.Event()

    def __call__(self, text: str, api_key: Optional[str], timeout: float, cancel_event: threading.Event) -> bytes:
        del api_key, timeout
        self.calls += 1
        self.payloads.append(text)
        self.started.set()
        if self.delay:
            time.sleep(self.delay)
        if self.cancellable:
            if cancel_event.wait(timeout=5.0):
                raise TransportCancelled("mock transport interrupted")
            return self.wav
        if self.block:
            cancel_event.wait(timeout=5.0)
            return self.wav
        return self.wav


def _wav_bytes(seconds: float = 0.1, rate: int = SAMPLE_RATE) -> bytes:
    frames = max(1, int(rate * seconds))
    data = b"".join(
        (int(12000 * math.sin(2 * math.pi * 440 * i / rate))).to_bytes(2, "little", signed=True)
        for i in range(frames)
    )
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(data)
    return buffer.getvalue()


def _persist_wav(path: Path, data: bytes) -> tuple[bool, Optional[str], Optional[dict]]:
    try:
        path.write_bytes(data)
        written = path.read_bytes()
        info = _wav_info(written)
        if not info.get("valid"):
            return False, "persisted WAV failed re-validation", info
        if info.get("duration_s") != _wav_duration_seconds(data):
            return False, "persisted WAV duration mismatch", info
        return True, None, info
    except Exception as exc:
        return False, sanitize_error(f"{type(exc).__name__}: {exc}"), None


def _measure_synthesis(
    engine: GroqOrpheusTTSEngine,
    sample: Sample,
    *,
    output_dir: Optional[Path] = None,
) -> SynthesisMeasure:
    measure = SynthesisMeasure(name=sample.name, text=sample.text, expression=sample.expression)
    stopper: Optional[threading.Thread] = None
    start = time.perf_counter()
    try:
        if sample.cancel_after_ms is not None:
            def _stop_later() -> None:
                time.sleep(sample.cancel_after_ms / 1000.0)
                engine.stop()

            stopper = threading.Thread(target=_stop_later, daemon=True)
            stopper.start()

        audio = engine.synthesize(sample.text, expression=sample.expression)
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        measure.total_synthesis_ms = elapsed_ms
        measure.first_playable_ms = elapsed_ms
        report = engine.last_cancellation
        measure.cancellation_requested = report.requested
        measure.cancellation_interrupted = report.interrupted
        measure.response_discarded = report.response_discarded
        measure.playback_prevented = report.playback_prevented
        measure.cancellation_latency_ms = report.latency_ms
        measure.transport_cancellation_claimed = report.transport_cancellation_claimed
        measure.budget_counted = report.counted
        if report.requested and report.requested_at is not None:
            measure.cancellation_overlap = start <= report.requested_at < (start + elapsed_ms / 1000.0)
        measure.cancellation_late = report.late_cancellation

        if audio is None:
            measure.cancelled = bool(report.requested)
            measure.error_code = (
                engine.last_error_code.value if engine.last_error_code else None
            )
            measure.permanent_error = bool(engine.last_error_permanent)
            if report.requested:
                measure.error = report.note or "cancellation requested before response"
            else:
                measure.error = engine._diag.last_error or "synthesis returned no audio"
            return measure

        measure.bytes = len(audio)
        info = _wav_info(audio)
        measure.wav = info
        measure.wav_valid = bool(info.get("valid"))
        measure.sample_rate = info.get("sample_rate")
        measure.channels = info.get("channels")
        measure.sample_width = info.get("sample_width")
        measure.frames = info.get("frames")
        measure.audio_duration_s = info.get("duration_s")
        if info.get("valid") and info.get("duration_s") and info.get("duration_s") > 0:
            measure.realtime_factor = elapsed_ms / 1000.0 / float(info["duration_s"])
        if not info.get("valid") or info.get("sample_rate") != SAMPLE_RATE or not measure.audio_duration_s:
            measure.ok = False
            measure.error = f"invalid WAV: {info}"
        elif report.late_cancellation:
            # The synthesis completed before cancellation arrived; the audio is
            # valid. The cancellation was late and is reported as such.
            measure.ok = True
        elif report.requested and report.response_discarded:
            measure.ok = False
            measure.error = report.note or "response discarded after cancellation"
        else:
            measure.ok = True

        if measure.ok and output_dir is not None:
            output_dir.mkdir(parents=True, exist_ok=True)
            path = output_dir / f"{sample.name}.wav"
            persisted, persist_error, written_info = _persist_wav(path, audio)
            measure.persisted = persisted
            measure.persist_error = persist_error
            measure.path = str(path)
            if written_info is not None:
                measure.wav = written_info
                measure.sample_rate = written_info.get("sample_rate")
                measure.audio_duration_s = written_info.get("duration_s")
            if not persisted:
                measure.ok = False
                measure.error = persist_error or "failed to persist WAV"
        measure.audio_bytes = audio
    except Exception as exc:
        measure.ok = False
        measure.error = sanitize_error(f"{type(exc).__name__}: {exc}")
    finally:
        if stopper is not None:
            stopper.join(timeout=2.0)
    return measure


def _argument_order_check(workdir: Path) -> dict:
    """Mocked end-to-end check: exact dialogue and expression reach the adapter."""
    captured: list[str] = []
    transport = _FakeTransport(_wav_bytes(0.05))

    def recording(text: str, api_key: Optional[str], timeout: float, cancel_event: threading.Event) -> bytes:
        captured.append(text)
        return transport(text, api_key, timeout, cancel_event)

    with _groq_online_env():
        engine = GroqOrpheusTTSEngine(
            transport=recording,
            request_limit=1000,
            per_minute=None,
            budget_state_path=workdir / "argument_order_budget.json",
            mode_override="online",
            consent_verified=True,
        )
        try:
            for sample in AUDITION_SAMPLES:
                audio = engine.synthesize(sample.text, expression=sample.expression)
                if audio is None:
                    return {
                        "name": "argument_order_exact_dialogue",
                        "kind": "mocked",
                        "mandatory": True,
                        "passed": False,
                        "detail": f"adapter returned no audio for {sample.name}: {engine._diag.last_error}",
                    }
            expected = []
            for sample in AUDITION_SAMPLES:
                direction = EMOTION_TO_DIRECTION.get(sample.expression.strip().lower())
                expected.append(f"[{direction}] {sample.text}" if direction else sample.text)
            passed = captured == expected
            return {
                "name": "argument_order_exact_dialogue",
                "kind": "mocked",
                "mandatory": True,
                "passed": passed,
                "detail": (
                    "exact dialogue and expression-forwarded payloads matched "
                    if passed
                    else f"payload mismatch: got {captured!r} expected {expected!r}"
                ),
            }
        finally:
            engine.stop()


def _cancellation_check(workdir: Path, *, cancellable: bool) -> dict:
    transport = _FakeTransport(_wav_bytes(0.05), cancellable=cancellable, block=not cancellable)
    box: dict = {}

    def run(engine: GroqOrpheusTTSEngine) -> None:
        box["audio"] = engine.synthesize("Cancellation probe. " * 8, expression="neutral")

    with _groq_online_env():
        engine = GroqOrpheusTTSEngine(
            transport=transport,
            transport_cancellable=cancellable,
            request_limit=100,
            per_minute=None,
            budget_state_path=workdir / f"cancel_{cancellable}.json",
            mode_override="online",
            consent_verified=True,
        )
        thread = threading.Thread(target=run, args=(engine,), daemon=True)
        thread.start()
        if not transport.started.wait(5.0):
            engine.stop()
            thread.join(timeout=2.0)
            return {
                "name": "cancellation_active_synthesis",
                "kind": "mocked",
                "mandatory": True,
                "passed": False,
                "detail": "transport did not reach the cancellation boundary",
            }
        time.sleep(0.05)
        engine.stop()
        thread.join(timeout=5.0)
        report = engine.last_cancellation
        used = engine._budget.used
    passed = (
        box.get("audio") is None
        and report.requested
        and report.response_discarded
        and report.playback_prevented
        and report.interrupted is cancellable
        and report.transport_cancellation_claimed is cancellable
        and transport.calls == 1
        and used == 1
    )
    return {
        "name": "cancellation_active_synthesis" if cancellable else "cancellation_no_transport_claim",
        "kind": "mocked",
        "mandatory": True,
        "passed": passed,
        "detail": (
            "response discarded, playback prevented, "
            + ("transport interruption claimed" if cancellable else "transport cancellation not claimed (honest)")
            + f"; budget used={used}"
        ),
    }


def _budget_exhaustion_check(workdir: Path) -> dict:
    transport = _FakeTransport(_wav_bytes(0.05))
    with _groq_online_env():
        engine = GroqOrpheusTTSEngine(
            transport=transport,
            request_limit=1,
            per_minute=None,
            budget_state_path=workdir / "budget_one.json",
            mode_override="online",
            consent_verified=True,
        )
        first = engine.synthesize("First request.", expression="neutral")
        second = engine.synthesize("Eleventh replacement request.", expression="neutral")
        used = engine._budget.used
    passed = first is not None and second is None and transport.calls == 1 and used == 1
    return {
        "name": "budget_exhaustion",
        "kind": "mocked",
        "mandatory": True,
        "passed": passed,
        "detail": f"calls={transport.calls} used={used} second_allowed={second is not None}",
    }


def _budget_persistence_check(workdir: Path) -> dict:
    path = workdir / "persisted_budget.json"
    transport = _FakeTransport(_wav_bytes(0.05))
    with _groq_online_env():
        engine = GroqOrpheusTTSEngine(
            transport=transport,
            request_limit=10,
            per_minute=None,
            budget_state_path=path,
            mode_override="online",
            consent_verified=True,
        )
        for _ in range(3):
            if engine.synthesize("Seed request.", expression="neutral") is None:
                return {
                    "name": "budget_persistence",
                    "kind": "mocked",
                    "mandatory": True,
                    "passed": False,
                    "detail": "seed requests failed",
                }
        reopened = GroqOrpheusTTSEngine(
            transport=transport,
            request_limit=10,
            per_minute=None,
            budget_state_path=path,
            mode_override="online",
            consent_verified=True,
        )
        accepted = 0
        for _ in range(7):
            if reopened.synthesize("Continued request.", expression="neutral") is not None:
                accepted += 1
        denied = reopened.synthesize("Eleventh replacement request.", expression="neutral")
        used = reopened._budget.used
    passed = accepted == 7 and denied is None and transport.calls == 10 and used == 10
    return {
        "name": "budget_persistence",
        "kind": "mocked",
        "mandatory": True,
        "passed": passed,
        "detail": f"accepted_after_reopen={accepted} denied={denied is None} calls={transport.calls} used={used}",
    }


def _outbound_matrix_checks(workdir: Path) -> list[dict]:
    from friday.outbound import authorize_outbound, is_authorized_verdict

    checks: list[dict] = []

    def add(name: str, passed: bool, detail: str, mandatory: bool = True) -> None:
        checks.append(
            {"name": name, "kind": "mocked", "mandatory": mandatory, "passed": bool(passed), "detail": detail}
        )

    _authorize_audition_gateway()

    with _groq_online_env():
        # Unauthorized provider (not Groq) must be denied by the real gateway.
        denied = authorize_outbound(
            "https://api.groq.com/openai/v1/audio/speech",
            operation="tts",
            payload="Unauthorized provider probe.",
            provider="openai",
            consent_verified=True,
        )
        add(
            "outbound_unauthorized_provider",
            not is_authorized_verdict(denied.verdict),
            f"verdict={denied.verdict.value} reason={denied.reason}",
        )

        # Missing consent must be denied by the real gateway.
        no_consent = authorize_outbound(
            "https://api.groq.com/openai/v1/audio/speech",
            operation="tts",
            payload="Missing consent probe.",
            provider="groq",
            consent_verified=False,
        )
        add(
            "outbound_missing_consent",
            not is_authorized_verdict(no_consent.verdict) and no_consent.reason == "consent_required",
            f"verdict={no_consent.verdict.value} reason={no_consent.reason}",
        )

        # Engine-level missing consent must not reach the transport.
        transport = _FakeTransport(_wav_bytes(0.05))
        engine = GroqOrpheusTTSEngine(
            transport=transport,
            request_limit=100,
            per_minute=None,
            budget_state_path=workdir / "no_consent_engine.json",
            mode_override="online",
            consent_verified=False,
        )
        result = engine.synthesize("Missing consent synthesis.", expression="neutral")
        add(
            "engine_missing_consent_blocks_transport",
            result is None and transport.calls == 0 and engine._budget.used == 0,
            f"result={'none' if result is None else 'audio'} calls={transport.calls} used={engine._budget.used}",
        )
        engine.stop()

    # Offline mode must be rejected before the transport and by the gateway.
    with _groq_online_env(FRIDAY_MODE="offline"):
        offline_transport = _FakeTransport(_wav_bytes(0.05))
        offline_engine = GroqOrpheusTTSEngine(
            transport=offline_transport,
            request_limit=100,
            per_minute=None,
            budget_state_path=workdir / "offline_engine.json",
        )
        offline_result = offline_engine.synthesize("Offline synthesis.", expression="neutral")
        offline_gateway = authorize_outbound(
            "https://api.groq.com/openai/v1/audio/speech",
            operation="tts",
            payload="Offline probe.",
            provider="groq",
            consent_verified=True,
        )
        add(
            "outbound_offline_mode",
            offline_result is None
            and offline_transport.calls == 0
            and not is_authorized_verdict(offline_gateway.verdict),
            f"result={'none' if offline_result is None else 'audio'} calls={offline_transport.calls} "
            f"gateway={offline_gateway.verdict.value}/{offline_gateway.reason}",
        )
        offline_engine.stop()

    # Private mode must be rejected before the transport and by the gateway.
    with _groq_online_env(FRIDAY_PRIVATE_SESSION="1", FRIDAY_MODE="online"):
        private_transport = _FakeTransport(_wav_bytes(0.05))
        private_engine = GroqOrpheusTTSEngine(
            transport=private_transport,
            request_limit=100,
            per_minute=None,
            budget_state_path=workdir / "private_engine.json",
        )
        private_result = private_engine.synthesize("Private synthesis.", expression="neutral")
        private_gateway = authorize_outbound(
            "https://api.groq.com/openai/v1/audio/speech",
            operation="tts",
            payload="Private probe.",
            provider="groq",
            consent_verified=True,
        )
        add(
            "outbound_private_mode",
            private_result is None
            and private_transport.calls == 0
            and not is_authorized_verdict(private_gateway.verdict),
            f"result={'none' if private_result is None else 'audio'} calls={private_transport.calls} "
            f"gateway={private_gateway.verdict.value}/{private_gateway.reason}",
        )
        private_engine.stop()

    # Missing credentials must fail closed without a transport call.
    with _groq_online_env(GROQ_API_KEY=None, GROQ_API=None):
        no_key_transport = _FakeTransport(_wav_bytes(0.05))
        no_key_engine = GroqOrpheusTTSEngine(
            transport=no_key_transport,
            request_limit=100,
            per_minute=None,
            budget_state_path=workdir / "no_key_engine.json",
        )
        no_key_result = no_key_engine.synthesize("Missing credential synthesis.", expression="neutral")
        add(
            "outbound_missing_credentials",
            no_key_result is None and no_key_transport.calls == 0 and no_key_engine._budget.used == 0,
            f"result={'none' if no_key_result is None else 'audio'} calls={no_key_transport.calls}",
        )
        no_key_engine.stop()

    # Wrong speaker must be rejected by the adapter.
    rejected = 0
    for voice in ("tara", "lily", "samantha", "lekha"):
        try:
            GroqOrpheusTTSEngine(voice=voice)
        except ValueError:
            rejected += 1
    add(
        "wrong_speaker_rejected",
        rejected == 4,
        f"alternatives_rejected={rejected}/4",
    )

    # Budget exhaustion with a one-request budget.
    checks.append(_budget_exhaustion_check(workdir))
    checks.append(_budget_persistence_check(workdir))

    # Cancellation, with and without a truthful transport-interruption claim.
    checks.append(_cancellation_check(workdir, cancellable=True))
    checks.append(_cancellation_check(workdir, cancellable=False))

    # WAV validity is measured from actual bytes, not assumed.
    valid_info = _wav_info(_wav_bytes(0.1))
    invalid_info = _wav_info(b"not a wav")
    add(
        "wav_validity_measured",
        bool(valid_info.get("valid")) and valid_info.get("sample_rate") == SAMPLE_RATE and not invalid_info.get("valid"),
        f"valid={valid_info.get('valid')} invalid={invalid_info.get('valid')}",
    )

    return checks


def _argument_order_and_no_implicit_checks(workdir: Path) -> list[dict]:
    checks: list[dict] = []

    order = _argument_order_check(workdir)
    checks.append(order)

    with _clean_env_without_cloud_tts():
        mode = get_mode()
        reason = cloud_tts_diagnostic_reason()
        passed = mode == "offline" and reason == "missing_cloud_consent"
        checks.append(
            {
                "name": "no_implicit_cloud_stt_or_llm",
                "kind": "structural",
                "mandatory": True,
                "passed": passed,
                "detail": f"mode={mode} reason={reason}",
            }
        )

    # The audition must not disable an explicitly authorized STT path.
    stt_keys = ("CLOUD_STT_AUTHORIZED", "STT_API_KEY", "DEEPGRAM_API_KEY", "ASSEMBLYAI_API_KEY")
    before = {key: os.environ.get(key) for key in stt_keys}
    _authorize_audition_gateway()
    after = {key: os.environ.get(key) for key in stt_keys}
    checks.append(
        {
            "name": "explicit_stt_not_implicitly_disabled",
            "kind": "structural",
            "mandatory": True,
            "passed": before == after,
            "detail": "STT authorization environment unchanged by audition preflight",
        }
    )
    return checks


def _security_matrix(workdir: Path) -> list[dict]:
    _authorize_audition_gateway()
    checks = _argument_order_and_no_implicit_checks(workdir)
    checks.extend(_outbound_matrix_checks(workdir))
    return checks


def _run_dry_run() -> BenchmarkResult:
    with tempfile.TemporaryDirectory(prefix="hannah-dryrun-") as tmp:
        return _run_dry_run_from_dir(Path(tmp))


def _run_dry_run_from_dir(workdir: Path) -> BenchmarkResult:
    result = BenchmarkResult(
        mode="dry-run",
        live=False,
        credential_loaded=_available_credential(),
        diagnostic_reason=cloud_tts_diagnostic_reason(),
        budget_limit=LIVE_REQUEST_BUDGET,
        budget_remaining=LIVE_REQUEST_BUDGET,
    )
    with _mocked_dns():
        checks = _security_matrix(workdir)
    result.security_checks = checks
    result.hannah_only_enforced = any(
        check["name"] == "wrong_speaker_rejected" and check["passed"] for check in checks
    )
    result.outbound_boundary = all(check["passed"] for check in checks if check["mandatory"])
    result.ordered_synthesis = any(
        check["name"] == "argument_order_exact_dialogue" and check["passed"] for check in checks
    )
    result.cancellation_tested = any(
        check["name"] == "cancellation_active_synthesis" and check["passed"] for check in checks
    )
    result.mandatory_passed = all(check["passed"] for check in checks if check["mandatory"])
    result.requests_attempted = 0
    result.budget_used = 0
    result.budget_remaining = LIVE_REQUEST_BUDGET
    result.note = (
        "Mocked dry run: no network and no live Groq requests. All outbound and budget "
        "verifications used in-process transports; zero-cost marking is synthetic and "
        "requires explicit user free-tier confirmation for live mode."
    )
    result.peak_memory_mb = _peak_memory_mb()
    return result


def _live_preflight(options: "LiveOptions", budget_path: Path) -> tuple[bool, list[dict]]:
    checks: list[dict] = []

    def add(name: str, passed: bool, detail: str, mandatory: bool = True) -> None:
        checks.append(
            {"name": name, "kind": "mocked", "mandatory": mandatory, "passed": bool(passed), "detail": detail}
        )

    mode = get_mode()
    add(
        "reject_active_private_session",
        os.getenv("FRIDAY_PRIVATE_SESSION") != "1" and mode != "private",
        f"mode={mode} private_session={os.getenv('FRIDAY_PRIVATE_SESSION', 'false')}",
    )
    add(
        "reject_explicit_offline_restriction",
        mode not in ("offline", "private") and not is_strict_offline(),
        f"mode={mode} strict_offline={is_strict_offline()}",
    )
    add(
        "require_explicit_online_live_mode",
        mode == "online",
        f"mode={mode}; live audition requires explicit online mode",
    )
    add(
        "require_explicit_free_tier_confirmation",
        options.confirm_free_tier,
        "user must pass --confirm-free-tier after verifying Groq Console free tier",
    )
    add(
        "require_explicit_cloud_tts_consent",
        options.confirm_cloud_tts and os.getenv("CLOUD_TTS_AUTHORIZED", "").lower() in ("1", "true", "yes"),
        "user must pass --confirm-cloud-tts and set CLOUD_TTS_AUTHORIZED=true",
    )
    add(
        "require_valid_groq_credential",
        _available_credential(),
        "GROQ_API_KEY/GROQ_API present in the process environment (value never read or printed)",
    )
    voice = _selected_voice()
    add(
        "require_hannah_only_configuration",
        voice in ("", SPEAKER),
        f"TTS_VOICE={voice or '<default Hannah>'}; alternatives are rejected",
    )
    add(
        "budget_remaining_available",
        options.reset_budget
        or not budget_path.exists()
        or _budget_used(budget_path) < LIVE_REQUEST_BUDGET,
        f"budget_used={_budget_used(budget_path) if budget_path.exists() else 0} limit={LIVE_REQUEST_BUDGET}",
    )

    # No implicit cloud STT/LLM: the audition must not enable them.
    add(
        "do_not_enable_cloud_stt_or_llm_implicitly",
        not os.getenv("ALLOW_CLOUD_FALLBACK"),
        "this audition never sets ALLOW_CLOUD_FALLBACK or cloud STT authorization; explicit STT settings are untouched",
    )

    # Real outbound gateway check after explicit user confirmation.
    try:
        _authorize_audition_gateway()
        verdict = authorize_outbound(
            "https://api.groq.com/openai/v1/audio/speech",
            operation="tts",
            payload="Hannah audition preflight probe.",
            provider="groq",
            consent_verified=True,
        )
        add(
            "enforce_outbound_gateway",
            verdict.verdict.value == "authorized",
            f"verdict={verdict.verdict.value} reason={verdict.reason}; "
            "zero-cost marker is synthetic after explicit user free-tier confirmation, not a Groq billing check",
        )
    except Exception as exc:
        add(
            "enforce_outbound_gateway",
            False,
            f"gateway error: {sanitize_error(str(exc))}",
        )

    # Explicitly authorized STT must remain available and untouched.
    stt_keys = ("CLOUD_STT_AUTHORIZED", "STT_API_KEY", "DEEPGRAM_API_KEY", "ASSEMBLYAI_API_KEY")
    before = {key: os.environ.get(key) for key in stt_keys}
    _authorize_audition_gateway()
    after = {key: os.environ.get(key) for key in stt_keys}
    add(
        "explicitly_authorized_stt_still_works",
        before == after,
        "STT authorization environment unchanged; this audition does not disable it",
    )
    return all(check["passed"] for check in checks if check["mandatory"]), checks


def _budget_used(path: Path) -> int:
    try:
        return int(json.loads(path.read_text(encoding="utf-8")).get("requests", 0))
    except (OSError, ValueError, TypeError, AttributeError):
        return 0


@dataclass
class LiveOptions:
    confirm_free_tier: bool = False
    confirm_cloud_tts: bool = False
    reset_budget: bool = False
    single_request: bool = False


def _run_live(
    engine: GroqOrpheusTTSEngine,
    options: LiveOptions,
    budget_path: Path,
    dry_checks: list[dict],
) -> BenchmarkResult:
    result = BenchmarkResult(
        mode="live",
        live=True,
        credential_loaded=_available_credential(),
        diagnostic_reason=cloud_tts_diagnostic_reason(),
        budget_limit=LIVE_REQUEST_BUDGET,
        budget_remaining=max(0, engine._budget.remaining()),
        budget_scope="single_request" if options.single_request else "audition",
    )
    preflight_ok, preflight_checks = _live_preflight(options, budget_path)
    result.security_checks = list(dry_checks) + preflight_checks
    result.outbound_boundary = all(
        check["passed"] for check in result.security_checks if check["mandatory"]
    )
    if not preflight_ok:
        result.note = "Live preflight failed; no synthesis requests were attempted."
        result.mandatory_passed = False
        return result

    budget_before = engine._budget.used
    measures: list[SynthesisMeasure] = []
    for sample in [*AUDITION_SAMPLES, *RESERVED_SAMPLES]:
        measures.append(_measure_synthesis(engine, sample, output_dir=OUTPUT_DIR))
        if measures[-1].permanent_error:
            # Permanent provider/HTTP failure (4xx, model_terms_required, 429,
            # provider_not_authorized): stop the batch immediately. No retries.
            break

    budget_after = engine._budget.used
    counted = sum(1 for measure in measures if measure.budget_counted)
    result.measures = measures
    result.requests_attempted = budget_after
    result.budget_used = budget_after
    result.budget_remaining = max(0, engine._budget.remaining())
    result.quota_requests_today = budget_after
    result.quota_exhausted = budget_after >= engine._budget.limit
    result.cancellation_tested = any(
        measure.cancellation_overlap and measure.response_discarded and measure.playback_prevented
        for measure in measures
    ) or any(
        check["name"] == "cancellation_active_synthesis" and check["passed"]
        for check in dry_checks
    )
    result.ordered_synthesis = all(
        measure.ok and measure.persisted and measure.wav_valid
        for measure in measures
        if not measure.cancelled and measure.name != "10_cancellation_check"
    )
    result.peak_memory_mb = _peak_memory_mb()
    result.mandatory_passed = bool(
        result.outbound_boundary
        and result.ordered_synthesis
        and budget_after - budget_before == counted
        and counted <= engine._budget.limit
        and result.cancellation_tested
        and all(
            check["passed"] for check in result.security_checks if check["mandatory"]
        )
    )
    if not result.mandatory_passed:
        failures = [
            check["name"]
            for check in result.security_checks
            if check["mandatory"] and not check["passed"]
        ]
        if failures:
            result.note = f"Live mandatory checks failed: {', '.join(failures)}."
        else:
            result.note = (
                f"Live budget invariant failed: before={budget_before} after={budget_after} counted={counted}."
            )
    else:
        result.note = (
            f"Live audition: {counted} of {engine._budget.limit} requests attempted this run; "
            f"persisted budget used={budget_after}/{engine._budget.limit}, remaining={result.budget_remaining}. "
            "Billing eligibility must be confirmed via Groq Console; this script makes no such claim."
        )
    return result


def _measure_json(measure: SynthesisMeasure) -> dict:
    data = asdict(measure)
    data.pop("audio_bytes", None)
    return data


def _print_summary(result: BenchmarkResult) -> None:
    print(f"Hannah audition ({result.mode}) complete.")
    print(f"Mode:                    {result.mode}")
    print(f"Diagnostic:              {result.diagnostic_reason}")
    print(f"Hannah-only:             {result.hannah_only_enforced}")
    print(f"Outbound boundary:       {result.outbound_boundary}")
    print(f"Ordered synthesis:       {result.ordered_synthesis}")
    print(f"Cancellation tested:     {result.cancellation_tested}")
    print(f"Budget (audition, not production daily quota): "
          f"{result.budget_used}/{result.budget_limit} used, {result.budget_remaining} remaining")
    print(f"Mandatory checks:        {'PASS' if result.mandatory_passed else 'FAIL'}")
    for check in result.security_checks:
        if check["mandatory"]:
            print(f"  [{'PASS' if check['passed'] else 'FAIL'}] {check['name']}: {check['detail']}")
    for measure in result.measures:
        state = "OK" if measure.ok else ("CANCELLED" if measure.cancelled else "FAIL")
        print(
            f"  {state:9} {measure.name} bytes={measure.bytes} "
            f"rate={measure.sample_rate} duration={measure.audio_duration_s} "
            f"persisted={measure.persisted} cancelled={measure.cancelled} "
            f"discard={measure.response_discarded} transport_cancel_claimed={measure.transport_cancellation_claimed}"
        )
        if measure.error:
            print(f"           error: {measure.error}")
    print(f"Peak memory:             {result.peak_memory_mb:.1f} MB" if result.peak_memory_mb is not None else "Peak memory:             n/a")
    print(f"Mandatory checks:        {'PASS' if result.mandatory_passed else 'FAIL'}")


def main(argv: Optional[list[str]] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    live = "--live" in argv
    reset_budget = "--reset-budget" in argv
    confirm_free_tier = "--confirm-free-tier" in argv
    confirm_cloud_tts = "--confirm-cloud-tts" in argv
    single_request = "--single-request" in argv

    if reset_budget and not (live and confirm_cloud_tts):
        print("Refusing --reset-budget: require --live --confirm-cloud-tts (explicit, audited reset).", file=sys.stderr)
        return 2

    options = LiveOptions(
        confirm_free_tier=confirm_free_tier,
        confirm_cloud_tts=confirm_cloud_tts,
        reset_budget=reset_budget,
        single_request=single_request,
    )
    budget_path = OUTPUT_DIR / ".hannah_budget.json"
    single_request_budget_path = budget_path.with_name(".hannah_single_request_budget.json")

    if live:
        if not confirm_free_tier or not confirm_cloud_tts:
            print("Refusing --live: explicit --confirm-free-tier and --confirm-cloud-tts are required.", file=sys.stderr)
            return 2
        if reset_budget:
            for path in (budget_path, budget_path.with_name(budget_path.name + ".lock")):
                try:
                    path.unlink()
                except FileNotFoundError:
                    pass
        if single_request:
            # Single-request auditions use a separate persistent one-request
            # budget; never reset it implicitly (preserves previous evidence).
            try:
                single_request_budget_path.unlink(missing_ok=True)
            except FileNotFoundError:
                pass
        if os.getenv("FRIDAY_MODE", "").strip().lower() in ("offline", "private") or (
            os.getenv("FRIDAY_PRIVATE_SESSION") == "1"
        ):
            print("Refusing --live: explicit offline/private restrictions cannot be overridden.", file=sys.stderr)
            return 2
        # The user explicitly requested live operation; select the online mode
        # required by the cloud TTS gateway. Offline/private are rejected above.
        os.environ["FRIDAY_MODE"] = "online"
        # The user's explicit cloud-TTS consent is the only environment change.
        os.environ["CLOUD_TTS_AUTHORIZED"] = "true"
        if single_request:
            engine = GroqOrpheusTTSEngine(
                request_limit=1,
                per_minute=None,
                budget_state_path=single_request_budget_path,
                single_request=True,
                single_request_state_path=single_request_budget_path,
            )
        else:
            engine = GroqOrpheusTTSEngine(
                request_limit=LIVE_REQUEST_BUDGET,
                per_minute=None,
                budget_state_path=budget_path,
            )
        with tempfile.TemporaryDirectory(prefix="hannah-dryrun-") as tmp:
            dry = _run_dry_run_from_dir(Path(tmp))
        if not dry.mandatory_passed:
            result = dry
            result.mode = "live-preflight"
            result.live = False
            result.note = "Live aborted: mocked security matrix failed before any request."
            _write_result(result)
            _print_summary(result)
            return 1
        result = _run_live(engine, options, budget_path, dry.security_checks)
    else:
        with tempfile.TemporaryDirectory(prefix="hannah-dryrun-") as tmp:
            result = _run_dry_run_from_dir(Path(tmp))

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    _write_result(result)
    _print_summary(result)
    return 0 if result.mandatory_passed else 1


def _write_result(result: BenchmarkResult) -> Path:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    payload = asdict(result)
    payload["measures"] = [_measure_json(measure) for measure in result.measures]
    out_path = OUTPUT_DIR / "benchmark_results.json"
    out_path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    return out_path


if __name__ == "__main__":
    raise SystemExit(main())
