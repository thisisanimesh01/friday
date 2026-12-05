"""FRIDAY H.4 recovery — genuine human-speech benchmark (FLEURS hi_in, CC-BY-4.0).

Supplements the synthetic 90-fixture benchmark with >=30 **licensed genuine human**
Hindi clips (Mozilla/Google FLEURS, CC-BY-4.0, read speech). Human and synthetic
results are reported separately. Identical normalization (raw/script/semantic/
proper/numeric) from ``h4_stt_benchmark.py`` is applied to reference and hypothesis.

No physical microphone/speakers. No hosted API. One model per process.

Usage:
  PYTHONPATH=src .venv/bin/python tests/h4_stt_human_benchmark.py \
      --engine indic-hi --tsv /tmp/fleurs_hi_test.tsv --wavdir /tmp/fleurs_hi/test \
      --n 30 --out tests/h4_stt_human_indic_hi.json
"""

from __future__ import annotations

import argparse
import json
import os
import resource
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
sys.path.insert(0, os.path.dirname(__file__))

import h4_stt_benchmark as B  # noqa: E402
import h4_stt_sherpa_benchmark as S  # noqa: E402
import numpy as np  # noqa: E402


def read_wav(path):
    import soundfile as sf

    audio, sr = sf.read(path, dtype="float32", always_2d=False)
    audio = np.asarray(audio, dtype=np.float32)
    if audio.ndim > 1:
        audio = audio.mean(axis=1)
    if sr != 16000 and audio.size:
        idx = np.arange(round(audio.size * 16000 / sr)) * (sr / 16000)
        audio = np.interp(idx, np.arange(audio.size), audio).astype(np.float32)
    return audio


def load_rows(tsv, n):
    rows = []
    with open(tsv, encoding="utf-8") as f:
        for line in f:
            parts = line.rstrip("\n").split("\t")
            if len(parts) < 4:
                continue
            fname = parts[1]
            ref = parts[3].strip() or parts[2].strip()
            rows.append((fname, ref))
            if len(rows) >= n:
                break
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", required=True, choices=list(S._MODELS))
    ap.add_argument("--tsv", required=True)
    ap.add_argument("--wavdir", required=True)
    ap.add_argument("--n", type=int, default=30)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    rss0 = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024 / 1024
    rec = S.build(args.engine)
    rows = load_rows(args.tsv, args.n)
    recs = []
    for fname, ref in rows:
        path = os.path.join(args.wavdir, fname)
        if not os.path.isfile(path):
            recs.append({"file": fname, "ref": ref, "hyp": "", "err": "missing"})
            continue
        audio = read_wav(path)
        t0 = time.perf_counter()
        s = rec.create_stream()
        s.accept_waveform(16000, audio)
        rec.decode_stream(s)
        hyp = s.result.text.strip()
        ms = (time.perf_counter() - t0) * 1000
        recs.append({
            "file": fname, "ref": ref, "hyp": hyp, "ms": round(ms, 1),
            "raw_wer": round(B.raw_wer(ref, hyp), 3),
            "raw_cer": round(B.raw_cer(ref, hyp), 3),
            "script_wer": round(B.script_wer(ref, hyp), 3),
            "script_cer": round(B.script_cer(ref, hyp), 3),
            "sem": round(B.semantic(ref, hyp), 3),
            "proper": round(B.proper_accuracy(ref, hyp), 3),
            "numeric": round(B.numeric_accuracy(ref, hyp), 3),
            "rejected": bool(not hyp),
        })
    rss1 = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024 / 1024
    n = len(recs) or 1
    summary = {
        "n": len(recs),
        "raw_wer": round(sum(r.get("raw_wer", 1.0) for r in recs) / n, 3),
        "raw_cer": round(sum(r.get("raw_cer", 1.0) for r in recs) / n, 3),
        "script_wer": round(sum(r.get("script_wer", 1.0) for r in recs) / n, 3),
        "script_cer": round(sum(r.get("script_cer", 1.0) for r in recs) / n, 3),
        "sem": round(sum(r.get("sem", 0.0) for r in recs) / n, 3),
        "proper": round(sum(r.get("proper", 1.0) for r in recs) / n, 3),
        "numeric": round(sum(r.get("numeric", 1.0) for r in recs) / n, 3),
        "rejected": sum(1 for r in recs if r.get("rejected")),
        "ms_avg": round(sum(r["ms"] for r in recs) / n, 1),
    }
    result = {"engine": args.engine, "source": "FLEURS hi_in test (CC-BY-4.0)",
              "rss0_mb": round(rss0, 1), "rss_mb": round(rss1, 1),
              "summary": summary, "rows": recs}
    with open(args.out, "w") as f:
        json.dump(result, f, indent=2, default=str)
    print(json.dumps({"engine": args.engine, **summary}, indent=2, default=str))
    print("evidence:", args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
