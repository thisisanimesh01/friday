"""Bounded PCM WAV validation and conversion for Hannah playback."""

import struct

import numpy as np

from friday.audio.engines.groq_orpheus import MAX_RESPONSE_BYTES, SAMPLE_RATE

SUPPORTED_RATES = frozenset({8000, 16000, 22050, 24000, 32000, 44100, 48000})
PCM_GUID = bytes.fromhex("0100000000001000800000aa00389b71")


def decode_wav(data: bytes, metadata: dict) -> tuple[str, np.ndarray | None]:
    if len(data) > MAX_RESPONSE_BYTES:
        return "response_too_large", None
    if len(data) < 12 or data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        return "invalid_wav_container", None
    end = struct.unpack_from("<I", data, 4)[0] + 8
    if end > len(data):
        return "truncated_audio", None
    if end != len(data):
        return "invalid_wav_container", None
    fmt = pcm = None
    pos = 12
    while pos + 8 <= end:
        kind, size = struct.unpack_from("<4sI", data, pos)
        start = pos + 8
        pos = start + size + (size & 1)
        if start + size > end or (pos > end and kind != b"data"):
            return "truncated_audio", None
        if kind == b"fmt ":
            if fmt is not None:
                return "invalid_wav_container", None
            fmt = memoryview(data)[start:start + size]
        if kind == b"data":
            if pcm is not None:
                return "invalid_wav_container", None
            pcm = memoryview(data)[start:start + size]
    if (pos != end and pos != end + 1) or fmt is None or pcm is None or len(fmt) < 16:
        return "invalid_wav_container", None

    encoding, channels, rate, byte_rate, alignment, bits = struct.unpack_from("<HHIIHH", fmt)
    width = bits // 8
    metadata.update(sample_rate=rate, channels=channels, sample_width=width)
    if rate not in SUPPORTED_RATES:
        return "unsupported_sample_rate", None
    if channels not in (1, 2):
        return "unsupported_channel_count", None
    if encoding == 0xFFFE:
        if len(fmt) < 40 or struct.unpack_from("<H", fmt, 16)[0] < 22:
            return "invalid_wav_container", None
        if fmt[24:40] != PCM_GUID or struct.unpack_from("<H", fmt, 18)[0] != bits:
            return "unsupported_pcm_encoding", None
    elif encoding != 1:
        return "unsupported_pcm_encoding", None
    if bits not in (8, 16, 24, 32):
        return "unsupported_pcm_encoding", None
    if alignment != channels * width or byte_rate != rate * alignment:
        return "invalid_wav_container", None
    frames, remainder = divmod(len(pcm), alignment)
    metadata["frame_count"] = frames
    if remainder:
        return "truncated_audio", None
    if not frames:
        return "empty_audio", None
    if frames > 60 * rate:
        return "response_too_large", None

    if width == 1:
        samples = np.frombuffer(pcm, dtype=np.uint8).astype(np.float32) - 128
    elif width == 3:
        octets = np.frombuffer(pcm, dtype=np.uint8).reshape(-1, 3).astype(np.int32)
        packed = octets[:, 0] | (octets[:, 1] << 8) | (octets[:, 2] << 16)
        samples = ((packed ^ 0x800000) - 0x800000).astype(np.float32)
    else:
        samples = np.frombuffer(pcm, dtype=f"<i{width}").astype(np.float32)
    samples /= 2 ** (bits - 1)
    samples = samples.reshape(-1, channels).mean(axis=1)
    if rate != SAMPLE_RATE:
        positions = np.arange(max(1, round(frames * SAMPLE_RATE / rate))) * (rate / SAMPLE_RATE)
        samples = np.interp(positions, np.arange(frames), samples).astype(np.float32)
    if not samples.any():
        return "silent_audio", None
    return "ok", samples
