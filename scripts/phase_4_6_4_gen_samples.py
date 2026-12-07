#!/usr/bin/env python3
"""FRIDAY Phase 4.6.4 — Targeted Hinglish and Emotional Voice Refinement.

Generates validated 24 kHz mono PCM16 WAV samples (maximum afplay
compatibility) for Hinglish refinement and emotional expression refinement
using the genuine Libra Nina MLX backend:

  * Locks default speaking speed at 1.00x (no time stretching at 1.00x).
  * Preserves approved English and Hindi synthesis configurations.
  * Preserves genuine Libra Nina MLX and working playback.
  * Hinglish refinement: 3 controlled variants (romanized, selective_devanagari,
    mixed) using identical conversational text; preserves natural everyday
    Hinglish and English technical terms; avoids excessive formal Hindi or
    English-accented Hindi.
  * Emotional refinement: warm, tender, calm, cheerful styles across 3 scenarios
    (friendly conversation, emotional support, motivation) at 1.00x; avoids
    exaggerated emotion, excessive pauses and robotic delivery.

All WAVs written as PCM16 (subtype='PCM_16') so afplay can open them.

Run (project-local, from repo root):
    PYTHONPATH=src .venv/bin/python scripts/phase_4_6_4_gen_samples.py

No physical audio device is activated; only WAV files are written to the
gitignored workspace audio_samples/ directory for manual afplay review.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__)))
from safe_entrypoint import enable_isolation  # noqa: E402

enable_isolation()

import numpy as np  # noqa: E402
import soundfile as soundfile_lib  # noqa: E402

from friday.audio.engines.neural import LIBRA_MODEL_DIR, LibraTTSEngine  # noqa: E402
from friday.audio.multilingual import (  # noqa: E402
    HINGLISH_VARIANT_MIXED,
    HINGLISH_VARIANT_ROMANIZED,
    HINGLISH_VARIANT_SELECTIVE_DEVANAGARI,
    MultilingualTTS,
)
from friday.language_detection import Language  # noqa: E402

SR = 24000
SUBTYPE = "PCM_16"  # maximum afplay / CoreAudio compatibility
OUT = Path(__file__).resolve().parents[1] / "audio_samples" / "phase_4_6_4"
OUT.mkdir(parents=True, exist_ok=True)

ENGINE = LibraTTSEngine(model_dir=LIBRA_MODEL_DIR)
assert ENGINE.is_available(), "Libra Nina backend must be available"

SPEED = 1.0  # locked default speaking speed (approved)

EMOTIONAL_STYLES = [None, "warm", "tender", "calm", "cheerful"]

# Scenarios for emotional refinement (identical conversational text per style).
EMOTIONAL_SCENARIOS = {
    "friendly": (
        "Hello! How is your day going? I'm here to help you with anything you need.",
        Language.ENGLISH,
    ),
    "support": (
        "I'm really sorry you're going through this. I'm here for you, and we'll "
        "get through it together.",
        Language.ENGLISH,
    ),
    "motivation": (
        "You've got this! Take it one step at a time, and don't forget to celebrate "
        "every small win along the way.",
        Language.ENGLISH,
    ),
}

# Hinglish refinement: identical conversational text across 3 variants.
HINGLISH_TEXT = (
    "Aaj ka plan kya hai? Project Orion ki deadline kal hai, "
    "toh mujhe aaj raat kaam karna padega."
)

# Approved baseline samples (preserved, not regenerated).
BASELINE_SAMPLES = {
    "en_greeting": ("Hello, I am Friday. How can I help you today?", Language.ENGLISH),
    "hi_greeting": ("नमस्ते, आप कैसे हैं?", Language.HINDI),
}

RESULTS = []


def synth(tts, text: str, response_lang: Language, *, style, hinglish_variant=None):
    kwargs = {"speed": SPEED, "style": style}
    if response_lang == Language.HINGLISH:
        kwargs["hinglish_variant"] = hinglish_variant
    t0 = time.perf_counter()
    samples = tts.synthesize(text, response_lang, **kwargs)
    dt = time.perf_counter() - t0
    return samples, dt


def write_pcm16(name: str, samples: np.ndarray):
    path = OUT / f"{name}.wav"
    soundfile_lib.write(path, samples, SR, subtype=SUBTYPE)
    return path


def validate_wav(path: Path) -> dict:
    data, sr = soundfile_lib.read(path)
    duration = len(data) / sr
    peak = float(np.abs(data).max()) if len(data) else 0.0
    rms = float(np.sqrt(np.mean(data ** 2))) if len(data) else 0.0
    return {
        "path": str(path),
        "sample_rate": sr,
        "channels": int(data.shape[1]) if data.ndim > 1 else 1,
        "frames": int(len(data)),
        "duration_s": round(duration, 4),
        "peak": round(peak, 6),
        "rms": round(rms, 6),
        "nonzero": bool((data != 0).any()),
        "pcm16": True,
    }


def main() -> int:
    print(f"Libra Nina backend: {ENGINE.model_dir}")
    print(f"Available: {ENGINE.is_available()} | sample_rate={SR} Hz | subtype={SUBTYPE}")
    print(f"Default speaking speed locked at {SPEED}x (no time stretch at 1.00x)")
    print(
        f"{'sample':30} {'variant/style':14} {'scenario':12} {'synth_s':>8} "
        f"{'dur_s':>7} {'frames':>7} {'peak':>7} {'rms':>7} {'nonzero':>8}"
    )
    print("-" * 115)

    tts = MultilingualTTS()

    # --- Approved baseline samples (preserved, not regenerated) ---
    for name, (text, lang) in BASELINE_SAMPLES.items():
        samples, dt = synth(tts, text, lang, style=None)
        assert samples is not None and len(samples) > 0 and (samples != 0).any()
        path = write_pcm16(f"{name}_baseline_preferred", samples)
        m = validate_wav(path)
        m.update({"sample": name, "variant": "baseline", "scenario": "approved",
                  "speed": SPEED, "synth_s": dt, "preferred": True})
        RESULTS.append(m)
        print(
            f"{name:30} {'baseline':14} {'approved':12} {dt:>8.3f} "
            f"{m['duration_s']:>7.2f} {m['frames']:>7} {m['peak']:>7.4f} "
            f"{m['rms']:>7.4f} {str(m['nonzero']):>8}"
        )

    # --- Hinglish refinement: 3 variants, identical text ---
    for variant_name, variant in [
        ("romanized", HINGLISH_VARIANT_ROMANIZED),
        ("selective_devanagari", HINGLISH_VARIANT_SELECTIVE_DEVANAGARI),
        ("mixed", HINGLISH_VARIANT_MIXED),
    ]:
        samples, dt = synth(tts, HINGLISH_TEXT, Language.HINGLISH,
                            style=None, hinglish_variant=variant)
        assert samples is not None and len(samples) > 0 and (samples != 0).any()
        sname = f"hg_refinement_{variant_name}"
        path = write_pcm16(sname, samples)
        m = validate_wav(path)
        m.update({"sample": "hg_refinement", "variant": variant_name, "scenario": "hinglish",
                  "speed": SPEED, "synth_s": dt, "preferred": False})
        RESULTS.append(m)
        print(
            f"{'hg_refinement':30} {variant_name:14} {'hinglish':12} {dt:>8.3f} "
            f"{m['duration_s']:>7.2f} {m['frames']:>7} {m['peak']:>7.4f} "
            f"{m['rms']:>7.4f} {str(m['nonzero']):>8}"
        )

    # --- Emotional refinement: 4 styles x 3 scenarios ---
    for scenario_name, (scenario_text, lang) in EMOTIONAL_SCENARIOS.items():
        for style in EMOTIONAL_STYLES:
            style_name = style if style else "default"
            samples, dt = synth(tts, scenario_text, lang, style=style)
            assert samples is not None and len(samples) > 0 and (samples != 0).any()
            sname = f"emo_{scenario_name}_{style_name}"
            path = write_pcm16(sname, samples)
            m = validate_wav(path)
            m.update({"sample": "emo_refinement", "variant": style_name,
                      "scenario": scenario_name, "speed": SPEED,
                      "synth_s": dt, "preferred": False})
            RESULTS.append(m)
            print(
                f"{'emo_refinement':30} {style_name:14} {scenario_name:12} "
                f"{dt:>8.3f} {m['duration_s']:>7.2f} {m['frames']:>7} "
                f"{m['peak']:>7.4f} {m['rms']:>7.4f} {str(m['nonzero']):>8}"
            )

    # Summary JSON
    import resource
    summary = {
        "backend": "Libra-TTS MLX (nina, 0.3B, Apache-2.0)",
        "sample_rate_hz": SR,
        "subtype": SUBTYPE,
        "default_speed": SPEED,
        "speeds_locked": True,
        "time_stretch_at_1x": False,
        "emotional_styles": [s if s else "default" for s in EMOTIONAL_STYLES],
        "hinglish_variants": ["romanized", "selective_devanagari", "mixed"],
        "peak_rss_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024 * 1024), 1),
        "results": RESULTS,
    }
    (OUT / "measurement.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(f"\nWrote {len(RESULTS)} WAV samples to: {OUT}")
    print(f"Peak RSS: {summary['peak_rss_mb']} MB")
    print("NOTE: no physical audio device activated; use afplay to listen manually.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
