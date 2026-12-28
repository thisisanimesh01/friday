"""CI guard for the Phase 5 M1 synthetic application/window benchmark.

Runs the 120-scenario synthetic benchmark (mocked native layer, no real OS
mutation) and enforces the safety invariants and a minimum accuracy.  Synthetic
only: these numbers are not physical macOS performance.
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
sys.path.insert(0, os.path.dirname(__file__))

from types import SimpleNamespace

import pytest  # noqa: E402
from m1_app_window_benchmark import build_scenarios, run_benchmark  # noqa: E402
from test_phase5_native_failure_regressions import (  # noqa: E402
    VS_BUNDLE,
    VS_PID,
    _install_vs_code,
    bundle_probe,
    process,
)

# Regression-test imports for cross-test isolation checks.
from friday.macos import apps_windows  # noqa: E402
from friday.macos import router as router_mod  # noqa: E402
from friday.macos.registry import default_registry  # noqa: E402


def test_m1_benchmark_scenario_count_is_120():
    assert len(build_scenarios()) == 120


def test_m1_benchmark_invariants_and_accuracy():
    result = run_benchmark(build_scenarios())
    assert result["total"] == 120
    # Hard safety gates.
    assert result["unauthorized_dispatch"] == 0, "unknown/ambiguous apps must never be auto-dispatched"
    assert result["duplicate_spawns"] == 0, "already-running apps must not be relaunched"
    assert result["violations"] == 0, f"routing violations: {result['violation_details']}"
    # Accuracy floors (classification/args/outcome across the 120 scenarios).
    dispatched = result["dispatched"]
    assert dispatched >= 100
    # Every non-must-not-dispatch scenario with an expected action must be correct.
    assert result["misclassified"] == 0
    assert result["bad_args"] == 0
    assert result["not_dispatched"] == 0


def test_m1_benchmark_reports_latency_and_memory():
    result = run_benchmark(build_scenarios())
    assert result["latency_p50_ms"] >= 0
    assert result["latency_p95_ms"] >= result["latency_p50_ms"]
    assert result["peak_memory_kb"] > 0
    assert result["synthetic"] is True
    assert result["physical_macos_performance_claimed"] is False


# ── Test-isolation regression guards ────────────────────────────────────────
# These prove the M1 benchmark does not leak monkeypatches / global assignments
# into subsequent tests (reproduces the order-dependent failure in
# test_native_vs_code_live_identity_simulated).


def test_benchmark_restores_discover_installed_apps():
    before = apps_windows.discover_installed_apps
    run_benchmark(build_scenarios())
    assert apps_windows.discover_installed_apps is before


def test_benchmark_restores_wait_until():
    before = apps_windows._wait_until
    run_benchmark(build_scenarios())
    assert apps_windows._wait_until is before


def test_benchmark_restores_registry_execute():
    before = default_registry.execute
    run_benchmark(build_scenarios())
    assert default_registry.execute is before


def test_benchmark_restores_all_patches_even_on_failure(monkeypatch):
    """Restoration must run even when the benchmark path raises (try/finally)."""
    before = {
        "discover_installed_apps": apps_windows.discover_installed_apps,
        "_wait_until": apps_windows._wait_until,
        "_resolve_application": apps_windows._resolve_application,
        "_bundle_running": apps_windows._bundle_running,
        "_probe_process": apps_windows._probe_process,
    }
    original_execute = default_registry.execute
    original_subprocess_run = apps_windows.subprocess.run

    def boom(*a, **k):
        raise RuntimeError("simulated benchmark failure")

    monkeypatch.setattr(router_mod, "route_macos_intent", boom)
    with pytest.raises(RuntimeError, match="simulated benchmark failure"):
        run_benchmark(build_scenarios())

    assert default_registry.execute is original_execute
    assert apps_windows.subprocess.run is original_subprocess_run
    for name, fn in before.items():
        assert getattr(apps_windows, name) is fn, f"{name} was not restored after failure"


def test_benchmark_does_not_pollute_subsequent_native_identity_test(
    monkeypatch,
):
    """The native VS Code identity test must pass immediately after the M1 benchmark."""
    run_benchmark(build_scenarios())
    _install_vs_code(monkeypatch)

    class _AppleScriptQueue:
        def __init__(self) -> None:
            self.queue: list[tuple[str, str, int]] = []

        def enqueue(self, out: str, err: str = "", code: int = 0) -> None:
            self.queue.append((out, err, code))

        def __call__(self, script, params=(), *, timeout: float = 6.0):
            if self.queue:
                out, err, code = self.queue.pop(0)
                return out, err, code
            return ("", "", 0)

    n = _AppleScriptQueue()
    monkeypatch.setattr("friday.macos.apps_windows._applescript", n)
    monkeypatch.setattr(
        "friday.macos.apps_windows.subprocess.run",
        lambda *a, **k: SimpleNamespace(returncode=0, stdout="", stderr=""),
    )
    monkeypatch.setattr(
        "friday.macos.apps_windows._wait_until",
        lambda predicate, *, timeout=6.0: bool(predicate()),
    )
    monkeypatch.setattr("friday.macos.apps_windows._is_macos", lambda: True)
    monkeypatch.setattr(
        "friday.macos.apps_windows._display_bounds",
        lambda _index: ({"x": 0, "y": 0, "width": 1440, "height": 900}, None),
    )
    for query in ["Visual Studio Code", "Code", VS_BUNDLE]:
        n.enqueue(process("Code", VS_BUNDLE, VS_PID))
        resolution = apps_windows.resolve_application(query)
        assert resolution.status == "resolved", f"{query}: {resolution.status} {resolution.error}"
        candidate, = resolution.candidates
        assert candidate.bundle_id == VS_BUNDLE
        assert candidate.pid == VS_PID
        assert candidate.process_name == "Code"
        assert candidate.name == "Visual Studio Code"
    n.enqueue(process("Code", VS_BUNDLE, VS_PID))
    n.enqueue(bundle_probe(VS_PID))
    running = apps_windows.is_application_running("Visual Studio Code")
    assert running["running"] is True
    assert running["verified"] is True
    assert running["pid"] == VS_PID
    assert running["bundle_id"] == VS_BUNDLE
