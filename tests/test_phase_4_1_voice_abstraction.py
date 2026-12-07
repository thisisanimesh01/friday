"""Phase 4.1 — Voice Abstraction Hardening tests.

Non-disruptive: no real audio, no model loading, no protected directories.
All asset paths are synthetic files under a temporary authorized voices dir.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from friday.audio.voice_profile import (
    KNOWN_BACKENDS,
    KNOWN_LANGUAGES,
    VoiceProfile,
    VoiceProfileError,
    VoiceProfileValidationError,
    VoiceProfileValidator,
    VoiceRegistry,
    VoiceRollbackError,
    backend_available,
    default_voices_dir,
)


def _voices_dir(tmp_path: Path) -> Path:
    base = tmp_path / "voices"
    base.mkdir(parents=True, exist_ok=True)
    return base


def _custom_profile(base: Path, **overrides) -> VoiceProfile:
    embedding = base / "friend_embedding.npy"
    embedding.write_bytes(b"\x00\x01")
    kwargs = dict(
        profile_id="friend-human",
        display_name="Friend (Human Multilingual)",
        engine="neural",
        primary_voice="friend-human",
        hindi_voice="friend-human",
        speech_rate=200,
        supported_languages=["en", "hi", "hinglish"],
        embedding_path=str(embedding),
        is_custom=True,
        consent_reference="consent/friend-2026-12-07",
        rollback_to="hinata",
    )
    kwargs.update(overrides)
    return VoiceProfile(**kwargs)


# --- backward compatibility & unchanged defaults ---------------------------------


def test_default_profiles_unchanged():
    registry = VoiceRegistry()
    hinata = registry.get_profile("hinata")
    assert hinata.speech_rate == 200
    assert round(hinata.speech_rate / 175.0, 2) == 1.14
    assert hinata.primary_voice == "hinata"
    assert hinata.target_style == "gentle"
    assert "Lekha" in hinata.hindi_voice
    assert "Samantha" in hinata.fallback_voice
    assert hinata.resolved_backend == "neural"

    gentle = registry.get_profile("friday-gentle")
    assert gentle.primary_voice == "hinata"

    standard = registry.get_profile("friday-standard")
    assert standard.speech_rate == 185
    assert standard.resolved_backend == "native"


def test_extended_fields_default_to_neutral_values():
    hinata = VoiceRegistry().get_profile("hinata")
    assert hinata.backend is None
    assert hinata.model_weights_path is None
    assert hinata.embedding_path is None
    assert hinata.pronunciation is None
    assert hinata.expressiveness is None
    assert hinata.consent_reference is None
    assert hinata.rollback_to is None
    assert hinata.is_custom is False
    assert hinata.profile_version == "1.0"


def test_backward_compatible_construction():
    # Original positional/keyword construction must still work unchanged.
    profile = VoiceProfile(
        profile_id="legacy",
        display_name="Legacy",
        engine="native",
        primary_voice="Samantha",
        hindi_voice="Lekha",
        speech_rate=185,
    )
    assert profile.resolved_backend == "native"
    assert profile.is_custom is False
    assert profile.supports_language("en") is True


def test_registry_default_active_is_none():
    # No activation happens implicitly; get_profile() behaviour is unchanged.
    assert VoiceRegistry().active_profile_id is None


def test_get_profile_default_is_hinata(monkeypatch):
    monkeypatch.delenv("TTS_VOICE_PROFILE", raising=False)
    assert VoiceRegistry().get_profile().profile_id == "hinata"


# --- validation: valid / invalid configuration -----------------------------------


def test_validator_accepts_default_profile(tmp_path):
    result = VoiceProfileValidator(base_dir=_voices_dir(tmp_path), check_backend=False).validate(
        VoiceRegistry().get_profile("hinata")
    )
    assert result.is_valid, result.errors


def test_invalid_backend(tmp_path):
    profile = VoiceRegistry().get_profile("hinata")
    bad = VoiceProfile(
        **{**profile.__dict__, "engine": "espeak-ng"}
    )
    result = VoiceProfileValidator(base_dir=_voices_dir(tmp_path), check_backend=False).validate(bad)
    assert not result.is_valid
    assert any("unknown backend" in e for e in result.errors)


def test_no_supported_languages(tmp_path):
    profile = VoiceProfile(
        profile_id="x", display_name="X", engine="native", primary_voice="Samantha",
        hindi_voice="Lekha", speech_rate=185, supported_languages=[],
    )
    result = VoiceProfileValidator(base_dir=_voices_dir(tmp_path), check_backend=False).validate(profile)
    assert not result.is_valid
    assert any("no supported languages" in e for e in result.errors)


def test_unsupported_language(tmp_path):
    profile = VoiceProfile(
        profile_id="x", display_name="X", engine="native", primary_voice="Samantha",
        hindi_voice="Lekha", speech_rate=185, supported_languages=["en", "fr"],
    )
    result = VoiceProfileValidator(base_dir=_voices_dir(tmp_path), check_backend=False).validate(profile)
    assert not result.is_valid
    assert any("unsupported language 'fr'" in e for e in result.errors)


def test_nonpositive_speed(tmp_path):
    profile = VoiceProfile(
        profile_id="x", display_name="X", engine="native", primary_voice="Samantha",
        hindi_voice="Lekha", speech_rate=0,
    )
    result = VoiceProfileValidator(base_dir=_voices_dir(tmp_path), check_backend=False).validate(profile)
    assert not result.is_valid
    assert any("speech_rate must be positive" in e for e in result.errors)


# --- validation: assets, path escape, consent ------------------------------------


def test_missing_asset_is_warning_not_error(tmp_path):
    base = _voices_dir(tmp_path)
    profile = _custom_profile(base, embedding_path=str(base / "does_not_exist.npy"))
    result = VoiceProfileValidator(base_dir=base, check_backend=False).validate(profile)
    assert result.is_valid, result.errors
    assert any("not found" in w for w in result.warnings)


def test_absolute_path_escape_is_error(tmp_path):
    base = _voices_dir(tmp_path)
    profile = _custom_profile(base, embedding_path="/etc/passwd")
    result = VoiceProfileValidator(base_dir=base, check_backend=False).validate(profile)
    assert not result.is_valid
    assert any("escapes the authorized voices directory" in e for e in result.errors)


def test_relative_parent_traversal_is_error(tmp_path):
    base = _voices_dir(tmp_path)
    profile = _custom_profile(base, embedding_path="../outside.npy")
    result = VoiceProfileValidator(base_dir=base, check_backend=False).validate(profile)
    assert not result.is_valid
    assert any("escapes" in e for e in result.errors)


def test_custom_voice_requires_consent(tmp_path):
    base = _voices_dir(tmp_path)
    profile = _custom_profile(base, consent_reference=None)
    result = VoiceProfileValidator(base_dir=base, check_backend=False).validate(profile)
    assert not result.is_valid
    assert any("consent_reference" in e for e in result.errors)


def test_multilingual_custom_human_profile_valid(tmp_path):
    base = _voices_dir(tmp_path)
    profile = _custom_profile(base)
    result = VoiceProfileValidator(base_dir=base, check_backend=False).validate(profile)
    assert result.is_valid, result.errors
    assert profile.supports_language("en")
    assert profile.supports_language("hi")
    assert profile.supports_language("hinglish")
    assert not profile.supports_language("ja")


def test_register_validate_raises_on_invalid(tmp_path):
    registry = VoiceRegistry()
    bad = VoiceProfile(
        profile_id="bad", display_name="Bad", engine="does-not-exist",
        primary_voice="x", hindi_voice="y", speech_rate=200,
    )
    with pytest.raises(VoiceProfileValidationError):
        registry.register(bad, validate=True)
    # Default path (no validation) preserves previous behaviour.
    registry.register(bad)
    assert registry.get_profile("bad").profile_id == "bad"


# --- backend capability probe ----------------------------------------------------


def test_backend_available_unknown_is_false():
    assert backend_available("nope") is False


def test_backend_available_matches_host(monkeypatch):
    monkeypatch.setattr("friday.audio.voice_profile.shutil.which", lambda _name: "/usr/bin/say")
    assert backend_available("native") is True
    monkeypatch.setattr("friday.audio.voice_profile.shutil.which", lambda _name: None)
    assert backend_available("native") is False


def test_known_sets_are_populated():
    assert "neural" in KNOWN_BACKENDS and "native" in KNOWN_BACKENDS
    assert {"en", "hi", "hinglish"} <= KNOWN_LANGUAGES


# --- activation & rollback -------------------------------------------------------


def test_rollback_restores_previous_profile():
    registry = VoiceRegistry()
    registry.activate("hinata")
    registry.activate("friday-standard")
    assert registry.active_profile_id == "friday-standard"
    reverted = registry.rollback()
    assert reverted.profile_id == "hinata"
    assert registry.active_profile_id == "hinata"


def test_rollback_fails_closed_without_history():
    registry = VoiceRegistry()
    with pytest.raises(VoiceRollbackError):
        registry.rollback()


def test_activate_unknown_profile_fails():
    with pytest.raises(VoiceProfileError):
        VoiceRegistry().activate("ghost")


# --- consent asset removal -------------------------------------------------------


def test_remove_custom_voice_deletes_assets_and_reverts(tmp_path):
    base = _voices_dir(tmp_path)
    profile = _custom_profile(base)
    registry = VoiceRegistry()
    registry.register(profile)
    registry.activate("hinata")  # history baseline
    registry.activate("friend-human")
    assert registry.active_profile_id == "friend-human"

    result = registry.remove_custom_voice("friend-human", base_dir=base)
    assert result.ok, result.error
    assert result.reverted_to == "hinata"
    assert registry.active_profile_id == "hinata"
    assert registry.get_profile("friend-human").profile_id == "hinata"  # unregistered -> default
    assert not Path(profile.embedding_path).exists()
    assert all(Path(p).exists() is False for p in result.removed_paths)


def test_remove_non_custom_voice_refused(tmp_path):
    result = VoiceRegistry().remove_custom_voice("hinata", base_dir=_voices_dir(tmp_path))
    assert not result.ok
    assert "not a custom voice" in result.error


def test_remove_custom_without_consent_refused(tmp_path):
    base = _voices_dir(tmp_path)
    profile = _custom_profile(base, consent_reference=None)
    registry = VoiceRegistry()
    registry.register(profile)
    result = registry.remove_custom_voice("friend-human", base_dir=base)
    assert not result.ok
    assert "consent_reference" in result.error
    assert Path(profile.embedding_path).exists()  # untouched


def test_remove_custom_path_escape_refused_and_file_kept(tmp_path):
    base = _voices_dir(tmp_path)
    outside = tmp_path / "outside.npy"
    outside.write_bytes(b"\x00")
    profile = _custom_profile(base, embedding_path=str(outside))
    registry = VoiceRegistry()
    registry.register(profile)
    result = registry.remove_custom_voice("friend-human", base_dir=base)
    assert not result.ok
    assert "escapes" in result.error
    assert outside.exists()  # never deleted


def test_remove_unknown_profile_refused(tmp_path):
    result = VoiceRegistry().remove_custom_voice("ghost", base_dir=_voices_dir(tmp_path))
    assert not result.ok
    assert "not registered" in result.error


def test_default_voices_dir_is_private_and_stable():
    # The authorized root is the per-user Application Support dir, never the repo.
    base = default_voices_dir()
    assert base.name == "voices"
    assert "Application Support" in str(base)
    assert "Friday" in str(base)
