"""Phase 9.1 English-only runtime transition regression tests."""

from __future__ import annotations

import time

from friday.core.router import get_capability_router
from friday.core.runtime_profile import (
    DEFAULT_RUNTIME_LANGUAGE,
    get_runtime_language,
    get_stt_language,
    get_voice_profile,
    is_english_only_runtime,
)


def test_default_runtime_is_english_only(monkeypatch) -> None:
    monkeypatch.delenv("FRIDAY_MULTILINGUAL_MODE", raising=False)
    assert is_english_only_runtime() is True
    assert get_runtime_language() == DEFAULT_RUNTIME_LANGUAGE == "en"
    assert get_stt_language() == "en"


def test_voice_profile_is_english_female_without_auto_switching(monkeypatch) -> None:
    monkeypatch.delenv("FRIDAY_MULTILINGUAL_MODE", raising=False)
    profile = get_voice_profile()
    assert profile.language == "en"
    assert profile.gender == "female"
    assert profile.fallback_provider == "kokoro"
    assert profile.auto_multilingual_switching is False


def test_multilingual_mode_requires_explicit_opt_in(monkeypatch) -> None:
    monkeypatch.setenv("FRIDAY_MULTILINGUAL_MODE", "1")
    assert is_english_only_runtime() is False
    assert get_runtime_language() == "auto"
    assert get_stt_language() == "auto"
    assert get_voice_profile().auto_multilingual_switching is True


def test_english_command_routing_and_ambiguous_input_safety() -> None:
    router = get_capability_router()
    assert router.route("What is the current weather in Chennai?").intent == "get_weather"
    assert router.route("Tell me the latest news.").intent == "get_news"
    # Arbitrary non-English / ambiguous transcript must not trigger system actions
    decision = router.route("asdfghjkl qwertyuiop")
    assert decision.intent == "chat"


def test_english_only_routing_synthetic_overhead(monkeypatch) -> None:
    monkeypatch.delenv("FRIDAY_MULTILINGUAL_MODE", raising=False)
    router = get_capability_router()
    t0 = time.perf_counter()
    for q in ("What is the current weather in Chennai?", "Tell me the latest news.", "What is 3200 plus 15 percent?"):
        router.route(q)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert elapsed_ms < 500.0
