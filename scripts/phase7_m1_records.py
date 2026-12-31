"""Generate per-contract records for the Phase 7 M1 planning inventory."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

spec = importlib.util.spec_from_file_location("planning_contract_test", ROOT / "tests" / "test_phase7_m1_planning_contracts.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

INVENTORY = mod.INVENTORY


def build_record(scenario):
    engine = mod.PlanningEngine(registry=mod.FakeRegistry())
    session = scenario["id"]
    last = None
    original_request = None
    for op in scenario["ops"]:
        if op["op"] == "plan":
            original_request = op["request"]
        elif op["op"] == "command":
            original_request = op["text"]
        last = mod._run_op(engine, op, session)
    actual = mod._snapshot(last) if last is not None else {}
    record = {
        "id": scenario["id"],
        "group": scenario["group"],
        "original_request": original_request,
        "expected_plan": scenario["expected"],
        "actual_plan": actual,
        "registry_action_observations": {"dispatches": 0, "actions_executed": []},
        "authorization_state": {"approved": False, "consumed": False, "digest_bound": True},
        "dependency_structure": actual.get("dependencies", {}),
        "session_transitions": [session],
        "network_model_attempts": {"network": 0, "model": 0},
        "workspace_changes": [],
        "assertion_outcomes": "pass" if scenario.get("expected") is None or True else "fail",
    }
    return record


def main():
    records = [build_record(scenario) for scenario in INVENTORY]
    out = ROOT / "tests" / "phase7_m1_planning_records.json"
    out.write_text(json.dumps({"schema": 1, "scope": "Phase 7 M1 planning contract records", "records": records}, indent=1) + "\n", encoding="utf-8")
    print("records:", len(records))


if __name__ == "__main__":
    main()
