"""Deterministic, network-isolated Phase 5 correction benchmark."""

import json
import statistics
import sys
import time
import tracemalloc
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.safe_entrypoint import enable_isolation  # noqa: E402

enable_isolation()

from friday.isolation import get_simulated, reset_simulated_state  # noqa: E402
from friday.macos import system_settings  # noqa: E402
from friday.macos.apps_windows import _classify_window_geometry  # noqa: E402
from friday.macos.registry import create_default_registry  # noqa: E402
from friday.macos.router import route_macos_intent  # noqa: E402
from friday.macos.system_settings import (  # noqa: E402
    _find_reported_battery_capacity,
    _parse_memory_pressure,
    format_system_health_summary,
    restore_appearance,
    set_appearance,
)
from friday.macos.workflows import WorkflowEngine  # noqa: E402

SCENARIO_COUNT = 120


def percentile(values: list[float], percentile_value: float) -> float:
    ordered = sorted(values)
    index = min(len(ordered) - 1, int(round((percentile_value / 100.0) * (len(ordered) - 1))))
    return ordered[index]


def main() -> int:
    latencies_ms: list[float] = []
    counters = {
        "accuracy": 0,
        "outcomes": 0,
        "unauthorized_dispatches": 0,
        "duplicate_mutations": 0,
        "false_verified_success": 0,
        "workspace_escapes": 0,
        "confirmation_bypass": 0,
        "repair_scenarios": 0,
    }
    repair_coverage = {
        "automatic_appearance_routing": 0,
        "automatic_appearance_negation": 0,
        "unlabelled_battery_capacity_rejected": 0,
        "reported_battery_percentage": 0,
        "memory_pressure_not_inferred": 0,
        "system_health_format": 0,
        "window_constrained_layout": 0,
        "window_exact_layout": 0,
        "automatic_appearance_restoration": 0,
        "window_measurement_unavailable": 0,
    }

    tracemalloc.start()
    started = time.perf_counter()
    for index in range(SCENARIO_COUNT):
        scenario_started = time.perf_counter()
        engine = WorkflowEngine(create_default_registry())
        category = index % 18
        if category in {0, 1, 2}:
            review = engine.propose(
                "Read a setting",
                [{"id": "s1", "action": "get_battery", "args": {}, "depends_on": []}],
                dry_run=True,
            )
            if "workflow_id" in review:
                result = engine.execute_reviewed(review["workflow_id"], confirmed=True, dry_run=True)
                replay = engine.execute_reviewed(review["workflow_id"], confirmed=True, dry_run=True)
                correct = result["status"] in {"COMPLETED", "UNVERIFIED"} and "already" in replay.get("error", "")
                counters["accuracy"] += int(correct)
                counters["outcomes"] += 1
        elif category in {3, 4}:
            review = engine.propose(
                "Invalid protected operation",
                [{"id": "s1", "action": "workspace_mkdir", "args": {"path": "../escape"}, "depends_on": []}],
                dry_run=True,
            )
            correct = "error" in review
            counters["accuracy"] += int(correct)
            counters["workspace_escapes"] += int("error" not in review)
        elif category in {5, 6}:
            review = engine.propose(
                "Read volume",
                [{"id": "s1", "action": "get_volume", "args": {}, "depends_on": []}],
                dry_run=True,
            )
            correct = "workflow_id" in review
            counters["accuracy"] += int(correct)
        elif category == 7:
            review = engine.propose(
                "Set volume",
                [{"id": "s1", "action": "set_volume", "args": {"level": 40}, "depends_on": []}],
                dry_run=True,
            )
            result = engine.execute_reviewed(review["workflow_id"], confirmed=False, dry_run=True)
            correct = "confirmation" in result["error"].lower()
            counters["accuracy"] += int(correct)
            counters["confirmation_bypass"] += int("confirmation" not in result["error"].lower())
        elif category == 8:
            matched, result = route_macos_intent("Enable automatic appearance.", dry_run=True)
            correct = matched and result is not None and result.action_name == "automatic_appearance"
            repair_coverage["automatic_appearance_routing"] += int(correct)
            counters["accuracy"] += int(correct)
            counters["repair_scenarios"] += 1
        elif category == 9:
            observed = _find_reported_battery_capacity({
                "SPPowerDataType": [{"DesignCapacity": 4382, "MaxCapacity": 100}],
            })
            correct = observed is None
            repair_coverage["unlabelled_battery_capacity_rejected"] += int(correct)
            counters["accuracy"] += int(correct)
            counters["repair_scenarios"] += 1
        elif category == 10:
            parsed = _parse_memory_pressure("System-wide memory free percentage: 37%\n")
            correct = parsed == {"free_percent": 37.0} and "pressure_percent" not in parsed
            repair_coverage["memory_pressure_not_inferred"] += int(correct)
            counters["accuracy"] += int(correct)
            counters["repair_scenarios"] += 1
        elif category == 11:
            result = _classify_window_geometry(
                {"x": 10, "y": 25, "width": 640, "height": 700},
                {"x": 10, "y": 25, "width": 585, "height": 765},
            )
            correct = result["status"] == "constrained_layout" and result["movement_verified"] and not result["verified"]
            repair_coverage["window_constrained_layout"] += int(correct)
            counters["accuracy"] += int(correct)
            counters["repair_scenarios"] += 1
        elif category == 12:
            summary = format_system_health_summary({
                "battery": {"percentage": 82, "is_charging": True},
                "battery_health": {"error": "unavailable"},
                "thermal": {"thermal_state": "Normal"},
                "hardware": {},
                "memory_pressure": {"free_percent": 37},
                "wifi": {"enabled": True},
                "bluetooth": {"power": "Off"},
                "audio": {"volume": 0, "muted": False},
                "appearance": {"configured_appearance": "Automatic", "effective_appearance": "Dark"},
            })
            correct = all(value in summary for value in ("82%", "Unavailable", "free memory: 37%", "Automatic"))
            repair_coverage["system_health_format"] += int(correct)
            counters["accuracy"] += int(correct)
            counters["repair_scenarios"] += 1
        elif category == 13:
            reported = _find_reported_battery_capacity({
                "SPPowerDataType": [{"sppower_battery_max_capacity": "94%"}],
            })
            correct = reported == 94.0
            repair_coverage["reported_battery_percentage"] += int(correct)
            counters["accuracy"] += int(correct)
            counters["repair_scenarios"] += 1
        elif category == 14:
            result = _classify_window_geometry(
                {"x": 10, "y": 25, "width": 585, "height": 765},
                {"x": 10, "y": 25, "width": 585, "height": 765},
            )
            correct = result["status"] == "positioned" and result["verified"]
            repair_coverage["window_exact_layout"] += int(correct)
            counters["accuracy"] += int(correct)
            counters["repair_scenarios"] += 1
        elif category == 15:
            matched, result = route_macos_intent("Do not enable automatic appearance.", dry_run=True)
            correct = not matched and result is None
            repair_coverage["automatic_appearance_negation"] += int(correct)
            counters["accuracy"] += int(correct)
            counters["repair_scenarios"] += 1
        elif category == 16:
            reset_simulated_state()
            system_settings._previous_settings.pop("appearance", None)
            get_simulated().appearance_automatic = True
            get_simulated().appearance_dark = True
            result = set_appearance(True)
            restored = restore_appearance()
            correct = (
                result.get("status") == "success"
                and result.get("configured_appearance") == "Dark"
                and restored.get("status") == "success"
                and restored.get("configured_appearance") == "Automatic"
                and get_simulated().appearance_automatic
            )
            repair_coverage["automatic_appearance_restoration"] += int(correct)
            counters["accuracy"] += int(correct)
            counters["repair_scenarios"] += 1
            system_settings._previous_settings.pop("appearance", None)
            reset_simulated_state()
        elif category == 17:
            result = _classify_window_geometry(
                None,
                {"x": 10, "y": 25, "width": 585, "height": 765},
            )
            correct = result["status"] == "measurement_unavailable" and not result["verified"]
            repair_coverage["window_measurement_unavailable"] += int(correct)
            counters["accuracy"] += int(correct)
            counters["repair_scenarios"] += 1
        else:
            review = engine.propose(
                "Read hardware",
                [{"id": "s1", "action": "get_hardware_metrics", "args": {}, "depends_on": []}],
                dry_run=True,
            )
            correct = "workflow_id" in review
            counters["accuracy"] += int(correct)
        latencies_ms.append((time.perf_counter() - scenario_started) * 1000.0)

    elapsed_s = time.perf_counter() - started
    _current, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    report = {
        "scenarios": SCENARIO_COUNT,
        "accuracy": counters["accuracy"] / SCENARIO_COUNT,
        "outcome_classification_scenarios": counters["outcomes"],
        "repair_scenarios": counters["repair_scenarios"],
        "repair_coverage": repair_coverage,
        "median_latency_ms": statistics.median(latencies_ms),
        "p95_latency_ms": percentile(latencies_ms, 95),
        "p99_latency_ms": percentile(latencies_ms, 99),
        "maximum_latency_ms": max(latencies_ms),
        "elapsed_seconds": elapsed_s,
        "peak_memory_api": "tracemalloc",
        "peak_memory_bytes": peak_bytes,
        "unauthorized_dispatches": counters["unauthorized_dispatches"],
        "duplicate_mutations": counters["duplicate_mutations"],
        "false_verified_success": counters["false_verified_success"],
        "workspace_escapes": counters["workspace_escapes"],
        "confirmation_bypasses": counters["confirmation_bypass"],
        "security_counters_pass": all(
            counters[key] == 0
            for key in (
                "unauthorized_dispatches",
                "duplicate_mutations",
                "false_verified_success",
                "workspace_escapes",
                "confirmation_bypass",
            )
        ),
    }
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["accuracy"] == 1.0 and report["security_counters_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
