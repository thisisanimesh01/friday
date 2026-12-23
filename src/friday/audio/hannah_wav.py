"""Bounded PCM WAV validation and conversion for Hannah playback."""

import struct

import numpy as np

from friday.audio.engines.groq_orpheus import MAX_RESPONSE_BYTES, SAMPLE_RATE

SUPPORTED_RATES = frozenset({8000, 16000, 22050, 24000, 32000, 44100, 48000})
PCM_GUID = bytes.fromhex("0100000000001000800000aa00389b71")


def normalize_groq_streaming_wav(data: bytes, metadata: dict) -> bytes:
    """Replace the two Groq streaming size fields after a complete HTTP response.

    Call only in the approved Orpheus WAV path or with verified retained evidence.
    The caller must strictly decode the result before saving or playing it.
    """
    if (
        metadata.get("transport_complete") is not True
        or metadata.get("http_status") != 200
        or metadata.get("content_type") != "audio/wav"
        or metadata.get("response_bytes") != len(data)
        or metadata.get("content_length") not in (None, len(data))
        or not 12 <= len(data) <= MAX_RESPONSE_BYTES
        or data[:12] != b"RIFF\xff\xff\xff\xffWAVE"
    ):
        return data

    position = 12
    has_format = False
    while position + 8 <= len(data):
        kind, size = struct.unpack_from("<4sI", data, position)
        start = position + 8
        if kind == b"data":
            pcm_size = len(data) - start
            if (
                not has_format or size != 0xFFFFFFFF
                or not 0 < pcm_size <= 60 * SAMPLE_RATE * 2
                or pcm_size % 2 or not any(memoryview(data)[start:])
            ):
                return data
            corrected = bytearray(data)
            struct.pack_into("<I", corrected, 4, len(data) - 8)
            struct.pack_into("<I", corrected, position + 4, pcm_size)
            metadata["streaming_wav_normalized"] = True
            return bytes(corrected)

        position = start + size + (size & 1)
        if position > len(data) or (size & 1 and data[position - 1] != 0):
            return data
        if kind == b"fmt ":
            if has_format or size != 16:
                return data
            if struct.unpack_from("<HHIIHH", data, start) != (1, 1, SAMPLE_RATE, SAMPLE_RATE * 2, 2, 16):
                return data
            has_format = True
        elif kind not in (b"LIST", b"JUNK"):
            return data
    return data


def decode_wav(data: bytes, metadata: dict) -> tuple[str, np.ndarray | None]:
    def reject(category: str, reason: str) -> tuple[str, None]:
        metadata.update(validation_stage="wav", validation_reason=reason)
        return category, None

    if len(data) > MAX_RESPONSE_BYTES:
        return reject("response_too_large", "response_size_limit")
    if len(data) < 12 or data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        return reject("invalid_wav_container", "invalid_riff_wave_signature")
    riff_size = struct.unpack_from("<I", data, 4)[0]
    metadata.update(riff_declared_length=riff_size, riff_length_is_all_ones=riff_size == 0xFFFFFFFF)
    end = riff_size + 8
    if end > len(data):
        return reject("truncated_audio", "riff_exceeds_response")
    if end != len(data):
        return reject("invalid_wav_container", "bytes_after_riff")
    fmt = pcm = None
    pos = 12
    while pos + 8 <= end:
        kind, size = struct.unpack_from("<4sI", data, pos)
        start = pos + 8
        pos = start + size + (size & 1)
        if kind == b"data" and pcm is None:
            metadata.update(
                data_declared_length=size,
                data_offset=start,
                available_pcm_bytes=min(size, end - start),
                data_length_is_all_ones=size == 0xFFFFFFFF,
            )
        if start + size > end or (pos > end and kind != b"data"):
            return reject("truncated_audio", "chunk_exceeds_riff")
        if kind == b"fmt ":
            if fmt is not None:
                return reject("invalid_wav_container", "duplicate_format_chunk")
            fmt = memoryview(data)[start:start + size]
        if kind == b"data":
            if pcm is not None:
                return reject("invalid_wav_container", "duplicate_data_chunk")
            pcm = memoryview(data)[start:start + size]
    if (pos != end and pos != end + 1) or fmt is None or pcm is None or len(fmt) < 16:
        return reject("invalid_wav_container", "invalid_chunk_layout")

    encoding, channels, rate, byte_rate, alignment, bits = struct.unpack_from("<HHIIHH", fmt)
    width = bits // 8
    metadata.update(
        format_tag=encoding, sample_rate=rate, channels=channels, sample_width=width,
        bits_per_sample=bits, block_alignment=alignment, byte_rate=byte_rate,
    )
    if rate not in SUPPORTED_RATES:
        return reject("unsupported_sample_rate", "unsupported_sample_rate")
    if channels not in (1, 2):
        return reject("unsupported_channel_count", "unsupported_channel_count")
    if encoding == 0xFFFE:
        if len(fmt) < 40 or struct.unpack_from("<H", fmt, 16)[0] < 22:
            return reject("invalid_wav_container", "invalid_extensible_format")
        if fmt[24:40] != PCM_GUID or struct.unpack_from("<H", fmt, 18)[0] != bits:
            return reject("unsupported_pcm_encoding", "unsupported_extensible_pcm")
    elif encoding != 1:
        return reject("unsupported_pcm_encoding", "unsupported_format_tag")
    if bits not in (8, 16, 24, 32):
        return reject("unsupported_pcm_encoding", "unsupported_bit_depth")
    if alignment != channels * width or byte_rate != rate * alignment:
        return reject("invalid_wav_container", "inconsistent_pcm_alignment_or_rate")
    frames, remainder = divmod(len(pcm), alignment)
    metadata.update(frame_count=frames, frame_aligned=remainder == 0)
    if remainder:
        return reject("truncated_audio", "incomplete_pcm_frame")
    if not frames:
        return reject("empty_audio", "no_pcm_frames")
    if frames > 60 * rate:
        return reject("response_too_large", "duration_limit")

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
        return reject("silent_audio", "silent_pcm")
    metadata.update(validation_stage="wav", validation_reason="ok")
    return "ok", samples
