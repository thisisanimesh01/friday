"""FRIDAY Phase 4.3 — Voice candidate registry & audition-prep tests.

Non-disruptive: no model loading, no audio device, no downloads.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

from friday.audio.candidates import (
    CANDIDATE_REGISTRY,
    enabled_candidates,
    experimental_voice_profile,
    get_candidate,
)
from friday.audio.voice_profile import VoiceProfile, VoiceRegistry
from friday.audio.voice_router import ResponseLanguage, RoutingMode, VoiceRouter


def test_all_candidates_disabled_by_default():
    assert CANDIDATE_REGISTRY, "registry must not be empty"
    assert all(not c.enabled for c in CANDIDATE_REGISTRY.values())
    assert enabled_candidates() == []


def test_required_candidates_present_with_verified_metadata():
    for cid in ("kokoro-hi-baseline", "indus-pocket-tts", "saryps-pocket-tts-hindi", "jugnu-pocket-tts"):
        info = get_candidate(cid)
        assert info.repo.startswith("https://huggingface.co/")
        assert "CC-BY-4.0" in info.license or "Apache-2.0" in info.license
        assert info.sample_rate == 24000
        assert info.params
    # Jugnu is gated (safe-execution blocker for unattended download).
    assert get_candidate("jugnu-pocket-tts").gated is True
    # Indus supports code-switching; Saryps is Hindi-only.
    assert get_candidate("indus-pocket-tts").code_switch is True
    assert get_candidate("saryps-pocket-tts-hindi").code_switch is False


def test_experimental_voice_profile_is_valid_and_not_custom():
    profile = experimental_voice_profile("indus-pocket-tts")
    assert isinstance(profile, VoiceProfile)
    assert profile.is_custom is False
    assert profile.profile_id == "indus-pocket-tts"
    assert "hinglish" in profile.supported_languages
    assert experimental_voice_profile("does-not-exist") is None


def test_disabled_candidates_never_selected_by_router():
    # Even if a language map points at a candidate, disabled/unusable candidates
    # must not enter synthesis (honest fallback preserved).
    router = VoiceRouter(registry=VoiceRegistry(), check_backend=False)
    d = router.route("Main market gaya aur shopping ki.")
    assert d.mode is RoutingMode.TEXT_FALLBACK
    # The default English/Hindi routing is unchanged.
    assert router.route("Hello there.").mode is RoutingMode.NEURAL
    assert router.route("नमस्ते, मैं फ्राइडे हूँ।").language is ResponseLanguage.HINDI_DEVANAGARI


def test_candidate_profile_registry_compatible():
    # A candidate profile can be registered but stays non-custom and valid.
    registry = VoiceRegistry()
    registry.register(experimental_voice_profile("saryps-pocket-tts-hindi"))
    assert registry.get_profile("saryps-pocket-tts-hindi").is_custom is False
    assert registry.is_usable("saryps-pocket-tts-hindi") is True


def test_audition_dataset_has_all_categories():
    spec = importlib.util.spec_from_file_location(
        "phase_4_3_audition",
        Path(__file__).resolve().parents[1] / "scripts" / "phase_4_3_audition.py",
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    names = [name for name, _ in module.AUDITION_TEXTS]
    assert len(module.AUDITION_TEXTS) == 8
    joined = " ".join(names)
    for token in (
        "natural_english",
        "devanagari_hindi",
        "roman_hindi",
        "everyday_hinglish",
        "technical_hinglish",
        "gentle_emotional",
        "professional_assistant",
        "longer_conversational",
    ):
        assert token in joined
    # Every text is non-empty synthetic content.
    assert all(text.strip() for _, text in module.AUDITION_TEXTS)


def test_candidate_module_imports_no_heavy_backends():
    # The registry module must stay lightweight (no torch/pocket_tts import).
    import friday.audio.candidates as candidates

    source = Path(candidates.__file__).read_text(encoding="utf-8")
    assert "import torch" not in source
    assert "pocket_tts" not in source
