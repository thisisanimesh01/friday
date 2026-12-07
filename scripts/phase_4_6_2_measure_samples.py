#!/usr/bin/env python3
"""FRIDAY Phase 4.6.2 — Voice naturalness & Hinglish optimization: measurement.

Measures synthesis latency, RTF and peak RAM for the optimized Libra Nina
pipeline (shared MLX model loaded once), and generates baseline-versus-optimized
WAV samples for English, Hindi and Hinglish (greetings, technical explanations,
emotional responses, natural Hinglish conversation).

Uses the shared Libra-TTS MLX engine (model loaded once, reused across calls)
so synthesis latency excludes the one-time model load.

Run (project-local, from repo root):
    PYTHONPATH=src .venv/bin/python scripts/phase_4_6_2_measure_samples.py

No physical audio device is activated; only WAV files are written to the
gitignored workspace audio_samples/ directory for manual afplay review.
"""

from __future__ import annotations

import json
import os
import resource
import sys
import time
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__)))
from safe_entrypoint import enable_isolation  # noqa: E402

enable_isolation()

import numpy as np  # noqa: E402
import soundfile as sf  # noqa: E402

from friday.audio.engines.neural import LIBRA_MODEL_DIR, LibraTTSEngine  # noqa: E402
from friday.audio.hindi_normalization import normalize_hindi_for_speech  # noqa: E402
from friday.audio.multilingual import (  # noqa: E402
    romanized_to_devanagari,
    speech_normalize,
)
from friday.language_detection import Language  # noqa: E402

SR = 24000
OUT = Path(__file__).resolve().parents[1] / "audio_samples" / "phase_4_6_2"
OUT.mkdir(parents=True, exist_ok=True)

ENGINE = LibraTTSEngine(model_dir=LIBRA_MODEL_DIR)
assert ENGINE.is_available(), "Libra Nina backend must be available"

# ── Sample texts (baseline vs optimized) ────────────────────────────────────
SAMPLES = [
    # (name, english_text, hindi_text_devanagari, hinglish_romanized, category)
    ("en_greeting", "Hello, I am Friday. How can I help you today?",
     "नमस्ते, मैं फ्राइडे हूँ। आज आपकी कैसे मदद कर सकता हूँ?",
     "Hello, main Friday hoon. Aaj aapki kaise madad kar sakta hoon?",
     "greeting"),
    ("en_technical", "The API endpoint returns JSON with a 200 OK status.",
     "API एंडपॉइंट 200 OK स्टेटस के साथ JSON लौटाता है।",
     "API endpoint 200 OK ke saath JSON return karta hai.",
     "technical"),
    ("en_emotional", "I'm really sorry about that. Let me fix it right away.",
     "मैं वास्तव में इसके लिए माफ़ी चाहता हूँ। मैं इसे तुरंत ठीक कर दूंगा।",
     "I'm really sorry about that. Main ise theek kar deta hoon.",
     "emotional"),
    ("hg_conversation", None, None,
     "Aaj ka plan kya hai? Project Orion ki deadline kal hai.",
     "hinglish_conv"),
]

# ── Baseline normalization (4.6.1 behavior) ─────────────────────────────────
def _baseline_normalize(text: str, lang: Language) -> str:
    """Replicate the pre-4.6.2 behavior: Hinglish -> Devanagari + hi, no pause tags."""
    from friday.audio.multilingual import expand_abbrev
    if lang == Language.HINDI:
        out, _ = romanized_to_devanagari(text)
        return normalize_hindi_for_speech(out)
    if lang == Language.HINGLISH:
        out, _ = romanized_to_devanagari(text)
        return normalize_hindi_for_speech(out)
    # English: abbrev + whitespace only (no pause tags).
    out = expand_abbrev(text)
    return re_collapse(out)


def re_collapse(text: str) -> str:
    import re
    return re.sub(r"\s+", " ", text or "").strip()


# ── Measurement ─────────────────────────────────────────────────────────────
def synth_with_engine(engine, text: str, lang_code: str, speed=None, style=None):
    t0 = time.perf_counter()
    samples = engine.synthesize(text, voice=engine.VOICE_NAME, lang=lang_code,
                                speed=speed, style=style)
    dt = time.perf_counter() - t0
    return samples, dt


def metrics(samples: np.ndarray, dt: float) -> dict:
    duration = len(samples) / SR
    rtf = dt / duration if duration > 0 else 0.0
    peak = float(np.abs(samples).max()) if len(samples) else 0.0
    rms = float(np.sqrt(np.mean(samples ** 2))) if len(samples) else 0.0
    return {"duration_s": duration, "synth_s": dt, "rtf": rtf,
            "peak": peak, "rms": rms}


def write_wav(name: str, samples: np.ndarray):
    sf.write(OUT / f"{name}.wav", samples, SR)


def peak_rss_mb() -> float:
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024 * 1024)


def main() -> int:
    print(f"Libra Nina backend: {ENGINE.model_dir}")
    print(f"Available: {ENGINE.is_available()} | sample_rate={SR} Hz")
    print(f"{'sample':24} {'category':12} {'mode':10} {'synth_s':>8} {'dur_s':>7} {'RTF':>6} {'peak':>7} {'rms':>7} {'lang':>5}")
    print("-" * 105)

    results = []
    for name, en_txt, hi_txt, hg_txt, cat in SAMPLES:
        cases = []
        if en_txt is not None:
            cases.append((f"{name}_baseline_en", en_txt, "en", _baseline_normalize(en_txt, Language.ENGLISH)))
            cases.append((f"{name}_optimized_en", en_txt, "en", speech_normalize(en_txt, Language.ENGLISH)))
        if hi_txt is not None:
            cases.append((f"{name}_baseline_hi", hi_txt, "hi", _baseline_normalize(hi_txt, Language.HINDI)))
            cases.append((f"{name}_optimized_hi", hi_txt, "hi", speech_normalize(hi_txt, Language.HINDI)))
        if hg_txt is not None:
            cases.append((f"{name}_baseline_hg", hg_txt, "hi", _baseline_normalize(hg_txt, Language.HINGLISH)))
            cases.append((f"{name}_optimized_hg", hg_txt, "en", speech_normalize(hg_txt, Language.HINGLISH)))

        for fname, raw, lang_code, norm in cases:
            samples, dt = synth_with_engine(ENGINE, norm, lang_code)
            m = metrics(samples, dt)
            m["sample"] = name
            m["category"] = cat
            m["mode"] = "baseline" if "baseline" in fname else "optimized"
            m["lang"] = lang_code
            m["text"] = norm
            results.append(m)
            write_wav(fname, samples)
            print(f"{fname:24} {cat:12} {m['mode']:10} {m['synth_s']:>8.3f} {m['duration_s']:>7.2f} "
                  f"{m['rtf']:>6.3f} {m['peak']:>7.4f} {m['rms']:>7.4f} {lang_code:>5}  | {norm[:60]}")

    # Speed sweep on optimized English greeting
    print("\nSpeed sweep (en_greeting_optimized_en):")
    base = next(r for r in results if r["sample"] == "en_greeting" and r["mode"] == "optimized" and r["lang"] == "en")
    text = base["text"]
    for sp in [0.8, 1.0, 1.2]:
        s, dt = synth_with_engine(ENGINE, text, "en", speed=sp)
        m = metrics(s, dt)
        print(f"  speed={sp}: synth={dt:.3f}s dur={m['duration_s']:.2f}s RTF={m['rtf']:.3f} samples={len(s)}")

    # Style sweep
    print("\nStyle sweep (en_emotional_optimized_en):")
    emo = next(r for r in results if r["sample"] == "en_emotional" and r["mode"] == "optimized" and r["lang"] == "en")
    text = emo["text"]
    for style in [None, "warm", "cheerful", "calm", "serious"]:
        s, dt = synth_with_engine(ENGINE, text, "en", style=style)
        m = metrics(s, dt)
        print(f"  style={style}: synth={dt:.3f}s dur={m['duration_s']:.2f}s RTF={m['rtf']:.3f}")

    peak = peak_rss_mb()
    print(f"\nPeak RSS: {peak:.1f} MB")
    print(f"WAV samples written to: {OUT}")
    print("NOTE: no physical audio device activated; use afplay to listen manually.")

    # Summary JSON
    summary = {
        "backend": "Libra-TTS MLX (nina, 0.3B, Apache-2.0)",
        "sample_rate_hz": SR,
        "model_reuse": "shared engine (loaded once)",
        "peak_rss_mb": round(peak, 1),
        "results": results,
    }
    (OUT / "measurement.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
