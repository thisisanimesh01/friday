"""Completed endpoint telemetry uses the existing runtime endpoint decisions."""

from types import SimpleNamespace

import pytest

from friday.audio.vad import SpeechEndpointDetector


@pytest.mark.parametrize(("max_recording_s", "reason"), [(2.0, "silence"), (0.5, "limit")])
def test_completed_endpoint_preserves_timing_until_next_capture(max_recording_s, reason):
    vad = SimpleNamespace(is_speech=lambda data, **kwargs: SimpleNamespace(is_speech=any(data)))
    detector = SpeechEndpointDetector(
        vad=vad, min_speech_duration_ms=100, speech_end_silence_ms=200,
        max_recording_s=max_recording_s,
    )
    for frame in [b"\x01\x00" * 1600] * 3:
        assert detector.process_chunk(frame) == (True, False)
    detector.process_chunk(bytes(3200))
    assert detector.process_chunk(bytes(3200)) == (False, True)
    assert detector.endpoint_reason == reason
    assert detector.completed_timing.elapsed_s == pytest.approx(0.5)
    assert detector.completed_timing.speech_s == pytest.approx(0.3)
    assert detector.completed_timing.trailing_silence_s == pytest.approx(0.2)
    detector.reset()
    assert detector.completed_timing is None
