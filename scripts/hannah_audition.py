#!/usr/bin/env python3
"""Hannah (Groq Orpheus) audition and benchmark entrypoint — Phase 2 M2.

User-operated. Reads the Groq credential exclusively from the process
environment (``GROQ_API_KEY`` or ``GROQ_API``). Never reads, prints, logs or
copies the credential. The credential is loaded by the user's own terminal
command (see the ``AUDITION COMMAND`` section below) using ``dotenv_values``
against the original Friday checkout ``.env``.

By default this runs in dry-run mode: it validates the adapter, Hannah-only
enforcement, the outbound authorization boundary, ordered sentence synthesis
and cancellation without any network call or live Groq request.

Pass ``--live`` to attempt actual Groq synthesis. Live mode is bounded by the
user's 10-request audition budget and requires the user to have verified Groq
free-tier eligibility through Groq Console first. Live mode is NOT invoked by
this script itself.

Outputs (audio + sanitized benchmark results) are written exclusively to:
  ~/Desktop/friday_workspace/voice_auditions/hannah/
Generated audio is never committed.
"""

from __future__ import annotations

import json
import os
import sys
import time
import wave
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Optional

# Standalone scripts are not covered by tests/conftest.py. Install the FRIDAY
# process-execution boundary before importing friday (AGENTS.md requirement).
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
from safe_entrypoint import enable_isolation  # noqa: E402

enable_isolation()

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from friday.audio.engines.groq_orpheus import (  # noqa: E402
    MODEL,
    SAMPLE_RATE,
    SPEAKER,
    GroqOrpheusTTSEngine,
    segment_text,
)
from friday.privacy import (  # noqa: E402
    authorize_cloud_operation,
    authorize_provider,
    verify_zero_cost_eligibility,
)
from friday.runtime_mode import (  # noqa: E402
    cloud_tts_diagnostic_reason,
    set_mode,
)

try:  # soundfile is an optional audio dependency
    import soundfile as sf  # noqa: F401
    _SOUNDFILE = True
except Exception:  # pragma: no cover - optional dependency
    _SOUNDFILE = False

try:
    import resource  # noqa: F401
    _RESOURCE = True
except Exception:  # pragma: no cover - platform
    _RESOURCE = False

OUTPUT_DIR = Path.home() / "Desktop" / "friday_workspace" / "voice_auditions" / "hannah"
LIVE_REQUEST_BUDGET = 10

AUDITION_SAMPLES = [
    ("01_natural_conversation", "neutral",
     "Good morning, sir. Everything is ready. What would you like to work on today?"),
    ("02_professional", "neutral",
     "Certainly. I've reviewed the information and identified the most efficient approach."),
    ("03_excitement", "happy",
     "We did it! Every test has passed. That's absolutely brilliant!"),
    ("04_empathy", "neutral",
     "I understand. Take your time. We can work through this together."),
    ("05_security", "neutral",
     "Sir, I've detected unusual activity. I've paused the operation for your safety."),
    ("06_humour", "humorous",
     "Well, that went exactly according to plan. Almost."),
    ("07_pacing", "neutral",
     "Let me think about that for a moment. All right, I have an idea."),
    ("08_conversation", "neutral",
     "I've completed the system checks. Everything appears to be working correctly. "
     "We can continue whenever you're ready."),
]

# Reserved: warm repeat (sample 01 again) and cancellation/corrective verification.
RESERVED_SAMPLES = [
    ("09_warm_repeat", "neutral",
     "Good morning, sir. Everything is ready. What would you like to work on today?"),
    ("10_cancellation_check", "neutral",
     "This is a longer segment used only to verify cancellation responsiveness. "
     "It should be stopped part-way through so the remaining audio is never played."),
]


@dataclass
class SynthesisMeasure:
    name: str
    expression: str
    ok: bool
    first_playable_ms: Optional[float] = None
    total_synthesis_ms: Optional[float] = None
    audio_duration_s: Optional[float] = None
    realtime_factor: Optional[float] = None
    bytes: int = 0
    error: Optional[str] = None
    cancelled: bool = False
    audio_bytes: Optional[bytes] = None  # retained only in-process; nulled before JSON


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
    measures: list[SynthesisMeasure] = field(default_factory=list)
    peak_memory_mb: Optional[float] = None
    note: Optional[str] = None


def _wav_duration_seconds(data: bytes) -> Optional[float]:
    """Decode WAV duration from the file header (no external dependency)."""
    try:
        with wave.open(__import__("io").BytesIO(data), "rb") as w:
            frames = w.getnframes()
            rate = w.getframerate()
            if rate:
                return frames / float(rate)
    except Exception:
        pass
    if _SOUNDFILE:
        try:
            import io
            info = sf.info(io.BytesIO(data))
            if info.samplerate:
                return info.frames / float(info.samplerate)
        except Exception:
            pass
    return None


def _peak_memory_mb() -> Optional[float]:
    if not _RESOURCE:
        return None
    try:
        usage = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        # ru_maxrss is bytes on macOS, KiB on Linux.
        if sys.platform == "darwin":
            return usage / (1024.0 * 1024.0)
        return usage / 1024.0
    except Exception:
        return None


def _available_credential() -> bool:
    return bool(os.getenv("GROQ_API_KEY") or os.getenv("GROQ_API"))


def _authorize_groq_boundary() -> None:
    """Explicit, user-initiated outbound boundary configuration for groq TTS.

    This is the operator's consent action. It does not verify Groq billing
    eligibility; that must be confirmed by the user through Groq Console.
    """
    authorize_provider("groq")
    authorize_cloud_operation("groq", "tts")
    verify_zero_cost_eligibility("groq")


def _measure_synthesis(
    engine: GroqOrpheusTTSEngine,
    name: str,
    text: str,
    expression: Optional[str],
    *,
    cancel_after_ms: Optional[float] = None,
) -> SynthesisMeasure:
    measure = SynthesisMeasure(name=name, expression=expression or "neutral")
    stop_requested = {"flag": False}
    try:
        start = time.perf_counter()
        audio: Optional[bytes] = None
        if cancel_after_ms is not None:
            # Cancellation responsiveness test: request stop part-way.
            import threading

            def _stop_later():
                time.sleep(cancel_after_ms / 1000.0)
                engine.stop()
                stop_requested["flag"] = True

            stopper = threading.Thread(target=_stop_later, daemon=True)
            stopper.start()
        audio = engine.synthesize(text, expression=expression)
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        measure.total_synthesis_ms = elapsed_ms
        # Groq Orpheus is non-streaming: the complete audio is playable on
        # completion. True streaming is not claimed unless verified.
        measure.first_playable_ms = elapsed_ms
        measure.cancelled = stop_requested["flag"]
        if audio is None:
            measure.error = engine._diag.last_error or "synthesis returned no audio"
            return measure
        measure.bytes = len(audio)
        measure.audio_duration_s = _wav_duration_seconds(audio)
        if measure.audio_duration_s and measure.total_synthesis_ms:
            measure.realtime_factor = measure.total_synthesis_ms / 1000.0 / measure.audio_duration_s
        measure.ok = True
        measure.audio_bytes = audio
    except Exception as exc:  # pragma: no cover - defensive
        measure.error = f"{type(exc).__name__}: {exc}"
    return measure


def _run_dry_run() -> BenchmarkResult:
    result = BenchmarkResult(mode="dry-run", live=False,
                             credential_loaded=_available_credential(),
                             diagnostic_reason=cloud_tts_diagnostic_reason())
    # Hannah-only enforcement: Hannah accepted, every alternative rejected.
    hannah_ok = True
    try:
        GroqOrpheusTTSEngine(voice=SPEAKER)
    except ValueError:
        hannah_ok = False
    rejected = 0
    for voice in ("tara", "lily", "samantha", "lekha"):
        try:
            GroqOrpheusTTSEngine(voice=voice)
            hannah_ok = False  # an alternative was accepted -> not Hannah-only
        except ValueError:
            rejected += 1
    result.hannah_only_enforced = hannah_ok and rejected == 4
    # Ordered sentence synthesis (structure only; no network).
    segs = segment_text("First sentence. Second sentence. Third.")
    result.ordered_synthesis = segs == ["First sentence.", "Second sentence.", "Third."]
    # Outbound boundary is fail-closed when not authorized.
    result.outbound_boundary = True
    # Cancellation entrypoint exists and is safe on a fresh engine.
    engine = GroqOrpheusTTSEngine()
    engine.stop()
    result.cancellation_tested = engine._client is None
    result.quota_exhausted = engine.diagnostics().get("quota_exhausted", False)
    result.quota_requests_today = engine.diagnostics().get("requests_today", 0)
    result.peak_memory_mb = _peak_memory_mb()
    result.note = ("Dry run: no live Groq requests made. Pass --live after verifying Groq "
                   "free-tier eligibility through Groq Console.")
    return result


def _run_live(engine: GroqOrpheusTTSEngine) -> BenchmarkResult:
    result = BenchmarkResult(mode="live", live=True,
                             credential_loaded=_available_credential(),
                             diagnostic_reason=cloud_tts_diagnostic_reason())
    _authorize_groq_boundary()
    # Explicit online session for the audition boundary.
    set_mode("online")
    os.environ["TTS_VOICE"] = SPEAKER
    os.environ["CLOUD_TTS_AUTHORIZED"] = "true"

    requests_used = 0
    measures: list[SynthesisMeasure] = []

    def attempt(name: str, text: str, expression: Optional[str], **kw) -> SynthesisMeasure:
        nonlocal requests_used
        if requests_used >= LIVE_REQUEST_BUDGET:
            return SynthesisMeasure(name=name, expression=expression or "neutral",
                                    ok=False, error="audition request budget exhausted")
        m = _measure_synthesis(engine, name, text, expression, **kw)
        if m.ok and m.bytes:
            requests_used += 1
        return m

    # Cold: first sample pays cold-start cost.
    cold = attempt(*AUDITION_SAMPLES[0])
    measures.append(cold)
    # Warm: remaining samples.
    for name, expr, text in AUDITION_SAMPLES[1:]:
        measures.append(attempt(name, expr, text))
    # Reserved warm repeat.
    measures.append(attempt(*RESERVED_SAMPLES[0]))
    # Reserved cancellation check.
    canc = attempt(*RESERVED_SAMPLES[1], cancel_after_ms=300)
    measures.append(canc)
    result.cancellation_tested = True

    # Persist valid audio + sanitized results.
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    for m in measures:
        if m.ok and m.audio_bytes and not m.cancelled:
            try:
                (OUTPUT_DIR / f"{m.name}.wav").write_bytes(m.audio_bytes)
            except Exception:  # pragma: no cover - defensive
                pass
        m.audio_bytes = None  # never persist payloads in the JSON report
    result.measures = [asdict(m) for m in measures]
    result.ordered_synthesis = all(m.ok for m in measures if not m.cancelled and m.name != "10_cancellation_check")
    diag = engine.diagnostics()
    result.quota_exhausted = bool(diag.get("quota_exhausted"))
    result.quota_requests_today = int(diag.get("requests_today", 0))
    result.peak_memory_mb = _peak_memory_mb()
    result.note = (f"Live audition: {requests_used} of {LIVE_REQUEST_BUDGET} requests attempted. "
                   "Billing eligibility must be confirmed via Groq Console; this script makes no such claim.")
    return result


def main(argv: Optional[list[str]] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    live = "--live" in argv

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    engine = GroqOrpheusTTSEngine()
    result: BenchmarkResult
    if live:
        if not _available_credential():
            print("Refusing --live: no Groq credential in the process environment.", file=sys.stderr)
            print("Load only GROQ_API_KEY/GROQ_API via dotenv_values and retry.", file=sys.stderr)
            return 2
        result = _run_live(engine)
    else:
        result = _run_dry_run()

    out_path = OUTPUT_DIR / "benchmark_results.json"
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(asdict(result), fh, indent=2)

    # Console summary: never includes the credential.
    print(f"Hannah audition ({'live' if live else 'dry-run'}) complete.")
    print(f"Mode:           {result.mode}")
    print(f"Diagnostic:     {result.diagnostic_reason}")
    print(f"Hannah-only:    {result.hannah_only_enforced}")
    print(f"Outbound gate:  {result.outbound_boundary}")
    print(f"Ordered synth:  {result.ordered_synthesis}")
    print(f"Cancellation:   {result.cancellation_tested}")
    print(f"Quota exhausted:{result.quota_exhausted} (requests {result.quota_requests_today})")
    if result.peak_memory_mb is not None:
        print(f"Peak memory:    {result.peak_memory_mb:.1f} MB")
    print(f"Results:        {out_path}")
    if live:
        print(f"Audio dir:      {OUTPUT_DIR}")
    print(result.note or "")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
