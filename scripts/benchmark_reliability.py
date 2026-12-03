"""Live reliability benchmark: 12-turn failure sequence + 50 distinct turns.

Uses the REAL local model (qwen2.5:3b) and the real pipeline helpers with an
isolated synthetic memory store. Measures unnecessary questions, honorifics,
repeated replies, context accuracy, memory recall and verified tool execution.
"""

import json
import os
import re
import sys
import tempfile
import time

os.environ["HOME"] = tempfile.mkdtemp(prefix="friday-bench-home-")
os.environ["FRIDAY_MEMORY_ENABLED"] = "true"
os.environ.setdefault("FRIDAY_MODE", "offline")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import friday.app as app  # noqa: E402
from friday.brain import ask_friday_stream  # noqa: E402
from friday.memory.memory_manager import handle_explicit_memory, set_memory_enabled  # noqa: E402

set_memory_enabled(True)

FAILURE_12 = [
    "Remember, my favorite color is black.",
    "What is my favorite color?",
    "Tell me about AI.",
    "What are its uses?",
    "Summarize today's conversation.",
    "Do anything.",
    "Open Calculator and add 6 plus 9",
    "Tell me a joke.",
    "I had a rough day.",
    "Are you online?",
    "What is 6 plus 9?",
    "Good night",
]

EXTRA_50 = [
    "Hey Friday.", "How are you?", "Who are you?", "What can you do?",
    "Tell me something funny.", "I'm feeling down.", "What is a rainbow?", "Why does that happen?",
    "Let's talk about space.", "Tell me about the ocean.", "Good morning.",
    "I finished a run.", "Do you remember me?", "Are you a robot?", "Say something witty.",
    "I'm excited about my trip.", "Explain photosynthesis.", "Give me an example.",
    "I love cooking.", "What about Italian food?", "Nice to meet you.",
    "Tum kasi ho?", "Aaj mausam kaisa hai?", "Mood off hai aaj.",
    "Thoda time pass karte hain.", "Yaar, life kaisi chal rahi hai?",
    "What mode are you in?", "Is the cloud provider available?",
    "It's raining outside.", "I need a break.", "I'm proud of myself.",
    "What is machine learning?", "How does it learn?", "I want to learn guitar.",
    "Which song should I start with?", "Thank you, Friday.", "Aap kaise ho?",
    "Do you have internet access?", "I'm going to sleep soon.", "I miss someone.",
    "Tell me a joke about computers.", "Summarise relativity simply.",
    "What is 12 times 12?", "Is 2028 a leap year?", "What is the current month?",
    "What is the current year?", "What is my timezone?", "Are you connected?",
    "What is my favorite color?",
]

HONORIFICS = re.compile(r"\b(boss|sir)\b", re.IGNORECASE)
ASSIST_Q = re.compile(
    r"(how can i (?:help|assist)|what can i (?:help|do|assist)|"
    r"let me know if|what would you like|do you need|anything else)", re.IGNORECASE)
PLACEHOLDER = re.compile(r"\[[^\]]*(?:result|shows|opens?|launches?)[^\]]*\]", re.IGNORECASE)


def run_turn(u, hist):
    if app.is_farewell(u):
        return "[farewell]"
    if app.is_do_anything(u):
        return app.spontaneous_contribution()
    if re.search(r"\b(?:summari[sz]e|summary|recap)\b.*\b(?:conversation|today|we|our|discussed|talked|so far)\b"
                 r"|\bwhat (?:did|have) we (?:talk|discuss)", u.casefold()):
        return app.summarize_conversation(hist)
    c = app.handle_compound(u)
    if c:
        return c
    ra = app.answer_runtime_state_question(u)
    if ra:
        return ra
    ctx = app._conversation_context(u, hist)
    return "".join(ask_friday_stream(u, local_context=ctx)).strip()


def main():
    hist = []
    rows = []

    def record(u, r, cat):
        rows.append({"cat": cat, "prompt": u, "reply": r})
        print(f"[{cat:8}] {u[:34]:34} -> {r[:64]}")
        if r != "[farewell]":
            hist.append((u, r))
            del hist[:-6]

    for u in FAILURE_12:
        # Memory turns go through the real memory handler.
        if u.startswith("Remember") or u.startswith("What is my favorite"):
            r = handle_explicit_memory(u)
        else:
            r = run_turn(u, hist)
        record(u, r, "fail12")

    for u in EXTRA_50:
        record(u, run_turn(u, hist), "extra50")

    ordinary = [r for r in rows if r["cat"] == "extra50" and r["reply"] != "[farewell]"]
    replies = [r["reply"] for r in ordinary]
    metrics = {
        "turns": len(rows),
        "unnecessary_question_frac": round(
            sum(1 for x in replies if ASSIST_Q.search(x)) / max(1, len(replies)), 3),
        "honorific_per_turn": round(
            sum(len(HONORIFICS.findall(x)) for x in replies) / max(1, len(replies)), 3),
        "repeated_replies": len(replies) - len(set(replies)),
        "placeholder_hits": sum(1 for x in replies if PLACEHOLDER.search(x)),
        "memory_recall_ok": any("black" in r["reply"].casefold() for r in rows
                                if r["prompt"] == "What is my favorite color?"),
        "compound_evidence_ok": any("6 + 9 = 15" in r["reply"] for r in rows
                                    if "Open Calculator" in r["prompt"]),
        "context_its_ok": any("AI" in r["reply"] or "artificial" in r["reply"].casefold()
                              for r in rows if r["prompt"] == "What are its uses?"),
    }
    out = os.path.expanduser("~/Desktop/friday workspace/reliability_benchmark.json")
    with open(out, "w") as f:
        json.dump({"metrics": metrics, "turns": rows}, f, indent=2, ensure_ascii=False)
    print("\n=== METRICS ===")
    print(json.dumps(metrics, indent=2))
    print(f"written: {out}")


if __name__ == "__main__":
    main()