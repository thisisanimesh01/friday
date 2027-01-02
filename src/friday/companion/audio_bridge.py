"""Audio format bridge between D.U.M.-E. (16kHz PCM16) and FRIDAY (STT + Hannah 24kHz WAV)."""

from __future__ import annotations

import io
import struct
import wave
from typing import Callable

from friday.audio.engines import groq_orpheus

DUME_SAMPLE_RATE = 16000
DUME_FRAME_SAMPLES = 256
MAX_TTS_DURATION_S = 12


def resample_pcm16_linear(samples: list[int], src_rate: int, dst_rate: int) -> list[int]:
    if not samples or src_rate <= 0 or dst_rate <= 0 or src_rate == dst_rate:
        return list(samples)
    out_len = max(1, (len(samples) * dst_rate) // src_rate)
    out: list[int] = []
    n = len(samples)
    for i in range(out_len):
        pos = (i * src_rate) / dst_rate
        idx = int(pos)
        frac = pos - idx
        s0 = samples[min(idx, n - 1)]
        s1 = samples[min(idx + 1, n - 1)]
        val = int(round(s0 + (s1 - s0) * frac))
        if val > 32767:
            val = 32767
        elif val < -32768:
            val = -32768
        out.append(val)
    return out


def wav_bytes_to_dume_frames(wav_bytes: bytes, max_duration_s: int = MAX_TTS_DURATION_S) -> list[bytes]:
    """Decode WAV (e.g. 24kHz Groq Orpheus Hannah) and chunk into bounded 16kHz mono PCM16 frames."""
    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        rate = wf.getframerate()
        raw = wf.readframes(wf.getnframes())

    if sampwidth != 2 or channels < 1:
        raise ValueError("Unsupported WAV format")

    total_samples = len(raw) // 2
    all_samples = struct.unpack(f"<{total_samples}h", raw)
    if channels > 1:
        mono = [all_samples[i] for i in range(0, len(all_samples), channels)]
    else:
        mono = list(all_samples)

    resampled = resample_pcm16_linear(mono, rate, DUME_SAMPLE_RATE)
    max_samples = max_duration_s * DUME_SAMPLE_RATE
    if len(resampled) > max_samples:
        resampled = resampled[:max_samples]

    frames: list[bytes] = []
    for offset in range(0, len(resampled), DUME_FRAME_SAMPLES):
        chunk = resampled[offset : offset + DUME_FRAME_SAMPLES]
        frames.append(struct.pack(f"<{len(chunk)}h", *chunk))
    return frames


def synthesize_hannah_wav(
    text: str,
    *,
    tts_fn: Callable[[str, str], bytes] | None = None,
) -> bytes:
    """Synthesize English reply using approved Groq Orpheus Hannah (speaker='hannah')."""
    if tts_fn is not None:
        return tts_fn(text, groq_orpheus.SPEAKER)
    engine = groq_orpheus.GroqOrpheusTTSEngine()
    return engine.synthesize(text, voice=groq_orpheus.SPEAKER)
