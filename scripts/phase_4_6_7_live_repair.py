#!/usr/bin/env python3
"""FRIDAY Phase 4.6.7 — Live Conversation Repair verification (offline fixtures).

Runs 15 consecutive conversational turns (5 English, 5 Hindi, 5 Hinglish)
through the production speech pipeline with real offline audio-file STT
(multilingual faster-whisper), real Ollama (via the cognitive core) and real
Libra-TTS MLX (Nina) synthesis. Physical microphones and speakers are never
used: fixture WAV files stand in for speech input, and generated audio is
synthesized (not played).

Usage (project-local, from the repo root):
    PYTHONPATH=src .venv/bin/python scripts/phase_4_6_7_live_repair.py
"""

from __future__ import annotations

import glob
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
from safe_entrypoint import enable_isolation  # noqa: E402

enable_isolation()

import numpy as np  # noqa: E402
import soundfile as sf  # noqa: E402

from friday.audio.speech_pipeline import MultilingualSpeechPipeline  # noqa: E402
from friday.audio.stt import MultilingualSTTEngine  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]

TURN_IDS = (
    ["e%02d" % i for i in range(1, 6)]
    + ["h%02d" % i for i in range(1, 6)]
    + ["g%02d" % i for i in range(2, 7)]
)


def find_fixture_dir() -> Path:
    override = os.getenv("FRIDAY_FIXTURE_DIR")
    if override:
        return Path(override)
    candidates = glob.glob("/System/Volumes/Data/private/var/folders/*/T/h4-stt-fix-*")
    candidates += glob.glob("/tmp/h4-stt-fix-*")
    for cand in candidates[:1]:
        return Path(cand)
    raise SystemExit("fixture directory not found; set FRIDAY_FIXTURE_DIR")


def load_pcm16(path: Path) -> bytes:
    data, sr = sf.read(str(path), dtype="float64")
    if data.ndim > 1:
        data = data.mean(axis=1)
    if sr != 16000:
        n = int(len(data) * 16000 / sr)
        data = np.interp(np.arange(n) * 16000 / sr, np.arange(len(data)), data)
    pcm = (np.clip(data, -1.0, 1.0) * 32767).astype("<i2")
    return pcm.tobytes()


def main() -> int:
    fixture_dir = find_fixture_dir()
    pipeline = MultilingualSpeechPipeline(stt_engine=MultilingualSTTEngine())
    rows = []
    ok_count = 0
    for tid in TURN_IDS:
        path = fixture_dir / f"{tid}.wav"
        if not path.is_file():
            print(f"missing fixture: {path}", file=sys.stderr)
            return 1
        pcm = load_pcm16(path)
        t0 = time.perf_counter()
        r = pipeline.process(pcm, sample_rate=16000)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        good = r.ok and r.audio_available and (r.audio is not None and len(r.audio) > 0)
        ok_count += 1 if good else 0
        rows.append(
            {
                "id": tid,
                "ok": bool(r.ok),
                "reason": r.reason,
                "transcript": r.transcript,
                "stt_language": r.stt_language,
                "stt_confidence": r.stt_confidence,
                "response_text": r.response_text,
                "response_language": r.response_language,
                "audio_available": bool(r.audio_available),
                "audio_samples": int(len(r.audio)) if r.audio is not None else 0,
                "stt_ms": r.stt_ms,
                "llm_ms": r.llm_ms,
                "tts_ms": r.tts_ms,
                "total_ms": round(elapsed_ms, 1),
                "rtf": r.rtf,
            }
        )
        print(
            f"{tid:4} ok={int(good)} reason={r.reason or '-'} "
            f"transcript={r.transcript[:40]!r} audio={r.audio_available} "
            f"resp={r.response_text[:40]!r}"
        )
    print(json.dumps(rows, indent=1, ensure_ascii=False))
    print(f"turns={len(rows)} ok={ok_count}")
    return 0 if ok_count == len(rows) else 2


if __name__ == "__main__":
    raise SystemExit(main())
