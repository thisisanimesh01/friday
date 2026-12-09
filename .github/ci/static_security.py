"""Run Bandit with a redacted report of findings, without source snippets."""

import json
import subprocess
from collections import Counter


def main() -> int:
    run = subprocess.run(
        ["bandit", "-r", "src", "-q", "-f", "json"],
        capture_output=True, text=True, check=False,
    )
    if run.returncode not in (0, 1) or not run.stdout:
        print(f"Bandit could not complete (exit {run.returncode}).")
        return 2
    report = json.loads(run.stdout)
    if report["errors"]:
        print(f"Bandit encountered {len(report['errors'])} scan errors.")
        return 2
    results = report["results"]
    print("Bandit counts by severity:", dict(Counter(item["issue_severity"] for item in results)))
    blockers = [
        item for item in results
        if item["issue_severity"] in {"MEDIUM", "HIGH"} and item["issue_confidence"] in {"MEDIUM", "HIGH"}
    ]
    for item in blockers:
        print(f"{item['filename']}:{item['line_number']} {item['test_id']} "
              f"{item['test_name']} ({item['issue_severity']}/{item['issue_confidence']})")
    print(f"Bandit gate-level findings: {len(blockers)}")
    return int(bool(blockers))


if __name__ == "__main__":
    raise SystemExit(main())
