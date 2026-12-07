#!/usr/bin/env python3
"""FRIDAY Phase 4.3 — Offline voice-candidate audition generator (no playback).

Generates comparable audition WAVs from **synthetic text only** for one candidate
backend at a time, into the authorized workspace (``audition/phase_4_3/<backend>/``).
No physical speaker/microphone is ever opened; nothing is auto-played.

Run this in an **isolated** virtual environment (not the FRIDAY production venv),
one candidate at a time, e.g.::

    python scripts/phase_4_3_audition.py --backend kokoro
    python scripts/phase_4_3_audition.py --backend indus
    python scripts/phase_4_3_audition.py --backend saryps

Isolation is enabled before importing friday. Non-disruptive.
"""

from __future__ import annotations

import argparse
import json
import os
import resource
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
from safe_entrypoint import enable_isolation  # noqa: E402

enable_isolation()

# Identical synthetic texts across all compatible candidates. One speaker per
# response; no copyrighted/movie audio; no real personal data.
AUDITION_TEXTS = [
    ("01_natural_english", "Hello, I am Friday. How can I help you today?"),
    ("02_devanagari_hindi", "नमस्ते, मैं फ्राइडे हूँ। आज आप कैसे हैं?"),
    ("03_roman_hindi", "Aaj mausam accha hai, chalo bahar chalte hain."),
    ("04_everyday_hinglish", "Mera phone battery low hai, please charger la do."),
    ("05_technical_hinglish", "Server RAM 16GB hai, API config update kar do."),
    ("06_gentle_emotional", "Bilkul, main aapki madad karungi. Aap bas thoda intezaar kijiye."),
    ("07_professional_assistant", "Aapka appointment kal subah das baje set hai."),
    (
        "08_longer_conversational",
        "Agar aapko is feature ke baare mein aur jaankari chahiye, to main aapko bata "
        "sakti hoon ki yeh kaise kaam karta hai aur isse aap apna kaam aasan bana sakte hain.",
    ),
]

# A consented, openly-provided demo reference voice (Kyutai tts-voices, MIT/CC).
REFERENCE_VOICE = "hf://kyutai/tts-voices/alba-mackenna/casual.wav"

KOKORO_WEIGHTS = os.path.expanduser(
    "~/Library/Application Support/Friday/voices/hinata/kokoro-v1.0.onnx"
)
KOKORO_VOICES = os.path.expanduser(
    "~/Library/Application Support/Friday/voices/hinata/voices-v1.0.bin"
)

POCKET_REPOS = {
    "indus": "Indus-Labs/indus-pocket-tts",
    "saryps": "saryps-labs/pocket-tts-hindi",
}


def _write_wav(path: str, sample_rate: int, audio) -> None:
    import numpy as np
    import soundfile as sf

    data = audio.detach().cpu().numpy() if hasattr(audio, "detach") else np.asarray(audio)
    sf.write(path, data, sample_rate)


def _peak_rss_mb() -> float:
    usage = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # macOS reports bytes; Linux reports KiB.
    return usage / (1024 * 1024) if sys.platform == "darwin" else usage / 1024


def run_kokoro(out_dir: str) -> dict:
    from kokoro_onnx import Kokoro

    start = time.perf_counter()
    kokoro = Kokoro(KOKORO_WEIGHTS, KOKORO_VOICES)
    startup = time.perf_counter() - start
    results = []
    for name, text in AUDITION_TEXTS:
        t0 = time.perf_counter()
        audio, sr = kokoro.create(text, voice="hf_beta", speed=1.0, lang="hi")
        latency = time.perf_counter() - t0
        _write_wav(os.path.join(out_dir, f"{name}.wav"), sr, audio)
        results.append({"name": name, "latency_s": round(latency, 4), "samples": len(audio)})
    return {"backend": "kokoro", "startup_s": round(startup, 4), "items": results,
            "peak_rss_mb": round(_peak_rss_mb(), 1)}


def run_pocket(backend: str, out_dir: str) -> dict:
    """Synthesize in-process via pocket-tts (authenticated, local config)."""
    from huggingface_hub import snapshot_download
    from pocket_tts import TTSModel

    repo = POCKET_REPOS[backend]
    model_dir = os.path.join(".local", "models", backend)
    snapshot_download(repo, local_dir=model_dir)
    # The config uses a __REPO__ placeholder; substitute it with the repo id.
    with open(os.path.join(model_dir, "config.yaml"), encoding="utf-8") as fh:
        raw = fh.read().replace("__REPO__", repo)
    config = os.path.join(model_dir, "config.local.yaml")
    with open(config, "w", encoding="utf-8") as fh:
        fh.write(raw)
    ref = os.path.join("audition", "phase_4_3", "kokoro", "02_devanagari_hindi.wav")

    start = time.perf_counter()
    model = TTSModel.load_model(config=config, quantize=True)
    voice = model.get_state_for_audio_prompt(ref)
    startup = time.perf_counter() - start
    sr = getattr(model, "sample_rate", 24000)

    results = []
    for name, text in AUDITION_TEXTS:
        t0 = time.perf_counter()
        audio = model.generate_audio(voice, text)
        latency = time.perf_counter() - t0
        _write_wav(os.path.join(out_dir, f"{name}.wav"), sr, audio)
        results.append({"name": name, "latency_s": round(latency, 4)})
    return {"backend": backend, "repo": repo, "startup_s": round(startup, 4),
            "items": results, "peak_rss_mb": round(_peak_rss_mb(), 1)}


def run_jugnu(out_dir: str) -> dict:
    """Synthesize via the official jugnu_tts API (authenticated)."""
    from jugnu_tts import Jugnu

    ref = os.path.join("audition", "phase_4_3", "kokoro", "02_devanagari_hindi.wav")
    start = time.perf_counter()
    tts = Jugnu("lite")
    voice = tts.clone(ref)
    startup = time.perf_counter() - start
    results = []
    for name, text in AUDITION_TEXTS:
        t0 = time.perf_counter()
        tts.speak(text, voice, out=os.path.join(out_dir, f"{name}.wav"))
        results.append({"name": name, "latency_s": round(time.perf_counter() - t0, 4)})
    return {"backend": "jugnu", "repo": "altslate/jugnu-pocket-tts",
            "startup_s": round(startup, 4), "items": results,
            "peak_rss_mb": round(_peak_rss_mb(), 1)}


def _libra_lang(text: str) -> str:
    import re

    if re.search(r"[\u0900-\u097F]", text):
        return "hi"
    return "en"


def run_libra(out_dir: str) -> dict:
    """Synthesize via Libra-TTS (MLX, female voice 'nina', calm)."""
    from libra_tts import LibraTTS

    start = time.perf_counter()
    tts = LibraTTS()
    startup = time.perf_counter() - start
    results = []
    for name, text in AUDITION_TEXTS:
        t0 = time.perf_counter()
        audio = tts.synthesize(text, voice="nina", style="calm", lang=_libra_lang(text))
        latency = time.perf_counter() - t0
        tts.save(os.path.join(out_dir, f"{name}.wav"), audio)
        results.append({"name": name, "latency_s": round(latency, 4)})
    return {"backend": "libra", "repo": "Ekam/Libra-TTS", "startup_s": round(startup, 4),
            "items": results, "peak_rss_mb": round(_peak_rss_mb(), 1)}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--backend", required=True, choices=["kokoro", "indus", "saryps", "jugnu", "libra"])
    parser.add_argument("--out", default=None)
    args = parser.parse_args()

    out_dir = args.out or os.path.join("audition", "phase_4_3", args.backend)
    os.makedirs(out_dir, exist_ok=True)

    if args.backend == "kokoro":
        metrics = run_kokoro(out_dir)
    elif args.backend == "jugnu":
        metrics = run_jugnu(out_dir)
    elif args.backend == "libra":
        metrics = run_libra(out_dir)
    else:
        metrics = run_pocket(args.backend, out_dir)

    metrics["out_dir"] = out_dir
    metrics["generated"] = [f"{name}.wav" for name, _ in AUDITION_TEXTS]
    with open(os.path.join(out_dir, "metrics.json"), "w", encoding="utf-8") as fh:
        json.dump(metrics, fh, indent=2, ensure_ascii=False)
    print(json.dumps(metrics, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
