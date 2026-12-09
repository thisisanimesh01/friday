"""Report the measured baseline without setting an unmeasured threshold."""

import json
import sys
from pathlib import Path

CRITICAL = {
    "Privacy": ("security/", "isolation.py"),
    "Intelligence": ("brain.py", "cognition/", "runtime_mode.py"),
    "Persistent memory": ("memory/",),
    "Audio lifecycle and speech": ("audio/lifecycle.py", "audio/streaming_tts.py", "audio/stt.py", "audio/tts.py"),
}


def print_scope(label, summaries):
    print(label)
    for covered, total, subject in (
        ("covered_lines", "num_statements", "lines"),
        ("covered_branches", "num_branches", "branches"),
    ):
        numerator = sum(entry[covered] for entry in summaries)
        denominator = sum(entry[total] for entry in summaries)
        if denominator:
            print(f"  {subject}: {numerator}/{denominator} ({numerator / denominator:.2%})")
        else:
            print(f"  {subject}: no executable items measured")


def main(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    print_scope("Overall", [data["totals"]])
    for group, prefixes in CRITICAL.items():
        selected = [
            item["summary"] for name, item in data["files"].items()
            if name.removeprefix("src/friday/").startswith(prefixes)
        ]
        print_scope(group, selected)


if __name__ == "__main__":
    main(sys.argv[1])
