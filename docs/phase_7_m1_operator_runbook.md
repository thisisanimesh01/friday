# Phase 7 M1 Operator Acceptance Runbook

## Purpose

Operator runbook for Phase 7 M1 (revised roadmap):
Intelligent Goal Decomposition and Safe Autonomous Planning.

## Prerequisites

- macOS with the FRIDAY virtual environment installed.
- Python 3.10+ with pytest, ruff, and bandit available.
- The isolated worktree `~/Desktop/project/friday-autonomous-planning`
  with branch `intelligence/autonomous-goal-planning`.

## Automated acceptance (no physical mutation)

Run from the worktree root:

```bash
python -m pytest tests/test_phase7_m1_planning_contracts.py tests/test_phase7_m1_planning_negative_controls.py -q
python -m compileall -q src/friday/planning tests/test_phase7_m1_planning_contracts.py tests/test_phase7_m1_planning_negative_controls.py
ruff check src/friday/planning tests/test_phase7_m1_planning_contracts.py tests/test_phase7_m1_planning_negative_controls.py benchmarks/phase7_m1_planning_benchmark.py
bandit -r src/friday/planning -q
python benchmarks/phase7_m1_planning_benchmark.py
```

Expected results:

- 151 planning contract scenarios pass (152 collected with the inventory
  count check).
- 27 negative controls pass.
- Compileall succeeds.
- Ruff reports no new findings for the changed files.
- Bandit reports no issues in the planning package.
- Benchmark reports p50/p95/p99/max latency, peak traced memory, and
  peak process RSS for synthetic and native runs, with zero action
  dispatches during planning.

## Conversational commands (deterministic)

With a session active:

- `create a plan for this task <objective>` — decompose and store a plan.
- `show my current plan` — show the session's current plan.
- `explain the second step` — explain step N.
- `remove the second step` — edit the plan (dependency-invalid edits
  are rejected).
- `replace the second step with <action>` — replace a step.
- `why is approval required?` — explain the approval requirement.
- `cancel this plan` — cancel the session's current plan.

Cross-session access is denied: a plan token is only visible in its
own session.

## Safety gates for the operator

- Planning is mutation-free: no registry dispatch, no network call,
  no provider call.
- Execution requires a prior single-use approval; the approval digest
  must still match the current plan digest.
- Editing a plan invalidates the previous approval.
- Network-dependent actions are rejected during offline planning.
- Protected paths (for example `~/.ssh`) are rejected in step args.

## Phase 7 M2 — Execution and Recovery

### Automated acceptance (no physical mutation)

Run from the worktree root:

```bash
python -m pytest tests/test_phase7_m2_batch_b.py -q
python -m compileall -q src/friday/planning tests/test_phase7_m2_batch_b.py
ruff check src/friday/planning tests/test_phase7_m2_batch_b.py
```

Expected results:

- All execution contracts (planning, approval, execution, progress,
  cancellation, results) pass.
- All negative controls (replay, cross-session, stale approval, policy
  bypass, duplicate dispatch, false success, protected path) pass.
- Compileall and ruff succeed.

### Execution guarantees

- Bounded deadlines: the plan time budget (30s) and per-step timeouts block
  steps that would exceed them; a timed-out step is reported uncertain, not
  success.
- Dependency-aware dispatch: a step only runs after its prerequisites report
  `VERIFIED_SUCCESS`; a failed or uncertain prerequisite blocks dependents.
- Cancellation: `cancel this plan` transitions a running plan to
  `CANCEL_REQUESTED`; no new steps are dispatched, an admitted step may still
  finish, and completed verified operations are preserved.
- Single-use execution: approval and execution are each consumed once; a
  changed plan invalidates the prior approval (digest mismatch).
- No automatic retry: uncertain mutations are never repeated; retry is
  permitted only for known-failed or uncertain outcomes and requires explicit
  re-authorization.
- Privacy-safe receipts: execution receipts record only action identity, step
  status and bounded metadata; no private paths, credentials or raw output are
  retained.
