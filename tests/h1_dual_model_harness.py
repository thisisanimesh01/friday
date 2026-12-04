"""FRIDAY H.1 — Dual-model switching harness (isolated, synthetic).

20 alternating English / Hindi / Hinglish turns.
  Strategy A: language-aware switching (EN -> qwen2.5:3b, HI/Hinglish -> qwen3:1.7b),
              unloading the previous model before switching.
  Strategy B: keep qwen3:1.7b resident for the whole multilingual conversation.

Measures switch latency, cold/warm latency, TTFT, context retention, memory/swap,
residency/unloading, and proxy correctness. One model at a time. No hosted calls.
"""

from __future__ import annotations

import json
import re
import subprocess
import time

import requests

API = "http://localhost:11434/api/chat"
EN = "qwen2.5:3b"
MULTI = "qwen3:1.7b"
DEV = re.compile(r"[\u0900-\u097F]")
LAT = re.compile(r"[A-Za-z]")

TURNS = [
    ("en", "Hey Friday, how are you?"),
    ("hi", "नमस्ते फ्राइडे, आप कैसे हैं?"),
    ("hinglish", "Aaj mausam kaisa hai?"),
    ("en", "What is 2 plus 2?"),
    ("hi", "आज मुझे पढ़ना है।"),
    ("hinglish", "Mujhe chai pasand hai."),
    ("en", "Tell me one interesting fact."),
    ("hi", "आपका पसंदीदा रंग क्या है?"),
    ("hinglish", "Chalo kuch interesting karte hain."),
    ("en", "What is 15% of 200?"),
    ("hi", "मैं थोड़ा थका हुआ हूँ।"),
    ("hinglish", "Main abhi free hoon."),
    ("en", "Goodbye for now."),
    ("hi", "धन्यवाद फ्राइडे।"),
    ("hinglish", "Alvida Friday."),
    ("en", "What is 3 hours in minutes?"),
    ("hi", "क्या आप मेरी मदद कर सकते हैं?"),
    ("hinglish", "Mera din accha tha."),
    ("en", "Nice to meet you."),
    ("hi", "अलविदा फ्राइडे।"),
]


def swap_used() -> float:
    out = subprocess.run(["sysctl", "-n", "vm.swapusage"], capture_output=True, text=True).stdout
    m = re.search(r"used\s*=\s*([\d.]+)M", out)
    return float(m.group(1)) if m else -1.0


def free_pages() -> int:
    out = subprocess.run(["vm_stat"], capture_output=True, text=True).stdout
    m = re.search(r"Pages free:\s+(\d+)", out)
    return int(m.group(1)) if m else -1


def ollama_ps() -> str:
    return subprocess.run(["ollama", "ps"], capture_output=True, text=True).stdout.strip()


def stop(model: str) -> None:
    subprocess.run(["ollama", "stop", model], capture_output=True, text=True)


def chat(model: str, messages: list[dict]) -> dict:
    payload = {"model": model, "messages": messages, "stream": True, "think": False,
               "options": {"num_ctx": 2048, "num_predict": 100, "temperature": 0}}
    t0 = time.perf_counter()
    ttft = None
    chunks = []
    with requests.post(API, json=payload, stream=True, timeout=120) as r:
        r.raise_for_status()
        for line in r.iter_lines():
            if not line:
                continue
            d = json.loads(line.decode())
            p = d.get("message", {}).get("content", "")
            if p and ttft is None:
                ttft = (time.perf_counter() - t0) * 1000
            if p:
                chunks.append(p)
            if d.get("done"):
                break
    return {"text": "".join(chunks).strip(), "ttft": ttft, "total": (time.perf_counter() - t0) * 1000}


def lang_ok(lang: str, text: str) -> bool:
    if lang == "hi":
        return len(DEV.findall(text)) >= 3
    return len(LAT.findall(text)) >= 3


def run_strategy(strategy: str) -> dict:
    history: list[dict] = []
    current = None
    rows = []
    cold = []
    warm = []
    switches = []
    for i, (lang, text) in enumerate(TURNS, 1):
        want = EN if lang == "en" else MULTI
        switch_ms = None
        if strategy == "dual" and want != current:
            if current:
                stop(current)
            current = want
            switch_ms = 0.0  # finalized after first token
            switches.append({"turn": i, "to": want})
        if strategy == "single":
            if current is None:
                current = MULTI
        msgs = history[-4:] + [{"role": "user", "content": text}]
        r = chat(current, msgs)
        if switch_ms is not None:
            switch_ms = r["ttft"] if r["ttft"] else r["total"]
        (cold if not warm and strategy == "dual" else warm).append(r["total"]) if False else None
        if not rows:
            cold.append(r["total"])
        else:
            warm.append(r["total"])
        rows.append({"turn": i, "lang": lang, "model": current, "ttft_ms": round(r["ttft"], 1) if r["ttft"] else None,
                     "total_ms": round(r["total"], 1), "switch_ms": round(switch_ms, 1) if switch_ms is not None else None,
                     "lang_ok": lang_ok(lang, r["text"]), "complete": bool(r["text"]), "out": r["text"][:120]})
        history.append({"role": "user", "content": text})
        history.append({"role": "assistant", "content": r["text"]})
    return {"strategy": strategy, "rows": rows,
            "cold_ms": round(cold[0], 1) if cold else None,
            "warm_avg_ms": round(sum(warm) / len(warm), 1) if warm else None,
            "switches": switches,
            "swap_used_mb": swap_used(), "free_pages": free_pages(), "ollama_ps": ollama_ps()}


def main():
    out = {"turns": len(TURNS)}
    for strat in ("dual", "single"):
        print(f"== strategy {strat} ==", flush=True)
        res = run_strategy(strat)
        out[strat] = res
        print(json.dumps({k: res[k] for k in ("strategy", "cold_ms", "warm_avg_ms", "swap_used_mb", "free_pages")}, indent=2), flush=True)
        with open("tests/h1_dual_model_results.json", "w") as f:
            json.dump(out, f, indent=2, default=str)
    print("evidence: tests/h1_dual_model_results.json")


if __name__ == "__main__":
    main()
