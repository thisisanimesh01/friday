"""FRIDAY H.4 recovery — sherpa-onnx STT benchmark (IndicConformer / Oriserve Swift).

Reuses the 90 matched fixtures and the corrected raw/script/semantic/proper/numeric
scoring from ``h4_stt_benchmark.py`` (identical normalization on reference and
hypothesis). One sherpa-onnx model is loaded per process (``--engine``) so only one
STT model is resident. No physical microphone/speakers, no hosted API.

Engines:
  indic-hi       AI4Bharat IndicConformer Hindi (Devanagari), ~190 MB, MIT source
  hinglish-swift Oriserve Whisper-Hindi2Hinglish-Swift (romanized Hinglish), ~150 MB

Usage:
  PYTHONPATH=src .venv/bin/python tests/h4_stt_sherpa_benchmark.py \
      --engine indic-hi --out tests/h4_stt_indic_hi.json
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
import numpy as np  # noqa: E402

_MODELS = {
    "indic-hi": {
        "kind": "nemo_ctc",
        "dir": os.path.expanduser("~/.cache/friday/models/indicconformer"),
        "model": "model.int8.onnx",
        "tokens": "tokens.txt",
    },
    "hinglish-swift": {
        "kind": "whisper",
        "dir": os.path.expanduser("~/.cache/friday/models/hinglish-swift"),
        "encoder": "encoder.int8.onnx",
        "decoder": "decoder.int8.onnx",
        "tokens": "tokens.txt",
        "language": "en",
    },
    "hinglish-swift-hi": {
        "kind": "whisper",
        "dir": os.path.expanduser("~/.cache/friday/models/hinglish-swift"),
        "encoder": "encoder.int8.onnx",
        "decoder": "decoder.int8.onnx",
        "tokens": "tokens.txt",
        "language": "hi",
    },
}


def build(engine):
    import sherpa_onnx

    m = _MODELS[engine]
    d = m["dir"]
    if m["kind"] == "nemo_ctc":
        return sherpa_onnx.OfflineRecognizer.from_nemo_ctc(
            model=os.path.join(d, m["model"]), tokens=os.path.join(d, m["tokens"]),
            num_threads=2, decoding_method="greedy_search")
    return sherpa_onnx.OfflineRecognizer.from_whisper(
        encoder=os.path.join(d, m["encoder"]), decoder=os.path.join(d, m["decoder"]),
        tokens=os.path.join(d, m["tokens"]), num_threads=2,
        decoding_method="greedy_search", language=m["language"], task="transcribe")


def run(engine, hint_mode):
    B.gen_all()
    rec = build(engine)
    out = {}
    for g, rows, lang in (("en", B.EN, "en"), ("hi", B.HI, "hi"), ("hg", B.HG, "hinglish")):
        recs = []
        for sid, text, ho in rows:
            p = os.path.join(B._FIX, f"{sid}.wav")
            if not os.path.isfile(p):
                recs.append({"id": sid, "text": text, "hyp": "", "err": "fixture_missing", "held": ho})
                continue
            pcm, sr = B.read_pcm(p)
            audio = np.frombuffer(pcm[: len(pcm) // 2 * 2], dtype="<i2").astype(np.float32) / 32768.0
            t0 = time.perf_counter()
            s = rec.create_stream()
            s.accept_waveform(16000, audio)
            rec.decode_stream(s)
            hyp = s.result.text.strip()
            ms = (time.perf_counter() - t0) * 1000
            recs.append({
                "id": sid, "text": text, "hyp": hyp, "det": lang, "conf": 1.0,
                "ms": round(ms, 1), "held": ho,
                "raw_wer": round(B.raw_wer(text, hyp), 3),
                "raw_cer": round(B.raw_cer(text, hyp), 3),
                "script_wer": round(B.script_wer(text, hyp), 3),
                "script_cer": round(B.script_cer(text, hyp), 3),
                "sem": round(B.semantic(text, hyp), 3),
                "proper": round(B.proper_accuracy(text, hyp), 3),
                "numeric": round(B.numeric_accuracy(text, hyp), 3),
                "lang_ok": True,
                "rejected": bool(not hyp),
            })
        out[g] = recs
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", required=True, choices=list(_MODELS))
    ap.add_argument("--hint", default="explicit", choices=["explicit", "auto"])
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    rss0 = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024 / 1024
    res = run(args.engine, args.hint)
    rss1 = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024 / 1024
    result = {"engine": args.engine, "hint_mode": args.hint,
              "fixtures": len(B.EN) + len(B.HI) + len(B.HG),
              "held_out": sum(1 for rows in (B.EN, B.HI, B.HG) for _, _, ho in rows if ho),
              "rss0_mb": round(rss0, 1), "rss_mb": round(rss1, 1)}
    for g in ("en", "hi", "hg"):
        result[g] = B.summarize(res[g])
        result[g]["_rows"] = res[g]
    with open(args.out, "w") as f:
        json.dump(result, f, indent=2, default=str)
    print(json.dumps({"engine": args.engine,
                      "en": {k: v for k, v in result["en"].items() if k != "_rows"},
                      "hi": {k: v for k, v in result["hi"].items() if k != "_rows"},
                      "hg": {k: v for k, v in result["hg"].items() if k != "_rows"},
                      "rss_mb": result["rss_mb"]}, indent=2, default=str))
    print("evidence:", args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
