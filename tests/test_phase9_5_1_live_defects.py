"""Phase 9.5.1 live acceptance defect correction tests."""

from __future__ import annotations

from friday.diagnostics import get_collector
from friday.security.action_guard import is_dangerous


def test_is_dangerous_allows_information_and_blocks_format_command() -> None:
    assert is_dangerous("Where did you get that information?") is False
    assert is_dangerous("Please format the disk") is True
    assert is_dangerous("rm -rf /tmp/test") is True
    assert is_dangerous("wipe everything") is True


def test_diagnostics_reports_kokoro_bf_lily_even_if_tts_provider_sarvam(monkeypatch) -> None:
    monkeypatch.setenv("TTS_PROVIDER", "sarvam")
    monkeypatch.delenv("FRIDAY_TTS_VOICE", raising=False)
    diag = get_collector().collect_snapshot()
    assert diag.configured_tts_provider == "sarvam"
    assert diag.tts_status == "inactive" and diag.tts_provider == "N/A"
    assert diag.planned_tts_provider == "kokoro"
    assert diag.planned_tts_speaker == "bf_lily"
    assert "sarvam" not in diag.tts_model.lower()
