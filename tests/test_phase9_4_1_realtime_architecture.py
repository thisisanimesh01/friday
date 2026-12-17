"""Phase 9.4.1 production voice verification and real-time architecture tests."""

from __future__ import annotations

import time

from friday.audio.voice_router import ResponseLanguage, VoiceRouter
from friday.core.runtime_profile import get_voice_profile


def test_production_lily_profile_and_voice_router_consistency(monkeypatch) -> None:
    monkeypatch.delenv("FRIDAY_TTS_VOICE", raising=False)
    monkeypatch.delenv("FRIDAY_TTS_SPEED", raising=False)
    profile = get_voice_profile()
    assert profile.voice_id == "bf_lily"
    assert profile.speed == 1.05
    assert profile.engine == "kokoro"

    router = VoiceRouter()
    selected = router._map[ResponseLanguage.ENGLISH]
    assert "sarvam" not in selected.lower()


def test_synthetic_voice_init_and_chunking_overhead() -> None:
    t0 = time.perf_counter()
    for _ in range(20):
        _ = get_voice_profile()
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert elapsed_ms < 100.0
