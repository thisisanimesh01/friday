"""FRIDAY H.5 — Prosody (speed + softness) unit tests (deterministic, no model).

Verifies the pitch-preserving time stretch and the conservative softness
processing used to refine the provisional Rumik ``Ira`` voice:

  * ``time_stretch`` scales length by ``1/rate`` and preserves pitch.
  * ``soften`` preserves loudness (does not simply lower volume) and reduces
    high-frequency energy (harshness).
  * ``refine`` composes both and is a no-op at neutral values.
  * The rumik engine exposes configurable ``speed`` / ``softness`` (env + args).
"""

from __future__ import annotations

import numpy as np

from friday.audio.prosody import DEFAULT_SOFTNESS, DEFAULT_SPEED, refine, soften, time_stretch
from friday.language_detection import Language  # noqa: F401  (import sanity)


def _tone(sr: int = 24000, freq: float = 220.0, dur: float = 1.0) -> np.ndarray:
    t = np.arange(int(sr * dur)) / sr
    return (0.5 * np.sin(2 * np.pi * freq * t) + 0.2 * np.sin(2 * np.pi * 2 * freq * t)).astype(
        np.float32
    )


def _peak_freq(sig: np.ndarray, sr: int = 24000) -> float:
    spec = np.abs(np.fft.rfft(sig * np.hanning(len(sig))))
    freqs = np.fft.rfftfreq(len(sig), 1.0 / sr)
    return float(freqs[int(np.argmax(spec))])


def test_time_stretch_length_scales():
    x = _tone()
    for rate in (1.10, 1.15, 1.20):
        y = time_stretch(x, rate)
        assert abs(len(y) / len(x) - 1.0 / rate) < 0.01


def test_time_stretch_preserves_pitch():
    x = _tone(freq=220.0)
    y = time_stretch(x, 1.15)
    assert abs(_peak_freq(y) - 220.0) < 5.0


def test_time_stretch_neutral_is_copy():
    x = _tone()
    y = time_stretch(x, 1.0)
    assert np.array_equal(x, y)


def test_soften_preserves_loudness():
    x = _tone()
    y = soften(x, amount=0.5)
    rms_in = float(np.sqrt(np.mean(x.astype(np.float64) ** 2)))
    rms_out = float(np.sqrt(np.mean(y.astype(np.float64) ** 2)))
    assert abs(rms_in - rms_out) / rms_in < 0.05


def test_soften_reduces_high_frequency_energy():
    sr = 24000
    t = np.arange(sr) / sr
    # High-frequency-heavy signal.
    x = (0.4 * np.sin(2 * np.pi * 6000 * t)).astype(np.float32)
    y = soften(x, amount=1.0)

    def hf_energy(sig):
        spec = np.abs(np.fft.rfft(sig))
        freqs = np.fft.rfftfreq(len(sig), 1.0 / sr)
        return float(np.sum(spec[freqs > 4000] ** 2))

    assert hf_energy(y) < hf_energy(x)


def test_soften_zero_is_noop():
    x = _tone()
    assert np.array_equal(soften(x, amount=0.0), x)


def test_refine_composes_speed_and_softness():
    x = _tone()
    y = refine(x, speed=1.15, softness=0.5)
    assert abs(len(y) / len(x) - 1.0 / 1.15) < 0.01
    assert np.max(np.abs(y)) <= 1.0


def test_refine_neutral_is_identity():
    x = _tone()
    y = refine(x, speed=1.0, softness=0.0)
    assert np.array_equal(x, y)


def test_defaults_are_h5_candidates():
    assert DEFAULT_SPEED == 1.15
    assert 0.0 < DEFAULT_SOFTNESS <= 1.0


def test_rumik_engine_configurable_speed_softness():
    from friday.audio.engines.rumik import RumikTTSEngine

    eng = RumikTTSEngine(model_path="/nonexistent/rumik", speed=1.20, softness=0.7)
    assert eng.speed == 1.20
    assert eng.softness == 0.7
    # Missing weights -> unavailable, no import side effects.
    assert eng.is_available() is False


def test_rumik_engine_env_override(monkeypatch):
    from friday.audio.engines.rumik import RumikTTSEngine

    monkeypatch.setenv("FRIDAY_RUMIK_SPEED", "1.10")
    monkeypatch.setenv("FRIDAY_RUMIK_SOFTNESS", "0.3")
    eng = RumikTTSEngine(model_path="/nonexistent/rumik")
    assert eng.speed == 1.10
    assert eng.softness == 0.3
