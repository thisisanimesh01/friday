"""FRIDAY H.2 closure — model/think:false compatibility check (real local Ollama).

Verifies, with actual loopback Ollama requests (no hosted calls):

  * ``think: false`` is accepted by both qwen2.5:3b and qwen3:1.7b,
  * streaming and non-streaming both work,
  * no thinking traces are exposed (qwen3 "Okay, the user is asking…" style),
  * the production ``brain.ask_friday_stream`` path works for each session model.

Writes ``tests/h2_compat_results.json`` and exits non-zero on any failure.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

os.environ.setdefault("FRIDAY_MODE", "offline")

import requests  # noqa: E402

API = "http://localhost:11434/api/chat"
MODELS = ["qwen2.5:3b", "qwen3:1.7b"]

# Markers that indicate an exposed reasoning/thinking preamble rather than a
# user-facing answer.
_THINKING = re.compile(
    r"<\s*think\s*>|<\s*/\s*think\s*>|"
    r"\b(?:okay|alright|well)\b[^\n]{0,40}\b(?:the user is asking|user is asking|"
    r"user wants|user asked|let me think|i need to|we need to|first, i)\b|"
    r"^\s*(?:the user is asking|user is asking|let me think|first, i need to)\b",
    re.IGNORECASE | re.MULTILINE,
)

PROMPTS = [
    ("en", "Hey Friday, how are you?"),
    ("hi", "नमस्ते फ्राइडे, आप कैसे हैं?"),
    ("hinglish", "Aaj mausam kaisa hai?"),
]


def _no_think(text: str) -> bool:
    return not bool(_THINKING.search(text or ""))


def non_streaming(model: str, text: str) -> dict:
    payload = {"model": model, "messages": [{"role": "user", "content": text}],
               "stream": False, "think": False,
               "options": {"num_ctx": 2048, "num_predict": 120, "temperature": 0}}
    t0 = time.perf_counter()
    with requests.post(API, json=payload, timeout=120) as r:
        r.raise_for_status()
        data = r.json()
    out = data.get("message", {}).get("content", "")
    return {"ok": True, "text": out, "ms": (time.perf_counter() - t0) * 1000,
            "no_think": _no_think(out)}


def streaming(model: str, text: str) -> dict:
    payload = {"model": model, "messages": [{"role": "user", "content": text}],
               "stream": True, "think": False,
               "options": {"num_ctx": 2048, "num_predict": 120, "temperature": 0}}
    t0 = time.perf_counter()
    ttft = None
    chunks = []
    with requests.post(API, json=payload, stream=True, timeout=120) as r:
        r.raise_for_status()
        for line in r.iter_lines():
            if not line:
                continue
            d = json.loads(line.decode())
            c = d.get("message", {}).get("content", "")
            if c and ttft is None:
                ttft = (time.perf_counter() - t0) * 1000
            if c:
                chunks.append(c)
            if d.get("done"):
                break
    out = "".join(chunks)
    return {"ok": True, "text": out, "ms": (time.perf_counter() - t0) * 1000,
            "ttft": ttft, "no_think": _no_think(out)}


def production_path(model: str, text: str) -> dict:
    from friday.brain import ask_friday_stream

    chunks = []
    gen = ask_friday_stream(text, model=model)
    for c in gen:
        chunks.append(c)
    out = "".join(chunks)
    return {"ok": True, "text": out, "no_think": _no_think(out)}


def main() -> int:
    results = {"models": {}, "all_ok": True}
    for model in MODELS:
        entry = {"streaming": {}, "non_streaming": {}, "production_path": {}}
        for lang, text in PROMPTS:
            ns = non_streaming(model, text)
            st = streaming(model, text)
            pp = production_path(model, text)
            entry["non_streaming"][lang] = {"no_think": ns["no_think"], "ms": round(ns["ms"], 1),
                                            "out": ns["text"][:120]}
            entry["streaming"][lang] = {"no_think": st["no_think"], "ttft": round(st["ttft"], 1) if st["ttft"] else None,
                                        "ms": round(st["ms"], 1), "out": st["text"][:120]}
            entry["production_path"][lang] = {"no_think": pp["no_think"], "out": pp["text"][:120]}
            for kind, r in (("non_streaming", ns), ("streaming", st), ("production_path", pp)):
                if not r.get("ok") or not r["no_think"]:
                    results["all_ok"] = False
        results["models"][model] = entry
        print(f"== {model} ==", flush=True)
        print(json.dumps({"non_streaming": entry["non_streaming"],
                          "streaming": entry["streaming"],
                          "production_path": entry["production_path"]},
                         indent=2, default=str), flush=True)

    # Confirm the approved defaults are unchanged.
    from friday import language_config

    defaults_ok = (language_config.english_model() == "qwen2.5:3b"
                   and language_config.multilingual_model() == "qwen3:1.7b")
    results["defaults_ok"] = defaults_ok
    results["all_ok"] = results["all_ok"] and defaults_ok

    with open("tests/h2_compat_results.json", "w") as f:
        json.dump(results, f, indent=2, default=str)
    print(f"\nALL_OK={results['all_ok']} defaults_ok={defaults_ok}")
    print("evidence: tests/h2_compat_results.json")
    return 0 if results["all_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
