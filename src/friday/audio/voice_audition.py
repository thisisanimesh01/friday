"""Isolated, optional voice audition harness for FRIDAY Phase 2 M1.

This module is *deliberately separated* from the production voice pipeline
(``friday.audio.tts``, ``friday.audio.voice_manager``, ``friday.audio.voice_router``).
Importing it does not load any heavy TTS backend, does not download models, does not
make network requests, and does not change the default voice. It is intended for a
supervised, one-off audition of candidate female voices.

Nothing here is wired into ``main.py`` or the routing layer. Production voice
selection happens only after the user's personal audition and explicit selection
in Phase 2 M2.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

# Audition artifacts live only inside the authorized workspace, never in git.
AUDITION_DIR = Path.home() / "Desktop" / "friday_workspace" / "voice_auditions"

# Standardized, synthetic audition scripts. Fixture text only -- never real user
# data, never protected-folder content. Identical across every candidate so
# auditions are directly comparable.
AUDITION_SCRIPTS: dict[str, str] = {
    "english_conversation": (
        "Good afternoon. I am Friday, your assistant. How may I help you today?"
    ),
    "hindi_conversation": (
        "नमस्ते। मैं आपकी सहायक शुक्रवार हूँ। आज मैं आपकी कैसे मदद कर सकती हूँ?"
    ),
    "hinglish_roman": (
        "Hello, main aapki help karne ke liye taiyaar hoon. Kya aap chahte hain ki main calendar dekh loon?"
    ),
    "code_switching": (
        "Let's schedule the meeting for kal subah 10 baje, and I will send the invite."
    ),
    "technical_explanation": (
        "HTTP/2 multiplexing lets multiple requests share one TCP connection, "
        "which reduces handshake overhead and lowers latency."
    ),
    "friendly_greeting": (
        "Hello there! It is lovely to hear from you. What is on your mind?"
    ),
    "task_confirmation": (
        "Done. Your note has been saved to the workspace successfully."
    ),
    "calm_warning": (
        "Heads up: available storage is running low. Would you like me to "
        "identify the largest files?"
    ),
    "emotional_variation": (
        "I am really glad that worked out for you. Take your time -- there is no rush."
    ),
}

# A short, fixed probe used for latency/RFT benchmarking (identical across candidates).
BENCH_PROBE = "Systems online. Ready for your first instruction."


@dataclass(frozen=True)
class VoiceCandidate:
    """Metadata for one voice candidate evaluated in Phase 2 M1.

    ``execution`` is ``"local"`` for on-device inference (no network) or
    ``"api"`` for a cloud endpoint. ``zero_cost`` means there is a genuine
    unlimited-or-tiered free path with no paid tier required for basic use.
    ``m1_suitable`` is an estimate, not a measurement. ``status`` is one of
    ``eligible``, ``rejected`` or ``consent_required``.
    """

    provider: str
    model_id: str
    voice_id: str
    gender: str
    execution: str
    license: str
    zero_cost: bool
    languages: tuple[str, ...]
    m1_suitable: bool
    docs_url: str
    status: str
    notes: str = ""
    rejection_reason: str = ""
    requires_consent: bool = False


# ---------------------------------------------------------------------------
# Candidate registry. Based on official documentation and model cards consulted
# during Phase 2 M1 research. Benchmark measurements are filled in only where a
# candidate can be synthesized on this host without a model download; every other
# value is left unset rather than fabricated.
# ---------------------------------------------------------------------------

CANDIDATES: tuple[VoiceCandidate, ...] = (
    VoiceCandidate(
        provider="Apple macOS (native say / CoreAudio)",
        model_id="builtin",
        voice_id="Samantha",
        gender="female",
        execution="local",
        license="Proprietary (bundled with macOS)",
        zero_cost=True,
        languages=("en",),
        m1_suitable=True,
        docs_url="https://support.apple.com/guide/mac-help/add-or-change-the-system-voice-mh28046/mac",
        status="eligible",
        notes=(
            "Built-in macOS voice, available without any download or install. "
            "English-only; the baseline for latency and real-time factor on M1."
        ),
    ),
    VoiceCandidate(
        provider="Apple macOS (native say / CoreAudio)",
        model_id="builtin",
        voice_id="Lekha",
        gender="female",
        execution="local",
        license="Proprietary (bundled with macOS)",
        zero_cost=True,
        languages=("hi", "en"),
        m1_suitable=True,
        docs_url="https://support.apple.com/guide/mac-help/add-or-change-the-system-voice-mh28046/mac",
        status="eligible",
        notes=(
            "Built-in Hindi female voice. Suitable for Hindi and mixed "
            "English/Hindi (Hinglish) reads via the native fallback. English "
            "terms spoken with an Indian-accented English."
        ),
    ),
    VoiceCandidate(
        provider="Bodhan AI x AI4Bharat",
        model_id="bodhan-ai/indic-speak-preview-v2",
        voice_id="Kavya",
        gender="female",
        execution="local",
        license="Indic Open Model License v1.0",
        zero_cost=True,
        languages=("en", "hi", "hinglish"),
        m1_suitable=False,
        docs_url="https://huggingface.co/bodhan-ai/indic-speak-preview-v2",
        status="eligible",
        notes=(
            "3.36B-param (Llama-3.2-3B + SNAC + Vocos) multilingual TTS for 22 "
            "Indian languages + English; reads code-mixed Hinglish natively. "
            "Female Hindi voice: Kavya. No voice cloning, no sound effects. "
            "Heavy (~7 GB bf16) -- likely too large for routine use on an 8 GB "
            "M1 without quantization; benchmark requires a model download and "
            "explicit consent."
        ),
    ),
    VoiceCandidate(
        provider="AI4Bharat x Hugging Face",
        model_id="ai4bharat/indic-parler-tts",
        voice_id="Divya",
        gender="female",
        execution="local",
        license="Apache-2.0",
        zero_cost=True,
        languages=("en", "hi", "hinglish"),
        m1_suitable=True,
        docs_url="https://huggingface.co/ai4bharat/indic-parler-tts",
        status="eligible",
        notes=(
            "~0.9B-param Parler-TTS Mini multilingual TTS (21 Indic languages + "
            "English), Hindi female voices Divya/Rani, caption-driven emotion and "
            "speaking-rate control, 44.1 kHz DAC output. Apache-2.0 (zero-cost). "
            "AI4Bharat now recommends Indic-Speak, but Indic Parler-TTS remains "
            "Apache-2.0 and lighter. Benchmark requires a model download."
        ),
    ),
    VoiceCandidate(
        provider="Sarvam AI",
        model_id="bulbul-v4-flash",
        voice_id="simran_enhi_customer",
        gender="female",
        execution="api",
        license="Sarvam AI Terms (paid cloud API)",
        zero_cost=False,
        languages=("en", "hi", "hinglish"),
        m1_suitable=True,
        docs_url="https://docs.sarvam.ai/",
        status="consent_required",
        notes=(
            "Online neural TTS already integrated in FRIDAY (sarvam-simran "
            "profile). Requires SARVAM_API_KEY and CLOUD_TTS_AUTHORIZED=true; not "
            "zero-cost and not usable without explicit consent and existing "
            "outbound authorization. Simran is the approved female EN/HI/Hinglish "
            "voice."
        ),
        requires_consent=True,
    ),
    VoiceCandidate(
        provider="Resemble AI",
        model_id="chatterbox-multilingual-v3",
        voice_id="chatterbox_female_en",
        gender="female",
        execution="local",
        license="MIT",
        zero_cost=True,
        languages=("en", "hi"),
        m1_suitable=True,
        docs_url="https://github.com/resemble-ai/chatterbox",
        status="rejected",
        rejection_reason=(
            "Retired research as of August 2026: no longer maintained, no support "
            "or updates. Zero-shot voice cloning model raises unauthorized-cloning "
            "risk unless an authorized reference clip is supplied. Not suitable as "
            "a default assistant voice."
        ),
    ),
    VoiceCandidate(
        provider="Google",
        model_id="text-to-speech / gTTS-style endpoint",
        voice_id="female-en",
        gender="female",
        execution="api",
        license="Proprietary cloud API",
        zero_cost=False,
        languages=("en", "hi"),
        m1_suitable=True,
        docs_url="https://cloud.google.com/text-to-speech",
        status="rejected",
        rejection_reason=(
            "Paid cloud API with no reliable unlimited free tier; requires "
            "credentials and network. Not zero-cost for this ₹0 project."
        ),
    ),
    VoiceCandidate(
        provider="ElevenLabs",
        model_id="eleven_multilingual_v2",
        voice_id="voice_design_female_en",
        gender="female",
        execution="api",
        license="Proprietary (subscription)",
        zero_cost=False,
        languages=("en", "hi"),
        m1_suitable=True,
        docs_url="https://elevenlabs.io/",
        status="rejected",
        rejection_reason=(
            "Paid subscription required for production use; trial-only free tier. "
            "Not zero-cost."
        ),
    ),
)

SHORTLIST: tuple[VoiceCandidate, ...] = tuple(
    c for c in CANDIDATES if c.status == "eligible"
)


@dataclass(frozen=True)
class AuditionResult:
    """Outcome of auditioning one script on one candidate."""

    candidate: VoiceCandidate
    category: str
    text: str
    ok: bool
    latency_ms: float
    audio_bytes: int
    sample_rate_hz: int
    error: str = ""
    audio_path: Optional[str] = None


@dataclass(frozen=True)
class BenchmarkResult:
    """Measured (never fabricated) benchmark values for one candidate.

    All fields are ``None`` when the candidate could not be synthesized on this
    host (e.g. its model weights are not installed and downloading requires
    explicit consent).
    """

    candidate: VoiceCandidate
    cold_init_seconds: Optional[float] = None
    warm_latency_ms: Optional[float] = None
    time_to_first_audio_ms: Optional[float] = None
    total_generation_seconds: Optional[float] = None
    audio_duration_seconds: Optional[float] = None
    real_time_factor: Optional[float] = None
    streaming: bool = False
    peak_process_memory_mb: Optional[float] = None
    disk_footprint_mb: Optional[float] = None
    sample_rate_hz: int = 24000
    notes: str = ""


def _safe_name(candidate: VoiceCandidate) -> str:
    """Filesystem-safe identifier for a candidate (no private data)."""
    digest = hashlib.sha256(
        f"{candidate.provider}:{candidate.model_id}:{candidate.voice_id}".encode()
    ).hexdigest()[:12]
    base = f"{candidate.provider}_{candidate.voice_id}"
    safe = "".join(ch if ch.isalnum() or ch in {"_", "-"} else "_" for ch in base)
    return f"{safe}_{digest}"


def _audition_path(candidate: VoiceCandidate, category: str) -> Path:
    """Return a path strictly inside the authorized audition directory."""
    AUDITION_DIR.mkdir(parents=True, exist_ok=True)
    safe_cat = "".join(ch if ch.isalnum() or ch == "_" else "_" for ch in category)
    return AUDITION_DIR / f"{_safe_name(candidate)}_{safe_cat}.wav"


def _is_within_audition_dir(path: Path) -> bool:
    """Fail-closed containment check: the path must resolve inside AUDITION_DIR."""
    try:
        resolved = path.resolve(strict=False)
        base = AUDITION_DIR.resolve(strict=False)
    except (OSError, RuntimeError):
        return False
    return resolved == base or base in resolved.parents


# ---------------------------------------------------------------------------
# Synthesis adapters. Each is lazy and returns None (with an error) when its
# dependency is unavailable -- never a silent crash and never a network call.
# ---------------------------------------------------------------------------

class _SynthesisError(Exception):
    pass


def _synthesize_native_say(
    candidate: VoiceCandidate, text: str
) -> tuple[bytes, int, str]:
    """Synthesize with the built-in macOS ``say`` command (no download).

    ``say`` writes AIFF; ``afconvert`` converts it to WAV so the standard
    ``wave`` module can read it. Under the FRIDAY test-iteration guard both are
    simulated (benign success, no real file), so this raises and the caller
    treats the candidate as unavailable -- never a fabricated waveform.
    """
    voice = candidate.voice_id
    rate = 200 if candidate.voice_id == "Lekha" else 220
    aiff = tempfile.NamedTemporaryFile(suffix=".aiff", delete=False)
    wav = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
    aiff_path = Path(aiff.name)
    wav_path = Path(wav.name)
    aiff.close()
    wav.close()
    try:
        subprocess.run(
            ["say", "-v", voice, "-r", str(rate), "-o", str(aiff_path), text],
            check=True, capture_output=True, timeout=60,
        )
        subprocess.run(
            ["afconvert", "-f", "WAVE", "-d", "LEI16@22050", str(aiff_path), str(wav_path)],
            check=True, capture_output=True, timeout=60,
        )
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError) as exc:
        raise _SynthesisError(f"say/afconvert failed: {exc}") from exc
    audio = b""
    sample_rate = 22050
    try:
        import wave
        if wav_path.is_file():
            with wave.open(str(wav_path), "rb") as w:
                audio = w.readframes(w.getnframes())
                sample_rate = w.getframerate()
    finally:
        for p in (aiff_path, wav_path):
            try:
                p.unlink()
            except OSError:
                pass
    return audio, sample_rate, "wav"


def _synthesize_local_model(
    candidate: VoiceCandidate, text: str
) -> tuple[bytes, int, str]:
    """Placeholder adapter for heavy local models (Kokoro, Indic-Speak, Parler).

    Returns None when the dependency or weights are absent. It never triggers a
    download -- downloading requires explicit user consent.
    """
    raise _SynthesisError(
        f"{candidate.provider} {candidate.model_id} is not installed on this host; "
        "local synthesis requires a model download and explicit consent. Use the "
        "manual audition procedure in the Phase 2 M1 report."
    )


def _synthesize_sarvam_api(
    candidate: VoiceCandidate, text: str
) -> tuple[bytes, int, str]:
    """Cloud Sarvam synthesis -- gated on explicit authorization."""
    from friday.privacy import is_provider_authorized, verify_zero_cost_eligibility

    if not is_provider_authorized("sarvam"):
        raise _SynthesisError(
            "Sarvam cloud synthesis requires explicit provider authorization "
            "(CLOUD_TTS_AUTHORIZED=true and SARVAM_API_KEY). Not run in auditions."
        )
    verify_zero_cost_eligibility("sarvam")
    raise _SynthesisError(
        "Sarvam API synthesis is not executed in the offline audition harness; "
        "audition it manually with explicit consent."
    )


POCKET_BIN_ENV = "FRIDAY_POCKET_BIN"
POCKET_VOICE_ENV = "FRIDAY_POCKET_VOICE"
POCKET_LANG_ENV = "FRIDAY_POCKET_LANG"
POCKET_MODEL_DIR_ENV = "FRIDAY_POCKET_MODEL_DIR"
POCKET_DISK_MB_ENV = "FRIDAY_POCKET_DISK_MB"


def _pocket_config() -> tuple[str, str, str, Optional[Path], Optional[float]]:
    """Resolve Pocket TTS paths from the environment (never downloads weights)."""
    bin_path = os.environ.get(POCKET_BIN_ENV, "").strip()
    voice = os.environ.get(POCKET_VOICE_ENV, "alba").strip() or "alba"
    lang = os.environ.get(POCKET_LANG_ENV, "english").strip() or "english"
    model_dir = os.environ.get(POCKET_MODEL_DIR_ENV, "").strip()
    disk_raw = os.environ.get(POCKET_DISK_MB_ENV, "").strip()
    disk_mb = float(disk_raw) if disk_raw else None
    if not bin_path:
        raise _SynthesisError(
            "Pocket TTS not configured: set FRIDAY_POCKET_BIN to the standalone "
            "pocket-tts binary. The harness never downloads weights; do so only "
            "with explicit consent."
        )
    return bin_path, voice, lang, Path(model_dir) if model_dir else None, disk_mb


def _synthesize_pocket(
    candidate: VoiceCandidate, text: str
) -> tuple[bytes, int, str]:
    """Synthesize with a Kyutai Pocket TTS standalone binary (no Python/deps).

    Weights are never downloaded here; the binary and model must already be
    present and ``FRIDAY_POCKET_BIN`` set. Raises ``_SynthesisError`` otherwise.
    """
    bin_path, voice, lang, _model_dir, _disk = _pocket_config()
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as wf:
        wav_path = Path(wf.name)
    try:
        subprocess.run(
            [
                bin_path, "generate", "--text", text, "--language", lang,
                "--voice", voice, "--output-path", str(wav_path), "-q",
            ],
            check=True, capture_output=True, timeout=120,
        )
        if not wav_path.is_file():
            raise _SynthesisError("Pocket TTS produced no output file")
        import wave

        with wave.open(str(wav_path), "rb") as w:
            audio = w.readframes(w.getnframes())
            sample_rate = w.getframerate()
        return audio, sample_rate, "wav"
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError) as exc:
        raise _SynthesisError(f"Pocket TTS failed: {exc}") from exc
    finally:
        try:
            wav_path.unlink()
        except OSError:
            pass


def _adapter_for(candidate: VoiceCandidate) -> Callable[[VoiceCandidate, str], tuple[bytes, int, str]]:
    if candidate.execution == "local" and candidate.provider.startswith("Apple macOS"):
        return _synthesize_native_say
    if candidate.execution == "api" and candidate.provider == "Sarvam AI":
        return _synthesize_sarvam_api
    if candidate.provider == "Kyutai Pocket TTS":
        return _synthesize_pocket
    return _synthesize_local_model


class AuditionHarness:
    """Runs the standardized audition script across candidates.

    Never sends private text, never opens the microphone/camera/screen, and writes
    audio only under AUDITION_DIR. Candidates whose dependencies are missing are
    reported as unavailable with a clear error rather than fabricated results.
    """

    def __init__(self, *, out_dir: Optional[Path] = None) -> None:
        self.out_dir = Path(out_dir) if out_dir else AUDITION_DIR
        self._results: list[AuditionResult] = []

    def synthesize(self, candidate: VoiceCandidate, text: str) -> Optional[tuple[bytes, int]]:
        """Return ``(wav_bytes, sample_rate_hz)`` for ``text`` spoken by ``candidate``, or None."""
        adapter = _adapter_for(candidate)
        try:
            audio, sample_rate, _fmt = adapter(candidate, text)
        except _SynthesisError:
            return None
        except Exception:  # noqa: BLE001 - never crash the audition
            return None
        if not audio:
            return None
        return audio, sample_rate

    def audition(self, candidate: VoiceCandidate) -> list[AuditionResult]:
        """Run every script on one candidate and record results."""
        results: list[AuditionResult] = []
        for category, text in AUDITION_SCRIPTS.items():
            t0 = time.perf_counter()
            synthesized = self.synthesize(candidate, text)
            latency_ms = (time.perf_counter() - t0) * 1000.0
            if synthesized is None:
                results.append(
                    AuditionResult(
                        candidate=candidate,
                        category=category,
                        text=text,
                        ok=False,
                        latency_ms=latency_ms,
                        audio_bytes=0,
                        sample_rate_hz=24000,
                        error="synthesis_unavailable",
                    )
                )
                continue
            audio, sample_rate = synthesized
            path = _audition_path(candidate, category)
            if _is_within_audition_dir(path):
                try:
                    path.write_bytes(audio)
                except OSError:
                    path = None
            else:
                path = None
            results.append(
                AuditionResult(
                    candidate=candidate,
                    category=category,
                    text=text,
                    ok=True,
                    latency_ms=latency_ms,
                    audio_bytes=len(audio),
                    sample_rate_hz=sample_rate,
                    audio_path=str(path) if path else None,
                )
            )
        self._results.extend(results)
        return results

    def benchmark(self, candidate: VoiceCandidate) -> BenchmarkResult:
        """Measure latency/RTF/memory where synthesis is available.

        Only the native ``say`` path runs without a model download; every other
        candidate returns a BenchmarkResult with unset (None) measurements and a
        note explaining what is required.
        """
        if candidate.provider.startswith("Apple macOS") and candidate.execution == "local":
            return self._benchmark_native(candidate)
        if candidate.provider == "Kyutai Pocket TTS":
            try:
                return _benchmark_pocket(candidate)
            except _SynthesisError as exc:
                return BenchmarkResult(candidate=candidate, notes=str(exc))
        return BenchmarkResult(
            candidate=candidate,
            notes=(
                "Not measured on this host: model weights not installed and "
                "downloading requires explicit consent. Run the manual audition "
                "procedure to obtain these figures."
            ),
        )

    def _benchmark_native(self, candidate: VoiceCandidate) -> BenchmarkResult:
        import os

        def _say_peak_mb(voice: str, rate: int, text: str) -> float:
            # Run `say` in a fresh child and reap it with os.wait4 to get that
            # child's real peak RSS (macOS reports bytes) -- not the Python tracer.
            with tempfile.NamedTemporaryFile(suffix=".aiff", delete=False) as wf:
                aiff = Path(wf.name)
            wf.close()
            proc = subprocess.Popen(
                ["say", "-v", voice, "-r", str(rate), "-o", str(aiff), text],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            _pid, _status, usage = os.wait4(proc.pid, 0)
            try:
                aiff.unlink()
            except OSError:
                pass
            return usage.ru_maxrss / (1024 * 1024)

        # Cold initialization = first invocation (process spawn + voice load).
        t0 = time.perf_counter()
        synthesized = self.synthesize(candidate, BENCH_PROBE)
        cold_init = time.perf_counter() - t0
        # Warm latency = repeated invocations with a warm process.
        warm_samples = []
        for _ in range(5):
            t0 = time.perf_counter()
            synthesized = self.synthesize(candidate, BENCH_PROBE)
            warm_samples.append((time.perf_counter() - t0) * 1000.0)
        warm_latency = sum(warm_samples) / len(warm_samples)
        if synthesized is None:
            return BenchmarkResult(
                candidate=candidate,
                notes=(
                    "say was not physically executed (simulated under test "
                    "iteration guard or weights unavailable); no real measurement."
                ),
            )
        audio, sample_rate = synthesized
        duration = len(audio) / sample_rate if sample_rate else 0.0
        total = cold_init  # say is single-shot; cold init dominates
        rtf = total / duration if duration else None
        # Real `say` child peak RSS (fresh child, os.wait4), not the Python tracer.
        say_rate = 200 if candidate.voice_id == "Lekha" else 220
        say_peak_mb = _say_peak_mb(candidate.voice_id, say_rate, BENCH_PROBE)
        return BenchmarkResult(
            candidate=candidate,
            cold_init_seconds=cold_init,
            warm_latency_ms=warm_latency,
            time_to_first_audio_ms=cold_init * 1000.0,
            total_generation_seconds=total,
            audio_duration_seconds=duration,
            real_time_factor=rtf,
            streaming=False,
            peak_process_memory_mb=say_peak_mb,
            disk_footprint_mb=None,
            sample_rate_hz=sample_rate or 24000,
            notes=(
                "Measured with macOS say (CoreAudio), single-threaded, M1. "
                "Peak RSS is the real `say` child process (os.wait4), not the "
                "Python tracer."
            ),
        )

    def report(self) -> str:
        """Render a human-readable markdown evaluation report."""
        lines: list[str] = ["# Phase 2 M1 Voice Audition Report", ""]
        lines.append("Generated by the isolated audition harness (no production change).")
        lines.append("")
        lines.append("## Candidates evaluated")
        for c in CANDIDATES:
            lines.append(f"- **{c.provider} — {c.voice_id}** ({c.model_id})")
            lines.append(f"  - Status: {c.status}")
            lines.append(f"  - License: {c.license} | zero-cost: {c.zero_cost}")
            lines.append(f"  - Languages: {', '.join(c.languages)} | execution: {c.execution}")
            if c.rejection_reason:
                lines.append(f"  - Rejection reason: {c.rejection_reason}")
        lines.append("")
        lines.append("## Shortlist (eligible, zero-cost)")
        for c in SHORTLIST:
            lines.append(f"- {c.provider} — {c.voice_id} ({c.model_id})")
        lines.append("")
        lines.append("## Audition artifacts")
        lines.append(f"Directory: {self.out_dir}")
        lines.append("")
        lines.append("## Benchmarks (measured, never fabricated)")
        for c in CANDIDATES:
            bm = self.benchmark(c)
            lines.append(f"- {c.voice_id}: {bm.notes or 'measured'}")
        lines.append("")
        lines.append("## English-only evaluation (Phase 2 M1 extension)")
        lines.append(
            "Friday is fully English for this release; Hindi/Hinglish/multilingual "
            "is deferred to March-April 2027 and remains extensible. "
            f"English samples/benchmarks: {english_audition_dir()}"
        )
        lines.append("")
        lines.append("English candidates researched (official docs):")
        for c in ENGLISH_CANDIDATES:
            lines.append(f"- **{c.provider} — {c.voice_id}** ({c.model_id}): {c.status}")
            lines.append(f"  - License: {c.license} | zero-cost: {c.zero_cost} | languages: {', '.join(c.languages)}")
            if c.rejection_reason:
                lines.append(f"  - Rejection: {c.rejection_reason}")
        lines.append("")
        lines.append("English shortlist (eligible, zero-cost, local, female):")
        for c in ENGLISH_SHORTLIST:
            lines.append(f"- {c.provider} — {c.voice_id}")
        if ENGLISH_COMPARATOR:
            lines.append("Comparator (prior baseline, not selected for being installed):")
            for c in ENGLISH_COMPARATOR:
                lines.append(f"- {c.provider} — {c.voice_id}")
        lines.append("")
        lines.append(
            "Run `python scripts/voice_audition_english.py` (or "
            "`run_english_audition()`) to generate samples/benchmarks under the "
            "English directory. Neural voices needing downloads/venvs are "
            "permission-gated and not benchmarked here without consent."
        )
        return "\n".join(lines)


def run_full_audition() -> list[AuditionResult]:
    """Audit every eligible candidate and return all results."""
    harness = AuditionHarness()
    all_results: list[AuditionResult] = []
    for candidate in CANDIDATES:
        all_results.extend(harness.audition(candidate))
    return all_results


# ---------------------------------------------------------------------------
# English-only evaluation extension (Phase 2 M1, current release).
#
# Friday is fully English for this release; Hindi/Hinglish/multilingual is
# deferred to March-April 2027 while remaining extensible. This block is
# additive: the Phase 1 multilingual registry (CANDIDATES/SHORTLIST/
# AUDITION_SCRIPTS) is untouched so existing behaviour and tests stay intact.
# ---------------------------------------------------------------------------


def english_audition_dir() -> Path:
    """Return the English audition directory inside the authorized workspace.

    Computed lazily so tests can redirect ``AUDITION_DIR`` via monkeypatch.
    """
    return Path(AUDITION_DIR) / "english"


# Eight comparable English-only categories. Fixture text only -- no real user
# data, no protected-folder content. Identical across every candidate so the
# auditions are directly comparable.
ENGLISH_AUDITION_SCRIPTS: dict[str, str] = {
    "friendly_conversation": (
        "Hey, good to see you. I was thinking about what we could do today "
        "and I would love your input."
    ),
    "professional_greeting": (
        "Good morning. Thank you for your time. I have reviewed the proposal "
        "and I am ready to walk you through the next steps."
    ),
    "emotional_expression": (
        "That is wonderful news -- I am truly delighted, and I hope you feel "
        "as proud as you should. Take a moment to enjoy it."
    ),
    "technical_explanation": (
        "Vector databases store embeddings so a system can find similar items "
        "quickly, which is why semantic search can return relevant results "
        "even when the wording differs."
    ),
    "task_completion": (
        "All done. I have filed the request, confirmed the details, and sent "
        "you a summary you can review whenever it is convenient."
    ),
    "security_warning": (
        "Important: this request will share your files with an external "
        "service. Please confirm you are comfortable before I proceed."
    ),
    "long_conversational_response": (
        "Thank you for laying out the problem so clearly. My understanding is "
        "that you want the weekly report to arrive earlier, with fewer manual "
        "steps, and without losing the detail your team relies on. I would "
        "start by automating the data collection, then add a concise summary, "
        "and finally keep the full report available for anyone who wants it. "
        "If that order works for you, I can begin with the collection step "
        "and check in before we move on."
    ),
    "natural_pause_question": (
        "I can take care of that. Before I do -- do you want me to use the "
        "default settings, or would you prefer to adjust them first?"
    ),
}

# English-focused candidates researched from current official documentation.
# Statuses: eligible / rejected / consent_required. Unset benchmark values mean
# the candidate could not be synthesized on this host without a download or
# explicit consent -- never fabricated.
ENGLISH_CANDIDATES: tuple[VoiceCandidate, ...] = (
    VoiceCandidate(
        provider="Apple macOS (native say / CoreAudio)",
        model_id="builtin",
        voice_id="Karen",
        gender="female",
        execution="local",
        license="Proprietary (bundled with macOS)",
        zero_cost=True,
        languages=("en",),
        m1_suitable=True,
        docs_url="https://support.apple.com/guide/mac-help/add-or-change-the-system-voice-mh28046/mac",
        status="eligible",
        notes="Built-in Australian English female voice; no download; native M1.",
    ),
    VoiceCandidate(
        provider="Apple macOS (native say / CoreAudio)",
        model_id="builtin",
        voice_id="Moira",
        gender="female",
        execution="local",
        license="Proprietary (bundled with macOS)",
        zero_cost=True,
        languages=("en",),
        m1_suitable=True,
        docs_url="https://support.apple.com/guide/mac-help/add-or-change-the-system-voice-mh28046/mac",
        status="eligible",
        notes="Built-in Irish English female voice; no download; native M1.",
    ),
    VoiceCandidate(
        provider="Apple macOS (native say / CoreAudio)",
        model_id="builtin",
        voice_id="Tessa",
        gender="female",
        execution="local",
        license="Proprietary (bundled with macOS)",
        zero_cost=True,
        languages=("en",),
        m1_suitable=True,
        docs_url="https://support.apple.com/guide/mac-help/add-or-change-the-system-voice-mh28046/mac",
        status="eligible",
        notes="Built-in South African English female voice; no download; native M1.",
    ),
    VoiceCandidate(
        provider="Apple macOS (native say / CoreAudio)",
        model_id="builtin",
        voice_id="Kathy",
        gender="female",
        execution="local",
        license="Proprietary (bundled with macOS)",
        zero_cost=True,
        languages=("en",),
        m1_suitable=True,
        docs_url="https://support.apple.com/guide/mac-help/add-or-change-the-system-voice-mh28046/mac",
        status="eligible",
        notes="Built-in US English female voice; no download; native M1.",
    ),
    VoiceCandidate(
        provider="Apple macOS (native say / CoreAudio)",
        model_id="builtin",
        voice_id="Samantha",
        gender="female",
        execution="local",
        license="Proprietary (bundled with macOS)",
        zero_cost=True,
        languages=("en",),
        m1_suitable=True,
        docs_url="https://support.apple.com/guide/mac-help/add-or-change-the-system-voice-mh28046/mac",
        status="eligible",
        notes=(
            "Built-in US English female voice and the prior Phase 1 baseline. "
            "Included as a comparator only -- not selected merely because it "
            "is pre-installed."
        ),
    ),
    VoiceCandidate(
        provider="Kyutai Pocket TTS",
        model_id="english (english_2026-10, 18.2M params)",
        voice_id="alba",
        gender="female",
        execution="local",
        license="MIT (code); built-in voice embedding (no cloning)",
        zero_cost=True,
        languages=("en",),
        m1_suitable=True,
        docs_url="https://github.com/kyutai-labs/pocket-tts",
        status="eligible",
        notes=(
            "100M-param CPU neural TTS (18.2M English model), standalone macOS "
            "arm64 binary (no Python/PyTorch, no system-wide change), streaming, "
            "~200ms first-chunk. Built-in female voice 'alba' (precomputed "
            "embedding, no cloning). ~228 MB model + 7.3 MB binary. Requires "
            "the standalone binary present (FRIDAY_POCKET_BIN); weights are "
            "never downloaded automatically."
        ),
    ),
    VoiceCandidate(
        provider="OHF-Voice Piper",
        model_id="en_US-ljspeech-medium",
        voice_id="ljspeech",
        gender="female",
        execution="local",
        license="GPL-3.0 (code); ljspeech voice public domain",
        zero_cost=True,
        languages=("en",),
        m1_suitable=True,
        docs_url="https://github.com/OHF-Voice/piper1-gpl",
        status="eligible",
        notes=(
            "Fast local neural TTS (cp39-abi3 macOS arm64 wheel, bundles "
            "onnxruntime, no torch). Public-domain female voice (ljspeech). "
            "Engine is GPL-3.0 (licensing review before distribution). Not "
            "installed here; needs a project-local venv plus ~100 MB download "
            "(permission-gated). Not benchmarked without consent."
        ),
    ),
    VoiceCandidate(
        provider="KittenML",
        model_id="KittenML/kitten-tts-2-mini",
        voice_id="female-en (kitten-tts-2-mini)",
        gender="female",
        execution="local",
        license="Apache-2.0 (models and code)",
        zero_cost=True,
        languages=("en",),
        m1_suitable=True,
        docs_url="https://huggingface.co/KittenML/kitten-tts-2-mini",
        status="eligible",
        notes=(
            "82M ONNX int8 (~83 MB) CPU neural TTS, 16 languages, no PyTorch "
            "on the ONNX backend. Apache-2.0. Not installed here; needs "
            "onnxruntime plus a model download (permission-gated). Not "
            "benchmarked without consent."
        ),
    ),
    VoiceCandidate(
        provider="hexgrad",
        model_id="hexgrad/Kokoro-82M",
        voice_id="female-en (Kokoro-82M)",
        gender="female",
        execution="local",
        license="Apache-2.0",
        zero_cost=True,
        languages=("en",),
        m1_suitable=True,
        docs_url="https://huggingface.co/hexgrad/Kokoro-82M",
        status="eligible",
        notes=(
            "82M Apache-2.0 TTS, 54 voices, CPU-friendly; the required English "
            "comparison baseline. Needs onnxruntime or PyTorch plus weights "
            "(not installed here; permission-gated). Not benchmarked without "
            "consent."
        ),
    ),
    VoiceCandidate(
        provider="Resemble AI",
        model_id="chatterbox-turbo / chatterbox-nano (English)",
        voice_id="clone-required",
        gender="female",
        execution="local",
        license="MIT (archived, retired)",
        zero_cost=True,
        languages=("en",),
        m1_suitable=False,
        docs_url="https://github.com/resemble-ai/chatterbox",
        status="rejected",
        rejection_reason=(
            "Retired research as of August 2026 (no maintenance/updates). All "
            "English variants are zero-shot voice cloning (need an authorized "
            "reference clip) -- unauthorized-cloning risk. Heavy PyTorch "
            "deps. Not suitable for a maintained default assistant voice."
        ),
    ),
)

# Shortlist: 3-5 eligible, zero-cost, local, English female voices that can be
# benchmarked on this host. Samantha is deliberately NOT in the shortlist (the
# prior baseline is benchmarked separately as a comparator, not selected for
# being pre-installed).
ENGLISH_SHORTLIST: tuple[VoiceCandidate, ...] = tuple(
    c for c in ENGLISH_CANDIDATES if c.voice_id in {"Karen", "Moira", "Tessa", "Kathy", "alba"}
)

# Prior baseline, benchmarked as a comparator only (not shortlisted/selected).
ENGLISH_COMPARATOR: tuple[VoiceCandidate, ...] = tuple(
    c for c in ENGLISH_CANDIDATES if c.voice_id == "Samantha"
)


def _english_audition_path(candidate: VoiceCandidate, category: str, out_dir: Path) -> Path:
    """Filesystem-safe English audition path strictly inside ``out_dir``."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    safe_cat = "".join(ch if ch.isalnum() or ch == "_" else "_" for ch in category)
    return out_dir / f"{_safe_name(candidate)}_{safe_cat}.wav"


def _is_within_english_dir(path: Path, out_dir: Path) -> bool:
    """Fail-closed containment check against the English output directory."""
    try:
        resolved = Path(path).resolve(strict=False)
        base = Path(out_dir).resolve(strict=False)
    except (OSError, RuntimeError):
        return False
    return resolved == base or base in resolved.parents


def _dir_size_mb(path: Optional[Path]) -> Optional[float]:
    """Best-effort directory size in MiB (de-dupes symlink targets)."""
    if path is None:
        return None
    total = 0
    seen: set[str] = set()
    try:
        for root, _dirs, files in os.walk(path):
            for name in files:
                real = os.path.realpath(Path(root) / name)
                if real in seen:
                    continue
                seen.add(real)
                try:
                    total += os.path.getsize(real)
                except OSError:
                    pass
    except OSError:
        return None
    return total / (1024 * 1024)


def _benchmark_pocket(candidate: VoiceCandidate) -> BenchmarkResult:
    """Measure Pocket TTS end-to-end latency/RTF/RSS/disk (never fabricated)."""
    import resource

    bin_path, voice, lang, model_dir, disk_mb = _pocket_config()
    times: list[float] = []
    durations: list[float] = []
    for _ in range(6):
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as wf:
            out = Path(wf.name)
        t0 = time.perf_counter()
        try:
            subprocess.run(
                [
                    bin_path, "generate", "--text", BENCH_PROBE, "--language", lang,
                    "--voice", voice, "--output-path", str(out), "-q",
                ],
                check=True, capture_output=True, timeout=120,
            )
            times.append(time.perf_counter() - t0)
            import wave

            with wave.open(str(out), "rb") as w:
                durations.append(w.getnframes() / w.getframerate())
        finally:
            try:
                out.unlink()
            except OSError:
                pass
    cold = times[0]
    warm = sum(times[1:]) / len(times[1:])
    duration = sum(durations) / len(durations) if durations else 0.0
    rtf = warm / duration if duration else None
    rss_bytes = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss  # macOS: bytes
    peak_mb = rss_bytes / (1024 * 1024)
    disk = disk_mb if disk_mb is not None else _dir_size_mb(model_dir)
    return BenchmarkResult(
        candidate=candidate,
        cold_init_seconds=cold,
        warm_latency_ms=warm * 1000.0,
        time_to_first_audio_ms=cold * 1000.0,
        total_generation_seconds=warm,
        audio_duration_seconds=duration,
        real_time_factor=rtf,
        streaming=True,
        peak_process_memory_mb=peak_mb,
        disk_footprint_mb=disk,
        sample_rate_hz=24000,
        notes=(
            "Kyutai Pocket TTS, CPU, standalone macOS arm64 binary. Streaming "
            "via serve/API; CLI generates full files. Weights not auto-downloaded."
        ),
    )


def _english_summary_markdown(
    results: list[AuditionResult],
    benchmarks: dict[str, BenchmarkResult],
    out_dir: Path,
) -> str:
    lines = [
        "# English-only audition summary (Phase 2 M1 extension)",
        "",
        f"Directory: {out_dir}",
        "",
        "## Measured benchmarks (never fabricated)",
        "",
        "| Voice | Role | Provider | Cold (s) | Warm (ms) | TTFA (ms) | RTF | Peak RSS (MB) | Disk (MB) | Streaming |",
        "|---|---|---|---|---|---:|---:|---:|---:|---|---|",
    ]

    def cell(value: Optional[float], nd: int = 3) -> str:
        return "—" if value is None else f"{value:.{nd}f}"

    for label, group in (("shortlist", ENGLISH_SHORTLIST), ("comparator", ENGLISH_COMPARATOR)):
        for c in group:
            bm = benchmarks.get(c.voice_id)
            if bm is None:
                continue
            lines.append(
                f"| {c.voice_id} | {label} | {c.provider} | {cell(bm.cold_init_seconds)} | "
                f"{cell(bm.warm_latency_ms, 1)} | {cell(bm.time_to_first_audio_ms, 1)} | "
                f"{cell(bm.real_time_factor)} | {cell(bm.peak_process_memory_mb, 1)} | "
                f"{cell(bm.disk_footprint_mb, 1)} | {bm.streaming} |"
            )
    ok = sum(1 for r in results if r.ok)
    lines += ["", "## Audition artifacts", "", f"Successful samples: {ok} / {len(results)}", f"Directory: {out_dir}"]
    return "\n".join(lines)


def _write_pcm_wav(
    path: Path, frames: bytes, sample_rate: int, sampwidth: int = 2, channels: int = 1
) -> None:
    """Write raw little-endian PCM frames as a valid RIFF/WAVE file (atomic)."""
    import wave

    path = Path(path)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with wave.open(str(tmp), "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(sampwidth)
        w.setframerate(sample_rate)
        w.writeframes(frames)
    os.replace(tmp, path)


def run_english_audition(
    candidates: Optional[tuple[VoiceCandidate, ...]] = None,
    scripts: Optional[dict[str, str]] = None,
    out_dir: Optional[Path] = None,
    with_benchmark: bool = True,
) -> tuple[list[AuditionResult], dict[str, BenchmarkResult], str]:
    """Generate English-only auditions and benchmarks for the shortlist.

    Writes samples under ``AUDITION_DIR/english/`` by default. Candidates whose
    dependencies are absent are recorded as unavailable (no fabricated audio).
    Returns ``(results, benchmarks, summary_markdown)``.
    """
    candidates = tuple(candidates or ENGLISH_SHORTLIST + ENGLISH_COMPARATOR)
    scripts = scripts or ENGLISH_AUDITION_SCRIPTS
    out_dir = Path(out_dir) if out_dir else english_audition_dir()
    out_dir.mkdir(parents=True, exist_ok=True)
    harness = AuditionHarness(out_dir=out_dir)
    results: list[AuditionResult] = []
    for c in candidates:
        for category, text in scripts.items():
            t0 = time.perf_counter()
            audio = harness.synthesize(c, text)
            latency_ms = (time.perf_counter() - t0) * 1000.0
            if audio is None:
                results.append(
                    AuditionResult(
                        candidate=c, category=category, text=text, ok=False,
                        latency_ms=latency_ms, audio_bytes=0,
                        sample_rate_hz=24000, error="synthesis_unavailable",
                    )
                )
                continue
            frames, sample_rate = audio
            path = _english_audition_path(c, category, out_dir)
            if _is_within_english_dir(path, out_dir):
                try:
                    _write_pcm_wav(path, frames, sample_rate)
                except OSError:
                    path = None
            else:
                path = None
            results.append(
                AuditionResult(
                    candidate=c, category=category, text=text, ok=True,
                    latency_ms=latency_ms, audio_bytes=len(frames),
                    sample_rate_hz=sample_rate, audio_path=str(path) if path else None,
                )
            )
    benchmarks: dict[str, BenchmarkResult] = {}
    if with_benchmark:
        for c in dict.fromkeys(r.candidate for r in results):
            try:
                benchmarks[c.voice_id] = harness.benchmark(c)
            except Exception:  # noqa: BLE001 - never crash the audition
                benchmarks[c.voice_id] = BenchmarkResult(
                    candidate=c, notes="benchmark failed to run"
                )
    summary = _english_summary_markdown(results, benchmarks, out_dir)
    try:
        (out_dir / "english_benchmark_summary.md").write_text(summary)
    except OSError:
        pass
    return results, benchmarks, summary
