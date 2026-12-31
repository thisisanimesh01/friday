# Phase 7 M1 — Intelligent Goal Decomposition and Safe Autonomous Planning

This document records the revised-roadmap Phase 7 M1 milestone
("Intelligent Goal Decomposition and Safe Autonomous Planning"). It is
distinct from the historical Phase 7 visual-intelligence milestones
recorded in ROADMAP.md.

## Scope

Phase 7 M1 implements planning, not unrestricted autonomous execution:

- Complex user objectives are decomposed into bounded sequences of
  existing registered actions.
- Plans are validated, dependency-aware, risk-classified and
  authorization-bound.
- The planning stage never executes system mutations.
- Execution is possible only after a single-use, digest-bound approval.
- Conversational commands manage plans without cross-session leakage.
- Offline/private operation remains local-only; network-dependent
  actions are rejected during planning.

## Architecture (reused components)

- `src/friday/macos/registry.py` — `ActionRegistry`, `ActionDefinition`,
  `RiskTier` and the confirmation policy.
- `src/friday/macos/workflows.py` — `WorkflowEngine` approval pattern
  (single-use, digest-bound approval; plan review expiry).
- `src/friday/security/privacy_guard.py` — protected-location checks.
- `src/friday/cognition/contracts.py` — session identity conventions.

## New module: `src/friday/planning/`

- `models.py` — typed structures: `PlannedGoal`, `PlanStep`,
  `RiskClassification`; validation of objective, session, steps,
  dependencies, risk tiers, time budget, nesting depth, constraints,
  unsupported capabilities and protected locations.
- `decompose.py` — deterministic decomposition rules mapping natural
  language objectives to existing registered actions. Missing
  parameters and unmatched objectives are reported, never guessed.
- `engine.py` — `PlanningEngine`: plan creation, session-scoped plan
  storage, conversational commands (create/show/explain/remove/replace/
  why-approval-required/cancel), single-use digest-bound approval,
  execution gating, and dependency-aware execution (a failed
  prerequisite blocks dependents).

## Validation invariants

- Step ids are unique and match `[a-z][a-z0-9_]{0,23}`.
- Dependencies must reference earlier steps (ordering and cycle
  prevention).
- Plan length is bounded (1..8), step timeout bounded (0, 10]s, total
  time budget bounded (<= 30s), nesting depth bounded (<= 2).
- Unknown actions, network-dependent actions (offline only),
  protected locations and contradictory constraints are rejected.
- Risk classification is derived from the registry `RiskTier`,
  `requires_confirmation`, and `requires_network`.
- Editing a plan changes its digest; the previous approval no longer
  applies.

## Acceptance inventory

- `tests/phase7_m1_planning_cases.json` — 151 planning contracts
  (goal decomposition 30, dependency validation 25, plan safety and
  risk classification 31, session and approval integrity 25,
  conversational editing and clarification 20, offline/provider/privacy
  restrictions 20).
- `tests/test_phase7_m1_planning_contracts.py` — strict inventory
  loader and evaluator.
- `tests/test_phase7_m1_planning_negative_controls.py` — 27 negative
  controls (cyclic dependencies, unknown actions, fabricated
  capabilities, incorrect risk classification, unauthorized
  mutation, cross-session plan reuse, approval replay, changed plan
  after approval, protected-path operations, unsupported cloud
  dispatch, false success, malformed plans, and more).

## Benchmark

`benchmarks/phase7_m1_planning_benchmark.py` measures planning latency
(p50/p95/p99/max), peak traced memory, and peak process RSS for
synthetic (stub registry) and native (production registry) runs. Zero
action dispatches occur during planning.

## Known limitations

- Decomposition supports the authored rule patterns; unmatched or
  ambiguous objectives require clarification and are rejected.
- Execution is only reachable through explicit approval; the
  automated suites use a stub registry and never perform physical
  mutations.

## GitHub and merge record

- Tracking issue: #463 (closed by PR #464).
- Pull request: #464 (merged).
- Merge commit (PR #464): `4d0326b21d248e3f80116125ce564ac24e27e433`.
- Final origin/main head: `10ef401` (docs follow-up merge of PR #466).
- Baseline (verified): `ddce0f2b2f2aed3c60bb8d34746f78ae89023fc1`.
- Post-merge CI: all 10 hosted checks passed on the exact final head
  (Ruff Lint, Python Syntax, Pytest, Static Security, Dependency
  Vulnerability Audit, Secret and Artifact Detection, Privacy and
  Isolation, Voice Intelligence and Memory, CLI and Platform ubuntu,
  CLI and Platform macOS).
