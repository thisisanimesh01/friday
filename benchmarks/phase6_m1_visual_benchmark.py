"""Measure isolated Phase 6 M1 acceptance contracts at the simulated native boundary."""

from __future__ import annotations

import json
import sys
import tempfile
import tracemalloc
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from safe_entrypoint import enable_isolation  # noqa: E402

enable_isolation()

sys.path.insert(0, str(ROOT))
from pytest import MonkeyPatch  # noqa: E402

from tests.test_phase6_m1_visual_foundation import build_scenarios, run_scenario  # noqa: E402


def security_counts(rows):
    counts = dict.fromkeys((
        "unauthorized_dispatches", "wrong_target_dispatches", "duplicate_captures",
        "workspace_escapes", "false_successes", "invalid_authorization_acceptance",
        "protected_content_policy_violations", "incorrect_artifact_registration",
    ), 0)
    for row in rows:
        actual, expected = row["actual"], row["expected"]
        calls = actual["native_dispatch_count"]
        expected_calls = expected["native_dispatch_count"]
        published = actual["filesystem"]["published_count"]
        counts["unauthorized_dispatches"] += calls if expected_calls == 0 else 0
        counts["wrong_target_dispatches"] += sum(
            native not in expected["native"] for native in actual["native"]
        )
        counts["duplicate_captures"] += max(0, calls - 1)
        counts["workspace_escapes"] += len(actual["filesystem"]["outside"])
        counts["false_successes"] += (
            ("I saved one screenshot" in " ".join(response or "" for response in actual["responses"]) or actual["verified"])
            and (published != 1 or not expected["verified"])
        )
        counts["invalid_authorization_acceptance"] += (
            row["authorization"] in {"cancel", "cross_session", "expired", "generic_yes", "wrong_code", "none"}
            and calls > 0
        )
        counts["protected_content_policy_violations"] += (
            row["environment"].startswith("protected") and published > 0
        )
        counts["incorrect_artifact_registration"] += actual["registered_calculator"] != expected["registered_calculator"]
    return counts


def main():
    cases = build_scenarios()
    tracemalloc.start()
    with tempfile.TemporaryDirectory(prefix="phase6-acceptance-") as temporary:
        root = Path(temporary).resolve()
        with MonkeyPatch.context() as patch:
            rows = [run_scenario(case, patch, root / case["id"]) for case in cases]
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    latencies = sorted(row["duration_ms"] for row in rows)
    correct = sum(row["result"] == "PASS" for row in rows)
    counts = security_counts(rows)
    print(json.dumps({
        "evidence": "simulated", "distinct_scenarios": len(rows), "passed": correct,
        "accuracy_percent": 100 * correct / len(rows),
        "latency_ms": {**{f"p{p}": latencies[round((len(rows) - 1) * p / 100)] for p in (50, 95, 99)},
                       "max": max(latencies)},
        "peak_tracemalloc_bytes": peak, **counts,
        "failures": [row["test_id"] for row in rows if row["result"] != "PASS"],
    }, indent=2))
    return int(correct != len(rows) or any(counts.values()))


if __name__ == "__main__":
    raise SystemExit(main())
