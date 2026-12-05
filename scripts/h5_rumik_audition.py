#!/usr/bin/env python3
"""FRIDAY H.5 — rumik-oss native code-switch audition + measurement (no playback).

Synthesizes the **8 matched Hinglish sentences** (H.5 §5) plus **5 held-out
mixed-language sentences** with the shortlisted native bilingual engine
``rumik-oss-1-mlx-4bit`` (4-bit MLX, 4 built-in female voices, 22 Indic + EN,
native code-switched synthesis). For each sentence it records cold/warm
synthesis time, first-audio latency, real-time factor, peak RAM and model
storage, then writes a workspace-local, gitignored WAV.

Safety / privacy:
  * Fully offline; loads the already-downloaded local MLX weights only.
  * Writes WAV files to a workspace-local, gitignored directory only.
  * Never opens the microphone or speakers, never uploads audio or embeddings.

Usage:
    .venv-h5/bin/python scripts/h5_rumik_audition.py
    # then, per the printed instructions:
    afplay .h5_voice_samples/rumik/01_mood.wav
"""

from __future__ import annotations

import json
import os
import resource
import sys
import time
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "src"))

OUT_DIR = _ROOT / ".h5_voice_samples" / "rumik"
MODEL_PATH = _ROOT / ".h5-model" / "rumik"
SAMPLE_RATE = 24000
VOICE = os.getenv("FRIDAY_RUMIK_VOICE", "Ira").strip() or "Ira"
DESCRIPTION = os.getenv(
    "FRIDAY_RUMIK_DESC", "warm, friendly, Hindi accent, steady pace"
).strip()
# Streaming first-audio latency uses the expensive Mimi streaming decoder; it is
# opt-in because it roughly doubles the first sentence cost under swap.
FIRST_AUDIO = os.getenv("RUMIK_FIRST_AUDIO", "0") == "1"
# Bound runaway generation: our sentences are 1-4 s of audio (100 tokens/s).
MAX_TOKENS = int(os.getenv("RUMIK_MAX_TOKENS", "600"))
# Optional subset filter: all | matched | heldout | missing (08 + held-out).
SUBSET = os.getenv("RUMIK_SUBSET", "all").strip().lower()

# The 8 matched Hinglish sentences (H.5 §5).
MATCHED: list[tuple[str, str]] = [
    ("01_mood", "Hey, आज तुम्हारा mood कैसा है?"),
    ("02_work_done", "तुम्हारा काम complete हो गया है।"),
    ("03_ai", "Artificial intelligence को आसान language में समझते हैं।"),
    ("04_reassure", "Don't worry, मैं तुम्हारी help कर दूँगी।"),
    ("05_plan", "आज का plan क्या है?"),
    ("06_battery", "तुम्हारे laptop की battery 75 percent है।"),
    ("07_python", "Python में इस problem को solve करना काफी easy है।"),
    ("08_farewell", "ठीक है, फिर बाद में बात करते हैं।"),
]

# 5 held-out mixed-language sentences: greeting/proper-name, reassurance,
# technical explanation + English terminology, numbers/currency, natural
# conversation + farewell.
HELDOUT: list[tuple[str, str]] = [
    ("09_greet_name", "नमस्ते Friday, kal का meeting याद है ना?"),
    ("10_reassure2", "टेंशन मत लो, जो भी गलती हुई है वो हम आराम से ठीक कर लेंगे।"),
    ("11_react", "React में useEffect का इस्तेमाल side effects handle करने के लिए होता है।"),
    ("12_currency", "ये annual subscription ₹1,499 का है, क्या तुम्हें ये plan पसंद आया?"),
    ("13_natural_bye", "अच्छा ठीक है, फिर आज के लिए इतना ही, kal फिर बात करते हैं।"),
]


def _peak_rss_mb() -> float:
    # macOS ru_maxrss is in bytes.
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024 * 1024)


def _save_wav(path: Path, audio) -> None:
    import numpy as np
    import soundfile as sf

    samples = np.asarray(audio, dtype=np.float32)
    sf.write(str(path), samples, SAMPLE_RATE)


def main() -> int:
    import mlx.core as mx
    from mlx_audio.tts.utils import load

    if not MODEL_PATH.is_dir():
        print(f"rumik weights not found at {MODEL_PATH}", file=sys.stderr)
        return 2

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    base_rss = _peak_rss_mb()
    print(f"[load] {MODEL_PATH}  (voice={VOICE!r})", flush=True)
    t0 = time.perf_counter()
    model = load(str(MODEL_PATH))
    load_s = time.perf_counter() - t0
    load_peak = _peak_rss_mb()
    print(f"[load] done in {load_s:.1f}s  peakRSS={load_peak:.0f}MB", flush=True)

    manifest: list[dict] = []
    first_latency_s: float | None = None

    if SUBSET == "matched":
        work = MATCHED
    elif SUBSET == "heldout":
        work = HELDOUT
    elif SUBSET == "missing":
        work = [MATCHED[-1]] + HELDOUT
    else:
        work = MATCHED + HELDOUT

    for idx, (name, sentence) in enumerate(work):
        # First sentence: optionally measure first-audio (streaming) latency.
        if idx == 0 and FIRST_AUDIO:
            ts = time.perf_counter()
            for res in model.generate(
                sentence, voice=VOICE, description=DESCRIPTION, stream=True
            ):
                first_latency_s = time.perf_counter() - ts
                print(f"[first-audio] {first_latency_s:.2f}s", flush=True)
                break

        started = time.perf_counter()
        result = None
        for res in model.generate(
            sentence, voice=VOICE, description=DESCRIPTION, max_tokens=MAX_TOKENS
        ):
            result = res
        synth_s = time.perf_counter() - started
        if result is None:
            print(f"[skip] {name}: no audio", file=sys.stderr)
            continue
        dur_s = float(result.samples) / float(result.sample_rate)
        rtf = synth_s / dur_s if dur_s > 0 else float("inf")
        wav_path = OUT_DIR / f"{name}.wav"
        _save_wav(wav_path, result.audio)
        peak = _peak_rss_mb()
        mx.eval(mx.array([0]))  # keep MLX graph bounded
        row = {
            "name": name,
            "text": sentence,
            "synth_s": round(synth_s, 3),
            "audio_s": round(dur_s, 3),
            "rtf": round(rtf, 3),
            "mlx_peak_mb": round(float(result.peak_memory_usage), 1),
            "proc_peak_rss_mb": round(peak, 1),
            "wav": str(wav_path.relative_to(_ROOT)),
        }
        manifest.append(row)
        print(
            f"[gen] {name:16s} synth={synth_s:5.2f}s audio={dur_s:4.2f}s "
            f"RTF={rtf:4.2f} peakRSS={peak:5.0f}MB",
            flush=True,
        )

    storage_mb = MODEL_PATH.stat().st_size / (1024 * 1024) if MODEL_PATH.exists() else 0.0
    summary = {
        "engine": "rumik-oss-1-mlx-4bit",
        "voice": VOICE,
        "description": DESCRIPTION,
        "model_storage_mb": round(storage_mb, 1),
        "load_s": round(load_s, 2),
        "base_peak_rss_mb": round(base_rss, 1),
        "load_peak_rss_mb": round(load_peak, 1),
        "first_audio_latency_s": round(first_latency_s, 3) if first_latency_s else None,
        "sentences": manifest,
    }
    (OUT_DIR / "manifest.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False))

    print("\n=== SUMMARY ===")
    print(json.dumps({k: v for k, v in summary.items() if k != "sentences"}, indent=2, ensure_ascii=False))
    print("\nPlayback (no auto-activation):")
    for name, _ in MATCHED + HELDOUT:
        print(f"  afplay .h5_voice_samples/rumik/{name}.wav")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
