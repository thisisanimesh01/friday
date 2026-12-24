import pytest

from friday.audio.voice_profile import VoiceProfile, VoiceProfileError, VoiceRegistry


def test_voice_registry_defaults():
    registry = VoiceRegistry()
    profile = registry.get_profile()
    assert profile.profile_id == profile.primary_voice == profile.engine == "hannah"
    assert not profile.fallback_voice
    assert registry.get_profile("hannah") == profile


def test_voice_registry_rejects_unknown_and_legacy_profiles():
    registry = VoiceRegistry()
    for profile_id in ("non_existent_profile", "hinata", "friday-gentle"):
        with pytest.raises(VoiceProfileError):
            registry.get_profile(profile_id)
    assert [profile.profile_id for profile in registry.list_profiles()] == ["hannah"]


def test_voice_registry_rejects_custom_registration():
    registry = VoiceRegistry()
    custom = VoiceProfile(profile_id="custom-test", engine="native", primary_voice="custom")
    with pytest.raises(VoiceProfileError):
        registry.register(custom)
    assert registry.get_profile().profile_id == "hannah"
