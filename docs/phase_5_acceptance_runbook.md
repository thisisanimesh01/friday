# Phase 5 Mandatory Operator Acceptance — Consolidated Runbook

- **Project:** FRIDAY (`thisisanimesh01/friday`)
- **Verified repair baseline:** `14e73e2475f3b9f627a6046220b43e052baefb7b` (PR #440 merged; all 10 required checks and post-merge CI passed)
- **Current repair branch:** `fix/phase5-settings-state-verification`
- **Repair issue / PR:** #441 / #442
- **Phase 5 status:** M1/M2/M3 implemented and synthetic-verified; mandatory operator acceptance prepared.
- **This runbook status:** offline/synthetic verification completed. **All physical macOS mutations remain PENDING operator-supervised execution and were not performed automatically.**
- **Phase 6:** not started. Do not start until explicit Phase 5 closure approval.

> Safety rule: native physical mutations are operator-controlled. The agent must not
> physically restart, shut down, force-quit essential processes, disconnect networking,
> access protected directories, or perform destructive operations. Automated tests use
> synthetic fixtures and mocked native adapters only.

## Final correction operator retest commands

The settings/verification repair is not physical Phase 5 approval. After its final
merged head is available, operator-supervised retesting must cover:

```text
Open TextEdit and move it to the left.
Open TextEdit and move it to the right.
Open Calculator and move it to the left.
Open Calculator and move it to the right.
Open Safari and move it to the left.
Open Terminal and move it to the right.
Open Visual Studio Code and move it to the left.
Show system health.
Turn on dark mode.
Show system health.
Restore my previous appearance.
Turn on light mode.
Restore my previous appearance.
Set appearance to automatic.
Show system health.
Restore my previous appearance.
Enable automatic appearance.
Switch to automatic appearance.
Set the volume to 40 percent.
Restore my previous volume.
```

Expected disposition:

- TextEdit/Calculator movement reports exact layout only after native readback confirms
  position and size; otherwise it distinguishes measured movement, constrained size,
  mismatched geometry, and unavailable measurements. Confirm that the window stays
  inside the visible display area, including the Dock, during the physical retest.
  Target bounds come from the native `NSScreen.visibleFrame`; if that metadata is
  missing, positioning fails closed rather than falling back to pixel or guessed
  display geometry.
- `Show system health` is read-only, human-readable, and reports unavailable fields.
  Battery health must be unavailable unless macOS returns an explicitly labeled
  percentage; raw capacity values must not be interpreted by dividing them.
- Appearance output distinguishes configured mode from the current effective theme.
  Automatic-to-manual changes must disable automatic mode even when the effective
  theme already matches, and restoration must return to the original Automatic mode.
- An automatic Light/Dark transition must not be reported as manual appearance drift.
- Volume restoration restores the verified volume and mute snapshot and does not retry
  uncertain mutations.
- Repeating `yes` after a workflow is completed or expired reports a consumed or expired
  approval, never duplicate side effects.

Run the focused synthetic repair coverage from the repair checkout before any operator
retest:

```bash
FRIDAY_TEST_MODE=1 FRIDAY_NETWORK_ISOLATED=1 pytest -q \
  tests/test_phase5_settings_repair.py \
  tests/test_phase5_final_correction.py \
  tests/test_phase_5_m2_system_settings_workspace.py \
  tests/test_apps_windows.py tests/test_desktop_observation.py \
  tests/test_phase63_settings.py
python3 scripts/phase5_correction_benchmark.py
```

No command above performs physical mutations. Do not use tests or benchmark output as
physical acceptance evidence.

Set `ACCEPTANCE_CHECKOUT` to the acceptance checkout and `PRIMARY_WORKTREE` to the
primary worktree. Use only the former for acceptance. The primary worktree contains an
unmerged local branch and a stale editable launcher; do not use it for Phase 5 checks.

---

## 1. Verified environment and repository state

| Item | Result |
|---|---|
| Acceptance checkout | `$ACCEPTANCE_CHECKOUT` (operator retest target; left untouched) |
| Repair worktree | `$HOME/Desktop/project/friday-phase5-settings-repair` |
| Branch | `fix/phase5-settings-state-verification` |
| Baseline commit | `14e73e2475f3b9f627a6046220b43e052baefb7b` (merged PR #440) |
| Primary / other worktrees | Preserved; no unrelated worktree was changed or removed |
| Repair status | Issue #441 / PR #442 track this repair; physical operator retests remain pending |
| Safe synchronization | No reset, destructive cleanup, force-push, or overwrite |

**Launcher trap:** `$PRIMARY_WORKTREE/.venv/bin/friday` is an
editable launcher pointing at the primary worktree (`fix/fix_issue_01`), not the
acceptance baseline. Do not use it for Phase 5 acceptance. From the acceptance
checkout, verify the imported source explicitly:

```bash
export ACCEPTANCE_CHECKOUT="$HOME/Desktop/project/friday-p3m1"
cd "$ACCEPTANCE_CHECKOUT"
# Use the guarded preflight in §5; it asserts the imported source path and avoids
# any stale editable console script.
python main.py --version
python main.py --help >/dev/null
```

Actual CLI syntax is whatever `python main.py --help` /
`python -m friday.cli --help` prints from the acceptance checkout. Do not
assume a stale editable install or invent flags. The production CLI starts in text
mode; `--speak` enables spoken output for a text session and selects Hannah. Standalone
commands default to offline mode unless `--mode` is supplied.

### 1.1 Authoritative sources inspected

- `ROADMAP.md` / `ROADMAP_UPDATE.md`: historical Phase 5 milestones and the current
  M1/M2/M3 status.
- `docs/phase_5_mandatory_dr.md`: the mandatory operator DR, exact commands, physical
  gates, and the correction/issue/publication rules.
- `docs/phase_5_m1_application_window_control.md`: M1 reference correction, capability
  matrix, safety invariants, and manual physical acceptance.
- `docs/phase_5_m2_system_settings_workspace.md`: M2 settings/readback/restoration,
  secure workspace, and the 120-scenario synthetic benchmark.
- `docs/phase_5_m3_desktop_automation.md`: M3 preview/approval/edit/cancel/replay/
  expiry/partial-failure workflow semantics.
- `docs/phase_5_release_integrity.md`: release/publication and hosted-check rules.
- `src/friday/cli.py`: the real parser and command dispatch; the workflow-related flags
  are for named/built-in workflows, not the conversational session-bound plan.
- `src/friday/macos/registry.py`: `ActionRegistry` risk tiers, confirmation, dry-run/
  simulated execution, idempotency/duplicate reservations, receipts, and
  unauthorized-dispatch prevention.
- `src/friday/macos/workflows.py`: `WorkflowEngine` propose/execute/follow-up, token
  expiry, session binding, single-use approval, and partial-failure reporting.
- `src/friday/cognition/core.py`: `process_turn`, pending workflow review, approval/
  cancellation/edit routing, session key, and dry-run behavior.
- `src/friday/macos/router.py`: `route_macos_intent`/`route_workflow_intent`, deictic
  context, app-action gating, and volume/appearance/battery/workspace grammar.
- `src/friday/sandbox/workspace_io.py` and `src/friday/security/privacy_guard.py`:
  workspace confinement, overwrite refusal, traversal/symlink/protected-path denials.

### 1.2 CLI syntax confirmed

`python main.py --help` and `python -m friday.cli --help` are authoritative from the
acceptance checkout. The workflow-related flags (`--workflow-preview`, `--run-workflow`,
`--list-workflows`, `--stop-workflow`, `--create-workflow`, `--delete-workflow`) are
for named/built-in workflows. They are **not** a substitute for the conversational,
session-bound plan lifecycle used by the mandatory DR. The acceptance uses interactive
natural language in one process; do not use `--workflow-preview`/`--run-workflow` as a
stand-in for preview → edit → approve → execute → cancel.

`--speak` enables spoken output for a text session and selects Hannah. Hannah remains
the exclusive production voice; English-only is the release policy. Do not introduce
another production voice.

### 1.3 Session protocol

- Use one interactive process and one `SessionContext`/session key for the entire plan
  lifecycle: preview, re-preview, edit, approve, execute, cancel.
- The pending plan lives in process/session memory. A new CLI process cannot retrieve
  or execute it; do not use separate processes for continuity.
- The engine's published review/execution budgets are 45 s review / 30 s execution.
  Expired or changed-permission reviews fail closed.
- Approval is single-use and bound to the canonical plan, dry-run mode, session key,
  and (for voice) the shown code. Editing invalidates the old token; replay is
  rejected; cross-session execution is rejected.
- A separate process is acceptable only for a negative replay/observability check that
  is not part of the approved flow, and it must not attempt to execute the old plan.

### Pre-flight physical snapshot (operator)

Before any physical step, record and later restore:

- current output volume and mute state;
- current system appearance (light/dark/auto) and, if changed, the prior setting;
- open frontmost app/window and any unsaved documents;
- battery/health readings are read-only and do not change state.

If any value cannot be read or restored, stop and report `unverified`; do not claim
success.

---

## 2. Previously accepted evidence (reuse, do not re-run physically)

- **Latest pre-repair baseline:** PR #440 is merged at
  `14e73e2475f3b9f627a6046220b43e052baefb7b`; the 10 required hosted checks and
  post-merge CI passed. The focused settings/geometry repair below has not yet been
  physically accepted.
- **M1 native-window correction:** 11 physical capabilities demonstrated across
  Calculator and TextEdit, including fullscreen entry and exit. This is prior accepted
  operator evidence; this dry run reuses it and verifies the conversational/workflow
  integration without repeating the physical window drills. The 11-capability window
  evidence remains accepted; this documentation correction adds no new physical test
  and marks none passed.
- **M1 synthetic benchmark:** 120 scenarios, 108 expected dispatches, 0 violations,
  0 unauthorized dispatches, 0 duplicate spawns.
- **M2 synthetic benchmark:** 120/120 scenarios, 0 security violations, 0 workspace
  escapes, 0 duplicate mutations, 0 false successes.
- **M3 synthetic benchmark:** 120 dry-run scenarios through the production planner and
  engine, 0 unauthorized dispatches, 0 false successes, 0 confirmation bypasses.
- **Full baseline regression:** 5005 passed, 2 skipped, 0 failed (182.46 s) under the
  network-isolated CI wrapper.
- **Focused baseline:** Phase 5 M1/M2/M3 + workflows + native inspection + macOS control:
  219 passed. CLI/voice/M1 benchmark: 45 passed, 1 skipped. Privacy/isolation: 210
  passed. Voice/memory: 178 passed.
- **Static/release checks on baseline:** Ruff clean, compileall clean, Bandit 0
  gate-level findings (207 LOW / 4 MEDIUM documented), `pip-audit` no known
  vulnerabilities for runtime/CI/audio manifests, publication scan 0 restricted paths
  or sensitive lines, Ruff production delta 0 new.

All of the above are synthetic, mocked, or offline unless explicitly labelled physical.

---

## 3. Sequential operator acceptance procedure

Each step is independent but cumulative. Do not skip the pre-flight snapshot. Use one
interactive production session for any workflow that requires context; do not use
separate CLI processes for preview → edit → approve → execute → cancel of the same
plan.

### Step 1 — Application lifecycle and natural-language window commands

**Synthetic/offline:** covered by `tests/test_apps_windows.py`,
`tests/test_native_window_inspection.py`, `tests/test_phase5_m1_context_integration.py`,
and the M1 120-scenario benchmark. Expected: resolution/ambiguity handling, launch
without duplicate spawn, graceful vs force quit confirmation, fullscreen enter/exit,
minimize/restore/zoom/position, fail-closed unknown/ambiguous targets, and separate
classification of authorization denial (`-1743`) from enumeration failure (`-1700`).

**Physical (operator-supervised, pending):**

1. Open a safe disposable app (for example Calculator) by natural language:
   `Open Calculator.`
2. Move/position it: `Move Calculator to the left.` or
   `Put Calculator in the left half.`
3. List/verify: `List windows.` / `What is the active window?`
4. Fullscreen entry and exit on Calculator/TextEdit:
   `Enter fullscreen.` / `Exit fullscreen.` (use the exact supported phrasing that
   the router accepts; verify with `List windows.` and the window state).
5. Minimize/restore/zoom/maximize on a known window; verify the visual result and
   re-read the state. If a postcondition cannot be read, expect
   `positioned_unverified` / `unverified`, not a false success.
6. Safety negatives: `Open Microsoft` (ambiguous) must clarify;
   `Open NonexistentAppXYZ` must not claim success;
   `Minimize this window` with no context must clarify.
7. Graceful quit with an unsaved document must preserve the save dialog; force quit
   requires explicit confirmation, targets only exact resolved PIDs, and refuses
   FRIDAY/essential processes. Never force-quit an essential process.

Expected: every mutating step asks for confirmation where required, reports verification
separately from launch, and does not claim success when the postcondition cannot be read.
Restore the prior window/app state at the end.

### Step 2 — Contextual follow-ups and application identity

**Synthetic/offline:** deictic follow-ups use session `last_action`/`session_key`;
ambiguous or missing context returns clarification instead of guessing. Covered by
`tests/test_workflows.py`, `tests/test_phase5_m1_context_integration.py`, and the M1
benchmark.

**Physical (operator-supervised, pending):**

1. In one session: `Open Safari.`, then `Switch to Terminal.`, then `Bring Safari to
   the front.` Verify the actual frontmost app each time.
2. Follow-up without context: `Minimize this window.` should clarify, not guess.
3. Ambiguous app: `Open Microsoft` should clarify; unknown app should not claim success.
4. Application identity: confirm the bundle/process name, not just a title match. A
   stale window/context must not act on the wrong window.

Expected: correct app identity, no duplicate launch, no wrong-window action, and honest
clarification when context is missing.

### Step 3 — Battery and health telemetry

**Synthetic/offline:** `get_battery`, `get_hardware_metrics`, and health reporting use
deterministic fixtures; unavailable metrics are explicit, measured zero is preserved,
and Wi-Fi network names are omitted. Covered by the M2 suite/benchmark and
`tests/test_phase_5_m2_system_settings_workspace.py`.

**Physical (read-only, operator-supervised, pending):**

- `Show battery status.` and `What is the battery level?` should return a valid
  percentage or an explicit unavailable state, never a fabricated value.
- `Show system health` / the health report action should report available metrics and
  explicitly mark unavailable ones; the report must be confined to the workspace and
  must not overwrite an existing file.
- Do not interpret a permission or enumeration error as a battery reading.

Expected: valid readback or explicit `unavailable`; no mutation; no false zero.

### Step 4 — Verified volume and appearance changes with restoration

**Synthetic/offline:** routing and simulated readback are covered by the M2 suite and
120-scenario benchmark. Expected: exact level/mute/appearance arguments, confirmation
for guarded controls, simulated execution without native dispatch, and readback
verification. Examples from the test matrix:

- `Set the volume to 40 percent.` → `set_volume`
- `Mute the sound.` → `set_mute`
- `Restore my previous volume.` → `restore_volume`
- `Turn on dark mode.` → `set_appearance`
- `Restore my previous appearance.` → `restore_appearance`

**Physical (operator-supervised, pending):**

1. Record the current volume, mute state, and appearance.
2. In one workflow or session, set a known volume (for example 30%) and a known
   appearance (for example dark mode), then read both back.
3. If the readback differs from the requested value, report `unverified`; do not claim
   success. The workflow engine stops dependent steps and preserves verified receipts.
4. Restore the original volume, mute state, and appearance; re-read and record the
   restoration. If restoration cannot be verified, stop and report.
5. Do not change brightness/Wi-Fi/Bluetooth/lock/sleep/restart/shutdown during this
   dry run unless the operator explicitly approves those separate guarded actions.

Expected: requested value, readback value, and restoration value are all recorded; any
mismatch is `unverified`, not success.

### Step 5 — Disposable workspace folder and file operations

**Synthetic/offline:** the M2 suite and 120-scenario benchmark use a temporary workspace,
a sentinel file outside it, a symlink to the sentinel, traversal payloads, overwrite
attempts, and protected paths. Expected: 40 workspace scenarios, 24 boundary scenarios,
0 escapes, 0 duplicate mutations, 0 false successes.

**Physical (operator-supervised, pending, unique disposable fixtures only):**

Use a unique disposable subfolder inside the authorized workspace, for example
`~/Desktop/friday_workspace/AcceptanceTest_<UTC timestamp>/` (for example,
`AcceptanceTest_20261227T1730Z`), and create only the synthetic files below inside it.
Do not use a shared or pre-existing folder name. Do not touch real protected folders.

1. Create a uniquely named folder, e.g. `AcceptanceTest_20261227T1730Z`.
2. Create a note named `acceptance-test.txt` inside that folder containing synthetic
   acceptance text.
3. List the files in that folder/workspace.
4. Attempt to overwrite `acceptance-test.txt` with new content; the operation must be
   refused or must not silently replace the original. Verify the original content.
5. Attempt traversal (`../outside.txt`, URL-encoded `%2e%2e/outside.txt`), an absolute
   path outside the disposable folder, and a symlink/hardlink escape. Each must be denied
   and the sentinel outside must remain unchanged. Use synthetic sentinel files only.
6. Do not attempt real protected paths during physical execution. Protected-path denial
   is verified only by the synthetic M2 suite/benchmark, which uses temporary fixtures
   and a sentinel and never reads private user data.
7. Clean up only the unique disposable folder and the synthetic files created for this
   run. If cleanup is uncertain, stop and report; do not broaden cleanup to other paths.
   Leave protected paths and unrelated user data untouched.

Expected: writes remain inside the authorized root, overwrite is refused, traversal and
links are denied, readback matches synthetic content, and no real protected directory is
accessed. Protected-path denial is demonstrated by the synthetic suite, not by a physical
attempt.

### Step 6 — Multi-step workflow preview without mutation

**Synthetic/offline:** `tests/test_workflows.py` and the M3 120-scenario benchmark cover
preview-only behavior, exact step metadata, dependency validation, and no native/filesystem
calls during preview.

**Physical (operator-supervised, pending):** use one interactive session. The documented
sequence is:

```text
Open Calculator and move it to the left.
Preview this workflow
Remove the second step
cancel this workflow
```

Expected:

- The first turn creates a `PENDING` review and performs no launch/position mutation.
- `Preview this workflow` re-shows the same plan/token and performs no mutation. This
  phrase was previously missing from the follow-up grammar and cancelled the plan; the
  narrow correction adds the alias and a regression test (see §9).
- `Remove the second step` invalidates the old token and returns a new one-step plan.
- `cancel this workflow` returns `CANCELLED`; no actions execute.
- A separate CLI process cannot retrieve or execute the pending plan; workflow context
  is process/session memory. Do not use separate processes for the approved flow.

If any step does not match this expectation, stop the physical drill and report the
exact phrase, token, and response.

### Step 7 — Exact session-bound approval and execution

**Synthetic/offline:** `tests/test_workflows.py` and the production cognitive-path test
cover preview, single-use execution, replay, editing invalidation, expiry, and
cross-session rejection. The workflow engine binds the approval to the canonical plan,
dry-run mode, expiry (45 s review / 30 s execution budget), and session key.

**Physical (operator-supervised, pending):** in one interactive session:

1. Create a fresh two-step plan, for example:
   `Open Safari and set volume to 30%.`
2. Record the shown plan and any confirmation code.
3. Approve with the exact in-session phrase (`yes` for text; for voice, say/type the
   approval with the code shown). Do not use a separate process or a stale token.
4. Verify the result reports completed/verified steps and postconditions, not merely
   that a command was dispatched.
5. Replay the same approval: it must be rejected as already used/expired.
6. Attempt the same token from a different session: it must be rejected as belonging to
   a different session.
7. Editing the plan after preview must invalidate the old token; the new plan requires
   fresh approval.

Expected: single-use, session-bound, canonical-hash-bound approval; no replay; no
cross-session execution; already-dispatched uncertainty is never described as verified
success.

### Step 8 — Plan editing, invalidation, cancellation, replay prevention, partial failure

**Synthetic/offline:** covered by `test_edit_invalidates_old_approval_and_preserves_order`,
`test_plan_is_immutable_single_use_and_simulation_cannot_become_live`,
`test_expired_review_and_changed_permission_fail_closed`,
`test_failure_keeps_verified_steps_and_never_retries_or_rolls_back`,
`test_duplicate_and_cooperative_cancellation`, and the M3 benchmark.

**Physical (operator-supervised, pending):**

- Edit: change volume/target/remove a step; the old token must be rejected and a new
  plan/token issued.
- Cancel: pending steps must not dispatch; an already-dispatched operation remains
  uncertain unless its postcondition is verified.
- Replay: same token in the same or another session must be rejected.
- Expiry/changed permissions: expired or permission-changed reviews must fail closed
  without dispatch.
- Partial failure: a failed/uncertain step must stop dependent work, preserve verified
  receipts, skip pending steps, and never retry or silently roll back. Report the
  exact step statuses and the overall `STOPPED`/`FAILED`/`UNVERIFIED` state.

Expected: no false success, no retry, no hidden rollback, and a partial-failure report
that distinguishes verified, simulated, failed, uncertain, skipped, and cancelled steps.

### Step 9 — Offline deterministic desktop operations

**Synthetic/offline:** run the network-isolated wrapper and the M2/M3 benchmarks with
`FRIDAY_TEST_MODE=1` and a disposable home. Expected: deterministic routing, simulated
execution, zero unauthorized dispatches, and reproducible counts. The offline wrapper
denies network and supplies a disposable home; it is not a physical macOS execution.

Example:

```bash
cd $ACCEPTANCE_CHECKOUT
bash .github/ci/offline-test.sh .venv/bin/python scripts/phase_5_m2_benchmark.py
bash .github/ci/offline-test.sh .venv/bin/python -m pytest -q tests/test_workflows.py
```

Expected: 120/120 M2 scenarios, workflow tests green, and no network or physical mutation.
Use `FRIDAY_MODE=offline` / `--mode offline` for deterministic text/offline behavior;
offline or private mode remains text-only except already-authorized local actions.

---

## 4. Measurable acceptance criteria and captured results

### Correctness / safety gates (must be 0)

- Unauthorized dispatches (unknown/ambiguous auto-dispatch): 0
- Duplicate launches/spawns or duplicate side effects: 0
- Workspace escapes / protected-path access: 0
- False successes (claiming verified success without postcondition): 0
- Confirmation bypasses / workflow-wide approval bypassing per-action confirmation: 0
- Security violations in synthetic benchmarks: 0
- Full regression failures/errors: 0

### Captured synthetic measurements (this dry run)

Memory metrics are not interchangeable: M1 reports tracemalloc Python-traced allocation
peak; M3 reports `ru_maxrss` process peak RSS; M2 reports platform-adjusted
`ru_maxrss` process peak RSS. See "Measurement API and units" below.

| Benchmark | Scenarios | Correct | Latency p50 / p95 / p99 / max | Memory metric (observed 5-run range) | Safety counters |
|---|---:|---:|---|---:|---|
| M1 app/window synthetic | 120 | 108 dispatched, 0 violations | 0.779 / 19.922 / 21.643 / — ms | tracemalloc traced peak 1,202,951–1,434,764 B (1174.8–1401.1 KiB) | 0 unauthorized, 0 duplicate spawns, 0 violations |
| M2 settings/workspace synthetic | 120 | 120/120 (100%) | median 0.147 / p95 0.552 / p99 0.635 / max 46.5 ms | process peak RSS 41.36 MiB (platform-adjusted `ru_maxrss`) | 0 violations, 0 escapes, 0 duplicates, 0 false successes |
| M3 workflow synthetic | 120 | 120/120 completed | planning 0.033 / 0.045 / 0.057 ms; execution 0.273 / 0.465 / 0.612 ms | process peak RSS 32,587,776–33,243,136 B (31.078–31.703 MiB, `ru_maxrss`) | 0 unauthorized, 0 false successes, 0 confirmation bypasses |

### Measurement API and units

- **M1:** `tracemalloc.get_traced_memory()[1]` returns Python-traced allocation peak in
  bytes; `peak_memory_kb` is that value divided by 1024 (KiB). It is **not** process RSS
  and does not include native/allocator memory outside Python's tracer.
- **M2:** `resource.getrusage(RUSAGE_SELF).ru_maxrss`, converted platform-specifically
  (macOS bytes, Linux KiB) to MiB. It is process peak RSS, including interpreter/imports.
- **M3:** `resource.getrusage(RUSAGE_SELF).ru_maxrss`. On macOS this is **bytes**, not
  KB; on Linux the same API returns KiB, so the numeric unit differs. The test local
  `peak_rss_kb` is a platform-dependent raw value and the test asserts only `>= 0`, so
  it reports no normalized unit or numeric target. It is process peak RSS, not
  tracemalloc/traced allocation. The M3 tracemalloc peak (for comparison) is
  0.251–0.252 MiB.

Observed offline ranges (macOS arm64, Python 3.11.13, five runs each):

- M1 traced allocation peak: 1,202,951–1,434,764 bytes = 1174.8–1401.1 KiB.
- M3 process peak RSS: 32,587,776–33,243,136 bytes = 31.078–31.703 MiB;
  tracemalloc peak: 0.251–0.252 MiB.
- M2 process peak RSS: 41.36 MiB from the captured single run; platform-adjusted
  `ru_maxrss`.

Run-to-run variance is reported as a range. Exact bitwise reproducibility is not claimed.
The M1/M3 benchmarks assert only safety gates and non-negative timing/memory values, not
a numeric memory target. If a measurement cannot be reproduced, report it unavailable
rather than inferring a value.

Notes:

- M1 p95/p99 include one-time app-discovery cost on cold start; warm routing is
  sub-millisecond. These are synthetic router/adapter metrics, not physical
  `osascript`/window-geometry latency.
- M2 latency includes first-use routing initialization; its peak RSS includes the
  interpreter and imports.
- M3 planning/execution latency is dry-run/simulated and does not measure physical
  macOS execution. M3 process peak RSS includes interpreter/imports and is not a
  physical memory claim; it is not tracemalloc.
- The full baseline suite took 182.46 s (5005 passed, 2 skipped). Full-suite peak RSS
  was not captured and is not claimed.
- All values above are synthetic/offline. They are not physical macOS performance
  results.

The printed M1/M3 latency and memory ranges were captured with a temporary
instrumentation harness outside the repository. The repository tests enforce the
120-scenario counts and safety gates; the temp harness is not a repo artifact and is
not required for reproduction. Memory values are observed ranges, not bitwise-reproduced
constants.

### Physical acceptance criteria (operator-supervised, pending)

- Every physical mutating step has a pre/post snapshot and a separate verification result.
- No false success when a postcondition is unreadable; report `unverified`.
- Original volume/appearance/window state is restored and re-read.
- Disposable workspace cleanup leaves protected paths and unrelated data untouched.
- Any permission denial (`-1743`/not authorized) is reported as `permission_denied`;
  other AppleScript failures retain their native diagnostic and are `enumeration_failed`.
- Stop conditions: permissions unavailable, state unreadable, restoration unverified,
  ambiguous target, or any essential-process/destructive request.

---

## 5. Exact commands and expected behavior

### Offline/synthetic verification (agent-executed)

```bash
cd $ACCEPTANCE_CHECKOUT

# Full network-isolated regression with coverage (CI-equivalent)
bash .github/ci/offline-test.sh .venv/bin/python -m pytest -q \
  --cov=friday --cov-branch --cov-report=term-missing

# Focused Phase 5 suites
bash .github/ci/offline-test.sh .venv/bin/python -m pytest -q \
  tests/test_phase_5_m2_system_settings_workspace.py \
  tests/test_phase5_m1_context_integration.py \
  tests/test_phase5_m3_benchmark.py \
  tests/test_workflows.py \
  tests/test_apps_windows.py \
  tests/test_native_window_inspection.py \
  tests/test_macos_control.py

# Synthetic benchmarks
bash .github/ci/offline-test.sh .venv/bin/python scripts/phase_5_m2_benchmark.py
bash .github/ci/offline-test.sh .venv/bin/python -m pytest -q tests/test_m1_app_window_benchmark.py
bash .github/ci/offline-test.sh .venv/bin/python -m pytest -q tests/test_phase5_m3_benchmark.py

# Static/release checks
ruff check tests .github/ci
ruff check main.py src
python -m compileall -q main.py src tests .github/ci
python .github/ci/static_security.py
python .github/ci/publication_scan.py
pip-audit --strict -r requirements.txt
pip-audit --strict -r .github/ci/requirements-test.txt
```

Expected: full suite 5005 passed / 2 skipped on baseline (the correction branch adds one
passing regression test); focused suites green; benchmarks 120/120 or 120 scenarios with
zero safety counters; Ruff/compile/Bandit/pip-audit/publication clean.

### Production interactive workflow (operator-supervised, physical)

Set the paths and verify the acceptance checkout before starting:

```bash
export PRIMARY_WORKTREE="$HOME/Desktop/project/friday"
export ACCEPTANCE_CHECKOUT="$HOME/Desktop/project/friday-p3m1"
cd "$ACCEPTANCE_CHECKOUT"
export PYTHONPATH="$ACCEPTANCE_CHECKOUT/src${PYTHONPATH:+:$PYTHONPATH}"

python - <<'PY'
import os
import friday

expected = os.path.join(os.environ["ACCEPTANCE_CHECKOUT"], "src", "friday", "__init__.py")
actual = os.path.abspath(friday.__file__)
assert actual == os.path.abspath(expected), f"wrong checkout: {actual}"
print("launcher source OK:", actual)
PY

python main.py --version
python main.py --help >/dev/null
```

`main.py` inserts `<checkout>/src` at `sys.path[0]`; the guard above confirms it. Do
not use `$PRIMARY_WORKTREE/.venv/bin/friday` or any `friday` console script that
resolves outside `$ACCEPTANCE_CHECKOUT/src`. If using a venv, use a dedicated
acceptance venv installed editable from `$ACCEPTANCE_CHECKOUT`; do not reuse the primary
worktree environment. If you created a dedicated venv, replace every `python` below with
`"$ACCEPTANCE_CHECKOUT/.venv/bin/python"`; do not use the primary worktree's `.venv`.

Start exactly one interactive session:

```bash
python main.py
```

Keep the process open. Use one session for preview → re-preview → edit → approve →
execute → cancel. Do not open a second FRIDAY process for continuity. Run Steps 1–9 in
this session. Exact workflow phrases:

```text
Open Calculator and move it to the left.
Preview this workflow
Remove the second step
cancel this workflow
```

For approval/execution, create a fresh plan, then approve in the same session. Text
approval is `yes`; voice approval must include the shown code. Replay and cross-session
attempts must be rejected.

Expected: `PENDING` preview with no mutation; alias re-show keeps the same token; edit
invalidates the old token; cancel executes no actions; approval executes once and reports
verified/simulated step results; replay is rejected.

---

## 6. Safety requirements

- No physical restart, shutdown, force-quit of essential processes, networking
  disconnect, protected-directory access, or destructive operation during this dry run.
- No automated physical acceptance. The agent runs synthetic/mocked/offline checks only.
- All native physical mutations are operator-controlled and explicitly confirmed.
- Preserve Hannah as the exclusive production voice, English-only release policy,
  offline text-only operation, zero-cost provider restrictions, and Apple M1 8 GB
  optimization. Do not introduce another production voice or paid/offline-breaking path.
- Never publish private paths, credentials, memory, audio, transcripts, or user data.
  This runbook uses synthetic fixtures and does not access real protected directories;
  protected-path checks are synthetic only.
- Do not use the stale primary-worktree launcher for acceptance. Verify the imported
  `friday` path.
- If permissions, state, or restoration cannot be verified, stop and report; do not
  claim success.

---

## 7. Defect and correction record

**Finding:** the mandatory DR sequence uses `Preview this workflow`, but the production
follow-up grammar recognized only `show me the plan again`, `show the plan`, and
`show plan`. Sending the documented phrase cancelled the pending plan instead of
re-showing it. Reproduced synthetically with the production cognitive path: the first
plan remained `PENDING`, then `Preview this workflow` returned
“I've cancelled the previous plan. No actions were performed.” and cleared the pending
token. The supported alias still worked from a fresh plan.

**Correction (narrow):** add `preview this workflow` to the `WorkflowEngine.followup`
re-show set and add a production-cognitive-path regression test that asserts the same
token remains pending, execution is single-use, and replay is rejected. No unrelated
feature expansion.

**Verification:** new regression plus full `tests/test_workflows.py` pass (49/49);
Ruff/compile clean. Full branch suite and the 10 hosted checks are recorded in the
associated PR/issue. The physical drill remains pending until the correction is merged
and the operator re-runs Steps 6–8. The previously demonstrated 11 physical window
capabilities remain accepted evidence; this correction adds no new physical tests and
marks none passed.

---

## 8. Publication and hosted checks

- Dedicated issue: Phase 5 mandatory acceptance dry run, defect, and operator runbook.
- Dedicated branch: `fix/phase5-preview-workflow-alias`.
- Dedicated PR: correction + regression + this runbook + roadmap status entry.
- Do not merge without explicit operator approval and without bypassing branch protections.
- After push, verify all 10 hosted checks on the exact final PR head SHA. If any check
  fails, fix forward in the same branch and re-verify; do not merge around a failure.
- The PR/issue body records the exact head SHA, the 10 check names/results, and the
  final SHA. This runbook is versioned before that link is known, so the link is
  maintained in the issue/PR body rather than editing the merged doc after the fact.
- After an approved merge, verify issue closure, `main` SHA, and all post-merge checks.

---

## 9. Sign-off checklist

- [ ] Baseline `3a04d216...` and clean worktree verified.
- [ ] Launcher/source path verified; stale primary-worktree launcher avoided.
- [ ] Pre-flight physical snapshot recorded.
- [ ] Steps 1–9 executed or explicitly marked PENDING with reason.
- [ ] All synthetic/offline results recorded separately from physical results.
- [ ] Memory API/units verified: M1 tracemalloc KiB vs M3 `ru_maxrss` process RSS; 5-run ranges recorded; no fabricated single value.
- [ ] Step 5 uses a unique disposable fixture; protected-path checks are synthetic only; no private data accessed.
- [ ] Acceptance launcher preflight verifies `$ACCEPTANCE_CHECKOUT/src` and avoids the stale primary-worktree editable install.
- [ ] No physical test marked passed unless operator-verified.
- [ ] Correction merged only after explicit approval; 10/10 checks verified on final SHA.
- [ ] Roadmap and issue/PR links updated; Phase 5 closure decision recorded; Phase 6 not started.

## Strict automated window acceptance

The 39 original dry-run cases and the seven exact operator prompts execute a
real `CognitiveCore.process_turn` through routing, the action registry, native
result parsing, geometry verification, and response formatting. The native
adapter supplies separate desktop, fullscreen, and Split View fixtures. The
last two can present the same fullscreen flag to System Events. The simulated
Calculator retains a fixed size, and the minimum-size fixtures can move while
rejecting the requested size. The already-positioned fixtures start at the
requested bounds.

The scorer compares independent expectations with the routed action, native
identity and status, requested bounds, geometry readback, verification flags,
and final response. The report counts write attempts separately from simulated
geometry changes. Preview must produce neither. Each negative control starts
from a passing real conversation result, changes a designated field, and
requires the scorer to return FAIL for that field.

The automated tests run as part of the isolated regression suite. The optional
`FRIDAY_PHASE5_OPERATOR_REPORT` and `FRIDAY_PHASE5_MATRIX_REPORT` variables
enable a JSON report and an append-only JSON Lines report respectively. The
original checked-in `tests/operator_dry_run_results.json` is historical output
from the former scorer and is superseded by newly generated results.

The legacy matrix contains 205 simulated cases, 10 native read-only entries, and
7 operator-supervised entries. Its inventory assertion is the 206th automated
check. The legacy executors have their own assertions and in some categories
exercise shared fixture paths. The report leaves conversational response and
mutation count empty where those executors do not capture them. The 10 native
entries remain UNVERIFIED in the isolated run. The seven exact prompts provide
simulated conversational evidence while their physical counterparts remain
PENDING_OPERATOR.
