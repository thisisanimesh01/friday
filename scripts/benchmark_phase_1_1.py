"""Phase 1.1 verification driver (reuses benchmark_phase02 harness).

Runs the existing isolated-runtime / synthetic-memory / live-Ollama harness
(``benchmark_phase02.run``) twice against a throwaway candidate root:
  1. the 100 distinct production-path scenarios (phase02_scenarios), and
  2. a 30-turn live English conversational set.

The candidate root is a ``git archive`` export of the Phase 1.1 commit, so it
contains no ``memory.db`` (gitignored) -> synthetic memory only. Production
memory, credentials and the working tree are never touched.

Usage:
  .venv/bin/python scripts/benchmark_phase_1_1.py <repo_root> <home_dir> <out_dir> [ollama_base]
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import benchmark_phase02 as b  # noqa: E402

ENGLISH_30 = [
    ("en", "e01", "Hey FRIDAY, how's it going?"),
    ("en", "e02", "Remember, my name is Animesh."),
    ("en", "e03", "What is my name?"),
    ("en", "e04", "Remember, my favourite colour is black."),
    ("en", "e05", "What is my favorite color?"),
    ("en", "e06", "What is 2 + 4?"),
    ("en", "e07", "Calculate (125 * 8) / 4"),
    ("en", "e08", "Add 6 plus 9 and add 2 plus 3."),
    ("en", "e09", "What mode are you in?"),
    ("en", "e10", "Are you online right now?"),
    ("en", "e11", "Who are you?"),
    ("en", "e12", "What can you do?"),
    ("en", "e13", "Tell me something funny."),
    ("en", "e14", "I'm bored."),
    ("en", "e15", "Do something interesting."),
    ("en", "e16", "Explain photosynthesis briefly."),
    ("en", "e17", "What is machine learning?"),
    ("en", "e18", "How does it learn?"),
    ("en", "e19", "Let's talk about space."),
    ("en", "e20", "Actually, tell me about the ocean instead."),
    ("en", "e21", "What is the capital of France?"),
    ("en", "e22", "It's raining outside."),
    ("en", "e23", "I just finished a long run."),
    ("en", "e24", "What we have discussed so far?"),
    ("en", "e25", "Do you remember me?"),
    ("en", "e26", "What did I say?"),
    ("en", "e27", "Thank you, Friday."),
    ("en", "e28", "I'm going to sleep soon."),
    ("en", "e29", "What is my favorite color?"),
    ("en", "e30", "Goodbye."),
]


def main():
    root, home, out_dir = sys.argv[1], sys.argv[2], sys.argv[3]
    base = sys.argv[4] if len(sys.argv) > 4 else "http://localhost:11434"
    os.makedirs(out_dir, exist_ok=True)

    out100 = os.path.join(out_dir, "phase_1_1_benchmark_100.json")
    out30 = os.path.join(out_dir, "phase_1_1_benchmark_english_30.json")

    print("=== 100 production-path scenarios ===")
    b.SCENARIOS = list(b.SCENARIOS)
    b.run(root, home, out100, base)

    print("\n=== 30 live English turns ===")
    b.SCENARIOS = ENGLISH_30
    b.run(root, home, out30, base)


if __name__ == "__main__":
    main()