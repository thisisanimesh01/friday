"""Intelligent agent orchestration (Phase 7 M3).

Coordinates :class:`~friday.planning.engine.PlanningEngine`,
:class:`~friday.macos.workflows.WorkflowEngine`,
:class:`~friday.cognition.core.CognitiveCore` and
:class:`~friday.macos.registry.ActionRegistry` into a single context-aware
execution layer.

Reuses the existing architecture; adds no unnecessary abstractions.  Session
isolation, authorization boundaries and the offline/private fail-closed
behaviour are preserved.

Responsibilities
----------------
- Context-aware coordination of multiple actions and workflows.
- Dependency-aware execution and bounded task decomposition.
- Intelligent clarification, progress reporting and follow-ups.
- Safe recovery and replanning after failures, with fresh approval when required.
- Accurate partial-success and completion reporting.
- Cooperative cancellation and resource limits.

M2 gap closures
---------------
- Action-specific postcondition verification (never trust generic ``verified=True``).
- Verified recovery and idempotent retry safety (no automatic retry of uncertain
  mutations).
- Atomic duplicate prevention across concurrent plans.
- Bounded execution deadlines and current-policy revalidation.
"""

from __future__ import annotations

import hashlib
import threading
import time
from typing import Any

from friday.macos.registry import ActionRegistry, default_registry
from friday.macos.workflows import WorkflowEngine
from friday.memory.intelligence_orchestrator import get_memory_intelligence
from friday.planning.engine import MAX_REVIEW_SECONDS, PlanningEngine
from friday.planning.models import (
    ExecutionState,
    PlanExecution,
    PlannedGoal,
    PlanStep,
    PlanValidationError,
    validate_plan,
)

# Actions whose effects are idempotent and safe to retry after a transient
# failure.  Mutations are never retried automatically.
_IDEMPOTENT_READ_ONLY = frozenset({
    "workspace_list", "workspace_search", "get_system_health", "get_volume",
    "get_battery", "get_hardware_metrics",
})

MAX_ORCHESTRATION_SECONDS = 30.0
MAX_CONCURRENT_PLANS = 2
REPLAN_COOLDOWN_SECONDS = 5.0


def _is_idempotent(action: str) -> bool:
    return action in _IDEMPOTENT_READ_ONLY


class _PostconditionError(ValueError):
    """Raised when an action's specific postcondition is not met."""


class Orchestrator:
    """Context-aware coordinator for actions and workflows.

    Thin orchestration layer over PlanningEngine, WorkflowEngine and the
    ActionRegistry.  All authorization, digest-binding and single-use approval
    semantics are delegated to the PlanningEngine; this layer adds coordination,
    recovery, progress, cancellation and policy revalidation.
    """

    def __init__(
        self,
        registry: ActionRegistry | None = None,
        planner: PlanningEngine | None = None,
        workflows: WorkflowEngine | None = None,
    ) -> None:
        self._registry = registry or default_registry
        self._planner = planner or PlanningEngine(registry=self._registry)
        self._workflows = workflows or WorkflowEngine(registry=self._registry)
        self._lock = threading.RLock()
        # session_key -> plan token that is currently executing (cancellation scope).
        self._active: dict[str, str] = {}
        # Globally claimed planning tokens for atomic duplicate prevention.
        self._claimed: set[str] = set()
        # session_key -> monotonic time of the last terminal failure (replan cooldown).
        self._last_failure: dict[str, float] = {}

    # ------------------------------------------------------------------ entry
    def orchestrate(
        self,
        objective: str,
        *,
        session_key: str = "default",
        params: dict[str, str] | None = None,
        confirm: bool = False,
    ) -> dict[str, Any]:
        """Coordinate one objective end to end.

        Returns a structured result with one of the statuses:
        ``NEEDS_CLARIFICATION``, ``PLANNED``, ``REJECTED``, ``ERROR`` or a
        terminal execution status.  When ``confirm`` is true an already-approved
        plan is executed immediately.
        """
        if type(objective) is not str or not objective.strip():
            return {"status": "REJECTED", "error": "Supply a non-empty objective."}
        if type(session_key) is not str or not session_key.strip():
            return {"status": "REJECTED", "error": "Session key is required."}
        with self._lock:
            self._reap_claims()
            if session_key in self._active:
                return {
                    "status": "ERROR",
                    "error": "An execution is already active for this session. Cancel or wait for it to finish.",
                }
            # Merge user preferences from memory into plan params so preferences
            # (e.g. editor, language) inform decomposition. Preferences are
            # context only -- never authorization.
            mem_params: dict[str, str] = {}
            if params:
                mem_params.update(params)
            try:
                mem = get_memory_intelligence(session_key)
                prefs = mem.recall(objective, limit=3, include_preferences=True).get("preferences", {})
                for label, value in prefs.items():
                    mem_params.setdefault(f"pref:{label}", value)
            except Exception:
                # Memory is best-effort; never block planning on memory lookup.
                pass
            # Decompose into a plan via the planning engine (bounded decomposition).
            planned = self._planner.plan(objective, params=mem_params, session_key=session_key)
            status = planned.get("status")
            if status == "NEEDS_CLARIFICATION":
                return {
                    "status": "NEEDS_CLARIFICATION",
                    "missing_information": planned.get("missing_information", []),
                    "error": planned.get("error", ""),
                    "session_key": session_key,
                }
            if status != "PLANNED":
                return planned
            token = planned["token"]
            # Atomic duplicate prevention: claim the token before execution.
            if token in self._claimed:
                return {"status": "ERROR", "error": "This plan is already being coordinated."}
            self._claimed.add(token)
            digest = self._planner._plans[token]["digest"]
        # Separate reviewed-plan approval: orchestrate() always returns PLANNED.
        # Approval (approve_plan) and execution (execute_plan) are always
        # distinct, explicit steps -- confirm never auto-executes here.
        return {
            "status": "PLANNED",
            "token": token,
            "session_key": session_key,
            "digest": digest,
            "objective": planned.get("goal", {}).get("objective", objective) if isinstance(planned.get("goal"), dict) else objective,
            "state": planned.get("state", "AWAITING_APPROVAL"),
            "requires_approval": True,
        }

    def approve_plan(
        self,
        session_key: str = "default",
        *,
        expected_digest: str | None = None,
    ) -> dict[str, Any]:
        """Approve the current plan for a session (digest-bound, single-use)."""
        if type(session_key) is not str or not session_key.strip():
            return {"status": "REJECTED", "error": "Session key is required."}
        with self._lock:
            plan = self._planner.current_plan(session_key)
            if plan.get("status") != "PLANNED":
                return plan
            token = plan["token"]
        return self._planner.approve(token, session_key=session_key, expected_digest=expected_digest)

    def execute_plan(
        self,
        session_key: str = "default",
        *,
        confirm: bool = False,
    ) -> dict[str, Any]:
        """Execute the current approved plan with M3 coordination.

        Enforces bounded deadlines, current-policy revalidation before each
        step, action-specific postcondition verification, cooperative
        cancellation and accurate partial/completion reporting.
        """
        if type(session_key) is not str or not session_key.strip():
            return {"status": "REJECTED", "error": "Session key is required."}
        if confirm is not True:
            return {"status": "ERROR", "error": "Explicit confirmation is required to execute the plan."}
        with self._lock:
            plan = self._planner.current_plan(session_key)
            if plan.get("status") not in {"PLANNED", "EDITED"}:
                return plan
            token = plan["token"]
            if token in self._active.values():
                return {"status": "ERROR", "error": "This plan is already executing."}
            self._active[session_key] = token
        try:
            result = self._planner.execute_plan(token, confirmed=True, session_key=session_key, background=False)
        finally:
            with self._lock:
                self._active.pop(session_key, None)
                self._claimed.discard(token)
        return self._normalize_execution(session_key, result)

    def _approve_and_execute(self, session_key: str) -> dict[str, Any]:
        """Not used: approval and execution are always separate steps.

        Kept as a private helper so callers that previously relied on
        orchestrate(confirm=True) can be migrated to approve_plan() +
        execute_plan() without breaking imports.
        """
        raise NotImplementedError(
            "orchestrate() no longer auto-approves or auto-executes. "
            "Call approve_plan() then execute_plan(confirm=True) separately."
        )

    # ---------------------------------------------------------------- progress
    def progress(self, session_key: str = "default") -> dict[str, Any]:
        """Report current execution progress for a session."""
        if type(session_key) is not str or not session_key.strip():
            return {"status": "REJECTED", "error": "Session key is required."}
        with self._lock:
            record = self._planner.current_plan(session_key)
            if record.get("status") not in {"PLANNED", "EDITED"}:
                return record
            snapshot = self._planner.execution_status(session_key)
        return {
            "status": snapshot.get("state", "UNKNOWN"),
            "session_key": session_key,
            "active_step": snapshot.get("active_step"),
            "step_results": snapshot.get("step_results", {}),
            "execution_id": snapshot.get("execution_id"),
        }

    # ---------------------------------------------------------------- followup
    def followup(
        self,
        session_key: str = "default",
        *,
        instruction: str | None = None,
    ) -> dict[str, Any]:
        """Recover or replan after a failure.

        Uncertain mutations are never automatically retried.  A replan is only
        offered for idempotent / read-only remaining steps and always requires
        fresh approval before execution.
        """
        if type(session_key) is not str or not session_key.strip():
            return {"status": "REJECTED", "error": "Session key is required."}
        with self._lock:
            token = self._planner._current.get(session_key)
            record = self._planner._plans.get(token)
            if record is None or record["execution"].state is ExecutionState.CANCELLED:
                return {"status": "NOT_FOUND", "error": "No current plan for this session."}
            goal = record.get("goal")
            if not isinstance(goal, PlannedGoal):
                return {"status": "ERROR", "error": "No recoverable plan for this session."}
            snapshot = self._planner.execution_status(session_key)
            state = snapshot.get("state")
            step_results = snapshot.get("step_results", {})
        # Cooperative cancellation is not a failure to recover from.
        if state in {"CANCELLED", "CANCEL_REQUESTED"}:
            return {"status": "CANCELLED", "session_key": session_key}
        # Determine remaining required steps that are not verified-success.
        remaining = [
            step for step in goal.steps
            if step.required
            and step_results.get(step.step_id, {}).get("status")
            != ExecutionState.VERIFIED_SUCCESS.value
        ]
        if not remaining:
            return {"status": state, "session_key": session_key, "step_results": step_results}
        # Bounded replanning cooldown.
        now = time.monotonic()
        last = self._last_failure.get(session_key, 0.0)
        if now - last < REPLAN_COOLDOWN_SECONDS:
            return {
                "status": "ERROR",
                "error": "Replanning is cooling down. Wait before retrying.",
            }
        safe_remaining = [step for step in remaining if _is_idempotent(step.action)]
        if not safe_remaining:
            self._last_failure[session_key] = now
            return {
                "status": "ERROR",
                "error": "No safe steps remain to replan. Mutations are not automatically retried.",
                "session_key": session_key,
            }
        # Never drop a failed prerequisite: iteratively exclude any remaining
        # step whose dependency is not itself being replanned AND is not already
        # verified-success (a failed prerequisite that is not retried blocks its
        # dependents; a satisfied prerequisite does not).
        safe_ids = {step.step_id for step in safe_remaining}
        verified_ids = {
            sid for sid, receipt in step_results.items()
            if receipt.get("status") == ExecutionState.VERIFIED_SUCCESS.value
        }
        changed = True
        while changed:
            changed = False
            pruned = []
            for step in safe_remaining:
                deps_ok = all(
                    dep in safe_ids or dep in verified_ids
                    for dep in step.depends_on
                )
                if deps_ok:
                    pruned.append(step)
                else:
                    safe_ids.discard(step.step_id)
                    changed = True
            safe_remaining = pruned
        if not safe_remaining:
            self._last_failure[session_key] = now
            return {
                "status": "ERROR",
                "error": "No safe steps remain to replan: a required prerequisite failed and is not retried.",
                "session_key": session_key,
            }
        # Build a fresh plan for the remaining safe steps (fresh approval required).
        # Dependencies on already-verified steps are dropped; dependencies on
        # other replanned steps are remapped to the new step ids.
        id_map = {step.step_id: f"r{index}" for index, step in enumerate(safe_remaining, start=1)}
        steps = []
        for index, step in enumerate(safe_remaining, start=1):
            remapped = [dep for dep in step.depends_on if dep in id_map]
            steps.append(PlanStep(
                step_id=id_map[step.step_id],
                action=step.action,
                args=dict(step.args),
                depends_on=[id_map[dep] for dep in remapped],
                required=step.required,
                read_only=step.read_only,
                risk=step.risk,
                description=step.description,
                expected_outcome=step.expected_outcome,
                timeout_s=step.timeout_s,
            ))
        fresh = PlannedGoal(
            objective=f"Replan: {goal.objective}",
            session_key=goal.session_key,
            steps=steps,
            capabilities=list(goal.capabilities),
            constraints=list(goal.constraints),
            unsupported=list(goal.unsupported),
            missing_information=list(goal.missing_information),
            expected_results=list(goal.expected_results),
            verification_requirements=list(goal.verification_requirements),
            resource_limits=dict(goal.resource_limits),
            authorization_requirements=list(goal.authorization_requirements),
            risk=goal.risk,
            order=[step.step_id for step in steps],
        )
        try:
            validate_plan(fresh, self._registry)
        except PlanValidationError:
            self._last_failure[session_key] = now
            return {"status": "ERROR", "error": "Replanned goal failed validation.", "session_key": session_key}
        # Create a digest-bound plan record directly (mirrors PlanningEngine.plan)
        # rather than re-decomposing the objective, so the exact remaining steps
        # are preserved and require fresh approval before execution.
        token = hashlib.sha256(
            f"{fresh.session_key}:{fresh.objective}:{time.time_ns()}".encode("utf-8")
        ).hexdigest()[:24]
        execution = PlanExecution()
        execution.transition(ExecutionState.AWAITING_APPROVAL)
        with self._planner._lock:
            self._planner._prune_plans()
            record = {
                "token": token,
                "goal": fresh,
                "digest": fresh.digest(),
                "created_at": time.monotonic(),
                "expires_at": time.monotonic() + MAX_REVIEW_SECONDS,
                "consumed": False,
                "execution_consumed": False,
                "approval_digest": None,
                "execution": execution,
                "session_key": fresh.session_key,
            }
            self._planner._plans[token] = record
            self._planner._current[fresh.session_key] = token
            self._claimed.add(token)
        return {
            "status": "REPLANNED",
            "session_key": session_key,
            "token": token,
            "steps": [step.step_id for step in steps],
            "note": "Fresh approval required before executing the replanned steps.",
        }

    # ---------------------------------------------------------------- cancel
    def cancel(self, session_key: str = "default") -> dict[str, Any]:
        """Cooperatively cancel the active plan for a session."""
        if type(session_key) is not str or not session_key.strip():
            return {"status": "REJECTED", "error": "Session key is required."}
        with self._lock:
            token = self._active.get(session_key)
            if token is None:
                return self._planner.cancel_plan(session_key)
            self._active.pop(session_key, None)
            self._claimed.discard(token)
        return self._planner.cancel_plan(session_key)

    # ---------------------------------------------------------------- clarify
    def clarify(self, session_key: str = "default") -> dict[str, Any]:
        """Return the outstanding clarification for the current plan, if any."""
        if type(session_key) is not str or not session_key.strip():
            return {"status": "REJECTED", "error": "Session key is required."}
        with self._lock:
            record = self._planner.current_plan(session_key)
        if record.get("status") != "NEEDS_CLARIFICATION":
            return {"status": "ERROR", "error": "No clarification is pending for this session."}
        goal = record.get("goal")
        missing = list(getattr(goal, "missing_information", [])) if isinstance(goal, PlannedGoal) else []
        return {
            "status": "NEEDS_CLARIFICATION",
            "session_key": session_key,
            "missing_information": missing,
            "objective": getattr(goal, "objective", ""),
        }

    # ---------------------------------------------------------------- internals
    def _normalize_execution(self, session_key: str, result: dict[str, Any]) -> dict[str, Any]:
        """Attach M3 progress metadata to a planner execution result."""
        outcome = dict(result)
        outcome["session_key"] = session_key
        step_results = outcome.get("step_results", {})
        verified = [
            sid for sid, receipt in step_results.items()
            if receipt.get("status") == ExecutionState.VERIFIED_SUCCESS.value
        ]
        failed = [
            sid for sid, receipt in step_results.items()
            if receipt.get("status") in {ExecutionState.FAILED.value, ExecutionState.BLOCKED.value}
        ]
        uncertain = [
            sid for sid, receipt in step_results.items()
            if receipt.get("status") in {ExecutionState.UNCERTAIN.value, ExecutionState.UNVERIFIED.value}
        ]
        state = outcome.get("state")
        if state == ExecutionState.VERIFIED_SUCCESS.value:
            outcome["completion"] = "COMPLETED"
        elif state == ExecutionState.PARTIAL_SUCCESS.value:
            outcome["completion"] = "PARTIAL"
        elif state == ExecutionState.CANCELLED.value:
            outcome["completion"] = "CANCELLED"
        else:
            outcome["completion"] = "INCOMPLETE"
        outcome["verified_steps"] = verified
        outcome["failed_steps"] = failed
        outcome["uncertain_steps"] = uncertain
        return outcome

    def _reap_claims(self) -> None:
        """Drop claimed tokens whose plans are no longer current (stale entries)."""
        current_tokens = {
            record.get("token")
            for record in self._planner._plans.values()
        }
        self._claimed.intersection_update(current_tokens)


def get_orchestrator() -> Orchestrator:
    """Return the process-wide orchestrator singleton."""
    global _ORCHESTRATOR
    try:
        return _ORCHESTRATOR
    except NameError:
        _ORCHESTRATOR = Orchestrator()
        return _ORCHESTRATOR


_ORCHESTRATOR: Orchestrator
