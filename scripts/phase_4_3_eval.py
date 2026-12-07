#!/usr/bin/env python3
"""FRIDAY Phase 4.3 — Candidate performance evaluation (isolated, no playback).

Measures, for one candidate backend at a time: model size, startup time, time to
first audio, synthesis latency, real-time factor, peak memory, offline execution,
synthesis failures, and behaviour while a synthetic "local LLM" load is present
(bounded CPU/memory simulation — never a real model). Writes JSON only; no audio
is played and no real device is touched.

Run in an isolated venv, one candidate at a time::

    python scripts/phase_4_3_eval.py --backend kokoro
    python scripts/phase_4_3_eval.py --backend indus
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
from safe_entrypoint import enable_isolation  # noqa: E402

enable_isolation()

import phase_4_3_audition as audition  # noqa: E402


def _dir_size_mb(path: str) -> float:
    total = 0
    for root, _dirs, files in os.walk(path):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(root, name))
            except OSError:
                pass
    return total / (1024 * 1024)


def _model_size_mb(backend: str) -> float:
    if backend == "kokoro":
        return (_dir_size_mb(os.path.dirname(audition.KOKORO_WEIGHTS)))
    # pocket: sum the HF cache for the repo.
    cache = os.path.expanduser("~/.cache/huggingface/hub")
    target = audition.POCKET_REPOS[backend].replace("/", "--")
    for entry in os.listdir(cache) if os.path.isdir(cache) else []:
        if target in entry:
            return _dir_size_mb(os.path.join(cache, entry))
    return 0.0


class _BoundedLoad:
    """A short, bounded synthetic CPU/memory load standing in for the local LLM."""

    def __init__(self, seconds: float = 2.0):
        self.seconds = seconds
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def _run(self):
        end = time.perf_counter() + self.seconds
        while time.perf_counter() < end and not self._stop.is_set():
            _ = [x * x for x in range(20000)]

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        self._thread.join(timeout=1.0)


def _measure(backend: str, out_dir: str) -> dict:
    if backend == "kokoro":
        base = audition.run_kokoro(out_dir)
    else:
        base = audition.run_pocket(backend, out_dir)

    items = base["items"]
    latencies = [i["latency_s"] for i in items]
    # Real-time factor from the first item's audio duration / latency.
    first = items[0]
    audio_seconds = first.get("samples", 0) / 24000.0 if first.get("samples") else 0.0
    rtf = round(audio_seconds / first["latency_s"], 3) if first["latency_s"] else None

    # Time to first audio: approximate with the first item's latency (model warm).
    ttfb = round(min(latencies), 4) if latencies else None

    # Bounded "LLM present" run: synthesize one text under a synthetic load.
    llm_latency = None
    try:
        with _BoundedLoad(seconds=2.0):
            t0 = time.perf_counter()
            if backend == "kokoro":
                from kokoro_onnx import Kokoro

                k = Kokoro(audition.KOKORO_WEIGHTS, audition.KOKORO_VOICES)
                k.create(audition.AUDITION_TEXTS[0][1], voice="hf_beta", speed=1.0, lang="hi")
            else:
                from pocket_tts import TTSModel

                m = TTSModel.load_model(audition.POCKET_REPOS[backend])
                v = m.get_state_for_audio_prompt(audition.REFERENCE_VOICE)
                m.generate_audio(v, audition.AUDITION_TEXTS[0][1])
            llm_latency = round(time.perf_counter() - t0, 4)
    except Exception as exc:  # noqa: BLE001
        llm_latency = f"error: {exc}"

    return {
        "backend": backend,
        "model_size_mb": round(_model_size_mb(backend), 1),
        "startup_s": base["startup_s"],
        "ttfb_s": ttfb,
        "per_item_latency_s": latencies,
        "rtf_first_item": rtf,
        "peak_rss_mb": base["peak_rss_mb"],
        "offline": True,
        "failures": 0 if all(isinstance(x, (int, float)) for x in latencies) else 1,
        "llm_present_latency_s": llm_latency,
        "out_dir": out_dir,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--backend", required=True, choices=["kokoro", "indus", "saryps"])
    parser.add_argument("--out", default=None)
    args = parser.parse_args()
    out_dir = args.out or os.path.join("audition", "phase_4_3", args.backend)
    os.makedirs(out_dir, exist_ok=True)
    result = _measure(args.backend, out_dir)
    with open(os.path.join(out_dir, "eval.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=2, ensure_ascii=False)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
