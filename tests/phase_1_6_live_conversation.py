"""FRIDAY Phase 1.6 — Live English Ollama conversation test (30 turns).

Runs 30 real turns against the local Ollama qwen2.5:3b model through the
production CognitiveCore path. Measures model invocation counts and latency.

Uses synthetic conversation only. No private data.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from friday.cognition.contracts import SessionContext
from friday.cognition.core import get_core

# 30 synthetic English turns (multi-turn conversation)
TURNS = [
    "Hello there",
    "How are you today?",
    "Can you tell me a fun fact?",
    "That's interesting, can you elaborate?",
    "What about something scientific?",
    "Tell me more about that",
    "Can you give me an example?",
    "How does that work in practice?",
    "What are the real-world applications?",
    "Are there any limitations?",
    "What's the opposite of that?",
    "Can you summarize what we discussed?",
    "Let's talk about something different",
    "What is your favorite topic?",
    "Why do you think that is?",
    "Can you explain it more simply?",
    "What would happen if we changed the approach?",
    "How do I get started with that?",
    "What tools would I need?",
    "Is it beginner-friendly?",
    "What's the learning curve like?",
    "Can you recommend a resource?",
    "How long does it take to learn?",
    "What's the most important thing to know?",
    "Any common mistakes to avoid?",
    "How do I know if I'm doing it right?",
    "What's the next step?",
    "Can you give me a quick recap?",
    "Thanks for all the help",
    "Goodbye, have a great day",
]


def main():
    core = get_core()
    ctx = SessionContext()

    results = {
        "total_turns": len(TURNS),
        "completed": 0,
        "model_turns": 0,
        "respond_turns": 0,
        "errors": 0,
        "latencies_ms": [],
        "turn_details": [],
    }

    print(f"Running {len(TURNS)} live English turns against local Ollama qwen2.5:3b")
    print("=" * 60)

    for i, text in enumerate(TURNS, 1):
        start = time.perf_counter()
        try:
            out = core.process_turn(text, ctx)
            elapsed = (time.perf_counter() - start) * 1000
            results["completed"] += 1
            results["latencies_ms"].append(elapsed)
            if out.kind.value == "model":
                results["model_turns"] += 1
            else:
                results["respond_turns"] += 1
            results["turn_details"].append({
                "turn": i, "text": text[:40], "kind": out.kind.value,
                "latency_ms": round(elapsed, 1),
                "response": (out.response or "")[:50],
            })
            print(f"  [{i:2}/{len(TURNS)}] {out.kind.value:8} {elapsed:7.1f}ms  {text[:35]}")
        except Exception as e:
            results["errors"] += 1
            elapsed = (time.perf_counter() - start) * 1000
            results["latencies_ms"].append(elapsed)
            results["turn_details"].append({
                "turn": i, "text": text[:40], "error": type(e).__name__,
                "latency_ms": round(elapsed, 1),
            })
            print(f"  [{i:2}/{len(TURNS)}] ERROR {type(e).__name__}: {e}")

    # Compute latency stats
    lats = sorted(results["latencies_ms"])
    if lats:
        results["latency_median_ms"] = round(lats[len(lats) // 2], 1)
        results["latency_p95_ms"] = round(lats[int(len(lats) * 0.95)], 1)
        results["latency_max_ms"] = round(lats[-1], 1)

    print("=" * 60)
    print(f"Completed: {results['completed']}/{results['total_turns']}")
    print(f"Model turns: {results['model_turns']}, Respond turns: {results['respond_turns']}")
    print(f"Errors: {results['errors']}")
    if lats:
        print(f"Latency: median={results['latency_median_ms']}ms "
              f"p95={results['latency_p95_ms']}ms max={results['latency_max_ms']}ms")

    out = Path(__file__).parent / "phase_1_6_live_conversation_results.json"
    with open(out, "w") as f:
        json.dump(results, f, indent=2, default=str)
    print(f"\nEvidence: {out}")


if __name__ == "__main__":
    main()
