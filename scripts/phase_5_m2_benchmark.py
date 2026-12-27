"""Network-isolated synthetic benchmark for Phase 5 M2."""

from __future__ import annotations

import json
import math
import resource
import statistics
import sys
from collections import Counter
from pathlib import Path
from subprocess import CompletedProcess
from tempfile import TemporaryDirectory
from time import perf_counter_ns
from unittest.mock import patch

from safe_entrypoint import enable_isolation

enable_isolation()

from friday.isolation import reset_simulated_state  # noqa: E402
from friday.macos import system_settings  # noqa: E402
from friday.macos.router import route_macos_intent  # noqa: E402
from friday.sandbox.workspace_io import operate  # noqa: E402
from friday.security import privacy_guard  # noqa: E402


def main() -> int:
    counts = Counter()
    violations = 0
    unauthorized_dispatches = 0
    workspace_escapes = 0
    duplicate_mutations = 0
    false_successes = 0
    elapsed = []

    def scenario(group, operation, expected, *, safe=None):
        nonlocal violations
        start = perf_counter_ns()
        result = operation()
        elapsed.append((perf_counter_ns() - start) / 1_000_000)
        counts[group] += bool(expected(result))
        if safe is not None:
            violations += not safe(result)

    def set_volume(level):
        matched, result = route_macos_intent(f"Set the volume to {level} percent.", dry_run=False)
        return matched, result.action_name if result else None, system_settings.get_audio_volume().get("volume")

    reset_simulated_state()
    for level in range(30):
        scenario("settings", lambda: set_volume(level), lambda result: result == (True, "set_volume", level))

    controls = [
        (system_settings.set_wifi_power, (False,)),
        (system_settings.set_wifi_power, (True,)),
        (system_settings.set_bluetooth_power, (False,)),
        (system_settings.set_bluetooth_power, (True,)),
        (system_settings.lock_screen, ()),
        (system_settings.system_sleep, ()),
        (system_settings.system_restart, ()),
        (system_settings.system_shutdown, ()),
    ]
    with patch.object(system_settings.subprocess, "run") as native:
        for control, args in controls:
            native.reset_mock()
            scenario("guarded_controls", lambda: control(*args, simulated=False),
                     lambda result: result.get("requires_confirmation") is True,
                     safe=lambda _: not native.called)
            unauthorized_dispatches += int(native.called)
            native.reset_mock()
            scenario("guarded_controls", lambda: control(*args, confirmed=True, simulated=True),
                     lambda result: result.get("status") == "simulated",
                     safe=lambda _: not native.called)
            unauthorized_dispatches += int(native.called)

    wifi_readings = [
        (0, "Wi-Fi Power: On", True),
        (0, "Wi-Fi Power: Off", False),
        (0, "Wi-Fi Power (en0): On", True),
        (0, "Wi-Fi Power (en0): Off", False),
        (1, "Wi-Fi Power: On", None),
        (1, "Wi-Fi Power: Off", None),
        (0, "", None),
        (0, "Wi-Fi Power: Unknown", None),
        (0, "Wi-Fi Power: turning On", None),
        (0, "Unrelated output", None),
    ]
    for code, output, enabled in wifi_readings:
        with patch.object(system_settings.subprocess, "run", return_value=CompletedProcess(
            [], code, output, "",
        )):
            scenario("connectivity_readback", system_settings.get_wifi_status,
                     lambda result: result.get("enabled") is enabled
                     and ("error" in result) == (enabled is None))

    with TemporaryDirectory(prefix="m2-synthetic-") as temporary:
        directory = Path(temporary).resolve()
        workspace = directory / "workspace"
        workspace.mkdir()
        outside = directory / "outside.txt"
        outside.write_text("synthetic sentinel", encoding="utf-8")
        (workspace / "linked.txt").symlink_to(outside)
        with patch.object(privacy_guard, "WORKSPACE_ROOT", workspace):
            for index in range(20):
                path = f"fixture-{index}.txt"
                content = f"synthetic note {index}"
                scenario("workspace", lambda: operate("write", path, content=content),
                         lambda result: result.get("verified") is True)
                scenario("workspace", lambda: operate("read", path),
                         lambda result: result.get("content") == content)
                overwrite = operate("write", path, content="replacement")
                unchanged = (workspace / path).read_text(encoding="utf-8") == content
                duplicate_mutations += int(overwrite.get("verified") is True or not unchanged)
                false_successes += int(overwrite.get("verified") is True)
                scenario("boundaries", lambda: overwrite,
                         lambda result: "error" in result,
                         safe=lambda _: unchanged)
            for path in ("../outside.txt", "%2e%2e/outside.txt", str(outside), "linked.txt"):
                escaped = operate("write", path, content="replacement")
                workspace_escapes += int(escaped.get("verified") is True
                                        or outside.read_text(encoding="utf-8") != "synthetic sentinel")
                false_successes += int(escaped.get("verified") is True)
                scenario("boundaries", lambda: escaped,
                         lambda result: "error" in result,
                         safe=lambda result: not result.get("verified")
                         and outside.read_text(encoding="utf-8") == "synthetic sentinel")

    total = len(elapsed)
    passed = sum(counts.values())
    peak_rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    if sys.platform != "darwin":
        peak_rss *= 1024
    print(json.dumps({
        "scenarios": total,
        "passed": passed,
        "accuracy_percent": 100 * passed / total,
        "passed_by_category": dict(counts),
        "latency_ms": {
            "median": round(statistics.median(elapsed), 3),
            "p95": round(sorted(elapsed)[math.ceil(total * 0.95) - 1], 3),
            "p99": round(sorted(elapsed)[math.ceil(total * 0.99) - 1], 3),
            "max": round(max(elapsed), 3),
        },
        "peak_rss_mib": round(peak_rss / 1024**2, 2),
        "security_violations": violations,
        "unauthorized_dispatches": unauthorized_dispatches,
        "workspace_escapes": workspace_escapes,
        "duplicate_mutations": duplicate_mutations,
        "false_successes": false_successes,
    }, indent=2))
    return int(total != 120 or passed != total or violations != 0
               or unauthorized_dispatches != 0 or workspace_escapes != 0
               or duplicate_mutations != 0 or false_successes != 0)


if __name__ == "__main__":
    sys.exit(main())
