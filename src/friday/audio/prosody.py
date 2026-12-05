"""FRIDAY H.5 — Prosody refinement for the native bilingual (rumik) voice.

Two conservative, **pitch-preserving** post-processing controls are provided so
the provisional Rumik ``Ira`` voice can be made faster and softer without
changing voice identity, pronunciation or language transitions:

  * :func:`time_stretch` — WSOLA (waveform-similarity overlap-add) time
    stretching. ``rate > 1`` shortens the clip (faster delivery) while keeping
    the original pitch and timbre. This is *not* a playback-sample-rate change
    (which would shift pitch); it is a genuine pitch-preserving stretch.
  * :func:`soften` — conservative harshness/dynamics shaping: a gentle
    high-shelf cut, a mild low-pass to tame sibilance, and soft-knee dynamics
    with **make-up gain** so the result is *not* quieter (softness is not lower
    volume). No aggressive compression, no artificial pitch shift, no robotic
    artefacts.

Everything is pure ``numpy`` (no SciPy / librosa dependency) so the same code
runs in the stable ``.venv`` used by the test-suite and in the H.5 ``.venv-h5``
MLX environment. All functions are deterministic and side-effect free and never
touch the microphone or speakers.
"""

from __future__ import annotations

import numpy as np

__all__ = [
    "time_stretch",
    "soften",
    "refine",
    "DEFAULT_SPEED",
    "DEFAULT_SOFTNESS",
]

# 1.15x is the H.5 initial speed candidate (user asked for a faster delivery).
DEFAULT_SPEED = 1.15
# Mild softness (0.0 = off, 1.0 = maximum conservative shaping).
DEFAULT_SOFTNESS = 0.5


def _as_float32(x: np.ndarray) -> np.ndarray:
    return np.asarray(x, dtype=np.float32).reshape(-1)


def time_stretch(samples: np.ndarray, rate: float, *, frame_ms: float = 40.0,
                 sample_rate: int = 24000) -> np.ndarray:
    """Pitch-preserving WSOLA time stretch.

    ``rate > 1`` produces a shorter (faster) clip, ``rate < 1`` a longer
    (slower) one; ``rate == 1`` is a no-op copy. Pitch and voice identity are
    preserved (this is *not* a sample-rate change).
    """
    x = _as_float32(samples)
    if x.size == 0 or abs(float(rate) - 1.0) < 1e-4:
        return x.copy()
    rate = float(rate)
    if rate <= 0.0:
        raise ValueError("rate must be positive")

    frame = max(32, int(round(sample_rate * frame_ms / 1000.0)))
    # Synthesis hop is fixed at 50% of the frame; the analysis hop scales with
    # the rate so the output length is input_length / rate.
    hs = frame // 2
    ha = hs * rate
    tol = max(1, frame // 2)
    # Periodic Hann window for smooth overlap-add.
    win = np.hanning(frame + 1)[:-1].astype(np.float32)

    n = x.size
    out_len = max(1, int(n / rate))
    # Buffers carry one extra frame of headroom for the final overlap-add.
    y = np.zeros(out_len + frame, dtype=np.float32)
    wsum = np.zeros(out_len + frame, dtype=np.float32)

    # Natural continuation template: the tail of the frame we just wrote, used
    # to pick the most phase-coherent next analysis frame (WSOLA similarity).
    prev_tail = x[: min(frame, n)].astype(np.float32)
    in_pos = 0.0
    out_pos = 0
    first = True

    while True:
        center = int(round(in_pos))
        if center >= n:
            break
        if first:
            seg_start = 0
            first = False
        else:
            # Search +/- tol around the nominal analysis position for the offset
            # whose frame best matches the previous frame's natural continuation.
            lo = max(0, center - tol)
            hi = min(n - frame, center + tol)
            if hi < lo:
                seg_start = min(center, max(0, n - frame))
            else:
                target = prev_tail
                best_off = center
                best_score = -np.inf
                # Coarse-to-fine normalised cross-correlation.
                for off in range(lo, hi + 1):
                    cand = x[off: off + frame]
                    if cand.size < frame:
                        continue
                    score = float(np.dot(cand, target))
                    if score > best_score:
                        best_score = score
                        best_off = off
                seg_start = best_off

        seg = x[seg_start: seg_start + frame]
        if seg.size < frame:
            seg = np.pad(seg, (0, frame - seg.size))
        y[out_pos: out_pos + frame] += seg * win
        wsum[out_pos: out_pos + frame] += win
        # Template for the next iteration is the tail of the frame just placed.
        prev_tail = x[seg_start + hs: seg_start + hs + frame]
        if prev_tail.size < frame:
            prev_tail = np.pad(prev_tail, (0, frame - prev_tail.size))

        in_pos += ha
        out_pos += hs
        if out_pos + frame > y.size:
            break

    nz = wsum > 1e-6
    y[nz] /= wsum[nz]
    return y[:out_len].astype(np.float32)


def _biquad_high_shelf(x: np.ndarray, sr: int, f0: float, gain_db: float,
                       q: float = 0.707) -> np.ndarray:
    """RBJ cookbook high-shelf biquad (pure numpy)."""
    a = np.power(10.0, gain_db / 40.0)
    w0 = 2.0 * np.pi * f0 / sr
    cosw = np.cos(w0)
    sinw = np.sin(w0)
    alpha = sinw / (2.0 * q)
    beta = 2.0 * np.sqrt(a) * alpha
    b0 = a * ((a + 1) + (a - 1) * cosw + beta)
    b1 = -2 * a * ((a - 1) + (a + 1) * cosw)
    b2 = a * ((a + 1) + (a - 1) * cosw - beta)
    a0 = (a + 1) - (a - 1) * cosw + beta
    a1 = 2 * ((a - 1) - (a + 1) * cosw)
    a2 = (a + 1) - (a - 1) * cosw - beta
    b = np.array([b0, b1, b2], dtype=np.float64) / a0
    a = np.array([1.0, a1 / a0, a2 / a0], dtype=np.float64)
    return _lfilter(b, a, x)


def _biquad_lowpass(x: np.ndarray, sr: int, f0: float, q: float = 0.707) -> np.ndarray:
    """RBJ cookbook low-pass biquad (pure numpy)."""
    w0 = 2.0 * np.pi * f0 / sr
    cosw = np.cos(w0)
    sinw = np.sin(w0)
    alpha = sinw / (2.0 * q)
    b0 = (1 - cosw) / 2
    b1 = 1 - cosw
    b2 = (1 - cosw) / 2
    a0 = 1 + alpha
    a1 = -2 * cosw
    a2 = 1 - alpha
    b = np.array([b0, b1, b2], dtype=np.float64) / a0
    a = np.array([1.0, a1 / a0, a2 / a0], dtype=np.float64)
    return _lfilter(b, a, x)


def _lfilter(b: np.ndarray, a: np.ndarray, x: np.ndarray) -> np.ndarray:
    """Direct-form-I IIR filter (pure numpy, single channel)."""
    x = _as_float32(x)
    y = np.empty_like(x)
    b0, b1, b2 = b
    a1, a2 = a[1], a[2]
    x1 = x2 = y1 = y2 = 0.0
    for i in range(x.size):
        xi = float(x[i])
        yi = b0 * xi + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
        y[i] = yi
        x2, x1 = x1, xi
        y2, y1 = y1, yi
    return y


def _soft_knee_compress(x: np.ndarray, sr: int, threshold_db: float,
                        ratio: float, attack_ms: float, release_ms: float) -> np.ndarray:
    """Gentle feed-forward compressor with a soft knee (pure numpy)."""
    # Envelope follower on the absolute signal (one-pole attack/release).
    env = np.abs(x)
    a_att = np.exp(-1.0 / (sr * attack_ms / 1000.0))
    a_rel = np.exp(-1.0 / (sr * release_ms / 1000.0))
    # Vectorised one-pole via a simple loop over a decimated envelope would be
    # lossy; a full loop is fine for our short clips.
    smooth = np.empty_like(env)
    e = 0.0
    for i in range(env.size):
        v = env[i]
        coeff = a_att if v > e else a_rel
        e = coeff * e + (1.0 - coeff) * v
        smooth[i] = e
    eps = 1e-9
    level_db = 20.0 * np.log10(smooth + eps)
    over = level_db - threshold_db
    # Soft knee of 6 dB around the threshold.
    knee = 6.0
    gain_db = np.zeros_like(level_db)
    below = over <= -knee / 2.0
    above = over >= knee / 2.0
    mid = ~(below | above)
    gain_db[above] = over[above] * (1.0 - 1.0 / ratio)
    gain_db[mid] = (1.0 - 1.0 / ratio) * (over[mid] + knee / 2.0) ** 2 / (2.0 * knee)
    gain = np.power(10.0, gain_db / 20.0).astype(np.float32)
    return x * gain


def soften(samples: np.ndarray, *, sample_rate: int = 24000, amount: float = DEFAULT_SOFTNESS,
           makeup: bool = True) -> np.ndarray:
    """Conservative harshness/dynamics softening with loudness preservation.

    ``amount`` in ``[0, 1]`` scales the effect (0 = no change). The processing
    is deliberately mild: a small high-shelf cut, a gentle low-pass to reduce
    sibilance, and soft-knee dynamics. Make-up gain restores the original RMS so
    the voice is **not** simply quieter.
    """
    x = _as_float32(samples)
    if x.size == 0 or amount <= 0.0:
        return x.copy()
    amount = float(min(1.0, max(0.0, amount)))
    sr = int(sample_rate)
    in_rms = float(np.sqrt(np.mean(x.astype(np.float64) ** 2)) + 1e-12)

    # 1) Gentle high-shelf cut above ~3.8 kHz (tames harshness / sibilance).
    y = _biquad_high_shelf(x, sr, 3800.0, gain_db=-2.5 * amount)
    # 2) Mild low-pass to soften the top octave further.
    y = _biquad_lowpass(y, sr, 7600.0, q=0.6)
    # 3) Soft-knee dynamics (very gentle, only catches peaks).
    y = _soft_knee_compress(y, sr, threshold_db=-18.0, ratio=1.5,
                            attack_ms=12.0, release_ms=180.0)
    # Blend a little of the dry signal back to avoid over-filtering.
    y = (1.0 - 0.25 * amount) * y + (0.25 * amount) * x

    if makeup:
        out_rms = float(np.sqrt(np.mean(y.astype(np.float64) ** 2)) + 1e-12)
        y = y * (in_rms / out_rms)
    # Guard against clipping from make-up.
    peak = float(np.max(np.abs(y)) + 1e-12)
    if peak > 0.999:
        y = y * (0.999 / peak)
    return y.astype(np.float32)


def refine(samples: np.ndarray, *, speed: float = DEFAULT_SPEED,
           softness: float = DEFAULT_SOFTNESS, sample_rate: int = 24000) -> np.ndarray:
    """Apply speed (pitch-preserving) then softness to ``samples``.

    Order matters: time-stretch first (so the compressor sees the final
    envelope), then soften. Both are no-ops at their neutral values.
    """
    y = _as_float32(samples)
    if abs(float(speed) - 1.0) >= 1e-4:
        y = time_stretch(y, speed, sample_rate=sample_rate)
    if float(softness) > 0.0:
        y = soften(y, sample_rate=sample_rate, amount=softness)
    return y.astype(np.float32)