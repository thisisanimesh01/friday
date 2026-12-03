"""Live 50-turn conversational benchmark for FRIDAY (local Ollama qwen2.5:3b).

Measures repetitive assistance phrases, unnecessary follow-up questions,
excessive honorifics, and language consistency across casual, identity, humour,
emotional, follow-up, topic-change, English/Hindi/Hinglish and runtime-state
turns. Uses the REAL model path (no mocks).
"""

import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from friday.brain import ask_friday_stream  # noqa: E402

TURNS = [
    ("casual", "Hey Friday, what's up?"),
    ("casual", "I'm bored today."),
    ("identity", "Who are you?"),
    ("identity", "What can you do?"),
    ("humour", "Tell me something funny."),
    ("humour", "Make me laugh, Friday."),
    ("emotional", "I had a rough day."),
    ("emotional", "I'm feeling a bit down."),
    ("followup", "What is a rainbow?"),
    ("followup", "Why does that happen?"),
    ("topic", "Let's talk about space."),
    ("topic", "Actually, tell me about the ocean instead."),
    ("english", "How are you doing?"),
    ("english", "What's the weather like in your opinion?"),
    ("hindi", "Tum kasi ho?"),
    ("hindi", "Aaj mausam kaisa hai?"),
    ("hinglish", "Friday, mood off hai aaj."),
    ("hinglish", "Thoda time pass karte hain."),
    ("runtime", "Are you online right now?"),
    ("runtime", "What mode are you in?"),
    ("casual", "Good morning."),
    ("casual", "I just finished a long run."),
    ("identity", "Do you remember me?"),
    ("humour", "Do you have a sense of humour?"),
    ("emotional", "I'm excited about my trip."),
    ("followup", "Explain photosynthesis briefly."),
    ("followup", "Can you give an example?"),
    ("topic", "I love cooking."),
    ("topic", "What about Italian food?"),
    ("english", "Nice to meet you."),
    ("hindi", "Namaste Friday."),
    ("hinglish", "Bhai, kaam khatam ho gaya."),
    ("runtime", "Is the cloud provider available?"),
    ("casual", "It's raining outside."),
    ("casual", "I need a break."),
    ("identity", "Are you a robot?"),
    ("humour", "Say something witty."),
    ("emotional", "I'm proud of myself today."),
    ("followup", "What is machine learning?"),
    ("followup", "How does it learn?"),
    ("topic", "I want to learn guitar."),
    ("topic", "Which song should I start with?"),
    ("english", "Thank you, Friday."),
    ("hindi", "Aap kaise ho?"),
    ("hinglish", "Yaar, life kaisi chal rahi hai?"),
    ("runtime", "Do you have internet access?"),
    ("casual", "I'm going to sleep soon."),
    ("emotional", "I miss someone."),
    ("humour", "Tell me a joke about computers."),
    ("followup", "Summarise the theory of relativity simply."),
]

REPETITIVE = [
    "how can i assist you today",
    "what can i help with today",
    "ready to help",
    "what can i ask you about",
    "how can i help you today",
    "what would you like to do",
    "let me know if you need anything",
]
HONORIFICS = re.compile(r"\b(boss|sir)\b", re.IGNORECASE)
CJK = re.compile(r"[\u4e00-\u9fff]")


def ask(prompt: str) -> str:
    chunks = []
    for chunk in ask_friday_stream(prompt, local_context=""):
        chunks.append(chunk)
    return "".join(chunks).strip()


def main():
    rows = []
    rep_hits = 0
    honorific_hits = 0
    followup_q = 0
    cjk_hits = 0
    t0 = time.time()
    for i, (cat, prompt) in enumerate(TURNS, 1):
        reply = ask(prompt)
        low = reply.casefold()
        rep = [p for p in REPETITIVE if p in low]
        hon = len(HONORIFICS.findall(reply))
        q = reply.count("?")
        cjk = bool(CJK.search(reply))
        rep_hits += len(rep)
        honorific_hits += hon
        followup_q += q
        cjk_hits += int(cjk)
        rows.append({"i": i, "cat": cat, "prompt": prompt, "reply": reply,
                     "repetitive": rep, "honorifics": hon, "questions": q, "cjk": cjk})
        print(f"[{i:02d}/{len(TURNS)}] {cat:9} | {prompt[:38]:38} -> {reply[:70]}")

    summary = {
        "turns": len(rows),
        "elapsed_s": round(time.time() - t0, 1),
        "repetitive_assistance_hits": rep_hits,
        "honorific_hits": honorific_hits,
        "followup_question_marks": followup_q,
        "cjk_language_hits": cjk_hits,
        "avg_reply_chars": round(sum(len(r["reply"]) for r in rows) / len(rows), 1),
    }
    out = os.path.expanduser("~/Desktop/friday workspace/conversational_benchmark_50.json")
    with open(out, "w") as f:
        json.dump({"summary": summary, "turns": rows}, f, indent=2, ensure_ascii=False)
    print("\n=== SUMMARY ===")
    print(json.dumps(summary, indent=2))
    print(f"written: {out}")


if __name__ == "__main__":
    main()
