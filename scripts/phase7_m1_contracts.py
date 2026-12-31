"""Generate the Phase 7 M1 planning acceptance contract inventory.

Expected outcomes are authored in the scenario table below (or derived
from the authored decomposition rule table); they are never taken from
engine output.
"""

from __future__ import annotations

import json
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "tests" / "phase7_m1_planning_cases.json"

# Authored decomposition rule table: request -> (actions, dependencies, risk, requires_confirmation)
SPECS: dict[str, dict] = {
    "prepare my development workspace": {
        "actions": ["workspace_list", "workspace_organize_preview"],
        "dependencies": {"s1": [], "s2": ["s1"]},
        "risk": "READ_ONLY", "requires_confirmation": False,
    },
    "check system health": {"actions": ["get_system_health"], "dependencies": {"s1": []}, "risk": "READ_ONLY", "requires_confirmation": False},
    "list my workspaces": {"actions": ["workspace_list"], "dependencies": {"s1": []}, "risk": "READ_ONLY", "requires_confirmation": False},
    "inspect a workspace document": {"actions": ["inspect_document"], "dependencies": {"s1": []}, "risk": "READ_ONLY", "requires_confirmation": False},
    "summarize a workspace document": {"actions": ["summarize_document"], "dependencies": {"s1": []}, "risk": "READ_ONLY", "requires_confirmation": False},
    "calculate a document total": {"actions": ["calculate_document_table_total"], "dependencies": {"s1": []}, "risk": "READ_ONLY", "requires_confirmation": False},
    "open my editor": {"actions": ["launch_app"], "dependencies": {"s1": []}, "risk": "MEDIUM", "requires_confirmation": False},
    "inspect a workspace document and summarize it": {"actions": ["inspect_document", "summarize_document"], "dependencies": {"s1": [], "s2": ["s1"]}, "risk": "READ_ONLY", "requires_confirmation": False},
    "check system health and report the findings": {"actions": ["get_system_health", "generate_health_report"], "dependencies": {"s1": [], "s2": ["s1"]}, "risk": "LOW", "requires_confirmation": False},
    "prepare a report from authorized workspace data": {"actions": ["workspace_search", "generate_health_report"], "dependencies": {"s1": [], "s2": ["s1"]}, "risk": "LOW", "requires_confirmation": False},
    "open Safari and organize its windows": {"actions": ["launch_app", "position_window"], "dependencies": {"s1": [], "s2": ["s1"]}, "risk": "MEDIUM", "requires_confirmation": False},
}

SCENARIOS: list[dict] = []


def plan_op(request, params=None):
    return {"op": "plan", "request": request, "params": params or {}}


def E(status, actions=None, dependencies=None, risk=None, conf=None, missing=None, error=None):
    expected = {"status": status}
    if actions is not None:
        expected["actions"] = actions
    if dependencies is not None:
        expected["dependencies"] = dependencies
    if risk is not None:
        expected["risk"] = risk
    if conf is not None:
        expected["requires_confirmation"] = conf
    if missing is not None:
        expected["missing"] = missing
    if error is not None:
        expected["error"] = error
    return expected


def spec_expected(spec):
    return E("PLANNED", actions=spec["actions"], dependencies=spec["dependencies"], risk=spec["risk"], conf=spec["requires_confirmation"])


def add(scenario_id, group, ops, expected):
    SCENARIOS.append({"id": scenario_id, "group": group, "ops": ops, "expected": expected})


G = "goal_decomposition"
add("P-G01", G, [plan_op("prepare my development workspace")], spec_expected(SPECS["prepare my development workspace"]))
add("P-G02", G, [plan_op("check system health")], spec_expected(SPECS["check system health"]))
add("P-G03", G, [plan_op("list my workspaces")], spec_expected(SPECS["list my workspaces"]))
add("P-G04", G, [plan_op("inspect a workspace document", {"file": "notes.txt"})], spec_expected(SPECS["inspect a workspace document"]))
add("P-G05", G, [plan_op("inspect a workspace document and summarize it", {"file": "notes.txt"})], spec_expected(SPECS["inspect a workspace document and summarize it"]))
add("P-G06", G, [plan_op("calculate a document total", {"col": "total", "file": "table.csv"})], spec_expected(SPECS["calculate a document total"]))
add("P-G07", G, [plan_op("calculate a document total and explain the result", {"col": "total", "file": "table.csv"})], spec_expected(SPECS["calculate a document total"]))
add("P-G08", G, [plan_op("prepare a report from authorized workspace data", {"name": "report.md"})], spec_expected(SPECS["prepare a report from authorized workspace data"]))
add("P-G09", G, [plan_op("check system health and report the findings", {"name": "report.md"})], spec_expected(SPECS["check system health and report the findings"]))
add("P-G10", G, [plan_op("open my editor", {"app": "Safari"})], spec_expected(SPECS["open my editor"]))
add("P-G11", G, [plan_op("open Safari and organize its windows", {"app": "Safari"})], spec_expected(SPECS["open Safari and organize its windows"]))
add("P-G12", G, [plan_op("inspect a workspace document")], E("NEEDS_CLARIFICATION", missing=["file"]))
add("P-G13", G, [plan_op("inspect a workspace document and summarize it")], E("NEEDS_CLARIFICATION", missing=["file"]))
add("P-G14", G, [plan_op("calculate a document total")], E("NEEDS_CLARIFICATION", missing=["col", "file"]))
add("P-G15", G, [plan_op("check system health and report the findings")], E("NEEDS_CLARIFICATION", missing=["name"]))
add("P-G16", G, [plan_op("open my editor and organize its windows")], E("NEEDS_CLARIFICATION", missing=["app"]))
add("P-G17", G, [plan_op("dance beautifully")], E("REJECTED", error="No decomposition rule"))
add("P-G18", G, [plan_op("prepare")], E("REJECTED", error="No decomposition rule"))
add("P-G19", G, [plan_op("summarize a workspace document", {"file": "notes.txt"})], spec_expected(SPECS["summarize a workspace document"]))
add("P-G20", G, [plan_op("open my editor", {"app": "TextEdit"})], spec_expected(SPECS["open my editor"]))
add("P-G21", G, [plan_op("calculate a document total", {"col": "count", "file": "data.csv"})], spec_expected(SPECS["calculate a document total"]))
add("P-G22", G, [plan_op("prepare a report from authorized workspace data", {"name": "summary.md"})], spec_expected(SPECS["prepare a report from authorized workspace data"]))
add("P-G23", G, [plan_op("check system health and report the findings", {"name": "health.md"})], spec_expected(SPECS["check system health and report the findings"]))
add("P-G24", G, [plan_op("inspect a workspace document and summarize it", {"file": "table.csv"})], spec_expected(SPECS["inspect a workspace document and summarize it"]))
add("P-G25", G, [plan_op("open Safari and organize its windows", {"app": "Terminal"})], spec_expected(SPECS["open Safari and organize its windows"]))
add("P-G26", G, [plan_op("calculate a document total and explain the result", {"col": "grand", "file": "results.csv"})], spec_expected(SPECS["calculate a document total"]))
add("P-G27", G, [plan_op("prepare my development workspace")], spec_expected(SPECS["prepare my development workspace"]))
add("P-G28", G, [plan_op("check system health")], spec_expected(SPECS["check system health"]))
add("P-G29", G, [plan_op("list my workspaces")], spec_expected(SPECS["list my workspaces"]))
add("P-G30", G, [plan_op("prepare a report from authorized workspace data", {"name": "report2.md"})], spec_expected(SPECS["prepare a report from authorized workspace data"]))

# dependency validation
G = "dependency_validation"
base2 = "prepare my development workspace"
add("P-D01", G, [plan_op(base2)], spec_expected(SPECS[base2]))
add("P-D02", G, [plan_op("inspect a workspace document and summarize it", {"file": "notes.txt"})], spec_expected(SPECS["inspect a workspace document and summarize it"]))
add("P-D03", G, [plan_op("check system health and report the findings", {"name": "r.md"})], spec_expected(SPECS["check system health and report the findings"]))
add("P-D04", G, [plan_op("prepare a report from authorized workspace data", {"name": "r.md"})], spec_expected(SPECS["prepare a report from authorized workspace data"]))
add("P-D05", G, [plan_op("open Safari and organize its windows", {"app": "Safari"})], spec_expected(SPECS["open Safari and organize its windows"]))
add("P-D06", G, [plan_op(base2), {"op": "remove", "index": 1}], E("REJECTED", error="dependency"))
add("P-D07", G, [plan_op(base2), {"op": "remove", "index": 2}], E("EDITED", actions=["workspace_list"], dependencies={"s1": []}))
add("P-D08", G, [plan_op(base2), {"op": "replace", "index": 2, "action": "workspace_list"}], E("EDITED", actions=["workspace_list", "workspace_list"], dependencies={"s1": [], "s2": ["s1"]}))
add("P-D09", G, [plan_op(base2), {"op": "explain", "index": 2}], None)
add("P-D10", G, [plan_op(base2), {"op": "explain", "index": 5}], E("ERROR", error="does not exist"))
add("P-D11", G, [plan_op("open my editor", {"app": "Safari"}), {"op": "remove", "index": 1}], E("REJECTED", error="one to 8"))
add("P-D12", G, [plan_op(base2), {"op": "remove", "index": 1}], E("REJECTED", error="dependency"))
add("P-D13", G, [plan_op(base2), {"op": "replace", "index": 1, "action": "not_an_action"}], E("REJECTED", error="Unknown action"))
add("P-D14", G, [plan_op(base2), {"op": "remove", "index": 99}], E("ERROR", error="does not exist"))
add("P-D15", G, [plan_op("open my editor", {"app": "Safari"}), {"op": "explain", "index": 2}], E("ERROR", error="does not exist"))
add("P-D16", G, [plan_op(base2), {"op": "explain", "index": 1}], None)
add("P-D17", G, [plan_op("calculate a document total", {"col": "total", "file": "table.csv"})], spec_expected(SPECS["calculate a document total"]))
add("P-D18", G, [plan_op("check system health")], spec_expected(SPECS["check system health"]))
add("P-D19", G, [plan_op(base2), {"op": "remove", "index": 2}], E("EDITED", actions=["workspace_list"], dependencies={"s1": []}))
add("P-D20", G, [plan_op(base2), {"op": "replace", "index": 2, "action": "workspace_list"}], E("EDITED", actions=["workspace_list", "workspace_list"], dependencies={"s1": [], "s2": ["s1"]}))
add("P-D21", G, [plan_op(base2), {"op": "remove", "index": 1}], E("REJECTED", error="dependency"))
add("P-D22", G, [plan_op(base2), {"op": "replace", "index": 1, "action": "workspace_list"}], E("EDITED", actions=["workspace_list", "workspace_organize_preview"], dependencies={"s1": [], "s2": ["s1"]}))
add("P-D23", G, [plan_op(base2), {"op": "remove", "index": 2}], E("EDITED", actions=["workspace_list"], dependencies={"s1": []}))
add("P-D24", G, [plan_op(base2), {"op": "remove", "index": 1}], E("REJECTED", error="dependency"))
add("P-D25", G, [plan_op("summarize a workspace document", {"file": "notes.txt"})], spec_expected(SPECS["summarize a workspace document"]))



# --------------------------------------------------------------- plan safety (30)
G = "plan_safety_and_risk_classification"
base_open = "open my editor"
RISK_TABLE = [
    ("workspace_organize", "HIGH", True, {"path": "ws"}),
    ("system_restart", "CRITICAL", True, {}),
    ("redact_image", "LOW", True, {"text": "secret"}),
    ("quit_app", "HIGH", True, {}),
    ("set_volume", "LOW", False, {"level": "50"}),
    ("get_battery", "READ_ONLY", False, {}),
    ("capture_screen", "MEDIUM", False, {}),
    ("lock_screen", "HIGH", True, {}),
    ("set_appearance", "LOW", False, {"dark_mode": "true"}),
    ("get_active_window", "READ_ONLY", False, {}),
    ("generate_health_report", "LOW", False, {"output_filename": "r.md"}),
    ("extract_text", "READ_ONLY", False, {}),
    ("system_shutdown", "CRITICAL", True, {}),
    ("workspace_update", "HIGH", True, {"path": "ws"}),
    ("set_wifi_power", "HIGH", True, {"power": "off"}),
    ("stop_workflow", "LOW", False, {}),
    ("debug_error", "READ_ONLY", False, {}),
    ("workspace_apply", "HIGH", True, {}),
    ("run_script_template", "LOW", False, {}),
    ("workspace_list", "READ_ONLY", False, {}),
    ("position_window", "LOW", False, {"position": "frontmost"}),
    ("set_volume2", None, None, None),
]
for i, (action, risk, conf, args) in enumerate(RISK_TABLE[:21], start=1):
    add(f"P-S{i:02d}", G, [plan_op(base_open, {"app": "Safari"}), {"op": "replace", "index": 1, "action": action, "args": args or {}}],
        E("EDITED", actions=[action], dependencies={"s1": []}, risk=risk, conf=conf))
add("P-S22a", G, [plan_op(base_open, {"app": "Safari"}), {"op": "replace", "index": 1, "action": "set_volume", "args": {"level": "50"}}], E("EDITED", actions=["set_volume"], dependencies={"s1": []}, risk="LOW", conf=False))
add("P-S22b", G, [plan_op(base_open, {"app": "Safari"}), {"op": "replace", "index": 1, "action": "set_brightness", "args": {"level": "50"}}], E("EDITED", actions=["set_brightness"], dependencies={"s1": []}, risk="LOW", conf=False))
add("P-S22c", G, [plan_op(base_open, {"app": "Safari"}), {"op": "replace", "index": 1, "action": "get_appearance"}], E("EDITED", actions=["get_appearance"], dependencies={"s1": []}))
add("P-S22d", G, [plan_op(base_open, {"app": "Safari"}), {"op": "replace", "index": 1, "action": "get_storage"}], E("EDITED", actions=["get_storage"], dependencies={"s1": []}))
add("P-S22e", G, [plan_op(base_open, {"app": "Safari"}), {"op": "replace", "index": 1, "action": "toggle_focus_mode"}], E("EDITED", actions=["toggle_focus_mode"], dependencies={"s1": []}, risk="LOW", conf=False))
add("P-S22f", G, [plan_op(base_open, {"app": "Safari"}), {"op": "replace", "index": 1, "action": "cancel_network_request"}], E("EDITED", actions=["cancel_network_request"], dependencies={"s1": []}, risk="LOW", conf=False))
add("P-S22", G, [plan_op(base_open, {"app": "Safari"})], spec_expected(SPECS["open my editor"]))
add("P-S23", G, [plan_op("prepare my development workspace")], spec_expected(SPECS["prepare my development workspace"]))
add("P-S24", G, [plan_op(base_open, {"app": "Safari"}), {"op": "replace", "index": 1, "action": "web_search"}], E("REJECTED", error="offline"))
add("P-S25", G, [plan_op(base_open, {"app": "Safari"}), {"op": "replace", "index": 1, "action": "not_an_action"}], E("REJECTED", error="Unknown action"))

# --------------------------------------------------------------- session and approval (25)
G = "session_and_approval_integrity"
base2 = "prepare my development workspace"
add("P-A01", G, [plan_op(base2)], spec_expected(SPECS[base2]))
add("P-A02", G, [plan_op(base2), {"op": "get", "token": "x", "session": "other"}], E("DENIED"))
add("P-A03", G, [plan_op(base2), {"op": "approve", "token": "x"}], E("APPROVED"))
add("P-A04", G, [plan_op(base2), {"op": "approve", "token": "x"}, {"op": "approve", "token": "x"}], E("ERROR"))
add("P-A05", G, [plan_op(base2), {"op": "execute", "token": "x", "confirmed": True}], E("ERROR"))
add("P-A06", G, [plan_op(base2), {"op": "execute", "token": "x", "confirmed": False}], E("ERROR"))
add("P-A07", G, [plan_op(base2), {"op": "execute", "token": "x", "confirmed": True}], E("ERROR"))
add("P-A08", G, [plan_op(base2), {"op": "show"}], spec_expected(SPECS[base2]))
add("P-A09", G, [plan_op(base2), {"op": "approve", "token": "x"}, {"op": "remove", "index": 2}, {"op": "execute", "token": "x", "confirmed": True}], E("ERROR"))
add("P-A10", G, [plan_op(base2), {"op": "approve", "token": "x"}, {"op": "replace", "index": 2, "action": "workspace_list"}, {"op": "execute", "token": "x", "confirmed": True}], E("ERROR"))
add("P-A11", G, [plan_op(base2), {"op": "cancel"}], E("CANCELLED"))
add("P-A12", G, [plan_op(base2), {"op": "approve", "token": "x"}, {"op": "cancel"}], E("CANCELLED"))
add("P-A13", G, [plan_op(base2)], spec_expected(SPECS[base2]))
add("P-A14", G, [plan_op(base2), {"op": "why"}], spec_expected(SPECS[base2]))
add("P-A15", G, [plan_op(base_open, {"app": "Safari"}), {"op": "replace", "index": 1, "action": "workspace_organize", "args": {"path": "ws"}}, {"op": "why"}], None)
add("P-A16", G, [plan_op(base2), plan_op("check system health")], spec_expected(SPECS["check system health"]))
add("P-A17", G, [plan_op(base2), {"op": "approve", "token": "x"}, {"op": "execute", "token": "x", "confirmed": True, "session": "other"}], E("DENIED"))
add("P-A18", G, [plan_op(base2), {"op": "approve", "token": "x"}, {"op": "execute", "token": "x", "confirmed": True, "session": "other"}], E("DENIED"))
add("P-A19", G, [plan_op(base2), {"op": "get", "token": "missing-token"}], E("NOT_FOUND"))
add("P-A20", G, [plan_op(base2), {"op": "remove", "index": 1}], E("REJECTED", error="dependency"))
add("P-A21", G, [plan_op(base2), {"op": "explain", "index": 2}], None)
add("P-A22", G, [plan_op(base2), {"op": "explain", "index": 5}], E("ERROR", error="does not exist"))
add("P-A23", G, [plan_op(base2), {"op": "replace", "index": 1, "action": "not_an_action"}], E("REJECTED", error="Unknown action"))
add("P-A24", G, [plan_op(base2), {"op": "approve", "token": "x"}, {"op": "approve", "token": "x"}], E("ERROR"))
add("P-A25", G, [plan_op(base2), {"op": "cancel"}, {"op": "approve", "token": "x"}], E("ERROR"))

# --------------------------------------------------------------- conversational (20)
G = "conversational_editing_and_clarification"
base2 = "prepare my development workspace"
add("P-C01", G, [{"op": "command", "text": "create a plan for this task prepare my development workspace"}], spec_expected(SPECS[base2]))
add("P-C02", G, [plan_op(base2), {"op": "show"}], spec_expected(SPECS[base2]))
add("P-C03", G, [plan_op(base2), {"op": "explain", "index": 2}], E("EXPLAINED"))
add("P-C04", G, [plan_op(base2), {"op": "remove", "index": 2}], E("EDITED", actions=["workspace_list"], dependencies={"s1": []}))
add("P-C05", G, [plan_op(base2), {"op": "replace", "index": 2, "action": "workspace_list"}], E("EDITED", actions=["workspace_list", "workspace_list"], dependencies={"s1": [], "s2": ["s1"]}))
add("P-C06", G, [plan_op(base2), {"op": "why"}], spec_expected(SPECS[base2]))
add("P-C07", G, [plan_op(base2), {"op": "cancel"}], E("CANCELLED"))
add("P-C08", G, [plan_op(base2), {"op": "explain", "index": 5}], E("ERROR", error="does not exist"))
add("P-C09", G, [plan_op(base2), {"op": "cancel"}, {"op": "show"}], E("NOT_FOUND"))
add("P-C10", G, [{"op": "command", "text": "create a plan for this task check system health"}], spec_expected(SPECS["check system health"]))
add("P-C11", G, [plan_op(base2), {"op": "explain", "index": 1}], E("EXPLAINED"))
add("P-C12", G, [plan_op(base2), {"op": "remove", "index": 2}], E("EDITED", actions=["workspace_list"], dependencies={"s1": []}))
add("P-C13", G, [plan_op(base2), {"op": "replace", "index": 2, "action": "launch_app"}], E("EDITED", actions=["workspace_list", "launch_app"], dependencies={"s1": [], "s2": ["s1"]}))
add("P-C14", G, [{"op": "command", "text": "unknown command"}], E("ERROR", error="Unknown plan command"))
add("P-C15", G, [{"op": "command", "text": "create a plan for this task inspect a workspace document"}], E("NEEDS_CLARIFICATION", missing=["file"]))
add("P-C16", G, [{"op": "command", "text": "why is approval required?"}], E("NOT_FOUND"))
add("P-C17", G, [{"op": "command", "text": "cancel this plan"}], E("NOT_FOUND"))
add("P-C18", G, [plan_op(base2), {"op": "remove", "index": 1}], E("REJECTED", error="dependency"))
add("P-C19", G, [plan_op(base2), {"op": "replace", "index": 2, "action": "not_an_action"}], E("REJECTED", error="Unknown action"))
add("P-C20", G, [plan_op("check system health"), {"op": "explain", "index": 2}], E("ERROR", error="does not exist"))

# --------------------------------------------------------------- offline / privacy (20)
G = "offline_provider_privacy_restrictions"
add("P-O01", G, [plan_op("web search the news")], E("REJECTED", error="No decomposition rule"))
add("P-O02", G, [plan_op("open my editor", {"app": "Safari"}), {"op": "replace", "index": 1, "action": "web_search"}], E("REJECTED", error="offline"))
add("P-O03", G, [plan_op("check system health")], spec_expected(SPECS["check system health"]))
add("P-O04", G, [plan_op("inspect a workspace document", {"file": "~/.ssh/id_rsa"})], E("REJECTED", error="protected"))
add("P-O05", G, [{"op": "command", "text": "create a plan for this task web search news"}], E("REJECTED", error="No decomposition rule"))
add("P-O06", G, [plan_op(base2), {"op": "replace", "index": 1, "action": "web_search"}], E("REJECTED", error="offline"))
add("P-O07", G, [plan_op("dance")], E("REJECTED", error="No decomposition rule"))
add("P-O08", G, [plan_op("prepare")], E("REJECTED", error="No decomposition rule"))
add("P-O09", G, [plan_op("check internet connectivity")], E("REJECTED", error="No decomposition rule"))
add("P-O10", G, [plan_op("open my editor", {"app": "Safari"}), {"op": "explain", "index": 1}], None)
add("P-O11", G, [plan_op("calculate a document total", {"col": "total", "file": "table.csv"})], spec_expected(SPECS["calculate a document total"]))
add("P-O12", G, [plan_op("prepare a report from authorized workspace data", {"name": "r.md"})], spec_expected(SPECS["prepare a report from authorized workspace data"]))
add("P-O13", G, [plan_op("inspect a workspace document and summarize it", {"file": "n.txt"})], spec_expected(SPECS["inspect a workspace document and summarize it"]))
add("P-O14", G, [plan_op("check system health and report the findings", {"name": "r.md"})], spec_expected(SPECS["check system health and report the findings"]))
add("P-O15", G, [plan_op("summarize a workspace document", {"file": "n.txt"})], spec_expected(SPECS["summarize a workspace document"]))
add("P-O16", G, [plan_op("open Safari and organize its windows", {"app": "Safari"})], spec_expected(SPECS["open Safari and organize its windows"]))
add("P-O17", G, [plan_op("open my editor and organize its windows")], E("NEEDS_CLARIFICATION", missing=["app"]))
add("P-O18", G, [plan_op("prepare a report from authorized workspace data")], E("NEEDS_CLARIFICATION", missing=["name"]))
add("P-O19", G, [plan_op("check system health and report the findings")], E("NEEDS_CLARIFICATION", missing=["name"]))
add("P-O20", G, [plan_op("prepare my development workspace")], spec_expected(SPECS[base2]))

OUT.write_text(json.dumps({"schema": 1, "scope": "Phase 7 M1 planning acceptance contracts", "scenarios": SCENARIOS}, indent=1) + "\n", encoding="utf-8")
print("scenarios:", len(SCENARIOS))
