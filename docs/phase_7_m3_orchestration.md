# Phase 7 M3 — Intelligent Agent Orchestration

This document records the Phase 7 M3 milestone
("Intelligent Agent Orchestration"). It reuses the existing
PlanningEngine, WorkflowEngine, CognitiveCore and ActionRegistry and adds a
thin Orchestrator coordination layer; no unnecessary abstractions are
introduced.

Branch: `intelligence/agent-orchestration`
New module: `src/friday/orchestration/`

## Scope

- Context-aware coordination of multiple actions and workflows through a
  single orchestration entry point.
- Dependency-aware execution with bounded task decomposition (step, depth and
  time budgets inherited from PlanningEngine).
- Intelligent clarification (`NEEDS_CLARIFICATION`), progress reporting and
  follow-ups.
- Safe recovery and replanning after failures, with fresh approval when
  required; uncertain mutations are never automatically retried.
- Accurate partial-success and completion reporting.
- Cooperative cancellation and resource limits (bounded deadlines).

M2 gap closures:
- Action-specific postcondition verification instead of trusting generic
  `verified=True` (PlanningEngine `_execute_step` now also checks the action's
  own reported outcome).
- Verified recovery and idempotent-retry safety: only idempotent read-only
  steps are offered for replanning, and only after a fresh approval.
- Atomic duplicate prevention across concurrent plans (claimed planning tokens
  plus an active-execution guard per session).
- Bounded execution deadlines and current-policy revalidation before each
  step.

## Reused components

- `src/friday/planning/engine.py` — `PlanningEngine`: plan creation, digest-
  bound single-use approval, dependency-aware execution, cancellation and
  receipts.
- `src/friday/planning/models.py` — `PlannedGoal`, `PlanStep`,
  `ExecutionState`, `validate_plan`.
- `src/friday/macos/registry.py` — `ActionRegistry`, `ActionDefinition`,
  `RiskTier`, confirmation policy and duplicate-execution prevention.
- `src/friday/macos/workflows.py` — `WorkflowEngine` review/approval pattern.
- `src/friday/cognition/core.py` — `CognitiveCore` production text/voice
  entry point.

## Orchestrator API

`Orchestrator(registry, planner, workflows)` wraps the production components
and preserves session isolation (`session_key`) and authorization boundaries:

- `orchestrate(objective, *, session_key, params, confirm)` — decomposes into
  a bounded plan (or returns `NEEDS_CLARIFICATION`); claims the plan token for
  atomic duplicate prevention; when `confirm`, digest-bound approves then
  executes.
- `approve_plan(session_key, *, expected_digest)` — digest-bound, single-use
  approval delegated to PlanningEngine.
- `execute_plan(session_key, *, confirm)` — executes with deadlines,
  policy revalidation, postcondition verification, cooperative cancellation
  and partial/completion reporting.
- `progress(session_key)` — live execution progress and step receipts.
- `followup(session_key, *, instruction)` — recovery/replanning after failure;
  fresh approval required; uncertain mutations not retried.
- `cancel(session_key)` — cooperative cancellation.
- `clarify(session_key)` — returns any pending clarification.

## Verification

- New acceptance contracts: `tests/test_phase7_m3_orchestration.py` (17 tests).
- Benchmark: `benchmarks/phase7_m3_orchestration_benchmark.py` (latency,
  memory, correctness, safety).
- Existing Phase 7 M1/M2 contracts preserved: 263 planning/orchestration
  tests pass; ruff `tests/` clean; compileall clean.
- No real macOS mutation or network call is made in tests or benchmarks.

## Guardrails preserved

- English-only production output; Hannah-exclusive speech.
- Free-tier quotas; offline/private behavior is local-only and fails closed.
- Protected paths remain permanently denied.
- No paid inference, credential access, `.env` access or automated physical
  macOS mutations in automated tests.
