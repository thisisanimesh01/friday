"""Phase 9.4.3 natural turn detection and barge-in interruption tests."""

from __future__ import annotations

from friday.audio.streaming_pipeline import AudioChunk, BoundedAudioQueue
from friday.audio.turn_interruption import InterruptionController, TurnDetector


def test_turn_detector_speech_pause_and_echo_rejection() -> None:
    vad = TurnDetector(speech_threshold=0.02, silence_ms=500.0, echo_margin=0.05)
    # Background noise / self-echo below threshold
    assert vad.process_frame(0.01, 0.0) == "idle"
    assert vad.process_frame(0.04, 100.0, self_playback_active=True) == "idle"
    # Genuine user barge-in above echo margin
    assert vad.process_frame(0.08, 200.0, self_playback_active=True) == "speech_start"
    # Brief pause (< 500ms) does not prematurely end turn
    assert vad.process_frame(0.005, 450.0) == "idle"
    # Silence >= 500ms triggers turn_end
    assert vad.process_frame(0.005, 750.0) == "turn_end"


def test_interruption_controller_cancels_turn_and_stops_within_250ms() -> None:
    stopped = []
    q = BoundedAudioQueue()
    ctrl = InterruptionController(queue=q, stop_playback=lambda: stopped.append(True))
    token = ctrl.register_turn(1)
    assert q.enqueue(AudioChunk(1, 0, b"chunk0", "bf_lily", 1.05)) is True

    latency_ms = ctrl.interrupt(1)
    assert latency_ms < 250.0
    assert token.cancelled is True
    assert stopped == [True]
    assert len(q) == 0
    # Late chunk from cancelled turn is rejected
    assert q.enqueue(AudioChunk(1, 1, b"late", "bf_lily", 1.05)) is False
