#!/usr/bin/env python3
"""FRIDAY H.5 — Generate local Hindi voice audition samples (no playback).

Synthesizes identical sample sentences for each shortlisted **native Kokoro
Hindi female voice** (``hf_alpha`` / ``hf_beta``) so the user can compare
naturalness, pauses, pronunciation, latency and resource usage by ear.

Safety / privacy:
  * Fully offline; uses the already-installed Kokoro-82M ONNX model.
  * Writes WAV files to a workspace-local, gitignored directory only.
  * Never opens the microphone or speakers, never uploads audio or embeddings.

Usage:
    PYTHONPATH=src .venv/bin/python scripts/h5_hindi_voice_audition.py
    # then, per the printed instructions:
    afplay .h5_voice_samples/hf_alpha/01_greeting.wav
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import numpy as np

# Ensure the package is importable when run as a script.
_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "src"))

from friday.audio.engines.neural import NeuralTTSEngine  # noqa: E402
from friday.audio.hindi_normalization import normalize_hindi_for_speech  # noqa: E402
from friday.audio.multilingual import HINDI_VOICE_CANDIDATES  # noqa: E402

OUT_DIR = _ROOT / ".h5_voice_samples"
SAMPLE_RATE = 24000

# Identical sentences per category (H.5 §5). Danda punctuation is included in
# the multi-sentence category to exercise pause handling.
SAMPLES: list[tuple[str, str]] = [
    ("01_greeting", "नमस्ते फ्राइडे, आज आप कैसी हैं?"),
    ("02_warm", "कितना अच्छा लगा आपसे मिलकर। आपकी बातें सुनकर दिन और भी ख़ास हो गया।"),
    ("03_reassurance", "चिंता मत कीजिए, सब ठीक हो जाएगा। मैं आपके साथ हूँ, आप अकेले नहीं हैं।"),
    ("04_science", "प्रकाश वायु में लगभग तीन लाख किलोमीटर प्रति सेकंड की गति से चलता है।"),
    ("05_humour", "मैंने सोचा था कि मैं बहुत तेज़ हूँ, फिर उसने कहा कि तुम तो अभी लोड हो रही हो।"),
    ("06_numbers", "यह 500 रुपये है, और उस पर 18 प्रतिशत टैक्स लगेगा। कुल 590 रुपये होंगे।"),
    ("07_mixed", "मेरा project Orion में AI और machine learning का उपयोग करता है।"),
    ("08_danda", "यह पहला वाक्य है। यह दूसरा वाक्य है। अब तीसरा वाक्य आ रहा है।"),
]


def _write_wav(path: Path, samples: np.ndarray) -> None:
    import soundfile as sf

    sf.write(str(path), samples, SAMPLE_RATE)


def main() -> int:
    engine = NeuralTTSEngine()
    if not engine.is_available():
        print("Kokoro neural TTS is not available; cannot generate samples.", file=sys.stderr)
        return 2

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    manifest: list[dict] = []
    for voice in HINDI_VOICE_CANDIDATES:
        vdir = OUT_DIR / voice
        vdir.mkdir(parents=True, exist_ok=True)
        for name, sentence in SAMPLES:
            spoken = normalize_hindi_for_speech(sentence)
            started = time.perf_counter()
            samples = engine.synthesize(spoken, speed=1.0, voice_vector=voice, lang="hi")
            synth_ms = (time.perf_counter() - started) * 1000.0
            if samples is None:
                print(f"[skip] {voice}/{name}: synthesis failed", file=sys.stderr)
                continue
            samples = np.asarray(samples, dtype=np.float32)
            # Peak-normalize lightly to avoid clipping without changing timbre.
            peak = float(np.max(np.abs(samples))) or 1.0
            if peak > 0.99:
                samples = samples * (0.99 / peak)
            path = vdir / f"{name}.wav"
            _write_wav(path, samples)
            dur = len(samples) / SAMPLE_RATE
            manifest.append({
                "voice": voice,
                "sample": name,
                "file": str(path.relative_to(_ROOT)),
                "duration_s": round(dur, 2),
                "synth_ms": round(synth_ms, 1),
                "rtf": round(synth_ms / 1000.0 / dur, 3) if dur else None,
            })
            print(f"[ok] {voice}/{name}.wav  {dur:.2f}s  rtf={manifest[-1]['rtf']}")

    (OUT_DIR / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    print("\n=== Playback instructions (no auto-play) ===")
    print("Compare the two native Kokoro Hindi female voices:\n")
    for voice in HINDI_VOICE_CANDIDATES:
        print(f"# {voice}")
        for name, _ in SAMPLES:
            print(f"afplay {OUT_DIR.relative_to(_ROOT)}/{voice}/{name}.wav")
        print()
    print(f"Manifest: {OUT_DIR.relative_to(_ROOT)}/manifest.json")
    print("Selection stays provisional until your listening approval.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())