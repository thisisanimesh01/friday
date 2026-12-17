"""Phase 9.3.6 Kokoro bf_lily female voice integration tests."""

from __future__ import annotations

from friday.core.runtime_profile import get_voice_profile


def test_default_voice_profile_is_kokoro_bf_lily(monkeypatch) -> None:
    monkeypatch.delenv("FRIDAY_TTS_VOICE", raising=False)
    monkeypatch.delenv("FRIDAY_TTS_SPEED", raising=False)
    monkeypatch.delenv("FRIDAY_MULTILINGUAL_MODE", raising=False)
    monkeypatch.delenv("FRIDAY_LANGUAGE_MODE", raising=False)
    profile = get_voice_profile()
    assert profile.engine == "kokoro"
    assert profile.voice_id == "bf_lily"
    assert profile.language == "en"
    assert profile.accent == "en-GB"
    assert profile.gender == "female"
    assert profile.speed == 1.05
    assert profile.auto_multilingual_switching is False


def test_voice_profile_supports_configurable_speed_and_hinata_alternative(monkeypatch) -> None:
    monkeypatch.setenv("FRIDAY_TTS_VOICE", "hinata")
    monkeypatch.setenv("FRIDAY_TTS_SPEED", "1.15")
    profile = get_voice_profile()
    assert profile.voice_id == "hinata"
    assert profile.speed == 1.15
