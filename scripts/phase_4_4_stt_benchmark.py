#!/usr/bin/env python3
"""FRIDAY Phase 4.4 — Multilingual STT benchmark (offline, synthetic fixtures).

Transcribes the synthetic Kokoro audition WAVs (TTS-generated, non-private) with
the multilingual faster-whisper engine and reports WER, CER, latency and peak RAM.
No microphone/speaker/camera/screen access; isolation enabled before importing
friday. Writes ``tests/phase_4_4_stt_benchmark.json``.
"""

from __future__ import annotations

import json
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
from safe_entrypoint import enable_isolation  # noqa: E402

enable_isolation()

from phase_4_3_audition import AUDITION_TEXTS  # noqa: E402

from friday.audio.stt import MultilingualSTTEngine  # noqa: E402


def _edit_distance(ref: list, hyp: list) -> int:
    n, m = len(ref), len(hyp)
    dp = list(range(m + 1))
    for i in range(1, n + 1):
        prev = dp[0]
        dp[0] = i
        for j in range(1, m + 1):
            cur = dp[j]
            dp[j] = min(dp[j] + 1, dp[j - 1] + 1, prev + (ref[i - 1] != hyp[j - 1]))
            prev = cur
    return dp[m]


def _wer(ref: str, hyp: str) -> float:
    r, h = ref.split(), hyp.split()
    return _edit_distance(r, h) / len(r) if r else 0.0


def _cer(ref: str, hyp: str) -> float:
    return _edit_distance(list(ref), list(hyp)) / len(ref) if ref else 0.0


def _peak_rss_mb() -> float:
    import resource

    usage = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return usage / (1024 * 1024) if sys.platform == "darwin" else usage / 1024


def main() -> int:
    base = os.path.join("audition", "phase_4_3", "kokoro")
    if not os.path.isdir(base):
        print(f"[skip] fixtures not found: {base} (generate Kokoro audition WAVs first)")
        return 0

    engine = MultilingualSTTEngine()
    if not engine.is_available():
        print("[skip] faster-whisper not available")
        return 0
    # Allow the one-time project-local model download (HF_HOME is project-local).
    from faster_whisper import WhisperModel

    engine._faster_whisper_model = WhisperModel(
        "small", device="cpu", compute_type="int8", local_files_only=False
    )

    results = []
    for name, ref_text in AUDITION_TEXTS:
        wav = os.path.join(base, f"{name}.wav")
        if not os.path.isfile(wav):
            continue
        import soundfile as sf

        audio, sr = sf.read(wav, dtype="float32")
        pcm = (audio * 32767.0).astype("<i2").tobytes()
        t0 = time.perf_counter()
        res = engine.transcribe_pcm16(pcm, sample_rate=sr)
        latency = time.perf_counter() - t0
        results.append({
            "name": name,
            "ref": ref_text,
            "hyp": res.text,
            "wer": round(_wer(ref_text, res.text), 4),
            "cer": round(_cer(ref_text, res.text), 4),
            "latency_s": round(latency, 4),
            "confidence": round(res.confidence, 4),
        })

    out = {
        "engine": "faster-whisper small (multilingual, int8, CPU)",
        "fixtures": "synthetic Kokoro TTS WAVs (non-private)",
        "count": len(results),
        "mean_wer": round(sum(r["wer"] for r in results) / len(results), 4) if results else None,
        "mean_cer": round(sum(r["cer"] for r in results) / len(results), 4) if results else None,
        "p50_latency_s": round(sorted(r["latency_s"] for r in results)[len(results) // 2], 4) if results else None,
        "peak_rss_mb": round(_peak_rss_mb(), 1),
        "offline": True,
        "results": results,
    }
    path = os.path.join("tests", "phase_4_4_stt_benchmark.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=2, ensure_ascii=False)
    print(json.dumps({k: v for k, v in out.items() if k != "results"}, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
