"""Bounded, local noise suppression for fallback microphone capture."""

import numpy as np

FRAME_DURATION_MS = 20
_SAMPLES = 16000 * FRAME_DURATION_MS // 1000
FRAME_BYTES = _SAMPLES * 2  # Mono signed little-endian PCM16
_WINDOW = np.sin(np.pi * (np.arange(2 * _SAMPLES) + 0.5) / (2 * _SAMPLES))


class MicrophoneNoiseSuppressor:
    """Conservative spectral subtraction with one frame of lookahead.

    Use on a capture consumer. The noise estimate is updated only in stable,
    low-level windows. Preserve at least 30% amplitude in each bin, and skip
    filtering clipped windows. The leading output contains silence because the
    first input frame is emitted on the next call.
    """

    def __init__(self):
        self.reset()

    def reset(self):
        self._previous = np.zeros(_SAMPLES)
        self._tail = np.zeros(_SAMPLES)
        self._noise = np.zeros(_SAMPLES + 1)
        self._level = 0.0
        self._stable_frames = 0

    def process(self, pcm: bytes) -> bytes:
        if len(pcm) != FRAME_BYTES:
            raise ValueError("Expected a 20 ms mono 16 kHz PCM16 frame")
        current = np.frombuffer(pcm, dtype="<i2").astype(np.float64)
        signal = np.concatenate((self._previous, current))
        self._previous = current
        spectrum = np.fft.rfft(signal * _WINDOW)
        power = np.abs(spectrum) ** 2
        level = float(np.sqrt(np.mean(signal**2)))
        clipped = bool(np.any((signal <= -32768) | (signal >= 32767)))
        if 0 < level < 850 and abs(level - self._level) <= level * 0.12:
            self._stable_frames += 1
        else:
            self._stable_frames = 0
        self._level = level
        if self._stable_frames >= 12:
            self._noise += 0.15 * (power - self._noise)
        if not clipped:
            gain = np.sqrt(np.maximum(0.09, 1 - 1.6 * self._noise / np.maximum(power, 1)))
            spectrum *= gain
        filtered = np.fft.irfft(spectrum) * _WINDOW
        output = filtered[:_SAMPLES] + self._tail
        self._tail = filtered[_SAMPLES:]
        return np.clip(np.rint(output), -32768, 32767).astype("<i2").tobytes()
