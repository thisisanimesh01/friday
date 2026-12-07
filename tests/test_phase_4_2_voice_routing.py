"""FRIDAY Phase 4.2 — Intelligent voice & language routing tests.

Non-disruptive: no real audio, no model loading, no protected directories.
All custom-voice assets are synthetic files under a temporary authorized dir.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from friday.audio.multilingual import plan_tts_segments
from friday.audio.voice_profile import VoiceProfile, VoiceRegistry
from friday.audio.voice_router import (
    ResponseLanguage,
    RoutingMode,
    VoiceRouter,
    classify_response,
)
from friday.language_detection import Language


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


def _router(tmp_path: Path | None = None, **kwargs) -> VoiceRouter:
    base = _voices_dir(tmp_path) if tmp_path else None
    return VoiceRouter(registry=VoiceRegistry(), base_dir=base, check_backend=False, **kwargs)


# --- classification --------------------------------------------------------------


@pytest.mark.parametrize(
    "text,expected",
    [
        ("Hello, I am Friday.", ResponseLanguage.ENGLISH),
        ("How are you doing today?", ResponseLanguage.ENGLISH),
        ("नमस्ते, मैं फ्राइडे हूँ।", ResponseLanguage.HINDI_DEVANAGARI),
        ("आज का मौसम अच्छा है।", ResponseLanguage.HINDI_DEVANAGARI),
        ("Aaj mausam accha hai.", ResponseLanguage.HINDI_ROMAN),
        ("Main market gaya aur shopping ki.", ResponseLanguage.HINGLISH),
        ("मेरा project Orion है।", ResponseLanguage.HINGLISH),
        ("Don't worry, मैं तुम्हारी help कर दूँगी।", ResponseLanguage.HINGLISH),
        ("OK", ResponseLanguage.AMBIGUOUS),
        ("Hello", ResponseLanguage.ENGLISH),
        ("kya", ResponseLanguage.HINDI_ROMAN),
        ("", ResponseLanguage.AMBIGUOUS),
        ("!!!", ResponseLanguage.AMBIGUOUS),
    ],
)
def test_classify_response(text, expected):
    assert classify_response(text) is expected


def test_technical_terms_do_not_switch_language():
    # English technical terms / acronyms / code inside a Hindi sentence stay Hindi.
    assert classify_response("मेरा API config है") is ResponseLanguage.HINDI_DEVANAGARI
    assert classify_response("यह code है ```python\nprint(1)\n```") is ResponseLanguage.HINDI_DEVANAGARI
    assert classify_response("Server RAM 16GB है।") is ResponseLanguage.HINDI_DEVANAGARI


def test_mixed_scripts_and_short_signals():
    assert classify_response("है") is ResponseLanguage.HINDI_DEVANAGARI
    assert classify_response("hum theek hain") is ResponseLanguage.HINDI_ROMAN
    # Only technical tokens -> ambiguous (no usable language signal).
    assert classify_response("```x```") is ResponseLanguage.AMBIGUOUS


# --- profile selection -----------------------------------------------------------


def test_english_routes_to_approved_neural_voice():
    d = _router().route("Hello, I am Friday.")
    assert d.language is ResponseLanguage.ENGLISH
    assert d.mode is RoutingMode.NEURAL
    assert d.profile_id == "hinata"
    assert d.language_code == "en-us"
    assert d.locked is True


def test_devanagari_hindi_routes_to_multilingual_hi():
    d = _router().route("नमस्ते, मैं फ्राइडे हूँ।")
    assert d.language is ResponseLanguage.HINDI_DEVANAGARI
    assert d.mode is RoutingMode.MULTILINGUAL
    assert d.language_code == "hi"


def test_roman_hindi_and_hinglish_use_honest_text_fallback():
    for text in ("Aaj mausam accha hai.", "Main market gaya aur shopping ki."):
        d = _router().route(text)
        assert d.mode is RoutingMode.TEXT_FALLBACK, text
        assert d.is_text_fallback is True


def test_original_text_is_preserved():
    text = "मेरा project Orion है।"
    d = _router().route(text)
    assert d.text == text


def test_one_locked_profile_for_streamed_chunks():
    chunks = ["नमस्ते, ", "मैं फ्राइडे हूँ।"]
    full = "".join(chunks)
    d = _router().route(full)
    # One decision, one profile, and the planner yields a single segment.
    assert d.locked is True
    segs = plan_tts_segments(full, Language.HINDI)
    assert len(segs) == 1
    # Re-routing any chunk keeps the same locked profile (no mid-sentence switch).
    for chunk in chunks:
        assert _router().route(chunk).profile_id in ("hinata",)


# --- usability, assets, backend, authorization ----------------------------------


def test_missing_assets_fall_back_and_are_not_usable(tmp_path):
    base = _voices_dir(tmp_path)
    profile = _custom_profile(base, embedding_path=str(base / "missing.npy"))
    registry = VoiceRegistry()
    registry.register(profile)
    router = VoiceRouter(
        registry=registry, base_dir=base, check_backend=False,
        language_profile_map={ResponseLanguage.ENGLISH: "friend-human"},
    )
    d = router.route("Hello there.")
    assert d.mode is RoutingMode.TEXT_FALLBACK
    assert registry.is_usable("friend-human", base_dir=base) is False


def test_backend_unavailable_falls_back_for_custom_hindi(tmp_path):
    base = _voices_dir(tmp_path)
    registry = VoiceRegistry()
    registry.register(_custom_profile(base))
    router = VoiceRouter(
        registry=registry, base_dir=base, check_backend=True,
        language_profile_map={ResponseLanguage.HINDI_DEVANAGARI: "friend-human"},
    )
    import friday.audio.voice_router as vr

    orig = vr.backend_available
    vr.backend_available = lambda engine: False
    try:
        d = router.route("नमस्ते, मैं फ्राइडे हूँ।")
    finally:
        vr.backend_available = orig
    assert d.mode is RoutingMode.TEXT_FALLBACK


def test_builtin_hindi_not_blocked_by_backend_probe():
    # Built-in approved Hindi routing must not depend on a local kokoro install
    # (the runtime engine is the availability gate).
    router = VoiceRouter(registry=VoiceRegistry(), check_backend=True)
    import friday.audio.voice_router as vr

    orig = vr.backend_available
    vr.backend_available = lambda engine: False
    try:
        d = router.route("नमस्ते, मैं फ्राइडे हूँ।")
    finally:
        vr.backend_available = orig
    assert d.mode is RoutingMode.MULTILINGUAL
    assert d.language_code == "hi"


def test_custom_without_consent_not_selected(tmp_path):
    base = _voices_dir(tmp_path)
    profile = _custom_profile(base, consent_reference=None)
    registry = VoiceRegistry()
    registry.register(profile)
    router = VoiceRouter(
        registry=registry, base_dir=base, check_backend=False,
        language_profile_map={ResponseLanguage.HINGLISH: "friend-human"},
    )
    d = router.route("Main market gaya aur shopping ki.")
    assert d.mode is RoutingMode.TEXT_FALLBACK


def test_revoked_profile_cannot_enter_synthesis(tmp_path):
    base = _voices_dir(tmp_path)
    registry = VoiceRegistry()
    registry.register(_custom_profile(base))
    router = VoiceRouter(
        registry=registry, base_dir=base, check_backend=False,
        language_profile_map={ResponseLanguage.HINGLISH: "friend-human"},
    )
    text = "Main market gaya aur shopping ki."
    assert router.route(text).mode is RoutingMode.MULTILINGUAL
    # Withdraw consent + remove assets; the router must not substitute a voice.
    removal = registry.remove_custom_voice("friend-human", base_dir=base)
    assert removal.ok
    d = router.route(text)
    assert d.mode is RoutingMode.TEXT_FALLBACK
    assert d.profile_id == "hinata"


def test_rollback_invalidates_cached_handles(tmp_path):
    base = _voices_dir(tmp_path)
    registry = VoiceRegistry()
    registry.register(_custom_profile(base))
    router = VoiceRouter(
        registry=registry, base_dir=base, check_backend=False,
        language_profile_map={ResponseLanguage.HINGLISH: "friend-human"},
    )
    text = "Main market gaya aur shopping ki."
    first = router.route(text)
    assert first.mode is RoutingMode.MULTILINGUAL
    registry.activate("hinata")
    registry.activate("friend-human")
    registry.rollback()  # notifies listeners -> router.invalidate
    # Routing still resolves cleanly (no stale handle); Hinglish stays text fallback
    # only if the profile is gone; here it is still registered, so still multilingual.
    assert router.route(text).mode is RoutingMode.MULTILINGUAL
    router.invalidate("friend-human")
    assert router.route(text).mode is RoutingMode.MULTILINGUAL


# --- future: one authorized human voice across EN / HI / Hinglish ----------------


def test_one_human_voice_for_all_three_languages(tmp_path):
    base = _voices_dir(tmp_path)
    registry = VoiceRegistry()
    registry.register(_custom_profile(base))
    router = VoiceRouter(
        registry=registry, base_dir=base, check_backend=False,
        language_profile_map={
            ResponseLanguage.ENGLISH: "friend-human",
            ResponseLanguage.HINDI_DEVANAGARI: "friend-human",
            ResponseLanguage.HINGLISH: "friend-human",
        },
    )
    en = router.route("Hello, I am Friday.")
    hi = router.route("नमस्ते, मैं फ्राइडे हूँ।")
    hing = router.route("Main market gaya aur shopping ki.")
    assert en.profile_id == hi.profile_id == hing.profile_id == "friend-human"
    assert en.mode is RoutingMode.NEURAL
    assert hi.mode is RoutingMode.MULTILINGUAL
    assert hing.mode is RoutingMode.MULTILINGUAL


# --- user preference & session context for ambiguous input -----------------------


def test_ambiguous_uses_user_preference_then_hint():
    router = _router()
    d = router.route("OK", user_language="hi")
    assert d.language is ResponseLanguage.HINDI_DEVANAGARI
    d2 = router.route("OK", language_hint=Language.HINDI)
    assert d2.language is ResponseLanguage.HINDI_DEVANAGARI
    d3 = router.route("OK")
    assert d3.language is ResponseLanguage.ENGLISH


def test_no_model_calls_for_routing():
    class _ExplodingTTS:
        def __getattr__(self, name):
            raise AssertionError("router must not touch the TTS/model for routing")

    router = VoiceRouter(registry=VoiceRegistry(), tts=_ExplodingTTS(), check_backend=False)
    assert router.route("Hello there.").mode is RoutingMode.NEURAL
    assert router.route("नमस्ते, मैं फ्राइडे हूँ।").mode is RoutingMode.MULTILINGUAL


# --- finalization: conservative accuracy & honest fallback -----------------------


def test_roman_and_hinglish_never_select_english_voice():
    router = _router()
    for text in (
        "Aaj mausam accha hai.",
        "Main market gaya aur shopping ki.",
        "Please isko dekh lo.",
        "Yeh file update kar do.",
        "Mera phone kharab ho gaya.",
    ):
        d = router.route(text)
        assert d.mode is RoutingMode.TEXT_FALLBACK, (text, d.mode)
        assert d.profile_id == "hinata"  # only the approved fallback identity


def test_english_sentences_stay_english():
    router = _router()
    for text in (
        "How are you doing today?",
        "Please summarize the document.",
        "The server is running fine.",
        "I will call you later.",
        "This is a test message.",
    ):
        d = router.route(text)
        assert d.mode is RoutingMode.NEURAL, (text, d.mode)
        assert d.language is ResponseLanguage.ENGLISH


def test_technical_terms_inside_hindi_stay_hindi():
    router = _router()
    for text in ("यह API ठीक काम कर रहा है।", "Config file update कर दो।", "Server RAM कम है।"):
        d = router.route(text)
        assert d.language is ResponseLanguage.HINDI_DEVANAGARI
        assert d.mode is RoutingMode.MULTILINGUAL


def test_clear_response_language_not_overridden_by_preference():
    router = _router()
    # Explicit user preference must not override a clearly English response.
    d = router.route("Hello, I am Friday.", user_language="hi")
    assert d.language is ResponseLanguage.ENGLISH
    # ...but it resolves an ambiguous response.
    d2 = router.route("OK", user_language="hi")
    assert d2.language is ResponseLanguage.HINDI_DEVANAGARI


def test_partially_deleted_custom_profile_blocked_from_cache(tmp_path):
    base = _voices_dir(tmp_path)
    registry = VoiceRegistry()
    profile = _custom_profile(base)
    registry.register(profile)
    router = VoiceRouter(
        registry=registry, base_dir=base, check_backend=False,
        language_profile_map={ResponseLanguage.HINGLISH: "friend-human"},
    )
    text = "Main market gaya aur shopping ki."
    assert router.route(text).mode is RoutingMode.MULTILINGUAL  # cached handle
    # Simulate a partial asset-deletion failure: the embedding is gone.
    Path(profile.embedding_path).unlink()
    d = router.route(text)
    assert d.mode is RoutingMode.TEXT_FALLBACK  # no cached substitution


def test_backend_failure_is_honest_fallback_not_substitution(tmp_path):
    base = _voices_dir(tmp_path)
    registry = VoiceRegistry()
    registry.register(_custom_profile(base))
    router = VoiceRouter(
        registry=registry, base_dir=base, check_backend=True,
        language_profile_map={ResponseLanguage.HINDI_DEVANAGARI: "friend-human"},
    )
    import friday.audio.voice_router as vr

    orig = vr.backend_available
    vr.backend_available = lambda engine: False
    try:
        d = router.route("नमस्ते, मैं फ्राइडे हूँ।")
    finally:
        vr.backend_available = orig
    assert d.mode is RoutingMode.TEXT_FALLBACK
    assert d.profile_id == "hinata"
