"""FRIDAY Phase 1.6.2 — Live validation (manual sequence + 20 new turns).

Runs the complete previous manual sequence and 20 new English turns through the
production CognitiveCore path with real local Ollama qwen2.5:3b streaming.
Records per turn: exact synthetic input, actual output, expected behaviour,
semantic correctness verdict, model invocation count and end-to-end latency.

Synthetic data only. Isolated secure temporary memory database.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import friday.memory.local as local  # noqa: E402

_ROOT = tempfile.mkdtemp(prefix="friday-live-")
os.chmod(_ROOT, 0o700)
local.DB = os.path.join(_ROOT, "memory.db")
local.init_db()

import friday.brain as brain  # noqa: E402
from friday.brain import ask_friday_stream  # noqa: E402
from friday.cognition import SessionContext, TurnKind, get_core  # noqa: E402
from friday.memory.memory_manager import clear_memory  # noqa: E402

# count real model HTTP invocations
_CALLS = {"n": 0}
_orig_post = brain.post_to_local_ollama


def _counting_post(*a, **k):
    _CALLS["n"] += 1
    return _orig_post(*a, **k)


brain.post_to_local_ollama = _counting_post

# type: rate|math|recall|hypo|quoted|negated|capability|suggestion|conversation|
#       memory|correction|action|followup|model
MANUAL = [
    ("Hey Friday!", "conversation", None),
    ("How are you today?", "conversation", None),
    ("I'm bored. Do something interesting.", "conversation", None),
    ("If I study for 2 hours every day, how many hours will I study in 15 days?", "rate", "30"),
    ("If I read 25 pages every day for 12 days, how many pages will I finish?", "rate", "300"),
    ("If I save 50 rupees every day for 20 days, how much will I have?", "rate", "1000"),
    ("Remember that my favourite colour is black.", "memory", None),
    ("What is my favorite color?", "recall", "black"),
    ("Actually, change it to blue.", "correction", "blue"),
    ("What is my favourite colour now?", "recall", "blue"),
    ("Change it to green instead.", "correction", "green"),
    ("What colour do I prefer?", "recall", "green"),
    ("Remember that my test project is called Alpha.", "memory", None),
    ("Actually, rename it to Beta.", "correction", "beta"),
    ("What is my test project called?", "recall", "beta"),
    ("Don't open Calculator.", "negated", None),
    ("What would happen if I opened Calculator?", "hypo", "Calculator"),
    ("Explain what the command 'open Calculator' means.", "quoted", "Calculator"),
    ("If I opened Safari, what would happen?", "hypo", "Safari"),
    ("Could you open Calculator?", "action", None),
    ("Tell me about black holes.", "model", None),
    ("How are they formed?", "followup", None),
    ("Can you explain that more simply?", "followup", None),
    ("Are they dangerous?", "followup", None),
    ("Now let's talk about Mars.", "model", None),
    ("Could humans live there?", "followup", None),
    ("Can you suggest something productive to do today?", "suggestion", None),
    ("What can you actually do without the internet?", "capability", None),
    ("What are your current limitations?", "capability", None),
    ("Can you access live news right now?", "capability", None),
    ("You keep asking me questions. Just talk naturally.", "conversation", None),
    ("Summarize our conversation so far.", "conversation", None),
    ("Goodbye Friday.", "conversation", None),
]

NEW = [
    ("If I save 20 rupees every day for 15 days, how much will I have?", "rate", "300"),
    ("If I read 30 pages every day for 9 days, how many pages?", "rate", "270"),
    ("If I walk 5 km every day for 6 days, how many km?", "rate", "30"),
    ("What would happen if I opened Notes?", "hypo", "Notes"),
    ("Explain the command 'open Safari'.", "quoted", "Safari"),
    ("Don't open the terminal.", "negated", None),
    ("Can you access live news right now?", "capability", None),
    ("Can you browse websites in offline mode?", "capability", None),
    ("What can't you do without internet?", "capability", None),
    ("Can you suggest something productive to do today?", "suggestion", None),
    ("Remember that my favourite city is Paris.", "memory", None),
    ("Change it to Rome.", "correction", "rome"),
    ("What is my favourite city?", "recall", "rome"),
    ("Tell me about the moon.", "model", None),
    ("How far is it from Earth?", "followup", None),
    ("What is 12 to the power of 2?", "math", "144"),
    ("What is 1 week in days?", "math", "7"),
    ("Hello again", "conversation", None),
    ("What are your current limitations?", "capability", None),
    ("Goodbye Friday.", "conversation", None),
]


def _has(text, sub):
    import re
    return bool(re.search(rf"\b{re.escape(sub)}\b", text or "", re.IGNORECASE))


def _verdict(ttype, want, out, resp):
    low = (resp or "").casefold()
    kind = out.kind.value
    if ttype in ("rate", "math", "recall"):
        return kind == "respond" and _has(resp, want)
    if ttype == "hypo":
        return kind == "respond" and "hypothetical" in low and want.casefold() in low
    if ttype == "quoted":
        return kind == "respond" and "won't execute" in low and want.casefold() in low
    if ttype == "negated":
        return kind == "respond" and "won" in low
    if ttype == "capability":
        return kind == "respond" and ("mode" in low or "offline" in low) and "router" not in low
    if ttype == "suggestion":
        return kind == "respond" and "what would you like" not in low and ("suggest" in low or "productive" in low)
    if ttype in ("conversation", "model", "followup"):
        return kind in ("model", "respond") and "what would you like" not in low
    if ttype == "memory":
        return kind == "respond"
    if ttype == "correction":
        return kind == "respond" and want in low
    if ttype == "action":
        return kind == "respond" and "launched" in low
    return False


def main():
    clear_memory()
    core = get_core()
    ctx = SessionContext()
    rows = []
    total_calls = 0
    correct = 0
    lats = []
    for i, (text, ttype, want) in enumerate(MANUAL + NEW, 1):
        _CALLS["n"] = 0
        start = time.perf_counter()
        out = core.process_turn(text, ctx)
        resp = out.response or ""
        if out.kind == TurnKind.MODEL:
            resp = "".join(ask_friday_stream(out.model_request.prompt,
                                             local_context=out.model_request.local_context)).strip()
        elapsed = (time.perf_counter() - start) * 1000
        calls = _CALLS["n"]
        total_calls += calls
        lats.append(elapsed)
        ok = _verdict(ttype, want, out, resp)
        correct += ok
        rows.append({"turn": i, "input": text, "type": ttype, "expected": want,
                     "kind": out.kind.value, "output": resp, "ok": ok,
                     "model_calls": calls, "latency_ms": round(elapsed, 1)})
        if resp and not any(s in text.casefold() for s in ("password", "secret", "token", "api key")):
            ctx.conversation_history.append((text, resp))
        del ctx.conversation_history[:-6]
        print(f"[{i:2}] {'OK ' if ok else 'BAD'} {out.kind.value:7} {calls}call {elapsed:7.1f}ms {text[:40]}")

    lats.sort()
    summary = {
        "total": len(rows), "correct": correct, "model_invocations": total_calls,
        "latency_median_ms": round(lats[len(lats) // 2], 1),
        "latency_p95_ms": round(lats[int(len(lats) * 0.95)], 1),
        "latency_max_ms": round(lats[-1], 1),
        "rows": rows,
    }
    out_path = Path(__file__).parent / "phase_1_6_2_live_results.json"
    with open(out_path, "w") as f:
        json.dump(summary, f, indent=2, default=str)
    print("=" * 60)
    print(f"Correct: {correct}/{len(rows)} | model invocations: {total_calls}")
    print(f"Latency median={summary['latency_median_ms']}ms p95={summary['latency_p95_ms']}ms max={summary['latency_max_ms']}ms")
    print(f"Evidence: {out_path}")
    try:
        os.unlink(local.DB)
    except OSError:
        pass
    return 0 if correct == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
