from threading import Event

import numpy as np
import pytest

from friday.audio.duplex import DuplexMicrophone
from friday.audio.noise import FRAME_BYTES, MicrophoneNoiseSuppressor
from friday.audio.vad import SpeechEndpointDetector, VoiceActivityDetector


def _frames(audio):
    return np.asarray(audio, dtype="<i2").reshape(-1, 320)


def test_suppression_reduces_stationary_hum_and_preserves_quiet_onset():
    t = np.arange(16000 * 3) / 16000
    hum = 500 * np.sin(2 * np.pi * 50 * t)
    # A short, varying synthetic test signal in a separate frequency band.
    quiet = 500 * (1 + np.sin(2 * np.pi * 4 * t)) * np.sin(2 * np.pi * 600 * t)
    quiet[(t < 1.2) | (t >= 2)] = 0
    noise = MicrophoneNoiseSuppressor()
    output = np.concatenate([
        np.frombuffer(noise.process(frame.tobytes()), dtype="<i2")
        for frame in _frames(hum + quiet)
    ])[320:]
    level_ratio = np.linalg.norm(output[12000:16000]) / np.linalg.norm(hum[12000:16000])
    assert level_ratio < 0.32
    mixed = output[19200:32000]
    expected = quiet[19200:32000]
    assert np.dot(mixed.astype(float), expected) / np.dot(expected, expected) > 0.95


def test_silence_invalid_frame_and_reset():
    noise = MicrophoneNoiseSuppressor()
    assert noise.process(bytes(FRAME_BYTES)) == bytes(FRAME_BYTES)
    with pytest.raises(ValueError, match="20 ms"):
        noise.process(b"x")
    noise.process(np.full(320, 1000, dtype="<i2").tobytes())
    noise.reset()
    assert noise.process(bytes(FRAME_BYTES)) == bytes(FRAME_BYTES)


def test_native_gap_and_saturation_are_reported():
    microphone = DuplexMicrophone(None, None, lambda _: None)
    frame = bytes(FRAME_BYTES)
    microphone._on_native_frame(frame, 1, 0)
    microphone._on_native_frame(frame, 1.06, 0)
    assert microphone.dropped_frames == 2
    assert microphone._dropped.is_set()
    microphone._dropped = Event()
    for index in range(1, 12):
        microphone._on_native_frame(frame, 1.06 + index * 0.02, 0)
    assert microphone._frames.qsize() == 12
    assert microphone.dropped_frames == 3
    assert microphone._dropped.is_set()


def test_silence_endpoint_and_continuous_signal_limit():
    endpoint = SpeechEndpointDetector(
        speech_end_silence_ms=200, min_speech_duration_ms=100, max_recording_s=1,
    )
    voiced = np.full(320, 2000, dtype="<i2").tobytes()
    for _ in range(15):
        assert endpoint.process_chunk(voiced) == (True, False)
    for _ in range(11):
        result = endpoint.process_chunk(bytes(FRAME_BYTES))
        if result[1]:
            break
    assert result == (False, True)
    assert endpoint.endpoint_reason == "silence"
    for _ in range(50):
        result = endpoint.process_chunk(voiced)
    assert result == (False, True)
    assert endpoint.endpoint_reason == "limit"


def test_quiet_room_adaptation_preserves_noise_floor_and_quiet_speech():
    adapted = VoiceActivityDetector(quiet_room_adaptation=True)
    baseline = VoiceActivityDetector()
    quiet = np.full(320, 390, dtype="<i2").tobytes()
    for _ in range(15):
        assert not adapted.is_speech(quiet).is_speech
    assert not adapted.is_speech(quiet).is_speech
    for _ in range(20):
        assert not adapted.is_speech(bytes(FRAME_BYTES)).is_speech
    assert not baseline.is_speech(quiet).is_speech
    assert adapted.is_speech(quiet).is_speech
    assert not adapted.is_speech(b"\0").is_speech
