"""Phase 9 M2 — Behavioral tests for planning decomposition and command routing.

Covers the previously untested production paths in
``friday.planning.decompose`` (goal decomposition) and
``friday.planning.conversation`` (planning command parsing and session guards).
"""

from __future__ import annotations

import pytest

from friday.planning import decompose as decompose_module
from friday.planning.conversation import planning_command, route_planning_command

# ── friday.planning.decompose ────────────────────────────────────────────────

def test_find_rule_matches_known_objectives():
    assert decompose_module.find_rule("open my editor") is not None
    assert decompose_module.find_rule("prepare my development workspace") is not None
    assert decompose_module.find_rule("inspect a workspace document") is not None


def test_find_rule_rejects_unknown_objective():
    assert decompose_module.find_rule("open the pod bay doors") is None


def test_rule_parameters_extracts_placeholders():
    found = decompose_module.find_rule("calculate a document total")
    assert found is not None
    params = decompose_module.rule_parameters(found[1])
    assert params == ["col", "file"]


def test_rule_parameters_extracts_single_placeholder():
    found = decompose_module.find_rule("open my editor")
    assert found is not None
    assert decompose_module.rule_parameters(found[1]) == ["app"]


def test_decompose_resolves_parameters():
    steps, missing = decompose_module.decompose("open my editor", {"app": "TextEdit"})
    assert missing == []
    assert steps == [("launch_app", {"app_name": "TextEdit"}, [])]


def test_decompose_reports_missing_parameters():
    steps, missing = decompose_module.decompose("open my editor")
    assert steps == []
    assert missing == ["app"]


def test_decompose_unknown_objective_raises():
    with pytest.raises(ValueError):
        decompose_module.decompose("open the pod bay doors")


def test_decompose_rejects_non_string_parameter_values():
    with pytest.raises(TypeError):
        decompose_module.decompose("open my editor", {"app": 5})


# ── friday.planning.conversation ────────────────────────────────────────────

@pytest.mark.parametrize(
    "text,expected",
    [
        ("create a plan to open the pod bay doors", "create"),
        ("show plan", "show"),
        ("explain step 1", "explain"),
        ("explain the second step", "explain"),
        ("remove step 1", "remove"),
        ("replace step 1 with workspace_list | a=1", "replace"),
        ("approve the plan", "approve"),
        ("execute the approved plan", "execute"),
        ("cancel my plan", "cancel"),
    ],
)
def test_planning_command_parses_known_commands(text, expected):
    parsed = planning_command(text)
    assert parsed is not None
    assert parsed[0] == expected


def test_planning_command_rejects_plain_question():
    assert planning_command("what is the weather") is None


def test_route_planning_command_requires_active_session():
    from types import SimpleNamespace

    session = SimpleNamespace(session_key=None, mode="automatic")
    result = route_planning_command("show plan", session, preview_only=False)
    assert result == "Planning requires an active conversation session."


def test_route_planning_command_private_session_is_blocked():
    from types import SimpleNamespace

    session = SimpleNamespace(session_key="s1", mode="private")
    result = route_planning_command("show plan", session, preview_only=False)
    assert result == "Autonomous planning is unavailable in private sessions."


def test_route_planning_command_ignores_non_planning_text():
    from types import SimpleNamespace

    session = SimpleNamespace(session_key="s1", mode="automatic")
    assert route_planning_command("what is the weather", session, preview_only=False) is None
