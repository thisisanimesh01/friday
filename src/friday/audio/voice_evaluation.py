"""Standardized English female voice candidate evaluation harness for FRIDAY v1.0."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable

ORIGINAL_MARVEL_FRIDAY_AUTHORIZED = False


@dataclass(frozen=True)
class VoiceCandidate:
    """Metadata for an English female voice candidate."""

    provider: str
    voice_id: str
    execution: str  # local | api
    streaming: bool
    m1_8gb_suitable: bool
    requires_paid_auth: bool
    notes: str


VOICE_CANDIDATES: tuple[VoiceCandidate, ...] = (
    VoiceCandidate(
        "kokoro",
        "af_heart",
        "local",
        True,
        True,
        False,
        "Existing local ONNX English female voice; low memory footprint on M1 8GB.",
    ),
    VoiceCandidate(
        "gemini_tts",
        "Kore",
        "api",
        True,
        True,
        False,
        "Gemini API native audio/TTS candidate using existing GEMINI_API.",
    ),
    VoiceCandidate(
        "elevenlabs",
        "voice_design_female_en",
        "api",
        True,
        True,
        True,
        "High naturalness & Voice Design; requires paid subscription for production.",
    ),
    VoiceCandidate(
        "qwen3_tts",
        "qwen3_female_en",
        "local",
        True,
        False,
        False,
        "Expressive voice design; heavier concurrent RAM alongside Ollama on 8GB M1.",
    ),
    VoiceCandidate(
        "chatterbox",
        "chatterbox_female_en",
        "local",
        False,
        False,
        False,
        "Expressive local synthesis; higher latency/memory on 8GB M1.",
    ),
)

EVALUATION_SCRIPT: dict[str, str] = {
    "startup": "Systems online, Boss. All core modules are ready.",
    "greeting": "Good morning, Sir. How can I assist you today?",
    "casual": "I checked the schedule; your afternoon looks clear after 3:30 PM.",
    "task_confirmation": "Done, Boss. The backup completed in 1.4 seconds.",
    "technical": "HTTP/2 multiplexing reduces TCP handshake overhead across concurrent API calls.",
    "warning": "Heads up, Sir: disk usage on the primary volume reached 88 percent.",
    "empathy": "That sounds like a long day, Boss. Take a breather and we will pick this up.",
    "humour": "I would make a joke about UDP, but you might not get it.",
    "urgent": "Alert: the CI pipeline reported a timeout on the staging endpoint.",
    "farewell": "Signing off for now, Sir. Call me whenever you need me.",
}


@dataclass(frozen=True)
class EvaluationResult:
    """Result of evaluating one prompt on a voice candidate (no auto-playback)."""

    provider: str
    voice_id: str
    category: str
    ok: bool
    latency_ms: float
    audio_bytes: int
    error: str = ""


class VoiceEvaluationHarness:
    """Isolated, provider-independent voice evaluation harness."""

    def __init__(self, synthesizer: Callable[[VoiceCandidate, str], bytes]) -> None:
        self._synthesizer = synthesizer

    def evaluate_candidate(self, candidate: VoiceCandidate) -> list[EvaluationResult]:
        if candidate.provider == "sarvam":
            return [
                EvaluationResult(
                    candidate.provider,
                    candidate.voice_id,
                    cat,
                    False,
                    0.0,
                    0,
                    "sarvam_retired",
                )
                for cat in EVALUATION_SCRIPT
            ]
        results: list[EvaluationResult] = []
        for category, text in EVALUATION_SCRIPT.items():
            t0 = time.perf_counter()
            try:
                audio = self._synthesizer(candidate, text)
                latency_ms = (time.perf_counter() - t0) * 1000.0
                if not audio:
                    results.append(
                        EvaluationResult(
                            candidate.provider, candidate.voice_id, category, False, latency_ms, 0, "empty_audio"
                        )
                    )
                else:
                    results.append(
                        EvaluationResult(
                            candidate.provider, candidate.voice_id, category, True, latency_ms, len(audio)
                        )
                    )
            except Exception as exc:
                latency_ms = (time.perf_counter() - t0) * 1000.0
                results.append(
                    EvaluationResult(
                        candidate.provider, candidate.voice_id, category, False, latency_ms, 0, type(exc).__name__
                    )
                )
        return results
