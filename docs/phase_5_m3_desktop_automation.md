# Phase 5 M3 - Intelligent Desktop Automation

## Architecture

M3 uses the existing `CognitiveCore`, macOS intent router, `WorkflowEngine`,
and `ActionRegistry`. Model output is only a proposal source; it has no
permission or execution authority.

The production path is:

1. `CognitiveCore.process_turn` recognizes the active workflow session.
2. `route_macos_intent` / `route_workflow_intent` emits only allowlisted
   declarative steps.
3. `WorkflowEngine.propose` canonicalizes, validates and previews the plan.
4. The operator explicitly confirms the exact single-use review.
5. `WorkflowEngine.execute_reviewed` revalidates identity and permissions.
6. `ActionRegistry.execute` dispatches each approved action.
7. Postconditions are interpreted into verified, simulated, failed,
   uncertain or skipped step states.

## Planning

Each step is bounded to a supported action, exact arguments, dependencies,
risk, target, confirmation requirement, timeout and failure behavior. Plans
are limited to five steps and thirty seconds. Cycles, missing dependencies,
unsupported actions, protected destinations, invalid argument types and
same-target conflicts are rejected before dispatch.

## Authorization Lifecycle

Preview never launches apps, writes files or changes settings. Approval is
bound to the canonical workflow arguments, dry-run mode, expiry and session.
Editing or replacing a plan invalidates its old review. Confirmation is
single-use and replayed, expired or cross-session confirmations fail closed.
No workflow-wide approval bypasses a per-action confirmation requirement.

## Execution and Recovery

The engine preserves verified and simulated completed receipts. A failed,
uncertain or timed-out step stops dependent work. Pending steps are skipped
or cancelled. Cancellation prevents pending dispatch; an already-dispatched
operation remains uncertain unless its postcondition is verified.

M3 does not automatically roll back completed reversible side effects.
Compensation is a separate future proposal requiring fresh state validation
and approval.

## Built-in and Custom Workflows

Built-ins cover coding, study, application arrangement, workspace organization,
system health reporting and reviewed setting changes. Custom workflows are
stored only as validated JSON in `~/Desktop/friday_workspace/workflows/`. Saving
does not authorize execution and stored definitions are revalidated before use.

## Native Automation Safety

AppleScript and Shortcuts remain subject to fixed templates, exact names,
TCC/Automation/Accessibility permissions and existing confirmation boundaries.
Unknown Shortcuts and arbitrary scripts are not workflow actions.

## Benchmark and Limitations

The synthetic benchmark executes 120 dry-run scenarios through the production
planner and engine. It covers simple reads and reviewed setting steps and
asserts plan correctness, exact step shape, dry-run outcomes and zero security
counter violations. It is synthetic only and does not measure physical macOS
performance.

## Roadmap

Phase 5 M3 is complete. Phase 5 DR remains operator-controlled and must be
prepared but not performed by automated development. Phase 6 is not started.
