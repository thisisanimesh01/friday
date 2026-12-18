"""Phase 9.5.7 final verification regression tests."""

from __future__ import annotations

import time

from friday.cognition.verification import public_request
from friday.core.runtime_profile import get_stt_language
from friday.diagnostics import DiagnosticsCollector


def test_default_runtime_stt_language_is_english(monkeypatch) -> None:
    monkeypatch.delenv("FRIDAY_LANGUAGE_MODE", raising=False)
    monkeypatch.delenv("FRIDAY_MULTILINGUAL_MODE", raising=False)
    assert get_stt_language() == "en"

    monkeypatch.setenv("FRIDAY_LANGUAGE_MODE", "multilingual")
    assert get_stt_language() == "auto"


def test_per_turn_latency_resets_each_turn() -> None:
    collector = DiagnosticsCollector()
    collector.enable()

    # Turn 1
    collector.mark_turn_start()
    time.sleep(0.01)
    collector.mark_first_text()
    t1_text, t1_audio = collector.get_latencies()
    assert t1_text is not None and t1_text >= 5.0
    assert t1_audio is None

    # Turn 2 resets rather than accumulating Turn 1 duration
    time.sleep(0.02)
    collector.mark_turn_start()
    t2_before_text, t2_before_audio = collector.get_latencies()
    assert t2_before_text is None
    assert t2_before_audio is None
    collector.mark_first_text()
    t2_text, _ = collector.get_latencies()
    assert t2_text is not None and t2_text < 15.0


def test_diagnostics_reports_sanitized_fallback_reason() -> None:
    collector = DiagnosticsCollector()
    collector.enable()
    snapshot = collector.collect_snapshot(
        actual_llm_provider="ollama",
        actual_llm_model="qwen2.5:3b",
        llm_strategy="CLOUD",
        llm_fallback_reason="groq:TimeoutError",
    )
    assert snapshot.llm_fallback_reason == "groq:TimeoutError"
    formatted = collector.format_snapshot(snapshot)
    assert "Fallback Reason:  groq:TimeoutError" in formatted


def test_leadership_and_news_typo_routing() -> None:
    assert public_request("Who is OpenAI's CEO?") == "who is the current ceo of openai"
    assert public_request("latet AI news") == "latest news about ai"
