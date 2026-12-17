"""Phase 9.5.2 production runtime recovery tests."""

from __future__ import annotations

from friday import cli


def test_continuous_mode_starts_without_wake_word_backend(monkeypatch) -> None:
    monkeypatch.setenv("FRIDAY_MODE", "offline")
    called: dict[str, object] = {}

    def fake_run_friday(**kwargs):
        called.update(kwargs)

    monkeypatch.setattr("friday.app.run_friday", fake_run_friday)
    try:
        rc = cli.main(
            [
                "--mode",
                "online",
                "--continuous",
                "--speak",
                "--stream-speech",
                "--language",
                "en",
                "--voice",
                "bf_lily",
                "--voice-speed",
                "1.05",
                "--diagnostics",
            ]
        )
        assert rc == 0
        assert called["voice_mode"] is True
        assert called["wake_engine"] is None
        assert called["language"] == "en"
    finally:
        monkeypatch.setenv("FRIDAY_MODE", "offline")
