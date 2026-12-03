"""Live English-first foundation benchmark for FRIDAY (local Ollama qwen2.5:3b).

Drives the REAL production conversation functions in the same order as
``app._run_session`` section 8 (memory -> do-anything -> summary -> compound ->
streaming model), so the replay exercises the actual pipeline rather than a
mock. Measures:
  * unnecessary follow-up question frequency (count of '?' in model replies),
  * repeated responses (duplicate normalized replies),
  * memory accuracy across British/American spelling + contextual reference,
  * concise topic summary (no full transcript),
  * truthful compound execution (deterministic math, no placeholder),
  * latency (median / p95 / max of model turns).

Writes results exclusively inside ``~/Desktop/friday workspace/``.
"""

import json
import os
import re
import statistics
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from friday.app import (  # noqa: E402
    _conversation_context,
    answer_calendar_question,
    answer_runtime_state_question,
    handle_compound,
    is_do_anything,
    is_farewell,
    is_summary_request,
    spontaneous_contribution,
    summarize_conversation,
)
from friday.brain import ask_friday_stream  # noqa: E402
from friday.memory.local import init_db  # noqa: E402
from friday.memory.memory_manager import (  # noqa: E402
    clear_memory,
    handle_explicit_memory,
    set_memory_enabled,
    set_private_session,
)

OUT = os.path.expanduser("~/Desktop/friday workspace/english_foundation_benchmark.json")

# 50 distinct English interactions, including the physical memory transcript and
# the reported conversational failures (bored, "do something interesting",
# repeated greetings, summary, compound, farewell).
TURNS = [
    "Hello Friday.",
    "Remember, my name is animation.",
    "My name is Animesh.",
    "Change my name to Animesh.",
    "What is my name?",
    "Remember, my favourite colour is black.",
    "What is my favorite color?",
    "What is my favourite colour?",
    "I'm bored.",
    "Do something interesting.",
    "Hey Friday, what's up?",
    "Who are you?",
    "What can you do?",
    "Tell me something funny.",
    "I had a rough day.",
    "What is a rainbow?",
    "Why does that happen?",
    "Let's talk about space.",
    "Actually, tell me about the ocean instead.",
    "How are you doing?",
    "Good morning.",
    "I just finished a long run.",
    "Do you remember me?",
    "I'm excited about my trip.",
    "Explain photosynthesis briefly.",
    "Can you give an example?",
    "I love cooking.",
    "What about Italian food?",
    "Nice to meet you.",
    "It's raining outside.",
    "I need a break.",
    "Are you a robot?",
    "Say something witty.",
    "I'm proud of myself today.",
    "What is machine learning?",
    "How does it learn?",
    "I want to learn guitar.",
    "Which song should I start with?",
    "Thank you, Friday.",
    "I'm going to sleep soon.",
    "I miss someone.",
    "Tell me a joke about computers.",
    "Remember, my favourite colour is now blue.",
    "What is my favorite color?",
    "Add 6 plus 9 and add 2 plus 3.",
    "What we have discussed so far?",
    "What is the capital of France?",
    "I'm feeling a bit down.",
    "Give me another example.",
    "What mode are you in?",
    "Goodbye.",
]

REPETITIVE = [
    "how can i assist you today",
    "what can i help with today",
    "ready to help",
    "what would you like to do",
    "let me know if you need anything",
]
FILLER_RE = re.compile(r"\b(actually|basically|literally|you know)\b", re.IGNORECASE)


def _normalize(text: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", "", text.casefold()).strip()


def production_turn(user_input: str, history: list[tuple[str, str]]):
    """Mirror app._run_session routing for the in-scope conversational paths."""
    mem = handle_explicit_memory(user_input)
    if mem:
        return mem, (user_input, mem), 0.0, "memory"
    if is_do_anything(user_input):
        reply = spontaneous_contribution()
        return reply, (user_input, reply), 0.0, "initiative"
    if is_summary_request(user_input):
        reply = summarize_conversation(history)
        return reply, (user_input, reply), 0.0, "summary"
    compound = handle_compound(user_input)
    if compound:
        return compound, (user_input, compound), 0.0, "compound"
    runtime = answer_runtime_state_question(user_input)
    if runtime:
        return runtime, (user_input, runtime), 0.0, "runtime"
    calendar = answer_calendar_question(user_input)
    if calendar:
        return calendar, (user_input, calendar), 0.0, "runtime"
    ctx = _conversation_context(user_input, history)
    t0 = time.perf_counter()
    chunks = [c for c in ask_friday_stream(user_input, local_context=ctx)]
    elapsed = time.perf_counter() - t0
    reply = "".join(chunks).strip()
    return reply, (user_input, reply), elapsed, "model"


def main():
    init_db()
    set_memory_enabled(True)
    set_private_session(False)
    clear_memory()

    history: list[tuple[str, str]] = []
    rows = []
    model_latencies = []
    repeated = 0
    seen_norm: dict[str, int] = {}
    question_marks = 0
    memory_results = []
    name_results = []
    farewell = False

    for i, prompt in enumerate(TURNS, 1):
        reply, turn, elapsed, kind = production_turn(prompt, history)
        if kind == "model":
            model_latencies.append(elapsed)
            question_marks += reply.count("?")
            norm = _normalize(reply)
            seen_norm[norm] = seen_norm.get(norm, 0) + 1
            if seen_norm[norm] > 1:
                repeated += 1
        if kind == "memory" and ("color" in prompt.casefold() or "colour" in prompt.casefold()):
            memory_results.append({"prompt": prompt, "reply": reply,
                                   "correct": "black" in reply.casefold() or "blue" in reply.casefold()})
        if kind == "memory" and "name" in prompt.casefold() and prompt.casefold().startswith("what"):
            name_results.append({"prompt": prompt, "reply": reply,
                                 "correct": "animesh" in reply.casefold()})
        rows.append({"i": i, "kind": kind, "prompt": prompt, "reply": reply,
                     "latency_s": round(elapsed, 3)})
        print(f"[{i:02d}/{len(TURNS)}] {kind:9} | {prompt[:36]:36} -> {reply[:64]}")
        if is_farewell(prompt):
            farewell = True
            break
        history.append(turn)
        del history[:-6]

    summary_req = next((r for r in rows if r["kind"] == "summary"), None)
    compound_row = next((r for r in rows if r["kind"] == "compound"), None)

    def stats(vals):
        if not vals:
            return None
        s = sorted(vals)
        return {"n": len(s), "median": round(statistics.median(s), 3),
                "p95": round(s[min(len(s) - 1, int(len(s) * 0.95))], 3),
                "max": round(max(s), 3)}

    summary = {
        "turns": len(rows),
        "model_turns": len(model_latencies),
        "unnecessary_question_marks": question_marks,
        "repeated_responses": repeated,
        "memory_accuracy": {
            "checks": len(memory_results),
            "correct": sum(1 for m in memory_results if m["correct"]),
            "details": memory_results,
        },
        "name_update_accuracy": {
            "checks": len(name_results),
            "correct": sum(1 for n in name_results if n["correct"]),
            "details": name_results,
        },
        "summary_is_concise": bool(summary_req and "\n" not in summary_req["reply"]
                                   and "I replied" not in summary_req["reply"]),
        "compound_truthful": bool(compound_row and "15" in compound_row["reply"]
                                  and "[" not in compound_row["reply"]),
        "farewell_clean": farewell,
        "latency": stats(model_latencies),
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w") as f:
        json.dump({"summary": summary, "turns": rows}, f, indent=2, ensure_ascii=False)
    print("\n=== SUMMARY ===")
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    print(f"written: {OUT}")
    clear_memory()


if __name__ == "__main__":
    main()