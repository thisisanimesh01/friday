#!/usr/bin/env python3
"""FRIDAY H.5 — Rumik Ira voice refinement audition (profiles A/B/C).

Derives three matched comparison profiles from the **already-synthesized** Rumik
``Ira`` WAVs (no new MLX inference, so this is cheap and does not add memory
pressure):

  * **A — Original Ira**: the raw synthesized 24 kHz WAVs (newly synthesized by
    ``rumik-oss-1-mlx-4bit`` in a prior session; *not* post-processed).
  * **B — Ira 1.15x gentle**: pitch-preserving 1.15x time stretch + conservative
    softness (post-processed derivative of A).
  * **C — Ira 1.20x gentle**: pitch-preserving 1.20x time stretch + conservative
    softness (post-processed derivative of A).

The originals are read from the authorized FRIDAY workspace
(``~/Library/Application Support/Friday/audition/h5_rumik``) and the refined
profiles are written to a sibling directory. Nothing is uploaded; the
microphone and speakers are never touched; playback is manual only.

Usage:
    .venv/bin/python scripts/h5_rumik_refine_audition.py
    # then play manually, e.g.:
    afplay ~/Library/Application\\ Support/Friday/audition/h5_rumik_refined/B_1p15x/01_mood.wav
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "src"))

import numpy as np  # noqa: E402
import soundfile as sf  # noqa: E402

from friday.audio.prosody import refine  # noqa: E402

# Authorized FRIDAY workspace (outside the repository).
WORKSPACE = Path.home() / "Library" / "Application Support" / "Friday" / "audition"
SRC_DIR = WORKSPACE / "h5_rumik"
OUT_DIR = WORKSPACE / "h5_rumik_refined"
SAMPLE_RATE = 24000

# (speed, softness, label). B is the preferred candidate; C is the faster option.
PROFILES = [
    ("B_1p15x_gentle", 1.15, 0.5, "post-processed"),
    ("C_1p20x_gentle", 1.20, 0.5, "post-processed"),
]


def _load(path: Path) -> np.ndarray:
    data, sr = sf.read(str(path))
    assert sr == SAMPLE_RATE, f"unexpected sample rate {sr} in {path}"
    return np.asarray(data, dtype=np.float32).reshape(-1)


def _save(path: Path, audio: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(path), np.asarray(audio, dtype=np.float32), SAMPLE_RATE)


def main() -> int:
    if not SRC_DIR.is_dir():
        print(f"source audition dir not found: {SRC_DIR}", file=sys.stderr)
        return 2
    originals = sorted(SRC_DIR.glob("*.wav"))
    if not originals:
        print(f"no original WAVs in {SRC_DIR}", file=sys.stderr)
        return 2

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    manifest: dict = {
        "engine": "rumik-oss-1-mlx-4bit",
        "voice": "Ira",
        "note": (
            "A = newly synthesized originals (rumik, prior session); "
            "B/C = post-processed derivatives (pitch-preserving speed + softness)."
        ),
        "source_dir": str(SRC_DIR),
        "profiles": [],
        "samples": [],
    }

    for label, speed, softness, kind in PROFILES:
        manifest["profiles"].append(
            {"label": label, "speed": speed, "softness": softness, "kind": kind}
        )
        for src in originals:
            audio = _load(src)
            refined = refine(audio, speed=speed, softness=softness, sample_rate=SAMPLE_RATE)
            out_path = OUT_DIR / label / src.name
            _save(out_path, refined)
            manifest["samples"].append(
                {
                    "profile": label,
                    "name": src.stem,
                    "in_s": round(len(audio) / SAMPLE_RATE, 3),
                    "out_s": round(len(refined) / SAMPLE_RATE, 3),
                    "wav": str(out_path),
                }
            )

    (OUT_DIR / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    print(f"Wrote {len(manifest['samples'])} refined WAVs to {OUT_DIR}")
    print("\n=== PLAYBACK (manual only; nothing auto-plays) ===")
    print("# A — Original Ira (newly synthesized):")
    for src in originals:
        print(f"afplay {SRC_DIR / src.name}")
    for label, _s, _so, _k in PROFILES:
        print(f"\n# {label} (post-processed):")
        for src in originals:
            print(f"afplay {OUT_DIR / label / src.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())