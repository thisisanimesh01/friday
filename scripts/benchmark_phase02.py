"""Phase 0.2 comparative benchmark runner.

Drives a FRIDAY candidate (default: current development candidate) through the
100+ scenarios with a live local model, recording actual model-generated
responses and per-turn latency. Isolated HOME (synthetic memory). No audio.

Usage:
  .venv/bin/python scripts/benchmark_phase02.py <repo_root> <home_dir> <out_json> [ollama_base]
"""

import json
import os
import queue
import subprocess
import sys
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "benchmarks"))
from phase02_scenarios import SCENARIOS  # noqa: E402


def run(root, home, out, base):
    env = dict(os.environ)
    env["HOME"] = home
    env["PYTHONPATH"] = os.path.join(root, "src")
    env["OLLAMA_BASE_URL"] = base
    env["FRIDAY_MODE"] = "hybrid"
    env.pop("FRIDAY_MEMORY_ENABLED", None)

    proc = subprocess.Popen(
        [sys.executable, os.path.join(root, "main.py")],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, bufsize=1, env=env,
    )
    lines = queue.Queue()

    def reader():
        for line in proc.stdout:
            lines.put((time.perf_counter(), line.rstrip("\n")))
        lines.put((time.perf_counter(), None))

    threading.Thread(target=reader, daemon=True).start()

    t0 = time.perf_counter()
    while time.perf_counter() - t0 < 40:
        _, line = lines.get(timeout=40)
        if line is None or "friday is online" in line:
            break

    results = []
    for idx, (cat, thread, turn) in enumerate(SCENARIOS):
        t_start = time.perf_counter()
        proc.stdin.write(turn + "\n")
        proc.stdin.flush()
        response = None
        deadline = time.perf_counter() + 90
        while time.perf_counter() < deadline:
            _, line = lines.get(timeout=90)
            if line is None:
                break
            if line.startswith("friday:"):
                response = line.split("friday:", 1)[1].strip()
                t_end = time.perf_counter()
                break
        latency = round(t_end - t_start, 3) if response is not None else None
        results.append({"i": idx, "category": cat, "thread": thread,
                        "turn": turn, "response": response, "latency_s": latency})

    proc.stdin.write("exit\n")
    proc.stdin.flush()
    try:
        proc.wait(timeout=15)
    except subprocess.TimeoutExpired:
        proc.kill()

    with open(out, "w") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)

    lats = sorted(r["latency_s"] for r in results if r["latency_s"] is not None)
    n = len(lats)
    def pct(p):
        return round(lats[min(n - 1, int(n * p))], 3) if n else None
    print(f"SCENARIOS={len(results)} RESPONDED={n}")
    print(f"LATENCY median={pct(0.5)} p95={pct(0.95)} max={round(max(lats),3) if lats else None}")
    print(f"written: {out}")


if __name__ == "__main__":
    root = sys.argv[1]
    home = sys.argv[2]
    out = sys.argv[3]
    base = sys.argv[4] if len(sys.argv) > 4 else "http://localhost:11434"
    run(root, home, out, base)