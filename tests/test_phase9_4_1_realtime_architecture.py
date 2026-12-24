"""Phase 9.4.1 production voice verification and real-time architecture tests."""

from __future__ import annotations

import time

from friday.audio.voice_profile import VoiceRegistry
from friday.core.runtime_profile import get_voice_profile


def test_production_hannah_profile_and_legacy_voice_registry(monkeypatch) -> None:
    monkeypatch.delenv("FRIDAY_TTS_VOICE", raising=False)
    monkeypatch.delenv("FRIDAY_TTS_SPEED", raising=False)
    profile = get_voice_profile()
    assert profile.voice_id == "hannah"
    assert profile.speed == 1.15
    assert profile.engine == "groq"

    router = VoiceRegistry()
    selected = router.get_profile("hannah")
    assert "sarvam" not in selected.profile_id.lower()
    assert selected.primary_voice == "hannah"


def test_synthetic_voice_init_and_chunking_overhead() -> None:
    t0 = time.perf_counter()
    for _ in range(20):
        _ = get_voice_profile()
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert elapsed_ms < 100.0
