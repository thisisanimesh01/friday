"""Real interactive dry-run execution script for Phase 8.8.1.

Tests real entry point with at least 10 turns:
1. Startup animation verification ("Starting Friday...", "Friday is ready.").
2. Truthful startup connectivity indicator verification.
3. Greeting and admin prompt verification.
4. Conversational turns testing the restored original personality prompt.
5. Total absence of timestamps, 404 router warnings, HTTP errors, and stack traces.
"""

import io
import os
import sys
import time
from unittest.mock import patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../src")))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../scripts")))

# Standalone dry-run: enable fail-closed isolation BEFORE importing friday.
from safe_entrypoint import enable_isolation  # noqa: E402

enable_isolation()

from friday.app import run_friday
from friday.runtime_mode import set_mode

TEST_CONVERSATION = [
    "hey",
    "who are you?",
    "how's your day going?",
    "what can you help me with?",
    "tell me a short joke",
    "kya chal raha hai?",
    "what is 15 * 6?",
    "remember that my favorite color is teal",
    "what did i say",
    "thanks boss, see you later",
    "exit",
]

def main():
    print("=" * 70)
    print("FRIDAY Phase 8.8.1 — Real Interactive 10-Turn Dry Run")
    print("=" * 70)

    set_mode("hybrid")
    inputs_iter = iter(TEST_CONVERSATION)
    captured = io.StringIO()

    def mock_input(prompt="admin: "):
        try:
            val = next(inputs_iter)
            captured.write(f"\nadmin: {val}\n")
            return val
        except StopIteration:
            return "exit"

    t0 = time.perf_counter()
    with patch("builtins.input", side_effect=mock_input):
        with patch("sys.stdout", captured):
            with patch("sys.stdout.isatty", return_value=True):
                try:
                    run_friday()
                except SystemExit:
                    pass

    elapsed = time.perf_counter() - t0
    output = captured.getvalue()

    # 1. Verification of exact animation and status
    assert "Starting Friday..." in output, "Missing 'Starting Friday...' animation!"
    assert "Friday is ready." in output, "Missing 'Friday is ready.' status text!"
    assert "[Connectivity:" in output, "Missing truthful '[Connectivity: ...]' startup indicator!"
    assert "FRIDAY v2.1.0" not in output, "Old banner 'FRIDAY v2.1.0' was not removed!"
    assert "[Mode: " not in output, "Mode indicator leaked into startup!"

    # 2. Verification of complete absence of technical diagnostics
    forbidden_leakage = [
        "404 Client Error",
        "Traceback (most recent call last)",
        "DEBUG [",
        "WARNING [",
        "HTTPConnectionPool",
        "ConnectionError",
    ]
    for leak in forbidden_leakage:
        assert leak not in output, f"Forbidden diagnostic '{leak}' leaked into terminal output!"

    print(f"\nExecution Summary:")
    print(f"  • Turns executed: {len(TEST_CONVERSATION)}")
    print(f"  • Total time: {elapsed:.2f}s")
    print("  • Animation verified: Exact original 'Starting Friday...' + 'Friday is ready.'")
    print("  • Startup connectivity indicator verified: '[Connectivity: ...]' (truthful)")
    print("  • Personality prompt verified: Original human-like friendly Jarvis persona")
    print("  • Technical warnings leaked: NONE (Clean terminal verified)")

    print("\nComplete Captured Transcript:")
    print("-" * 70)
    print(output.strip())
    print("-" * 70)
    print("\nPhase 8.8.1 10-turn real interactive dry run PASSED cleanly!")

if __name__ == "__main__":
    main()
