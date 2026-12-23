"""Phase 9.4.2 native streaming speech pipeline tests."""

from __future__ import annotations

from friday.audio.streaming_pipeline import (
    AudioChunk,
    BoundedAudioQueue,
    NativeStreamingSpeechPipeline,
    SpeakableTextBuffer,
)


def test_speakable_text_buffer_preserves_abbreviations_and_decimals() -> None:
    buf = SpeakableTextBuffer()
    chunks = buf.push("Dr. Smith measured 3.14 volts. Systems are ready, Boss!")
    assert chunks == ["Dr. Smith measured 3.14 volts.", "Systems are ready, Boss!"]
    assert buf.flush() == ""


def test_bounded_audio_queue_rejects_stale_and_cancelled_turns() -> None:
    q = BoundedAudioQueue(max_size=2)
    q.start_turn(2)
    assert q.enqueue(AudioChunk(1, 0, b"stale", "bf_lily", 1.05)) is False
    assert q.enqueue(AudioChunk(2, 0, b"a1", "bf_lily", 1.05)) is True
    assert q.enqueue(AudioChunk(2, 1, b"a2", "bf_lily", 1.05)) is True
    assert q.enqueue(AudioChunk(2, 2, b"overflow", "bf_lily", 1.05)) is False
    q.cancel_turn(2)
    assert len(q) == 0


def test_native_streaming_pipeline_uses_production_voice_profile(monkeypatch) -> None:
    monkeypatch.delenv("FRIDAY_TTS_VOICE", raising=False)
    monkeypatch.delenv("FRIDAY_TTS_SPEED", raising=False)
    pipeline = NativeStreamingSpeechPipeline(
        synthesizer=lambda text, profile: f"{profile.voice_id}:{profile.speed}:{text}".encode("utf-8"),
    )
    count, first_ms = pipeline.process_stream(1, ["Hello ", "Boss. ", "Systems online."])
    assert count == 2
    assert first_ms < 50.0
    c0 = pipeline.queue.pop()
    c1 = pipeline.queue.pop()
    assert c0 is not None and c0.voice_id == "hannah" and c0.speed == 1.15
    assert c1 is not None and c1.audio == b"hannah:1.15:Systems online."
