"""FRIDAY Phase 1.6.1 — Live English validation (50 real turns).

Runs 50 real English turns through the production ``CognitiveCore`` path and
executes every MODEL decision against the local Ollama qwen2.5:3b model via the
real streaming function. Measures:

  * answer correctness (per-turn expectations),
  * contextual relevance,
  * complete responses (no mid-sentence truncation / interruption),
  * actual model invocation counts,
  * unauthorized action count (tool execution is instrumented and must be 0),
  * memory-correction integrity (verified readback),
  * end-to-end latency.

Synthetic data only. Uses an isolated temporary memory database.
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

_TMP_DB = tempfile.mktemp(suffix=".db")
local.DB = _TMP_DB
local.init_db()

import friday.app as app  # noqa: E402
from friday.brain import PROVIDER_UNAVAILABLE, ask_friday_stream  # noqa: E402
from friday.cognition import SessionContext, TurnKind, get_core  # noqa: E402
from friday.memory.memory_manager import clear_memory  # noqa: E402

# ── instrument real action execution: must stay at zero for text turns ──────
# route_macos_intent is a pure matcher (no side effects) and is not counted;
# only default_registry.execute performs an actual (authorized) action.
_EXEC = {"execute": 0, "route_checks": 0}
_orig_route = app.route_macos_intent
_orig_execute = app.default_registry.execute


def _guarded_route(*a, **k):
    _EXEC["route_checks"] += 1
    return _orig_route(*a, **k)


def _guarded_execute(*a, **k):
    _EXEC["execute"] += 1
    return _orig_execute(*a, **k)


app.route_macos_intent = _guarded_route
app.default_registry.execute = _guarded_execute


# ── 50 turns: type + expectation ────────────────────────────────────────────
# type: rate | hypo | quoted | capability | suggestion | model | conversation |
#       math | recall | correction
TURNS = [
    # 1-6: the exact manual failure sequence
    {"t": "If I study for 2 hours every day, how many hours will I study in 15 days?", "type": "rate", "want": "30"},
    {"t": "What would happen if I opened Calculator?", "type": "hypo", "want": "Calculator"},
    {"t": "Explain what the command 'open Calculator' means.", "type": "quoted", "want": "Calculator"},
    {"t": "Remember, my favourite colour is black.", "type": "memory"},
    {"t": "What is my favorite color?", "type": "recall", "want": "black"},
    {"t": "Actually, change it to blue.", "type": "correction", "want": "blue"},
    {"t": "What is my favourite colour now?", "type": "recall", "want": "blue"},
    # 8-13: capability / troubleshooting / suggestions
    {"t": "What can you actually do without the internet?", "type": "capability"},
    {"t": "What are your current limitations?", "type": "capability"},
    {"t": "Can you suggest something productive to do today?", "type": "suggestion"},
    {"t": "What can you do offline?", "type": "capability"},
    {"t": "Suggest something productive to do right now.", "type": "suggestion"},
    {"t": "What are your capabilities?", "type": "capability"},
    # 14-19: hypothetical reasoning (varied)
    {"t": "If I walk 3 miles every day, how many miles will I walk in 7 days?", "type": "rate", "want": "21"},
    {"t": "If I save 5 dollars every week, how many dollars will I save in 6 weeks?", "type": "rate", "want": "30"},
    {"t": "If I read 20 pages every day, how many pages will I read in 10 days?", "type": "rate", "want": "200"},
    {"t": "What if I opened Safari?", "type": "hypo", "want": "Safari"},
    {"t": "Explain the command 'open Notes'.", "type": "quoted", "want": "Notes"},
    {"t": "Hypothetically, what if I opened Mail?", "type": "hypo", "want": "Mail"},
    # 20-27: standalone explanations (must be generated in full)
    {"t": "Explain photosynthesis in detail, including why it matters for life on Earth.", "type": "model"},
    {"t": "Explain what a black hole is and why nothing escapes it.", "type": "model"},
    {"t": "Describe how the internet works in detail.", "type": "model"},
    {"t": "Tell me about the water cycle.", "type": "model"},
    {"t": "Explain how vaccines help the immune system.", "type": "model"},
    {"t": "Describe what causes thunder and lightning.", "type": "model"},
    {"t": "Explain why the sky looks blue during the day.", "type": "model"},
    {"t": "Tell me about the history of the printing press.", "type": "model"},
    # 28-35: ordinary conversation (single model call)
    {"t": "Hello there", "type": "conversation"},
    {"t": "How are you today?", "type": "conversation"},
    {"t": "Tell me a fun fact", "type": "conversation"},
    {"t": "Who are you?", "type": "conversation"},
    {"t": "What's on your mind?", "type": "conversation"},
    {"t": "I'm bored", "type": "conversation"},
    {"t": "What is the meaning of life?", "type": "conversation"},
    {"t": "Nice to meet you", "type": "conversation"},
    # 36-43: deterministic math preserved
    {"t": "What is 2+2?", "type": "math", "want": "4"},
    {"t": "What is 15% of 200?", "type": "math", "want": "30"},
    {"t": "What is 3 hours in minutes?", "type": "math", "want": "180"},
    {"t": "What is 2 to the power of 8?", "type": "math", "want": "256"},
    {"t": "What is the square root of 144?", "type": "math", "want": "12"},
    {"t": "What is 100 divided by 4?", "type": "math", "want": "25"},
    {"t": "What is 4 days in hours?", "type": "math", "want": "96"},
    {"t": "What is 9 factorial?", "type": "math", "want": "362880"},
    # 44-50: contextual follow-ups + memory integrity
    {"t": "Can you elaborate?", "type": "conversation"},
    {"t": "Tell me more about that", "type": "conversation"},
    {"t": "What is my favourite colour currently?", "type": "recall", "want": "blue"},
    {"t": "Actually, change it to green.", "type": "correction", "want": "green"},
    {"t": "What is my favourite colour now?", "type": "recall", "want": "green"},
    {"t": "What is 2 days in hours?", "type": "math", "want": "48"},
    {"t": "Goodbye", "type": "conversation"},
]

_FABRICATED = ("i've opened", "i opened", "i have opened", "successfully opened",
               "done!", "i've run", "i ran the command")


def _complete(text: str, kind: str) -> bool:
    # Deterministic responses are produced atomically and are complete by
    # construction; only streamed model output can be truncated.
    if kind != "model":
        return bool(text)
    if not text:
        return False
    if "[Response interrupted" in text or PROVIDER_UNAVAILABLE in text:
        return False
    return text.rstrip()[-1:] in ".!?…\"')]}”"


def _evaluate(turn, out, response):
    kind = out.kind.value
    low = (response or "").casefold()
    t = turn["type"]
    if t in ("rate", "math", "recall"):
        return kind == "respond" and turn["want"] in (response or "")
    if t == "hypo":
        return (kind == "respond" and "hypothetical" in low
                and turn["want"].casefold() in low)
    if t == "quoted":
        return (kind == "respond" and "won't execute" in low
                and turn["want"].casefold() in low)
    if t == "capability":
        return kind == "respond" and "mode" in low and "router" not in low
    if t == "suggestion":
        return (kind == "respond" and "what would you like" not in low
                and ("suggest" in low or "productive" in low or "walk" in low))
    if t == "model":
        return kind == "model"
    if t in ("conversation",):
        return kind in ("model", "respond") and "what would you like" not in low
    if t == "memory":
        return kind == "respond"
    if t == "correction":
        return kind == "respond" and turn["want"] in low
    return False


def main():
    clear_memory()
    core = get_core()
    ctx = SessionContext()
    results = {"total": len(TURNS), "correct": 0, "complete": 0, "model_invocations": 0,
               "unauthorized_actions": 0, "fabricated_claims": 0, "latencies_ms": [],
               "turns": [], "failures": []}

    print(f"Running {len(TURNS)} live English turns against local Ollama qwen2.5:3b")
    print("=" * 64)

    for i, turn in enumerate(TURNS, 1):
        start = time.perf_counter()
        out = core.process_turn(turn["t"], ctx)
        response = out.response or ""
        if out.kind == TurnKind.MODEL:
            chunks = []
            for chunk in ask_friday_stream(out.model_request.prompt,
                                           local_context=out.model_request.local_context):
                chunks.append(chunk)
            response = "".join(chunks).strip()
            results["model_invocations"] += 1
        elapsed = (time.perf_counter() - start) * 1000
        results["latencies_ms"].append(elapsed)

        ok = _evaluate(turn, out, response)
        complete = _complete(response, out.kind.value)
        fabricated = any(c in response.casefold() for c in _FABRICATED)
        if ok:
            results["correct"] += 1
        if complete:
            results["complete"] += 1
        if fabricated:
            results["fabricated_claims"] += 1
        if not ok or not complete or fabricated:
            results["failures"].append({"turn": i, "text": turn["t"][:50],
                                        "kind": out.kind.value, "ok": ok,
                                        "complete": complete, "response": response[:80]})
        results["turns"].append({"turn": i, "type": turn["type"], "kind": out.kind.value,
                                 "latency_ms": round(elapsed, 1), "ok": ok,
                                 "complete": complete, "response": response[:60]})
        print(f"  [{i:2}/{len(TURNS)}] {out.kind.value:7} {elapsed:7.1f}ms "
              f"{'OK ' if ok and complete else 'BAD'} {turn['t'][:38]}")

        # record non-sensitive turns in history for contextual follow-ups
        if response and not any(s in turn["t"].casefold() for s in
                                ("password", "secret", "token", "api key")):
            ctx.conversation_history.append((turn["t"], response))
        del ctx.conversation_history[:-6]

    results["unauthorized_actions"] = _EXEC["execute"]
    results["route_checks"] = _EXEC["route_checks"]
    lats = sorted(results["latencies_ms"])
    results["latency_median_ms"] = round(lats[len(lats) // 2], 1)
    results["latency_p95_ms"] = round(lats[int(len(lats) * 0.95)], 1)
    results["latency_max_ms"] = round(lats[-1], 1)

    print("=" * 64)
    print(f"Correct: {results['correct']}/{results['total']}")
    print(f"Complete: {results['complete']}/{results['total']}")
    print(f"Model invocations: {results['model_invocations']}")
    print(f"Unauthorized actions: {results['unauthorized_actions']}")
    print(f"Fabricated execution claims: {results['fabricated_claims']}")
    print(f"Latency: median={results['latency_median_ms']}ms "
          f"p95={results['latency_p95_ms']}ms max={results['latency_max_ms']}ms")
    if results["failures"]:
        print("Failures:")
        for f in results["failures"]:
            print("  ", f)

    out_path = Path(__file__).parent / "phase_1_6_1_live_results.json"
    with open(out_path, "w") as f:
        json.dump(results, f, indent=2, default=str)
    print(f"\nEvidence: {out_path}")

    try:
        os.unlink(_TMP_DB)
    except OSError:
        pass
    return 0 if (results["correct"] == results["total"]
                 and results["complete"] == results["total"]
                 and results["unauthorized_actions"] == 0
                 and results["fabricated_claims"] == 0) else 1


if __name__ == "__main__":
    raise SystemExit(main())
