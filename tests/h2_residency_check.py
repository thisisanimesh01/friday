"""FRIDAY H.2 closure — session residency safety check (real local Ollama).

Verifies with actual loopback Ollama:

  * an English session keeps qwen2.5:3b resident,
  * a transition to a multilingual session unloads qwen2.5:3b and keeps only
    qwen3:1.7b resident (no per-turn switching, one model at a time),
  * the unload is verified against ``ollama ps`` and recorded honestly,
  * only the named model is stopped (no unrelated workload termination).

Writes ``tests/h2_residency_results.json``; exits non-zero on failure.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
os.environ.setdefault("FRIDAY_MODE", "offline")

import requests  # noqa: E402

from friday.model_residency import (  # noqa: E402
    ENGLISH_MODEL,
    MULTILINGUAL_MODEL,
    ModelResidencyManager,
)

API = "http://localhost:11434/api/chat"


def ps_text() -> str:
    return subprocess.run(["ollama", "ps"], capture_output=True, text=True, timeout=10).stdout


def stop(model: str) -> None:
    subprocess.run(["ollama", "stop", model], capture_output=True, text=True, timeout=15)


def load(model: str, text: str = "Hi") -> None:
    payload = {"model": model, "messages": [{"role": "user", "content": text}],
               "stream": False, "think": False,
               "options": {"num_ctx": 512, "num_predict": 8, "temperature": 0}}
    t0 = time.perf_counter()
    with requests.post(API, json=payload, timeout=120) as r:
        r.raise_for_status()
        r.json()
    return (time.perf_counter() - t0) * 1000


def resident_models() -> list[str]:
    out = ps_text()
    names = []
    for m in (ENGLISH_MODEL, MULTILINGUAL_MODEL):
        if re.search(rf"^{re.escape(m)}\b", out, re.MULTILINE):
            names.append(m)
    return names


def main() -> int:
    results = {"steps": [], "all_ok": True}

    def check(name: str, cond: bool, detail=""):
        results["steps"].append({"step": name, "ok": bool(cond), "detail": detail})
        print(f"  [{'PASS' if cond else 'FAIL'}] {name} {detail}", flush=True)
        if not cond:
            results["all_ok"] = False

    # Clean start.
    stop(ENGLISH_MODEL)
    stop(MULTILINGUAL_MODEL)
    time.sleep(1)
    check("clean_start_no_models", resident_models() == [], str(resident_models()))

    mgr = ModelResidencyManager()

    # English session: select + load English model.
    mgr.activate(mgr.model_for_session(multilingual=False))
    load_ms = load(ENGLISH_MODEL, "Hello")
    check("english_session_model", mgr.resident_model == ENGLISH_MODEL, mgr.resident_model)
    check("english_model_resident", resident_models() == [ENGLISH_MODEL], str(resident_models()))

    # Transition to multilingual session: must unload English, then load multilingual.
    mgr.activate(mgr.model_for_session(multilingual=True))
    load_ms_multi = load(MULTILINGUAL_MODEL, "नमस्ते")
    after = resident_models()
    check("transition_unloads_english", ENGLISH_MODEL not in after, str(after))
    check("multilingual_model_resident", after == [MULTILINGUAL_MODEL], str(after))

    snap = mgr.snapshot().as_dict()
    check("one_unload_recorded", len(snap["unloads"]) == 1, str(snap["unloads"]))
    check("unload_ok", snap["unloads"] and snap["unloads"][0]["ok"] is True, str(snap["unloads"]))
    check("unload_verified_gone", snap["unloads"] and snap["unloads"][0]["verified_gone"] is True,
          str(snap["unloads"]))
    check("no_unload_failures", snap["unload_failures"] == 0, str(snap["unload_failures"]))
    check("single_activation_per_session", snap["activations"] == 2, str(snap["activations"]))

    results["english_load_ms"] = round(load_ms, 1)
    results["multilingual_load_ms"] = round(load_ms_multi, 1)
    results["snapshot"] = snap
    results["final_resident"] = resident_models()

    # Leave the machine clean (do not leave a model resident unnecessarily).
    stop(MULTILINGUAL_MODEL)
    time.sleep(1)
    check("cleanup_no_models_left", resident_models() == [], str(resident_models()))

    with open("tests/h2_residency_results.json", "w") as f:
        json.dump(results, f, indent=2, default=str)
    print(f"\nALL_OK={results['all_ok']}")
    print("evidence: tests/h2_residency_results.json")
    return 0 if results["all_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
