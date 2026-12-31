"""Deterministic goal decomposition rules.

Decomposition maps natural-language objectives to sequences of existing
registered actions.  It never invents action names, parameters, files,
applications or capabilities: every action must exist in the registry and
every parameter value must be supplied by the caller.
"""

from __future__ import annotations

import re
from typing import Any

# Each rule: (compiled regex, ordered step specs).
# A step spec is (action, args, deps).  Args may contain "<param>" placeholders
# that must be supplied via params.
RULE_PATTERNS: list[tuple[re.Pattern[str], list[tuple[str, dict[str, Any], list[str]]]]] = [
    (re.compile(r"prepare (?:my )?development workspace"), [
        ("workspace_list", {}, []),
        ("workspace_organize_preview", {}, ["s1"]),
    ]),
    (re.compile(r"open (.+?) and organize its windows"), [
        ("launch_app", {"app_name": "<app>"}, []),
        ("position_window", {"position": "frontmost"}, ["s1"]),
    ]),
    (re.compile(r"inspect (?:a )?workspace document and summarize it"), [
        ("inspect_document", {"file_path": "<file>"}, []),
        ("summarize_document", {"file_path": "<file>"}, ["s1"]),
    ]),
    (re.compile(r"check system health and report the findings"), [
        ("get_system_health", {}, []),
        ("generate_health_report", {"output_filename": "<name>"}, ["s1"]),
    ]),
    (re.compile(r"calculate a document total and explain the result"), [
        ("calculate_document_table_total", {"column": "<col>", "file_path": "<file>"}, []),
    ]),
    (re.compile(r"prepare a report from authorized workspace data"), [
        ("workspace_search", {}, []),
        ("generate_health_report", {"output_filename": "<name>"}, ["s1"]),
    ]),
    (re.compile(r"inspect a workspace document"), [
        ("inspect_document", {"file_path": "<file>"}, []),
    ]),
    (re.compile(r"summarize a workspace document"), [
        ("summarize_document", {"file_path": "<file>"}, []),
    ]),
    (re.compile(r"calculate a document total"), [
        ("calculate_document_table_total", {"column": "<col>", "file_path": "<file>"}, []),
    ]),
    (re.compile(r"check system health"), [
        ("get_system_health", {}, []),
    ]),
    (re.compile(r"list my workspaces"), [
        ("workspace_list", {}, []),
    ]),
    (re.compile(r"open my editor"), [
        ("launch_app", {"app_name": "<app>"}, []),
    ]),
]


def find_rule(objective: str) -> tuple[re.Pattern[str], list[tuple[str, dict[str, Any], list[str]]]] | None:
    for pattern, steps in RULE_PATTERNS:
        if pattern.fullmatch(objective.strip()):
            return pattern, steps
    return None


def rule_parameters(steps: list[tuple[str, dict[str, Any], list[str]]]) -> list[str]:
    params: list[str] = []
    for _action, args, _deps in steps:
        for value in args.values():
            if isinstance(value, str) and value.startswith("<") and value.endswith(">"):
                name = value[1:-1]
                if name not in params:
                    params.append(name)
    return params


def decompose(objective: str, params: dict[str, Any] | None = None) -> tuple[list[tuple[str, dict[str, Any], list[str]]], list[str]]:
    """Return (steps, missing_parameters).

    Steps are returned as (action, args, deps) triples.  Missing parameters
    are collected rather than guessed.
    """
    params = params or {}
    if type(params) is not dict or any(type(k) is not str or type(v) is not str for k, v in params.items()):
        raise TypeError("params must map parameter names to string values")
    found = find_rule(objective)
    if found is None:
        raise ValueError("No decomposition rule matches the objective.")
    _pattern, steps = found
    missing = [name for name in rule_parameters(steps) if name not in params]
    if missing:
        return [], missing
    resolved: list[tuple[str, dict[str, Any], list[str]]] = []
    for action, args, deps in steps:
        resolved_args: dict[str, Any] = {}
        for key, value in args.items():
            if isinstance(value, str) and value.startswith("<") and value.endswith(">"):
                name = value[1:-1]
                if name not in params:
                    raise ValueError(f"Missing parameter {name} for action {action}.")
                resolved_args[key] = params[name]
            else:
                resolved_args[key] = value
        resolved.append((action, resolved_args, deps))
    return resolved, missing
