#!/usr/bin/env python3
"""FRIDAY H.5 — Generate local Hinglish code-switch audition samples (no playback).

The user rejected ``hf_beta`` for Hinglish because English words are pronounced
poorly (H.5 §1). Root cause: the whole mixed sentence is synthesized in one
``lang="hi"`` pass with the Hindi-native voice, so embedded English words are read
through the Hindi phonemizer (British-ish phonemes, Hindi timbre).

This script generates **matched** samples for the same sentences so the user can
judge by ear whether the bounded, language-aware phonemization (H.5 §3) fixes the
English pronunciation while keeping **one consistent voice**:

  * ``current``    — approved default: one ``lang="hi"`` segment per sentence.
  * ``codeswitch`` — provisional: per-script runs (English runs ``en-us``,
                     Hindi runs ``hi``) with the SAME native Hindi voice.

Safety / privacy:
  * Fully offline; uses the already-installed Kokoro-82M ONNX model (one load).
  * Writes WAV files to a workspace-local, gitignored directory only.
  * Never opens the microphone or speakers, never uploads audio or embeddings.

Usage:
    PYTHONPATH=src .venv/bin/python scripts/h5_hinglish_codeswitch_audition.py
    # then, per the printed instructions (no auto-play):
    afplay .h5_voice_samples/codeswitch/current/01_mood.wav
    afplay .h5_voice_samples/codeswitch/codeswitch/01_mood.wav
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

from friday.audio.multilingual import MultilingualTTS  # noqa: E402
from friday.language_detection import Language  # noqa: E402

OUT_DIR = _ROOT / ".h5_voice_samples" / "codeswitch"
SAMPLE_RATE = 24000

# The 8 matched Hinglish sentences (H.5 §6), each exercising a different
# code-switch pattern (greeting, work completion, a technical term, reassurance,
# planning, numbers/currency, a coding sentence, a farewell).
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

# Held-out sentences (H.5 §6): unfamiliar English words, names and technical
# terminology the model has not been tuned on.
HELD_OUT: list[tuple[str, str]] = [
    ("09_name_place", "मुझे Sarah के साथ Zurich office में discuss करना है।"),
    ("10_kubernetes", "Kubernetes deployment में intermittent failure आ रहा है।"),
    ("11_macbook", "क्या तुमने MacBook का latest update install किया?"),
    ("12_economics", "Quantitative easing का effect महंगाई पर पड़ता है।"),
    ("13_timeline", "Ananya ने project की timeline extend कर दी है।"),
]

# The response language used for the whole sentence (mixed → Hindi family voice).
def _lang_for(_name: str, _text: str) -> Language:
    return Language.MIXED


def _write_wav(path: Path, samples: np.ndarray) -> None:
    import soundfile as sf

    sf.write(str(path), samples, SAMPLE_RATE)


def _render(tts: MultilingualTTS, text: str, lang: Language) -> tuple[np.ndarray | None, float]:
    started = time.perf_counter()
    samples = tts.synthesize(text, lang)
    synth_ms = (time.perf_counter() - started) * 1000.0
    if samples is None:
        return None, synth_ms
    samples = np.asarray(samples, dtype=np.float32)
    peak = float(np.max(np.abs(samples))) or 1.0
    if peak > 0.99:
        samples = samples * (0.99 / peak)
    return samples, synth_ms


def main() -> int:
    # One shared engine (loaded once); two planning modes over the same engine.
    current = MultilingualTTS(code_switch=False)
    codeswitch = MultilingualTTS(code_switch=True)
    if not current.is_available():
        print("Kokoro neural TTS is not available; cannot generate samples.", file=sys.stderr)
        return 2

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "current").mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "codeswitch").mkdir(parents=True, exist_ok=True)

    manifest: list[dict] = []
    all_samples = SAMPLES + HELD_OUT
    for name, sentence in all_samples:
        lang = _lang_for(name, sentence)
        for label, tts in (("current", current), ("codeswitch", codeswitch)):
            samples, synth_ms = _render(tts, sentence, lang)
            if samples is None:
                print(f"[skip] {label}/{name}: synthesis failed", file=sys.stderr)
                continue
            path = OUT_DIR / label / f"{name}.wav"
            _write_wav(path, samples)
            dur = len(samples) / SAMPLE_RATE
            manifest.append({
                "variant": label,
                "sample": name,
                "file": str(path.relative_to(_ROOT)),
                "text": sentence,
                "duration_s": round(dur, 2),
                "synth_ms": round(synth_ms, 1),
                "rtf": round(synth_ms / 1000.0 / dur, 3) if dur else None,
            })
            print(f"[ok] {label}/{name}.wav  {dur:.2f}s  rtf={manifest[-1]['rtf']}")

    (OUT_DIR / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    print("\n=== Playback instructions (no auto-play) ===")
    print("Compare each sentence: current (single lang=hi) vs codeswitch (per-script).\n")
    for name, _ in all_samples:
        print(f"# {name}")
        print(f"afplay {OUT_DIR.relative_to(_ROOT)}/current/{name}.wav")
        print(f"afplay {OUT_DIR.relative_to(_ROOT)}/codeswitch/{name}.wav")
        print()
    print(f"Manifest: {OUT_DIR.relative_to(_ROOT)}/manifest.json")
    print("Selection stays provisional until your listening approval.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())