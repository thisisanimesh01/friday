#!/usr/bin/env python3
"""FRIDAY H.5 — Generate local natural-Hinglish voice audition samples (no playback).

Synthesizes the **same 8 matched Hinglish sentences** (H.5 §5) for each
shortlisted **native Kokoro Hindi female voice** so the user can compare
naturalness, smooth Hindi-English transitions, pronunciation, pauses, latency
and resource usage by ear. ``hf_beta`` is the user-preferred voice;
``hf_alpha`` is generated only as a matched reference.

Safety / privacy:
  * Fully offline; uses the already-installed Kokoro-82M ONNX model.
  * Writes WAV files to a workspace-local, gitignored directory only.
  * Never opens the microphone or speakers, never uploads audio or embeddings.

Usage:
    PYTHONPATH=src .venv/bin/python scripts/h5_hindi_voice_audition.py
    # then, per the printed instructions:
    afplay .h5_voice_samples/hf_beta/01_mood.wav
"""

from __future__ import annotations

import json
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

# The 8 matched Hinglish sentences (H.5 §5). They exercise greeting/mood,
# work completion, a technical term, reassurance, planning, numbers/currency,
# a coding sentence and a farewell, with danda punctuation in the multi-clause
# farewell to exercise pause handling.
SAMPLES: list[tuple[str, str]] = [
    ("01_mood", "Hey, आज तुम्हारा mood कैसा है?"),
    ("02_work_done", "तुम्हारा काम complete हो गया है।"),
    ("03_ai", "Artificial intelligence को आसान language में समझते हैं।"),
    ("04_reassure", "Don't worry, मैं तुम्हारी help कर दूँगी।"),
    ("05_plan", "आज का plan क्या है?"),
    ("06_battery", "तुम्हारे laptop की battery 75 percent है।"),
    ("07_python", "Python में इस problem को solve करना काफी easy है।"),
    ("08_farewell", "ठीक है, फिर बाद में बात करते हैं।"),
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
                "text": sentence,
                "spoken": spoken,
                "duration_s": round(dur, 2),
                "synth_ms": round(synth_ms, 1),
                "rtf": round(synth_ms / 1000.0 / dur, 3) if dur else None,
            })
            print(f"[ok] {voice}/{name}.wav  {dur:.2f}s  rtf={manifest[-1]['rtf']}")

    (OUT_DIR / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")

    preferred = HINDI_VOICE_CANDIDATES[0]
    print("\n=== Playback instructions (no auto-play) ===")
    print(f"Preferred voice: {preferred} (user preference). Reference: {HINDI_VOICE_CANDIDATES[1:]}\n")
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