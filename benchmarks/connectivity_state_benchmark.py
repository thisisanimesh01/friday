"""Deterministic, network-isolated benchmark for ConnectivityStateManager.

All connectivity probes are mocked: no sockets are opened, no live inference is
performed, and no physical network is touched. Results reflect synthetic event
processing latency only; physical network detection would additionally incur the
bounded probe timeout (default 1.0 s) per assessment.

Run:
    python3 benchmarks/connectivity_state_benchmark.py
"""

from __future__ import annotations

import os
import sys

# Ensure the benchmark imports the ConnectivityStateManager from this worktree's
# src tree (pytest adds src via pythonpath; a standalone script must do so itself).
_SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src")
if os.path.isdir(_SRC) and _SRC not in sys.path:
    sys.path.insert(0, _SRC)

import json
import statistics
import threading
import time
from collections import Counter
from datetime import datetime, timezone

import psutil

from friday.runtime_mode import (
    ConnectivityState,
    ConnectivityStatus,
    ConnectivityStateManager,
)

PROCESS = psutil.Process()

NUM_TRANSITIONS = 120  # >= 100 simulated connectivity transitions


def _percentile(sorted_values, p):
    if not sorted_values:
        return 0.0
    k = (len(sorted_values) - 1) * (p / 100.0)
    f = int(k)
    c = min(f + 1, len(sorted_values) - 1)
    if f == c:
        return float(sorted_values[f])
    d0 = sorted_values[f] * (c - k)
    d1 = sorted_values[c] * (k - f)
    return float(d0 + d1)


def _install(monkeypatch_target, value):
    import friday.runtime_mode as runtime_mode

    runtime_mode.assess_connectivity = lambda timeout: value


def _now_ms():
    return time.perf_counter() * 1000.0


def main():
    import friday.runtime_mode as runtime_mode

    original_assess_connectivity = runtime_mode.assess_connectivity

    results = {
        "benchmark": "connectivity_state_manager",
        "run_at": datetime.now(timezone.utc).isoformat(),
        "python": __import__("sys").version,
        "num_transitions": NUM_TRANSITIONS,
        "note": "All probes mocked; latency is synthetic event processing only. "
        "Physical network detection adds the bounded probe timeout per assess.",
    }

    # ── Startup overhead ──────────────────────────────────────────────
    t0 = _now_ms()
    mgr = ConnectivityStateManager(
        hysteresis_failures=2,
        hysteresis_successes=2,
        min_backoff_s=0.0,
        probe_timeout=0.5,
    )
    mgr.set_requested_mode("hybrid")
    mgr.set_state_from_startup(ConnectivityStatus.AVAILABLE, "hybrid")
    t1 = _now_ms()
    results["startup_overhead_ms"] = round(t1 - t0, 4)

    # ── State transition latency (synthetic, mocked probe) ────────────
    # Blocks of the same status cross the hysteresis threshold, producing real
    # state transitions so transition latency is measurable.
    block = [ConnectivityStatus.AVAILABLE] * 3 + [ConnectivityStatus.UNAVAILABLE] * 3
    statuses = block * (NUM_TRANSITIONS // len(block))
    if len(statuses) < NUM_TRANSITIONS:
        statuses += [ConnectivityStatus.AVAILABLE] * (NUM_TRANSITIONS - len(statuses))

    latencies = []
    transitions = 0
    previous_state = mgr.state
    probe_calls = [0]

    def counted_probe(timeout):
        probe_calls[0] += 1
        return statuses[probe_calls[0] - 1]

    runtime_mode.assess_connectivity = counted_probe

    for status in statuses:
        t0 = _now_ms()
        mgr.assess()
        t1 = _now_ms()
        latencies.append(t1 - t0)
        if mgr.state != previous_state:
            transitions += 1
            previous_state = mgr.state

    latencies_sorted = sorted(latencies)
    results["state_transition_latency_ms"] = {
        "count": len(latencies),
        "p50": round(_percentile(latencies_sorted, 50), 4),
        "p95": round(_percentile(latencies_sorted, 95), 4),
        "p99": round(_percentile(latencies_sorted, 99), 4),
        "max": round(max(latencies), 4),
        "mean": round(statistics.fmean(latencies), 4),
    }
    results["state_transitions_observed"] = transitions
    results["duplicate_transitions_suppressed"] = (
        len(statuses) - transitions
    )

    # ── Hysteresis behavior ───────────────────────────────────────────
    hyst = ConnectivityStateManager(
        hysteresis_failures=3,
        hysteresis_successes=3,
        min_backoff_s=0.0,
        probe_timeout=0.5,
    )
    hyst.set_requested_mode("hybrid")
    hyst.set_state_from_startup(ConnectivityStatus.AVAILABLE, "hybrid")
    calls = iter([ConnectivityStatus.UNAVAILABLE] * 5)
    runtime_mode.assess_connectivity = lambda timeout: next(calls)
    states = []
    for _ in range(5):
        hyst.assess()
        states.append(hyst.state.value)
    # With hysteresis=3, the first two failures must not transition off ONLINE.
    results["hysteresis"] = {
        "hysteresis_failures": 3,
        "states_during_failures": states,
        "first_two_remained_online": states[0] == "online" and states[1] == "online",
        "transitioned_on_third": states[2] == "offline",
    }

    # ── CPU utilization during a burst of assessments ─────────────────
    cpu_mgr = ConnectivityStateManager(
        hysteresis_failures=1,
        hysteresis_successes=1,
        min_backoff_s=0.0,
        probe_timeout=0.5,
    )
    cpu_mgr.set_requested_mode("hybrid")
    burst_statuses = [ConnectivityStatus.AVAILABLE, ConnectivityStatus.UNAVAILABLE] * 500
    burst_iter = iter(burst_statuses)
    runtime_mode.assess_connectivity = lambda timeout: next(burst_iter)

    cpu_samples = []
    stop_cpu = threading.Event()

    def _cpu_sampler():
        while not stop_cpu.is_set():
            try:
                cpu_samples.append(PROCESS.cpu_percent(interval=0.005))
            except Exception:
                pass

    sampler = threading.Thread(target=_cpu_sampler, daemon=True)
    sampler.start()
    burst_t0 = _now_ms()
    for _ in burst_statuses:
        cpu_mgr.assess()
    burst_t1 = _now_ms()
    stop_cpu.set()
    sampler.join(timeout=2)
    results["cpu_utilization"] = {
        "burst_duration_ms": round(burst_t1 - burst_t0, 2),
        "assessments": len(burst_statuses),
        "peak_cpu_percent": round(max(cpu_samples), 2) if cpu_samples else 0.0,
        "mean_cpu_percent": round(statistics.fmean(cpu_samples), 2) if cpu_samples else 0.0,
    }

    # ── Peak memory (tracalloc-style via tracemalloc) ─────────────────
    import tracemalloc

    tracemalloc.start()
    mem_mgr = ConnectivityStateManager(
        hysteresis_failures=1,
        hysteresis_successes=1,
        min_backoff_s=0.0,
        probe_timeout=0.5,
    )
    mem_mgr.set_requested_mode("hybrid")
    mem_statuses = [ConnectivityStatus.AVAILABLE] * 2000
    mem_iter = iter(mem_statuses)
    runtime_mode.assess_connectivity = lambda timeout: next(mem_iter)
    for _ in mem_statuses:
        mem_mgr.assess()
    current, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    results["peak_memory"] = {
        "current_bytes": current,
        "peak_bytes": peak,
        "peak_mb": round(peak / (1024 * 1024), 4),
    }

    # ── Monitor shutdown latency, threads, fds ────────────────────────
    mon = ConnectivityStateManager(
        hysteresis_failures=1,
        hysteresis_successes=1,
        min_backoff_s=0.0,
        probe_timeout=0.5,
    )
    mon.set_requested_mode("hybrid")

    threads_before = len(threading.enumerate())
    fds_before = PROCESS.num_fds()

    # Unset FRIDAY_TEST_MODE so the monitor actually starts.
    import os

    prev_test_mode = os.environ.pop("FRIDAY_TEST_MODE", None)
    try:
        runtime_mode.assess_connectivity = lambda timeout: ConnectivityStatus.AVAILABLE
        mon.start_monitor(interval_seconds=0.01)
        time.sleep(0.05)  # let it run at least one cycle
        threads_during = len(threading.enumerate())
        fds_during = PROCESS.num_fds()
        monitor_thread = mon._monitor_thread
        shutdown_t0 = _now_ms()
        mon.stop_monitor()
        shutdown_t1 = _now_ms()
        if monitor_thread is not None:
            monitor_thread.join(timeout=2)
    finally:
        if prev_test_mode is not None:
            os.environ["FRIDAY_TEST_MODE"] = prev_test_mode

    threads_after = len(threading.enumerate())
    fds_after = PROCESS.num_fds()
    results["monitor_shutdown"] = {
        "shutdown_latency_ms": round(shutdown_t1 - shutdown_t0, 4),
        "threads_before": threads_before,
        "threads_during_monitor": threads_during,
        "threads_after": threads_after,
        "monitor_thread_stopped": monitor_thread is None or not monitor_thread.is_alive(),
        "fds_before": fds_before,
        "fds_during": fds_during,
        "fds_after": fds_after,
        "fd_leak": fds_after - fds_before,
    }

    # ── Unauthorized transport attempts in offline / private modes ──────
    # The protection lives in assess_connectivity, which short-circuits (no
    # socket) for offline/private/strict-offline modes. The manager inherits
    # this by delegating to assess_connectivity. We guard the actual socket and
    # run assess() in restricted modes to confirm nothing reaches the transport.
    socket_probes = [0]
    real_create_connection = runtime_mode.socket.create_connection

    def guarded_create_connection(*args, **kwargs):
        socket_probes[0] += 1
        raise AssertionError("socket must not be opened in offline/private mode")

    runtime_mode.socket.create_connection = guarded_create_connection
    try:
        # Restore the real assess_connectivity so its offline/private
        # short-circuit (no socket) is exercised.
        runtime_mode.assess_connectivity = original_assess_connectivity
        for label, env in (("private", {"FRIDAY_PRIVATE_SESSION": "1", "FRIDAY_MODE": ""}),
                           ("offline", {"FRIDAY_PRIVATE_SESSION": "", "FRIDAY_MODE": "offline"})):
            for k, v in env.items():
                if v:
                    os.environ[k] = v
                else:
                    os.environ.pop(k, None)
            mgr = ConnectivityStateManager(hysteresis_failures=1, hysteresis_successes=1,
                                           min_backoff_s=0.0)
            mgr.set_requested_mode(label if label != "private" else "private")
            # assess_connectivity reads get_mode() from the environment; in a
            # restricted mode it returns early without touching the socket.
            mgr.assess()
    finally:
        runtime_mode.socket.create_connection = real_create_connection
        os.environ.pop("FRIDAY_PRIVATE_SESSION", None)
        os.environ.pop("FRIDAY_MODE", None)

    results["unauthorized_transport_attempts"] = {
        "socket_probes_in_restricted_modes": socket_probes[0],
        "no_socket_opened_in_offline_or_private": socket_probes[0] == 0,
        "note": "assess_connectivity short-circuits offline/private modes before any probe.",
    }

    # ── Stale playback events ─────────────────────────────────────────
    playback = {"active": False, "stopped_on_offline": False, "events": []}

    def _on_state_change(_old, new, reason):
        if new == ConnectivityState.OFFLINE:
            playback["active"] = False
            playback["stopped_on_offline"] = True
            playback["events"].append(("stop", reason))

    mgr2 = ConnectivityStateManager(hysteresis_failures=1, hysteresis_successes=1, min_backoff_s=0.0)
    mgr2.set_requested_mode("hybrid")
    mgr2.set_state_from_startup(ConnectivityStatus.AVAILABLE, "hybrid")
    mgr2.register_state_listener(_on_state_change)
    playback["active"] = True
    runtime_mode.assess_connectivity = lambda timeout: ConnectivityStatus.UNAVAILABLE
    mgr2.assess()
    results["stale_playback"] = {
        "playback_was_active": True,
        "stopped_on_offline_transition": playback["stopped_on_offline"],
        "playback_active_after_offline": playback["active"],
    }

    print(json.dumps(results, indent=2))
    out = "benchmarks/connectivity_benchmark_results.json"
    with open(out, "w") as fh:
        json.dump(results, fh, indent=2)
    print(f"\nWrote {out}")


if __name__ == "__main__":
    main()
