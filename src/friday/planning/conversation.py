"""Deterministic planning commands shared by text and speech turns."""

from __future__ import annotations

import json
import re
import shlex
from typing import TYPE_CHECKING

from friday.planning.engine import PLAN_ACTIONS, get_planning_engine
from friday.runtime_mode import is_private_mode

if TYPE_CHECKING:
    from friday.cognition.contracts import SessionContext


_STEP = r"(?:the )?(?:step (?P<number>[1-8])|(?P<ordinal>first|second|third|fourth|fifth|sixth|seventh|eighth) step)"
_ORDINALS = ("first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth")
_COMMANDS = {
    "create": r"(?:create|make|build|draft) (?:a |me a )?plan (?:for(?: this task)?[: ]|to )\s*(?P<objective>.+)",
    "show": r"(?:show(?: me)?|display|review) (?:my |the |this )?(?:current )?plan",
    "explain": rf"(?:explain|describe) {_STEP}",
    "remove": rf"(?:remove|delete|drop) {_STEP}",
    "replace": rf"(?:replace|change) {_STEP} with (?P<action>[a-z][a-z_]*(?: [a-z][a-z_]*)*?)(?:\s+\|\s*(?P<params>.+))?",
    "approve": r"(?:approve|authorize) (?:this|the|my)(?: current)? plan",
    "execute": r"(?:execute|run|start) (?:the|my) approved plan",
    "progress": r"(?:show(?: me)?|display|check) (?:the |my )?(?:(?:plan |execution )(?:progress|status))",
    "cancel": r"(?:cancel|stop|abort) (?:this|the|my)(?: current| approved)? plan",
    "result": r"(?:show(?: me)?|display|review) (?:the |my )?(?:plan |execution )results?",
}


def planning_command(text: str) -> tuple[str, re.Match[str]] | None:
    # A question, additional clause, or conditional is never approval or execution.
    text = re.sub(r"^(?:friday[,]?\s+)?(?:please\s+)?", "", text.strip(), flags=re.IGNORECASE)
    text = re.sub(r"(?:,?\s+please)?\.$|,?\s+please$", "", text, flags=re.IGNORECASE)
    for command, pattern in _COMMANDS.items():
        match = re.fullmatch(pattern, text, flags=re.IGNORECASE)
        if match:
            return command, match
    return None


def _parameters(text: str) -> dict[str, str]:
    params = {}
    for part in shlex.split(text):
        key, sep, value = part.partition("=")
        if not sep or not re.fullmatch(r"[a-z_]+", key) or not value or key in params:
            raise ValueError("Use unique name=value parameters. Put values containing spaces in quotes.")
        params[key] = value
    return params


def _format_plan(plan: dict) -> str:
    goal = plan.get("goal", plan)
    steps = []
    for index, step in enumerate(goal["steps"], 1):
        arguments = ", ".join(f"{name}={json.dumps(value)}" for name, value in step["args"].items())
        action = step["action"].replace("_", " ")
        detail = f" with {arguments}" if arguments else ""
        steps.append(f"{index}. {action}{detail} ({step['risk'].lower()} risk)")
    state = plan.get("state", "AWAITING_APPROVAL").replace("_", " ").lower()
    return f"Plan for {goal['objective']}\n" + "\n".join(steps) + f"\nPlan status is {state}."


def _format_execution(result: dict) -> str:
    state = result["state"]
    lines = [f"Plan status is {state.replace('_', ' ').lower()}."]
    for step, receipt in result.get("step_results", {}).items():
        lines.append(f"{step} {receipt['action'].replace('_', ' ')}: {receipt['status'].replace('_', ' ').lower()}.")
    if state == "CANCEL_REQUESTED":
        lines.append("Any admitted step may still finish. No new steps will start.")
    return "\n".join(lines)


def route_planning_command(text: str, session: SessionContext, *, preview_only: bool) -> str | None:
    parsed = planning_command(text)
    if parsed is None:
        return None
    command, match = parsed
    key = session.session_key
    if type(key) is not str or not key.strip():
        return "Planning requires an active conversation session."
    private = session.mode == "private" or is_private_mode()
    if private:
        return "Autonomous planning is unavailable in private sessions."
    engine = get_planning_engine()
    try:
        if command == "create":
            objective, _, params = match["objective"].partition("|")
            result = engine.plan(objective.strip().lower(), params=_parameters(params), session_key=key)
            if result["status"] == "NEEDS_CLARIFICATION":
                return "Provide " + ", ".join(result["missing_information"]) + " after | as name=value."
        elif command == "show":
            result = engine.current_plan(key)
        elif command in {"explain", "remove", "replace"}:
            number = int(match["number"]) if match["number"] else _ORDINALS.index(match["ordinal"].lower()) + 1
            if command == "explain":
                result = engine.explain_step(key, number)
            elif command == "remove":
                result = engine.remove_step(key, number)
            else:
                action = match["action"].lower().replace(" ", "_")
                if action not in PLAN_ACTIONS:
                    return "That action is unavailable in autonomous plans."
                result = engine.replace_step(key, number, action=action, args=_parameters(match["params"] or ""))
        elif command in {"approve", "execute"}:
            if preview_only:
                return "This session can preview plans only."
            if not session.user_initiated:
                return "Approval and execution require a direct request from the session owner."
            if session.pending_action:
                return "Resolve the pending confirmation before authorizing or executing a plan."
            plan = engine.current_plan(key)
            if plan["status"] != "PLANNED":
                return plan["error"]
            if command == "approve":
                result = engine.approve(plan["token"], session_key=key, expected_digest=plan["digest"])
            else:
                result = engine.execute_plan(plan["token"], session_key=key, confirmed=True, background=True)
        elif command == "cancel":
            result = engine.cancel_plan(key)
            if result["status"] == "NOT_FOUND" and (session.pending_action or {}).get("type") == "workflow_review":
                return None
            if result["status"] in {"CANCEL_REQUESTED", "CANCELLED"}:
                return _format_execution(engine.execution_status(key))
        else:
            result = engine.execution_status(key)
    except ValueError as exc:
        # Parameter parsing errors are fixed messages and do not echo user input.
        return str(exc) if str(exc).startswith("Use unique") else "Check the quoting in your plan parameters."

    status = result.get("status")
    if "error" in result:
        return str(result["error"])
    if status == "PLANNED":
        return _format_plan(result)
    if status == "APPROVED":
        return "Plan authorized. Say ‘execute the approved plan’ to start."
    if status == "EXPLAINED":
        return f"Step {result['step_index']} uses {result['action'].replace('_', ' ')}. Risk is {result['risk'].lower()}."
    if status == "EDITED":
        return "Plan updated. If it was already approved, create a fresh plan before authorizing execution."
    return _format_execution(result)
