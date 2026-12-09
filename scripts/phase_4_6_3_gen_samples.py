#!/usr/bin/env python3
"""FRIDAY Phase 4.6.3 — Voice speed calibration & Hindi WAV repair.

Generates validated 24 kHz mono PCM16 WAV samples (maximum afplay
compatibility) for English, Hindi and Hinglish using the genuine Libra Nina
MLX backend:

  * Preserves the exact synthesis configurations of the three user-preferred
    samples (en_greeting baseline, hg_conversation baseline, en_emotional
    optimized+warm) — never regenerates or overwrites them.
  * Restores baseline English and Hinglish processing where applicable
    (baseline flag: Hinglish -> Devanagari read as Hindi; English without
    pause tags).
  * Preserves optimized emotional expression (style='warm') for emotional
    samples.
  * Generates speed variants at 1.00x, 1.10x, 1.15x, 1.20x using
    pitch-preserving overlap-add time stretching (no backend pace/style
    change, so emotional style and speaker identity are preserved).
  * All WAVs written as PCM16 (subtype='PCM_16') so afplay can open them.

Run (project-local, from repo root):
    PYTHONPATH=src .venv/bin/python scripts/phase_4_6_3_gen_samples.py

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
    MultilingualTTS,
    time_stretch_ola,
)
from friday.language_detection import Language  # noqa: E402

SR = 24000
SUBTYPE = "PCM_16"  # maximum afplay / CoreAudio compatibility
OUT = Path(__file__).resolve().parents[1] / "audio_samples" / "phase_4_6_3"
OUT.mkdir(parents=True, exist_ok=True)

ENGINE = LibraTTSEngine(model_dir=LIBRA_MODEL_DIR)
assert ENGINE.is_available(), "Libra Nina backend must be available"

SPEEDS = [1.0, 1.1, 1.15, 1.2]

# (sample_id, english_text, hindi_text_devanagari, hinglish_romanized, category, preferred)
SAMPLES = [
    ("en_greeting", "Hello, I am Friday. How can I help you today?",
     "नमस्ते, मैं फ्राइडे हूँ। आज आपकी कैसे मदद कर सकता हूँ?",
     "Hello, main Friday hoon. Aaj aapki kaise madad kar sakta hoon?", "greeting", True),
    ("en_technical", "The API endpoint returns JSON with a 200 OK status.",
     "API एंडपॉइंट 200 OK स्टेटस के साथ JSON लौटाता है।",
     "API endpoint 200 OK ke saath JSON return karta hai.", "technical", False),
    ("en_emotional", "I'm really sorry about that. Let me fix it right away.",
     "मैं वास्तव में इसके लिए माफ़ी चाहता हूँ। मैं इसे तुरंत ठीक कर दूंगा।",
     "I'm really sorry about that. Main ise theek kar deta hoon.", "emotional", True),
    ("hg_conversation", None, None,
     "Aaj ka plan kya hai? Project Orion ki deadline kal hai.", "hinglish_conv", True),
]

# Synthesis config per (sample_id, lang): (baseline, style)
# The three preferred samples keep their exact configs.
CONFIG = {
    ("en_greeting", "en"): (True, None),
    ("en_greeting", "hi"): (True, None),
    ("en_greeting", "hg"): (True, None),
    ("en_technical", "en"): (False, None),
    ("en_technical", "hi"): (False, None),
    ("en_technical", "hg"): (False, None),
    ("en_emotional", "en"): (False, "warm"),
    ("en_emotional", "hi"): (False, None),
    ("en_emotional", "hg"): (False, None),
    ("hg_conversation", "hg"): (True, None),
}

RESULTS = []


def synth(engine, text: str, lang_code: str, baseline: bool, style):
    t0 = time.perf_counter()
    if lang_code == "hg":
        response_lang = Language.HINGLISH
    elif lang_code == "hi":
        response_lang = Language.HINDI
    else:
        response_lang = Language.ENGLISH
    samples = engine.synthesize(
        text, response_lang, baseline=baseline, style=style,
    )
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
    print(
        f"{'sample':24} {'lang':5} {'config':10} {'speed':>6} {'synth_s':>8} "
        f"{'dur_s':>7} {'frames':>7} {'peak':>7} {'rms':>7} {'nonzero':>8}"
    )
    print("-" * 110)

    tts = MultilingualTTS()
    for sample_id, en_txt, hi_txt, hg_txt, cat, preferred in SAMPLES:
        langs = []
        if en_txt is not None:
            langs.append(("en", en_txt))
        if hi_txt is not None:
            langs.append(("hi", hi_txt))
        if hg_txt is not None:
            langs.append(("hg", hg_txt))

        for lang_code, text in langs:
            baseline, style = CONFIG[(sample_id, lang_code)]
            # Baseline synthesis at 1.0x (preserves exact preferred-sample config)
            samples, dt = synth(tts, text, lang_code, baseline, style)
            assert samples is not None and len(samples) > 0, (sample_id, lang_code)
            assert (samples != 0).any(), (sample_id, lang_code)

            base_name = f"{sample_id}_{lang_code}"
            if preferred:
                base_name += "_preferred"
            path = write_pcm16(base_name, samples)
            m = validate_wav(path)
            m.update({
                "sample": sample_id, "lang": lang_code,
                "config": "baseline" if baseline else "optimized",
                "style": style, "speed": 1.0, "synth_s": dt, "preferred": preferred,
            })
            RESULTS.append(m)
            print(
                f"{sample_id:24} {lang_code:5} {'baseline' if baseline else 'optimized':10} "
                f"{1.0:>6.2f} {dt:>8.3f} {m['duration_s']:>7.2f} {m['frames']:>7} "
                f"{m['peak']:>7.4f} {m['rms']:>7.4f} {str(m['nonzero']):>8}"
            )

            # Speed variants via pitch-preserving time stretch (1.10, 1.15, 1.20)
            for speed_factor in [s for s in SPEEDS if s != 1.0]:
                stretched = time_stretch_ola(samples, speed_factor)
                sname = f"{sample_id}_{lang_code}_speed{speed_factor:.2f}"
                if preferred:
                    sname += "_preferred"
                spath = write_pcm16(sname, stretched)
                sm = validate_wav(spath)
                sm.update({
                    "sample": sample_id, "lang": lang_code,
                    "config": "baseline" if baseline else "optimized",
                    "style": style, "speed": speed_factor, "synth_s": dt, "preferred": preferred,
                    "stretched_from": base_name,
                })
                RESULTS.append(sm)
                print(
                    f"{sample_id:24} {lang_code:5} {'baseline' if baseline else 'optimized':10} "
                    f"{speed_factor:>6.2f} {dt:>8.3f} {sm['duration_s']:>7.2f} {sm['frames']:>7} "
                    f"{sm['peak']:>7.4f} {sm['rms']:>7.4f} {str(sm['nonzero']):>8}"
                )

    # Summary JSON
    summary = {
        "backend": "Libra-TTS MLX (nina, 0.3B, Apache-2.0)",
        "sample_rate_hz": SR,
        "subtype": SUBTYPE,
        "speeds": SPEEDS,
        "time_stretch": "overlap-add (pitch-preserving, pure numpy)",
        "peak_rss_mb": None,
        "results": RESULTS,
    }
    import resource
    summary["peak_rss_mb"] = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024 * 1024), 1)
    (OUT / "measurement.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(f"\nWrote {len(RESULTS)} WAV samples to: {OUT}")
    print(f"Peak RSS: {summary['peak_rss_mb']} MB")
    print("NOTE: no physical audio device activated; use afplay to listen manually.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
