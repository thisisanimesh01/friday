"""Safe planning engine: decompose, validate, review, edit and authorize.

The planning stage never executes system mutations.  Execution is only
possible after a single-use, digest-bound approval, following the same
pattern as WorkflowEngine.execute_reviewed.

Single-process limitation: all coordination in this engine (plan storage,
approval consumption, dispatch claiming and cancellation) uses
in-process threading locks only.  Cross-process execution authorization
is not implemented or verified.
"""

from __future__ import annotations

import hashlib
import re
import threading
import time
from copy import deepcopy
from typing import Any

from friday.planning.decompose import decompose
from friday.planning.models import (
    MAX_PLAN_SECONDS,
    MAX_PLAN_STEPS,
    PlannedGoal,
    PlanStep,
    PlanValidationError,
    RiskClassification,
    validate_plan,
)

MAX_PLANS = 20
MAX_REVIEW_SECONDS = 45.0

_STEP_ID_RE = re.compile(r"s[0-9]+")
_ORDINAL_RE = re.compile(r"(?:the )?(first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth)\b", re.I)
_ORDINAL_INDEX = {
    "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5,
    "sixth": 6, "seventh": 7, "eighth": 8, "ninth": 9, "tenth": 10,
}


def _step_from_dict(data: dict) -> PlanStep:
    """Build a PlanStep from a serialized step dict."""
    return PlanStep(
        step_id=data["step_id"],
        action=data["action"],
        args=dict(data.get("args", {})),
        depends_on=list(data.get("depends_on", [])),
        required=bool(data.get("required", True)),
        read_only=bool(data.get("read_only", False)),
        risk=data.get("risk", "READ_ONLY"),
        description=data.get("description", ""),
        expected_outcome=data.get("expected_outcome", ""),
        timeout_s=data.get("timeout_s", 10.0),
    )


class PlanningEngine:
    """Bounded, session-scoped planning with digest-bound single-use approval."""

    def __init__(self, registry: Any = None):
        self._registry = registry
        self._plans: dict[str, dict[str, Any]] = {}
        self._current: dict[str, str] = {}
        self._lock = threading.RLock()
        self._executing: set[str] = set()

    # ------------------------------------------------------------------ registry
    @property
    def registry(self):
        if self._registry is None:
            from friday.macos.registry import default_registry

            self._registry = default_registry
        return self._registry

    def action_names(self) -> set[str]:
        return set(self.registry.list_actions() and [entry["name"] if isinstance(entry, dict) else entry.name for entry in self.registry.list_actions()])

    # -------------------------------------------------------------------- plan
    def plan(self, objective: str, *, session_key: str | None = None, params: dict[str, str] | None = None) -> dict[str, Any]:
        """Decompose an objective into a validated plan for the session."""
        if type(objective) is not str or not objective.strip():
            return {"status": "REJECTED", "error": "Supply a non-empty objective."}
        if session_key is None:
            session_key = "default"
        if type(session_key) is not str or not session_key.strip():
            return {"status": "REJECTED", "error": "Session key is required."}
        try:
            resolved, missing = decompose(objective, params)
            if missing:
                return {
                    "status": "NEEDS_CLARIFICATION",
                    "missing_information": missing,
                    "error": f"Missing information: {', '.join(missing)}.",
                }
            steps = self._steps_from_resolution(resolved)
            goal = self._build_goal(objective, session_key, steps)
            validate_plan(goal, self.registry)
            token = hashlib.sha256(f"{session_key}:{objective}:{time.time_ns()}".encode("utf-8")).hexdigest()[:24]
            with self._lock:
                if len(self._plans) >= MAX_PLANS:
                    return {"status": "REJECTED", "error": "Too many plans are awaiting review."}
                self._current[session_key] = token
                record = {
                    "token": token,
                    "goal": goal,
                    "digest": goal.digest(),
                    "created_at": time.monotonic(),
                    "expires_at": time.monotonic() + MAX_REVIEW_SECONDS,
                    "consumed": False,
                    "execution_consumed": False,
                    "approval_digest": None,
                    "session_key": session_key,
                }
                self._plans[token] = record
            return {
                "status": "PLANNED",
                "token": token,
                "plan_id": token,
                "session_key": session_key,
                "goal": goal.to_dict(),
            }
        except PlanValidationError as exc:
            return {"status": "REJECTED", "error": str(exc)}
        except (ValueError, TypeError, KeyError) as exc:
            return {"status": "REJECTED", "error": f"Plan rejected: {exc}"}

    def _steps_from_resolution(self, resolved: list[tuple[str, dict[str, Any], list[str]]]) -> list[PlanStep]:
        steps: list[PlanStep] = []
        for index, (action, args, deps) in enumerate(resolved, start=1):
            definition = self.registry.get(action)
            if definition is None:
                raise PlanValidationError(f"Unknown action {action!r}.")
            if getattr(definition, "requires_network", False):
                raise PlanValidationError(f"Action {action!r} requires network; offline planning only.")
            tier = getattr(definition.risk, "value", None) or str(getattr(definition, "risk", "READ_ONLY"))
            steps.append(
                PlanStep(
                    step_id=f"s{index}",
                    action=action,
                    args=dict(args),
                    depends_on=list(deps),
                    required=True,
                    read_only=tier == "READ_ONLY",
                    risk=tier,
                    description=f"{action} for the requested objective",
                    expected_outcome="",
                    timeout_s=min(getattr(definition, "timeout_s", 5.0) or 5.0, 10.0),
                )
            )
        # Remap pseudo dependency ids (s1, s2, ...) to actual step ids.
        for step in steps:
            step.depends_on = [f"s{dep[1:]}" for dep in step.depends_on]
        return steps

    def _refresh_steps(self, steps: list[PlanStep]) -> RiskClassification:
        risk = RiskClassification()
        for step in steps:
            definition = self.registry.get(step.action)
            if definition is None:
                raise PlanValidationError(f"Unknown action {step.action!r}.")
            tier = getattr(definition.risk, "value", None) or str(getattr(definition, "risk", "READ_ONLY"))
            step.risk = tier
            step.read_only = tier == "READ_ONLY"
            step.timeout_s = min(getattr(definition, "timeout_s", 5.0) or 5.0, 10.0)
            if bool(getattr(definition, "requires_confirmation", False)) or tier in {"HIGH", "CRITICAL"}:
                risk.requires_confirmation = True
            if step.action not in risk.step_risks:
                risk.step_risks[step.action] = tier
        if risk.step_risks:
            from friday.planning.models import RISK_RANK

            risk.highest_risk = max(risk.step_risks.values(), key=lambda n: RISK_RANK.get(n, -1))
        return risk

    def _build_goal(
        self, objective: str, session_key: str, steps: list[PlanStep]
    ) -> PlannedGoal:
        capabilities: list[str] = []
        risk = self._refresh_steps(steps)
        for step in steps:
            definition = self.registry.get(step.action)
            for perm in sorted(getattr(definition, "required_permissions", None) or frozenset()):
                if perm not in capabilities:
                    capabilities.append(perm)
        return PlannedGoal(
            objective=objective,
            session_key=session_key,
            steps=steps,
            capabilities=capabilities,
            constraints=[],
            unsupported=[],
            missing_information=[],
            expected_results=[f"Objective: {objective}"],
            verification_requirements=[f"Step outcomes verified for: {', '.join(sorted({s.action for s in steps}))}"],
            resource_limits={"max_steps": MAX_PLAN_STEPS, "max_time_budget_seconds": MAX_PLAN_SECONDS},
            authorization_requirements=[],
            risk=risk,
            order=[step.step_id for step in steps],
        )

    # ---------------------------------------------------------------- accessors
    def current_plan(self, session_key: str = "default") -> dict[str, Any]:
        if type(session_key) is not str or not session_key.strip():
            return {"status": "DENIED", "error": "Session key is required."}
        with self._lock:
            token = self._current.get(session_key)
            if not token or token not in self._plans:
                return {"status": "NOT_FOUND", "error": "No current plan for this session."}
            return self.plan_summary(self._plans[token])

    def get_plan(self, token: str, session_key: str = "default") -> dict[str, Any]:
        with self._lock:
            record = self._plans.get(token)
            if record is None:
                return {"status": "NOT_FOUND", "error": "Unknown plan token."}
            if type(session_key) is not str or record["session_key"] != session_key:
                return {"status": "DENIED", "error": "Plan not found in this session."}
            return self.plan_summary(record)

    def plan_summary(self, record: dict[str, Any]) -> dict[str, Any]:
        goal: PlannedGoal = record["goal"]
        return {
            "status": "PLANNED",
            "token": record["token"],
            "session_key": record["session_key"],
            "objective": goal.objective,
            "steps": [step.to_dict() for step in goal.steps],
            "risk": goal.risk.to_dict(),
            "digest": record["digest"],
            "expires_in_seconds": max(0.0, record["expires_at"] - time.monotonic()),
            "requires_confirmation": goal.risk.requires_confirmation,
            "approval_required": True,
            "dependencies": {step.step_id: list(step.depends_on) for step in goal.steps},
        }

    # --------------------------------------------------------------- commands
    def handle_command(self, text: str, session_key: str = "default") -> dict[str, Any]:
        text = text.strip()
        lowered = text.lower()
        if lowered.startswith("create a plan") or lowered.startswith("make a plan"):
            objective = text.split("for this task", 1)[-1].strip() if "for this task" in text else text
            return self.plan(objective, session_key=session_key)
        if lowered.startswith("show my current plan"):
            return self.current_plan(session_key)
        if "explain" in lowered and "step" in lowered:
            index = self._parse_ordinal(text)
            if index is None:
                return {"status": "ERROR", "error": "Specify which step to explain (first, second, ...)."}
            return self.explain_step(session_key, index)
        if "remove" in lowered and "step" in lowered:
            index = self._parse_ordinal(text)
            if index is None:
                return {"status": "ERROR", "error": "Specify which step to remove (first, second, ...)."}
            return self.remove_step(session_key, index)
        if "replace" in lowered and "step" in lowered:
            index = self._parse_ordinal(text)
            if index is None:
                return {"status": "ERROR", "error": "Specify which step to replace (first, second, ...)."}
            rest = text.split("step", 1)[1].strip() if "step" in text else ""
            tokens = rest.split()
            action = ""
            args: dict[str, Any] = {}
            if "with" in tokens:
                tokens = tokens[tokens.index("with") + 1:]
            if tokens:
                action = tokens[0]
            for token in tokens[1:]:
                if "=" in token:
                    key, value = token.split("=", 1)
                    args[key] = value
            return self.replace_step(session_key, index, action=action, args=args)
        if "why is approval required" in lowered:
            plan = self.current_plan(session_key)
            if plan.get("status") != "PLANNED":
                return plan
            return {
                "status": "EXPLANATION",
                "requires_approval": True,
                "reason": "Plan steps bind to the registry risk/confirmation policy; any HIGH/CRITICAL or confirmation-required action requires explicit approval.",
                "digest": plan.get("digest"),
            }
        if "cancel" in lowered and "plan" in lowered:
            return self.cancel_plan(session_key)
        return {"status": "ERROR", "error": "Unknown plan command."}

    def _parse_ordinal(self, text: str) -> int | None:
        lowered = text.lower()
        for name, index in _ORDINAL_INDEX.items():
            if re.search(rf"\b{name}\b", lowered):
                return index
        match = re.search(r"step\s*(\d+)", lowered)
        if match:
            return int(match.group(1))
        return None

    # ------------------------------------------------------------- edit / explain
    def explain_step(self, session_key: str, index: int) -> dict[str, Any]:
        plan = self.current_plan(session_key)
        if plan.get("status") != "PLANNED":
            return plan
        steps = plan.get("steps", [])
        if index < 1 or index > len(steps):
            return {"status": "ERROR", "error": f"Step {index} does not exist (plan has {len(steps)} steps)."}
        step = steps[index - 1]
        return {
            "status": "EXPLAINED",
            "step_index": index,
            "step_id": step.get("step_id"),
            "action": step.get("action"),
            "args": step.get("args", {}),
            "depends_on": step.get("depends_on", []),
            "risk": step.get("risk"),
            "read_only": step.get("read_only", False),
            "description": step.get("description"),
        }

    def remove_step(self, session_key: str, index: int) -> dict[str, Any]:
        plan = self.current_plan(session_key)
        if plan.get("status") != "PLANNED":
            return plan
        steps = plan.get("steps", [])
        if index < 1 or index > len(steps):
            return {"status": "ERROR", "error": f"Step {index} does not exist (plan has {len(steps)} steps)."}
        new_steps = [step for i, step in enumerate(steps, start=1) if i != index]
        return self._edit_plan(session_key, plan["token"], plan["digest"], new_steps)

    def replace_step(self, session_key: str, index: int, *, action: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
        plan = self.current_plan(session_key)
        if plan.get("status") != "PLANNED":
            return plan
        steps = plan.get("steps", [])
        if index < 1 or index > len(steps):
            return {"status": "ERROR", "error": f"Step {index} does not exist (plan has {len(steps)} steps)."}
        if not action or self.registry.get(action) is None:
            return {"status": "REJECTED", "error": f"Unknown action {action!r}."}
        definition = self.registry.get(action)
        if getattr(definition, "requires_network", False):
            return {"status": "REJECTED", "error": "Action requires network; offline planning only."}
        new_steps = []
        for i, step in enumerate(steps, start=1):
            if i == index:
                merged = dict(step.get("args", {}))
                if args:
                    merged.update(args)
                new_step = dict(step)
                new_step["action"] = action
                new_step["args"] = merged
                definition = self.registry.get(action)
                tier = getattr(definition.risk, "value", None) or str(getattr(definition, "risk", "READ_ONLY"))
                new_step["risk"] = tier
                new_step["read_only"] = tier == "READ_ONLY"
                new_step["timeout_s"] = min(getattr(definition, "timeout_s", 5.0) or 5.0, 10.0)
                new_steps.append(new_step)
            else:
                new_steps.append(step)
        return self._edit_plan(session_key, plan["token"], plan["digest"], new_steps)

    def _edit_plan(
        self, session_key: str, token: str, digest: str, new_steps: list[PlanStep],
    ) -> dict[str, Any]:
        with self._lock:
            record = self._plans.get(token)
            if self._current.get(session_key) != token or record is None or record["digest"] != digest:
                return {"status": "ERROR", "error": "Current plan changed during editing."}
            if token in self._executing:
                return {"status": "ERROR", "error": "Plan is executing."}
            old_goal: PlannedGoal = record["goal"]
            normalized = []
            for step in new_steps:
                if isinstance(step, dict):
                    normalized.append(_step_from_dict(step))
                else:
                    normalized.append(step)
            refreshed_risk = self._refresh_steps(normalized)
            edited = PlannedGoal(
                objective=old_goal.objective,
                session_key=old_goal.session_key,
                steps=normalized,
                capabilities=old_goal.capabilities,
                constraints=old_goal.constraints,
                unsupported=old_goal.unsupported,
                missing_information=old_goal.missing_information,
                expected_results=old_goal.expected_results,
                verification_requirements=old_goal.verification_requirements,
                resource_limits=old_goal.resource_limits,
                authorization_requirements=old_goal.authorization_requirements,
                risk=refreshed_risk,
                order=[step.step_id for step in normalized],
            )
            try:
                validate_plan(edited, self.registry)
            except PlanValidationError as exc:
                return {"status": "REJECTED", "error": str(exc)}
            record["goal"] = edited
            record["digest"] = edited.digest()
            record["approval_digest"] = None
            return {
                "status": "EDITED",
                "plan_id": token,
                "session_key": session_key,
                "steps": [step.to_dict() for step in edited.steps],
                "digest": edited.digest(),
                "requires_confirmation": edited.risk.requires_confirmation,
                "approval_required": True,
                "note": "Editing the plan changes its digest; the previous approval no longer applies.",
            }

    # ------------------------------------------------------------- approval flow
    def approve(self, token: str, session_key: str = "default") -> dict[str, Any]:
        with self._lock:
            record = self._plans.get(token)
            if record is None:
                return {"status": "ERROR", "error": "Unknown plan token."}
            if type(session_key) is not str or record["session_key"] != session_key:
                return {"status": "DENIED", "error": "Plan not found in this session."}
            if record["consumed"]:
                return {"status": "ERROR", "error": "Approval already used (single-use)."}
            if time.monotonic() >= record["expires_at"]:
                return {"status": "ERROR", "error": "Plan review expired."}
            record["consumed"] = True
            record["approval_digest"] = record["digest"]
            return {"status": "APPROVED", "token": token, "digest": record["digest"]}

    def execute_plan(self, token: str, *, confirmed: bool = False, session_key: str = "default") -> dict[str, Any]:
        with self._lock:
            record = self._plans.get(token)
            if record is None:
                return {"status": "ERROR", "error": "Unknown plan token."}
            if type(session_key) is not str or record["session_key"] != session_key:
                return {"status": "DENIED", "error": "Plan not found in this session."}
            if token in self._executing:
                return {"status": "ERROR", "error": "Concurrent execution detected; only one execution at a time per plan."}
            if record["execution_consumed"]:
                return {"status": "ERROR", "error": "Execution authorization already used (single-use)."}
            if not record["consumed"]:
                return {"status": "ERROR", "error": "Plan has not been approved. Execution is denied."}
            if time.monotonic() >= record["expires_at"]:
                return {"status": "ERROR", "error": "Plan review expired."}
            goal = deepcopy(record["goal"])
            if record["approval_digest"] != goal.digest():
                return {"status": "ERROR", "error": "Plan changed after approval; digest mismatch."}
            if confirmed is not True:
                return {"status": "ERROR", "error": "Explicit confirmation is required to execute the plan."}
            record["execution_consumed"] = True
            self._executing.add(token)
        try:
            return self._dispatch(goal)
        finally:
            with self._lock:
                self._executing.discard(token)

    def _dispatch(self, goal: PlannedGoal) -> dict[str, Any]:
        step_results: dict[str, dict[str, Any]] = {}
        blocked: set[str] = set()
        executed: set[str] = set()
        failed: set[str] = set()
        unverified: set[str] = set()
        steps_by_id = {step.step_id: step for step in goal.steps}
        for step_id in goal.order:
            step = steps_by_id[step_id]
            if any(dep not in executed for dep in step.depends_on):
                blocked.add(step.step_id)
                step_results[step.step_id] = {"status": "BLOCKED", "action": step.action}
                continue
            definition = self.registry.get(step.action)
            if definition is None:
                failed.add(step.step_id)
                step_results[step.step_id] = {"status": "FAILED", "action": step.action}
                continue
            try:
                result = self.registry.execute(step.action, dry_run=False, confirmed=True, **step.args)
            except Exception:
                failed.add(step.step_id)
                step_results[step.step_id] = {"status": "FAILED", "action": step.action, "error": "Execution error"}
                continue
            data = getattr(result, "data", None)
            evidence = data if isinstance(data, dict) else {}
            success = getattr(result, "success", False) is True
            if not success and evidence.get("status") != "unverified":
                failed.add(step.step_id)
                step_results[step.step_id] = {"status": "FAILED", "action": step.action}
                continue
            if (
                not success or getattr(result, "dry_run", False) or getattr(result, "simulated", False)
                or evidence.get("status") == "unverified"
                or ("verified" in evidence and evidence["verified"] is not True)
                or (evidence.get("verified") is not True and (not step.read_only or data is None))
            ):
                unverified.add(step.step_id)
                step_results[step.step_id] = {"status": "UNVERIFIED", "action": step.action}
                continue
            executed.add(step.step_id)
            step_results[step.step_id] = {"status": "SUCCESS", "action": step.action}
        if failed:
            status = "FAILED"
        elif unverified:
            status = "UNVERIFIED"
        elif blocked:
            status = "BLOCKED"
        else:
            status = "COMPLETED"
        return {
            "status": status,
            "executed": sorted(executed),
            "failed": sorted(failed),
            "unverified": sorted(unverified),
            "blocked": sorted(blocked),
            "step_results": step_results,
        }

    def cancel_plan(self, session_key: str = "default") -> dict[str, Any]:
        if type(session_key) is not str or not session_key.strip():
            return {"status": "DENIED", "error": "Session key is required."}
        with self._lock:
            token = self._current.get(session_key)
            if token in self._executing:
                return {"status": "ERROR", "error": "Plan is executing."}
            if token and token in self._plans:
                del self._plans[token]
                if self._current.get(session_key) == token:
                    del self._current[session_key]
                return {"status": "CANCELLED", "plan_id": token}
            return {"status": "NOT_FOUND", "error": "No current plan for this session."}


_ENGINE: PlanningEngine | None = None


def get_planning_engine() -> PlanningEngine:
    global _ENGINE
    if _ENGINE is None:
        _ENGINE = PlanningEngine()
    return _ENGINE
