"""Typed structures for intelligent goal decomposition and safe planning."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any

MAX_PLAN_STEPS = 8
MAX_STEP_DEPTH = 2
MAX_PLAN_SECONDS = 30.0
MAX_STEP_TIMEOUT_S = 10.0
STEP_ID_RE = re.compile(r"[a-z][a-z0-9_]{0,23}")

RISK_TIERS = ("READ_ONLY", "LOW", "MEDIUM", "HIGH", "CRITICAL")
RISK_RANK = {name: index for index, name in enumerate(RISK_TIERS)}


class ExecutionState(str, Enum):
    PLANNED = "PLANNED"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    AUTHORIZED = "AUTHORIZED"
    RUNNING = "RUNNING"
    VERIFIED_SUCCESS = "VERIFIED_SUCCESS"
    PARTIAL_SUCCESS = "PARTIAL_SUCCESS"
    FAILED = "FAILED"
    BLOCKED = "BLOCKED"
    UNVERIFIED = "UNVERIFIED"
    CANCEL_REQUESTED = "CANCEL_REQUESTED"
    CANCELLED = "CANCELLED"
    UNCERTAIN = "UNCERTAIN"


_RUN_RESULTS = frozenset({
    ExecutionState.VERIFIED_SUCCESS, ExecutionState.PARTIAL_SUCCESS,
    ExecutionState.FAILED, ExecutionState.BLOCKED, ExecutionState.UNVERIFIED,
    ExecutionState.UNCERTAIN,
})
_TRANSITIONS = {
    ExecutionState.PLANNED: {ExecutionState.AWAITING_APPROVAL},
    ExecutionState.AWAITING_APPROVAL: {ExecutionState.AUTHORIZED, ExecutionState.CANCELLED},
    ExecutionState.AUTHORIZED: {
        ExecutionState.AWAITING_APPROVAL, ExecutionState.RUNNING, ExecutionState.CANCELLED,
    },
    ExecutionState.RUNNING: _RUN_RESULTS | {ExecutionState.CANCEL_REQUESTED},
    ExecutionState.CANCEL_REQUESTED: {ExecutionState.CANCELLED, ExecutionState.UNCERTAIN},
}


@dataclass
class PlanExecution:
    state: ExecutionState = ExecutionState.PLANNED
    execution_id: str | None = None
    active_step: str | None = None
    step_results: dict[str, dict[str, str]] = field(default_factory=dict)

    def transition(self, state: ExecutionState) -> None:
        if state not in _TRANSITIONS.get(self.state, ()):
            raise ValueError(f"Invalid transition from {self.state} to {state}.")
        self.state = state

    def snapshot(self) -> dict[str, Any]:
        return {
            "state": self.state.value,
            "execution_id": self.execution_id,
            "active_step": self.active_step,
            "step_results": {key: value.copy() for key, value in self.step_results.items()},
        }


class PlanValidationError(ValueError):
    """Raised when a plan, goal or step is malformed or unsafe."""


def risk_rank(name: str) -> int:
    return RISK_RANK.get(name, -1)


@dataclass
class RiskClassification:
    step_risks: dict[str, str] = field(default_factory=dict)
    highest_risk: str = "READ_ONLY"
    requires_confirmation: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "step_risks": dict(self.step_risks),
            "highest_risk": self.highest_risk,
            "requires_confirmation": bool(self.requires_confirmation),
        }


@dataclass
class PlanStep:
    step_id: str
    action: str
    args: dict[str, Any] = field(default_factory=dict)
    depends_on: list[str] = field(default_factory=list)
    required: bool = True
    read_only: bool = False
    risk: str = "READ_ONLY"
    description: str = ""
    expected_outcome: str = ""
    timeout_s: float = 10.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class PlannedGoal:
    objective: str
    session_key: str
    steps: list[PlanStep] = field(default_factory=list)
    capabilities: list[str] = field(default_factory=list)
    constraints: list[str] = field(default_factory=list)
    unsupported: list[str] = field(default_factory=list)
    missing_information: list[str] = field(default_factory=list)
    expected_results: list[str] = field(default_factory=list)
    verification_requirements: list[str] = field(default_factory=list)
    resource_limits: dict[str, Any] = field(default_factory=dict)
    authorization_requirements: list[str] = field(default_factory=list)
    risk: RiskClassification = field(default_factory=RiskClassification)
    order: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "objective": self.objective,
            "session_key": self.session_key,
            "steps": [step.to_dict() for step in self.steps],
            "capabilities": list(self.capabilities),
            "constraints": list(self.constraints),
            "unsupported": list(self.unsupported),
            "missing_information": list(self.missing_information),
            "expected_results": list(self.expected_results),
            "verification_requirements": list(self.verification_requirements),
            "resource_limits": dict(self.resource_limits),
            "authorization_requirements": list(self.authorization_requirements),
            "risk": self.risk.to_dict(),
            "order": list(self.order),
        }

    def digest(self) -> str:
        payload = json.dumps(self.to_dict(), sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _validate_string_list(value: Any, field_name: str) -> None:
    if type(value) is not list or any(type(item) is not str or not item for item in value):
        raise PlanValidationError(f"{field_name} must be a list of non-empty strings.")
    if len(set(value)) != len(value):
        raise PlanValidationError(f"{field_name} must not contain duplicates.")


def action_names(registry: Any) -> set[str]:
    """Return the set of registered action names."""
    names: set[str] = set()
    list_actions = getattr(registry, "list_actions", None)
    if callable(list_actions):
        try:
            entries = list_actions()
        except Exception:
            entries = []
        for entry in entries:
            if isinstance(entry, dict) and "name" in entry:
                names.add(entry["name"])
            elif hasattr(entry, "name"):
                names.add(entry.name)
    return names


def _args_reference_protected_location(args: dict[str, Any]) -> bool:
    """Recursively inspect action arguments (keys and nested values)."""
    from friday.security.privacy_guard import references_protected_location

    def scan(value: Any) -> bool:
        if isinstance(value, (str, Path)):
            return references_protected_location(value)
        if isinstance(value, dict):
            return any(scan(k) or scan(v) for k, v in value.items())
        if isinstance(value, (list, tuple, set, frozenset)):
            return any(scan(item) for item in value)
        return False

    return any(scan(key) or scan(item) for key, item in args.items())


def validate_plan(goal: PlannedGoal, registry: Any) -> None:
    """Validate every field of a planned goal before it is accepted."""
    if type(goal.objective) is not str or not 1 <= len(goal.objective) <= 400 or not goal.objective.isprintable():
        raise PlanValidationError("Objective must be 1-400 printable characters.")
    if type(goal.session_key) is not str or not goal.session_key:
        raise PlanValidationError("Session key is required.")
    _validate_string_list(goal.capabilities, "capabilities")
    _validate_string_list(goal.constraints, "constraints")
    _validate_string_list(goal.unsupported, "unsupported")
    _validate_string_list(goal.missing_information, "missing_information")
    _validate_string_list(goal.expected_results, "expected_results")
    if type(goal.verification_requirements) is not list or any(type(item) is not str for item in goal.verification_requirements):
        raise PlanValidationError("verification_requirements must be a list of strings.")
    if type(goal.resource_limits) is not dict or not goal.resource_limits:
        raise PlanValidationError("Resource limits must be a non-empty mapping.")
    if type(goal.authorization_requirements) is not list or any(type(item) is not str for item in goal.authorization_requirements):
        raise PlanValidationError("Authorization requirements must be a list of strings.")

    if type(goal.steps) is not list or not 1 <= len(goal.steps) <= MAX_PLAN_STEPS:
        raise PlanValidationError(f"Provide one to {MAX_PLAN_STEPS} ordered steps.")
    known_actions = action_names(registry)
    seen_ids: set[str] = set()
    position: dict[str, int] = {}
    total_timeout = 0.0
    for index, step in enumerate(goal.steps):
        if type(step) is not PlanStep:
            raise PlanValidationError("Each step must be a PlanStep.")
        if type(step.step_id) is not str or not STEP_ID_RE.fullmatch(step.step_id):
            raise PlanValidationError(f"Step id {step.step_id!r} is invalid.")
        if step.step_id in seen_ids:
            raise PlanValidationError(f"Duplicate step id {step.step_id!r}.")
        seen_ids.add(step.step_id)
        position[step.step_id] = index
        if type(step.action) is not str or step.action not in known_actions:
            raise PlanValidationError(f"Unknown action {step.action!r}.")
        if type(step.args) is not dict:
            raise PlanValidationError(f"Step {step.step_id}: args must be a dict.")
        if _args_reference_protected_location(step.args):
            raise PlanValidationError(f"Step {step.step_id} references a protected location.")
        if type(step.depends_on) is not list or any(type(dep) is not str for dep in step.depends_on):
            raise PlanValidationError(f"Step {step.step_id}: dependencies must be a list of strings.")
        if len(set(step.depends_on)) != len(step.depends_on):
            raise PlanValidationError(f"Step {step.step_id}: duplicate dependencies.")
        for dep in step.depends_on:
            if dep not in position or position[dep] >= index:
                raise PlanValidationError(f"Step {step.step_id} dependency {dep!r} must be an earlier step.")
        if type(step.required) is not bool:
            raise PlanValidationError(f"Step {step.step_id}: required must be a bool.")
        if type(step.risk) is not str or step.risk not in RISK_TIERS:
            raise PlanValidationError(f"Step {step.step_id}: invalid risk tier.")
        if type(step.read_only) is not bool:
            raise PlanValidationError(f"Step {step.step_id}: read_only must be a bool.")
        if type(step.timeout_s) not in (int, float) or not 0 < step.timeout_s <= MAX_STEP_TIMEOUT_S:
            raise PlanValidationError(f"Step {step.step_id}: timeout_s must be within (0, {MAX_STEP_TIMEOUT_S}].")
        total_timeout += step.timeout_s
    if total_timeout > MAX_PLAN_SECONDS:
        raise PlanValidationError(f"Plan time budget exceeded ({total_timeout:.1f}s > {MAX_PLAN_SECONDS}s).")
    # Cycle prevention is implied by the ordering check, but detect self-reference.
    for step in goal.steps:
        if step.step_id in step.depends_on:
            raise PlanValidationError(f"Step {step.step_id} depends on itself.")
    # Maximum nesting depth: follow every predecessor, not only the first.
    step_by_id = {step.step_id: step for step in goal.steps}

    def _chain_depth(step_id: str, seen: set[str]) -> int:
        if step_id in seen:
            raise PlanValidationError(f"Dependency cycle detected at step {step_id!r}.")
        seen.add(step_id)
        depth = 0
        for dep in step_by_id[step_id].depends_on:
            depth = max(depth, _chain_depth(dep, seen) + 1)
        seen.discard(step_id)
        return depth

    for step in goal.steps:
        if _chain_depth(step.step_id, set()) > MAX_STEP_DEPTH:
            raise PlanValidationError(f"Step {step.step_id} exceeds maximum nesting depth {MAX_STEP_DEPTH}.")
    if not goal.order:
        raise PlanValidationError("Plan has no execution order.")
    if sorted(goal.order) != sorted(seen_ids):
        raise PlanValidationError("Execution order must contain every step id exactly once.")
    execution_position = {step_id: index for index, step_id in enumerate(goal.order)}
    for step in goal.steps:
        if any(execution_position[dep] >= execution_position[step.step_id] for dep in step.depends_on):
            raise PlanValidationError("Execution order must place prerequisites before dependent steps.")
        if step.action not in goal.risk.step_risks:
            raise PlanValidationError(f"Step {step.step_id} has no risk classification.")
    for capability in goal.unsupported:
        if capability in known_actions:
            raise PlanValidationError(f"Unsupported capability {capability!r} is actually registered.")
    lowered = [item.lower() for item in goal.constraints]
    for i in range(len(lowered)):
        for j in range(i + 1, len(lowered)):
            if lowered[i] in lowered[j]:
                raise PlanValidationError(f"Contradictory constraints: {goal.constraints[i]!r}, {goal.constraints[j]!r}.")
