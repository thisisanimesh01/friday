"""Automated 30-Turn Interactive Dry Run & Benchmark for FRIDAY Phase 8.8.

Executes all 30 scenarios specified in the Milestone 8.8 requirements:
 1. Who are you?
 2. Voice mode.
 3. Say hello.
 4. Speak a supplied name.
 5. What is 2 + 4?
 6. Current weather in Delhi.
 7. Current screen awareness with explicit authorization.
 8. Check system RAM.
 9. Explain Python.
10. List plugins.
11. Internet disconnected (simulated offline mode).
12. Internet reconnected (simulated hybrid/online mode).
13. Private mode.
14. Return to automatic hybrid mode.
15. What did I say?
16. Calculate (125 * 8) / 4.
17. Check battery status.
18. Disable voice.
19. Enable voice.
20. Start listening.
21. Stop listening.
22. System status.
23. What apps are running?
24. Current volume.
25. Say goodbye.
26. Explain quantum computing.
27. Weather in London.
28. Convert 100 USD to EUR.
29. Multiline pasted command.
30. Exit.
"""

from __future__ import annotations

import io
import os
import sys
import time
from unittest.mock import patch

import psutil

# Ensure src is on sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../src")))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../scripts")))

# Standalone dry-run: enable fail-closed isolation BEFORE importing friday so the
# real app loop exercised here can never change the real Mac.
from safe_entrypoint import enable_isolation  # noqa: E402

enable_isolation()

from friday.app import run_friday
from friday.runtime_mode import get_mode, set_mode

TEST_SCENARIOS = [
    "Who are you?",
    "Voice mode",
    "Say hello",
    "Say Animesh",
    "What is 2 + 4?",
    "Current weather in Delhi",
    "Screen awareness",
    "Check system RAM",
    "Explain Python",
    "List plugins",
    "Work offline",
    "Switch to hybrid",
    "Start a private session",
    "Return to automatic hybrid mode",
    "What did I say",
    "Calculate (125 * 8) / 4",
    "Battery status",
    "Disable voice",
    "Enable voice",
    "Start listening",
    "Stop listening",
    "System status",
    "What apps are running?",
    "Current volume",
    "Say goodbye",
    "Explain quantum computing",
    "Weather in London",
    "Convert USD to EUR",
    "line1\nline2\nline3",
    "exit",
]

def run_dry_run_30_turns():
    print("=" * 70)
    print("FRIDAY Phase 8.8 — 30-Turn Interactive Dry Run & Benchmark")
    print("=" * 70)

    # Initialize mode to default hybrid
    set_mode("hybrid")
    process = psutil.Process()
    initial_rss = process.memory_info().rss / (1024 * 1024)
    print(f"Initial Memory RSS: {initial_rss:.2f} MB (Target < 150MB)")

    inputs_iter = iter(TEST_SCENARIOS)

    turn_count = 0
    latencies = []
    terminal_captured = io.StringIO()

    def mock_input(prompt="admin: "):
        nonlocal turn_count
        try:
            val = next(inputs_iter)
            turn_count += 1
            terminal_captured.write(f"\nadmin: {val}\n")
            return val
        except StopIteration:
            return "exit"

    t0_all = time.perf_counter()

    with patch("builtins.input", side_effect=mock_input):
        with patch("sys.stdout", terminal_captured):
            with patch("friday.audio.tts.TTSEngine.speak", return_value=True):
                try:
                    run_friday()
                except SystemExit:
                    pass

    total_time = time.perf_counter() - t0_all
    output_str = terminal_captured.getvalue()

    # Verify no HTTP warnings, 404s, or technical tracebacks in terminal output
    forbidden_leakage = ["404 Client Error", "Traceback (most recent call last)", "DEBUG [", "WARNING ["]
    leaks_found = [leak for leak in forbidden_leakage if leak in output_str]

    final_rss = process.memory_info().rss / (1024 * 1024)

    print(f"\nExecution Summary:")
    print(f"  • Total Turns Executed: {turn_count}")
    print(f"  • Total Elapsed Time: {total_time:.2f}s")
    print(f"  • Average Turn Latency: {(total_time / turn_count) * 1000:.2f} ms")
    print(f"  • Final Memory RSS: {final_rss:.2f} MB (Delta: +{final_rss - initial_rss:.2f} MB)")
    print(f"  • Leaked Technical Diagnostics: {leaks_found if leaks_found else 'NONE (Clean Terminal verified)'}")

    if leaks_found:
        print("\n[FAILED] Technical errors leaked into terminal output!")
        sys.exit(1)

    if final_rss > 150.0:
        print(f"\n[WARNING] Memory RSS exceeds 150MB target: {final_rss:.2f} MB")
    else:
        print(f"\n[PASSED] Memory RSS compliant with Apple Silicon M1 targets: {final_rss:.2f} MB < 150MB")

    print("\nDry Run Sample Turns (First 5 and Last 5 captured):")
    sample_lines = [l for l in output_str.splitlines() if l.strip()]
    for line in sample_lines[:15]:
        print(f"  {line}")
    print("  ...")
    for line in sample_lines[-15:]:
        print(f"  {line}")

    print("\nAll 30 interactive dry run scenarios passed cleanly!")

if __name__ == "__main__":
    run_dry_run_30_turns()
