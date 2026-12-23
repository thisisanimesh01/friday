"""Phase 9.3.6 production voice profile tests."""

from __future__ import annotations

from friday.core.runtime_profile import get_voice_profile


def test_default_voice_profile_is_groq_hannah(monkeypatch) -> None:
    monkeypatch.delenv("FRIDAY_TTS_VOICE", raising=False)
    monkeypatch.delenv("FRIDAY_TTS_SPEED", raising=False)
    monkeypatch.delenv("FRIDAY_MULTILINGUAL_MODE", raising=False)
    monkeypatch.delenv("FRIDAY_LANGUAGE_MODE", raising=False)
    profile = get_voice_profile()
    assert profile.engine == "groq"
    assert profile.voice_id == "hannah"
    assert profile.language == "en"
    assert profile.accent == "en-US"
    assert profile.gender == "female"
    assert profile.speed == 1.15
    assert profile.auto_multilingual_switching is False


def test_voice_profile_ignores_legacy_hinata_selection(monkeypatch) -> None:
    monkeypatch.setenv("FRIDAY_TTS_VOICE", "hinata")
    monkeypatch.setenv("FRIDAY_TTS_SPEED", "1.15")
    profile = get_voice_profile()
    assert profile.voice_id == "hannah"
    assert profile.speed == 1.15
