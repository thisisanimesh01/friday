#!/usr/bin/env python3
"""FRIDAY H.5 — Bounded MLX/rumik inference profiler (no playback, no mic).

Measures, on the real ``rumik-oss-1-mlx-4bit`` MLX model:

  * model load time (cold init),
  * MLX active / cache / peak memory (``mx.get_*_memory``),
  * macOS memory pressure (``memory_pressure -Q``) before/after,
  * warm per-sentence synthesis time and **real-time factor (RTF)** for a short
    and a medium sentence (two warm calls each, first warm call discarded),
  * process peak RSS (reported for reference only — *not* treated as total
    unified-memory usage).

The aim is warm RTF < 1.0; the actual measured value is reported even if the
target is not met (8 GB M1 under swap). Fully offline; loads already-downloaded
local weights only; never opens the microphone or speakers.

Usage:
    .venv-h5/bin/python scripts/h5_mlx_profile.py
    # hard-timeout wrapper is recommended on low-memory hosts:
    #   timeout 240 .venv-h5/bin/python scripts/h5_mlx_profile.py
"""

from __future__ import annotations

import json
import os
import resource
import subprocess
import sys
import time
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "src"))

MODEL_PATH = _ROOT / ".h5-model" / "rumik"
OUT = _ROOT / "tests" / "h5_mlx_profile.json"
VOICE = os.getenv("FRIDAY_RUMIK_VOICE", "Ira").strip() or "Ira"
DESCRIPTION = os.getenv(
    "FRIDAY_RUMIK_DESC", "warm, gentle, soft, relaxed, smooth, friendly Hindi accent"
).strip()

# Short + medium sentences (well under the 600-token / 6 s cap).
SENTENCES = [
    ("short", "आज का plan क्या है?"),
    ("medium", "Python में इस problem को solve करना काफी easy है।"),
]


def _mem_pressure() -> str:
    try:
        out = subprocess.run(
            ["memory_pressure", "-Q"], capture_output=True, text=True, timeout=20
        ).stdout
        for line in out.splitlines():
            if "free percentage" in line:
                return line.strip()
    except Exception:  # noqa: BLE001
        pass
    return "unavailable"


def _rss_mb() -> float:
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024 * 1024)


def main() -> int:
    import mlx.core as mx
    from mlx_audio.tts.utils import load

    if not MODEL_PATH.is_dir():
        print(f"rumik weights not found at {MODEL_PATH}", file=sys.stderr)
        return 2

    report: dict = {
        "engine": "rumik-oss-1-mlx-4bit",
        "voice": VOICE,
        "description": DESCRIPTION,
        "host": "Apple M1, 8 GB unified memory (macOS)",
        "mem_pressure_before": _mem_pressure(),
    }

    t0 = time.perf_counter()
    model = load(str(MODEL_PATH))
    report["load_s"] = round(time.perf_counter() - t0, 2)
    report["mem_after_load"] = {
        "mlx_active_mb": round(mx.get_active_memory() / 1e6, 1),
        "mlx_cache_mb": round(mx.get_cache_memory() / 1e6, 1),
        "mlx_peak_mb": round(mx.get_peak_memory() / 1e6, 1),
        "proc_peak_rss_mb": round(_rss_mb(), 1),
    }
    print(f"[load] {report['load_s']}s  {report['mem_after_load']}", flush=True)

    rows = []
    for name, sentence in SENTENCES:
        # One discarded warm-up, then two measured warm calls.
        for res in model.generate(sentence, voice=VOICE, description=DESCRIPTION, max_tokens=600):
            pass
        mx.synchronize()
        for call in (1, 2):
            started = time.perf_counter()
            result = None
            for res in model.generate(
                sentence, voice=VOICE, description=DESCRIPTION, max_tokens=600
            ):
                result = res
            synth_s = time.perf_counter() - started
            dur_s = float(result.samples) / float(result.sample_rate)
            rtf = synth_s / dur_s if dur_s > 0 else float("inf")
            row = {
                "name": name,
                "call": call,
                "synth_s": round(synth_s, 3),
                "audio_s": round(dur_s, 3),
                "rtf": round(rtf, 3),
                "mlx_active_mb": round(mx.get_active_memory() / 1e6, 1),
                "mlx_cache_mb": round(mx.get_cache_memory() / 1e6, 1),
                "mlx_peak_mb": round(mx.get_peak_memory() / 1e6, 1),
            }
            rows.append(row)
            print(f"[warm] {name} call{call}: {row}", flush=True)

    report["warm"] = rows
    report["mem_pressure_after"] = _mem_pressure()
    report["proc_peak_rss_mb"] = round(_rss_mb(), 1)
    report["warm_rtf_min"] = min(r["rtf"] for r in rows)
    report["warm_rtf_median"] = sorted(r["rtf"] for r in rows)[len(rows) // 2]
    report["target_warm_rtf"] = 1.0
    report["target_met"] = report["warm_rtf_median"] < 1.0

    OUT.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print("\n=== SUMMARY ===")
    print(json.dumps({k: v for k, v in report.items() if k != "warm"}, indent=2, ensure_ascii=False))
    print(f"\nWrote {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())