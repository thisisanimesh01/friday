"""FRIDAY Phase 4.3 — Experimental voice-candidate registry (disabled by default).

This module is intentionally lightweight and side-effect free: it only *describes*
candidate TTS models and produces experimental :class:`VoiceProfile` objects. It
never imports a heavy backend, downloads weights, or touches a real audio device.

All candidates are **experimental and disabled by default** (``enabled=False``).
They are never selected by :class:`~friday.audio.voice_router.VoiceRouter` unless
explicitly enabled and validated, and the honest text fallback is always preserved.
The approved production voices (Kokoro/Hinata ``en-us`` @ 1.14x, ``hf_beta`` Hindi)
are untouched.

Real evaluation/audition happens only through the isolated scripts
``scripts/phase_4_3_eval.py`` / ``scripts/phase_4_3_audition.py`` in a separate
virtual environment, with synthetic text and no playback.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from friday.audio.voice_profile import VoiceProfile


@dataclass(frozen=True)
class CandidateInfo:
    """Verified metadata for an experimental TTS candidate."""

    candidate_id: str
    display_name: str
    repo: str
    license: str
    params: str
    sample_rate: int
    languages: tuple[str, ...]
    code_switch: bool
    requirements: str
    notes: str
    enabled: bool = False  # experimental: disabled by default
    gated: bool = False

    def to_voice_profile(self) -> VoiceProfile:
        """Return an experimental (non-custom) profile; never auto-selected."""
        return VoiceProfile(
            profile_id=self.candidate_id,
            display_name=self.display_name,
            engine="neural",
            primary_voice=self.candidate_id,
            hindi_voice=self.candidate_id,
            speech_rate=200,
            supported_languages=list(self.languages),
            description=self.notes,
            target_style="calm",
            is_custom=False,
        )


# Verified from official Hugging Face model cards on 2026-12-07. All weights are
# CC-BY-4.0; runtimes are MIT. Jugnu is gated (HF terms + Kyutai codec account).
CANDIDATE_REGISTRY: dict[str, CandidateInfo] = {
    "kokoro-hi-baseline": CandidateInfo(
        candidate_id="kokoro-hi-baseline",
        display_name="Kokoro hf_beta (approved Hindi baseline)",
        repo="https://huggingface.co/hexgrad/Kokoro-82M",
        license="Apache-2.0",
        params="82M",
        sample_rate=24000,
        languages=("hi", "en"),
        code_switch=False,
        requirements="kokoro-onnx + onnxruntime (already in FRIDAY)",
        notes="Current approved Hindi voice; production baseline for comparison.",
        enabled=False,
    ),
    "indus-pocket-tts": CandidateInfo(
        candidate_id="indus-pocket-tts",
        display_name="Indus Pocket TTS (Inaya)",
        repo="https://huggingface.co/Indus-Labs/indus-pocket-tts",
        license="CC-BY-4.0 (weights); MIT (scripts/runtime)",
        params="110M",
        sample_rate=24000,
        languages=("hi", "hinglish"),
        code_switch=True,
        requirements="CPU PyTorch + pocket-tts (pinned commit) + huggingface_hub",
        notes="Hinglish customer-service voice; one female voice; cloning disabled; Roman Hindi read as English.",
        enabled=False,
    ),
    "saryps-pocket-tts-hindi": CandidateInfo(
        candidate_id="saryps-pocket-tts-hindi",
        display_name="Saryps Pocket TTS Hindi",
        repo="https://huggingface.co/saryps-labs/pocket-tts-hindi",
        license="CC-BY-4.0 (weights); MIT (runtime)",
        params="109.5M",
        sample_rate=24000,
        languages=("hi",),
        code_switch=False,
        requirements="pocket-tts + reference WAV (or native ONNX build)",
        notes="Hindi only; code-switch not systematically tested; punctuation absent; needs a consented reference clip.",
        enabled=False,
    ),
    "jugnu-pocket-tts": CandidateInfo(
        candidate_id="jugnu-pocket-tts",
        display_name="Jugnu Pocket TTS (Lite/Base)",
        repo="https://huggingface.co/altslate/jugnu-pocket-tts",
        license="CC-BY-4.0 (weights); MIT (code)",
        params="89M (Lite) / 165M (Base)",
        sample_rate=24000,
        languages=("hi", "en", "hinglish"),
        code_switch=True,
        requirements="HF account + accepted terms + Kyutai Mimi codec (own account) + PyTorch",
        notes="Hindi/English/Hinglish code-switch + cloning; research preview; gated access.",
        enabled=False,
        gated=True,
    ),
    "libra-tts": CandidateInfo(
        candidate_id="libra-tts",
        display_name="Libra-TTS (Nina, 0.3B)",
        repo="https://huggingface.co/Ekam/Libra-TTS",
        license="Apache-2.0",
        params="0.3B (+114M codec)",
        sample_rate=24000,
        languages=("hi", "en", "hinglish"),
        code_switch=True,
        requirements="mlx (Apple Silicon) — project-local .local/venv-libra",
        notes="16 languages incl Hindi; 8 voices (4 female) + 12 styles; MLX ~1GB; no cloning; Apache-2.0.",
        enabled=False,
    ),
}


def get_candidate(candidate_id: str) -> CandidateInfo:
    """Return a candidate by id (raises ``KeyError`` if unknown)."""
    return CANDIDATE_REGISTRY[candidate_id]


def list_candidates() -> list[CandidateInfo]:
    """Return all known candidates (all disabled by default)."""
    return list(CANDIDATE_REGISTRY.values())


def enabled_candidates() -> list[CandidateInfo]:
    """Return only explicitly enabled candidates (empty by default)."""
    return [c for c in CANDIDATE_REGISTRY.values() if c.enabled]


def experimental_voice_profile(candidate_id: str) -> Optional[VoiceProfile]:
    """Return an experimental profile for a candidate, or ``None`` if unknown."""
    info = CANDIDATE_REGISTRY.get(candidate_id)
    return info.to_voice_profile() if info else None
