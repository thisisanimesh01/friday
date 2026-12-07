#!/usr/bin/env python3
"""FRIDAY Phase 4.6.1 — Manual voice verification: STT -> Ollama -> Libra Nina TTS.

Runs 15 audio-fixture turns (5 English, 5 Hindi, 5 Hinglish) through the real
Libra-TTS MLX backend (Nina voice), measuring STT/LLM/TTS/total latency and
peak RAM. No physical microphone or speakers are used: fixture transcripts stand
in for recognized STT text, and TTS produces real synthesis buffers (not played).

Usage (project-local, from the repo root):
    PYTHONPATH=src .venv/bin/python scripts/phase_4_6_1_manual_tts_turns.py
"""

from __future__ import annotations

import json
import os
import resource
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
from safe_entrypoint import enable_isolation  # noqa: E402

enable_isolation()

import numpy as np  # noqa: E402
from friday.audio.engines.neural import LibraTTSEngine, LIBRA_MODEL_DIR  # noqa: E402
from friday.audio.multilingual import MultilingualTTS  # noqa: E402
from friday.language_detection import Language  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = {
    Language.ENGLISH: ROOT / "tests" / "en_fixtures_expanded.json",
    Language.HINDI: ROOT / "tests" / "hi_fixtures_expanded.json",
    Language.HINGLISH: ROOT / "tests" / "hg_fixtures_expanded.json",
}

OLLAMA_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen3:1.7b")


def query_ollama(text: str, lang: Language) -> tuple[str, float]:
    """Ask Ollama to reply in the same language; return (response, llm_ms)."""
    instr = {
        Language.ENGLISH: "Reply in English, one short sentence.",
        Language.HINDI: "हिन्दी में एक छोटा वाक्य में उत्तर दें।",
        Language.HINGLISH: "Hinglish mein ek chhota jawab dein.",
    }[lang]
    prompt = f"{instr}\nUser: {text}\nFriday:"
    payload = json.dumps({"model": OLLAMA_MODEL, "prompt": prompt, "stream": False}).encode()
    req = urllib.request.Request(
        f"{OLLAMA_URL}/api/generate", data=payload,
        headers={"Content-Type": "application/json"}, method="POST",
    )
    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=90) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    llm_ms = (time.perf_counter() - t0) * 1000.0
    return (data.get("response", "") or "").strip(), llm_ms


def synth(text: str, lang: Language, tts: MultilingualTTS) -> tuple[np.ndarray | None, float]:
    tts_lang = "en" if lang is Language.ENGLISH else "hi"
    t0 = time.perf_counter()
    samples = tts.synthesize(text, lang)
    tts_ms = (time.perf_counter() - t0) * 1000.0
    return samples, tts_ms


def main() -> int:
    engine = LibraTTSEngine(model_dir=LIBRA_MODEL_DIR)
    if not engine.is_available():
        print(f"Libra-TTS backend unavailable at {LIBRA_MODEL_DIR}; cannot run real synthesis.")
        return 1
    tts = MultilingualTTS(engine=engine)

    turns = []
    for lang, path in FIXTURES.items():
        rows = json.loads(path.read_text(encoding="utf-8"))
        for row in rows[:5]:
            turns.append((row["id"], row["text"], lang))

    print(f"Ollama model: {OLLAMA_MODEL}  |  TTS backend: Libra-TTS MLX (Nina)  |  model: {LIBRA_MODEL_DIR}")
    print(f"{'id':5} {'lang':8} {'stt_ms':>8} {'llm_ms':>9} {'tts_ms':>9} {'total_ms':>10} {'samples':>9} {'ok':>4}")
    print("-" * 75)

    peak_rss_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024 * 1024)
    total_stt = total_llm = total_tts = total_total = 0.0
    ok = 0
    for tid, text, lang in turns:
        # STT: fixture transcript stands in for recognized speech (no mic).
        stt_ms = 0.0
        response, llm_ms = query_ollama(text, lang)
        samples, tts_ms = synth(response, lang, tts)
        total_ms = stt_ms + llm_ms + tts_ms
        good = samples is not None and len(samples) > 0 and (samples != 0).any()
        ok += 1 if good else 0
        total_stt += stt_ms
        total_llm += llm_ms
        total_tts += tts_ms
        total_total += total_ms
        peak_rss_mb = max(peak_rss_mb, resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024 * 1024))
        print(f"{tid:5} {lang.value:8} {stt_ms:>8.1f} {llm_ms:>9.1f} {tts_ms:>9.1f} "
              f"{total_ms:>10.1f} {len(samples) if samples is not None else 0:>9} {int(good):>4}")
        print(f"      LLM: {response[:90]}")

    n = len(turns)
    print("-" * 75)
    print(f"{'MEAN':5} {'':8} {total_stt/n:>8.1f} {total_llm/n:>9.1f} {total_tts/n:>9.1f} "
          f"{total_total/n:>10.1f} {'':>9} {'':>4}")
    print(f"turns={n} ok={ok}  peak_rss_mb={peak_rss_mb:.1f}  "
          f"stt_avg={total_stt/n:.1f}ms llm_avg={total_llm/n:.1f}ms tts_avg={total_tts/n:.1f}ms "
          f"total_avg={total_total/n:.1f}ms")
    print("STT: simulated from fixture transcripts (no physical microphone).")
    print("TTS: real Libra-TTS MLX float32 synthesis, Libra Nina voice, 24 kHz.")
    return 0 if ok == n else 2


if __name__ == "__main__":
    raise SystemExit(main())
