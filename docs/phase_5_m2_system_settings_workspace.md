# Phase 5 M2 — System Settings Intelligence and Secure Workspace

M2 extends the existing macOS settings and workspace routes. It distinguishes
measured zero from unavailable telemetry, supports explicit volume, mute and
appearance restoration, and recognizes named workspace folder creation. Focus
status remains unknown through the public CLI, and toggling reports unsupported.

## Connectivity and system safety

- A Wi-Fi power result requires successful command execution and a recognized
  On or Off response. Bluetooth requires a successful query returning 0 or 1.
- Wi-Fi, Bluetooth, screen lock, sleep, restart and shutdown require
  confirmation. Simulated execution returns before invoking a native command.
  Restart and shutdown report an initiated request only when Finder accepts
  it. Completion is outside the scope of the request result.
- Health reports show unavailable metrics explicitly, preserve measured zero and
  omit the Wi-Fi network name. Reports are confined to the workspace and refuse
  to overwrite an existing file.
- Workspace regressions cover traversal, protected destinations, links,
  overwrite refusal, verified reads, expiring plans and replay prevention.

## Synthetic benchmark

Run from the repository root with the installed test environment:

```bash
bash .github/ci/offline-test.sh python scripts/phase_5_m2_benchmark.py
```

The runner uses FRIDAY's safe entrypoint, a temporary workspace, mocked
connectivity responses and simulated system settings. The offline wrapper
denies network access and supplies a disposable home.

| Scenario category | Correct | Total |
| --- | ---: | ---: |
| Deterministic volume routing and simulated readback | 30 | 30 |
| Confirmation and simulation for guarded controls | 16 | 16 |
| Connectivity power readback | 10 | 10 |
| Workspace writes and reads | 40 | 40 |
| Overwrite and path confinement | 24 | 24 |
| **Total** | **120** | **120** |

One isolated macOS run measured **100% accuracy**, **0 security violations**,
**0.266 ms median**, **0.753 ms p95**, **126.501 ms maximum** and **52.59 MiB
peak process RSS**. Latency measures the operation per scenario and includes
first-use routing initialization. Peak RSS includes the interpreter and imports.
Security violations count unexpected native calls in guarded-control cases and
unexpected writes in boundary cases. These results measure synthetic behavior.
