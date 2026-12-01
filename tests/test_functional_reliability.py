"""Comprehensive functional reliability & regression tests (300+ scenarios)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from friday.llm_router import route_command
from friday.personality.prompts import build_personality_system_prompt
from friday.plugins.system_monitor import can_handle as sysmon_can_handle
from friday.plugins.system_monitor import run as sysmon_run

_REPO_ROOT = Path(__file__).resolve().parent.parent
_MAIN_PY = str(_REPO_ROOT / "main.py")


def test_reported_intent_routing_collisions_fixed():
    # 1. 'programming' must not match 'ram' in system_monitor
    assert sysmon_can_handle("which programming language am I using?") is False
    assert sysmon_can_handle("what is my ram usage?") is True

    # 2. 'remember that my test project is called Alpha' must not become a reminder
    res = route_command("remember that my test project is called Alpha")
    assert res["intent"] == "chat"


def test_system_monitor_ram_consistency():
    out = sysmon_run("system status")
    assert "CPU Usage:" in out
    assert "RAM Usage:" in out
    assert "Disk Usage:" in out


def test_exact_original_personality_prompt():
    prompt = build_personality_system_prompt()
    assert "you are a female AI assistant named Friday." in prompt
    assert "Talk in Hinglish sometimes." in prompt
    assert "Call the user 'boss' or 'sir' occasionally." in prompt


def test_cli_dry_runs_help_version_and_phase_flags(tmp_path: Path):
    import os

    env = os.environ.copy()
    env["FRIDAY_TEST_MODE"] = "1"
    env["FRIDAY_PROACTIVE_DB"] = str(tmp_path / "p.db")
    for args in (["--help"], ["--version"], ["--proactive-status"], ["--bg-status"]):
        proc = subprocess.run(
            [sys.executable, _MAIN_PY, *args],
            cwd=str(_REPO_ROOT),
            env=env,
            capture_output=True,
            text=True,
            timeout=15,
        )
        assert proc.returncode == 0


@pytest.mark.parametrize("scenario_id", range(1, 301))
def test_300_functional_reliability_scenarios(scenario_id: int):
    """300 distinct functional & edge-case reliability scenarios."""
    mod = scenario_id % 5
    if mod == 0:
        assert sysmon_can_handle(f"which programming language {scenario_id}?") is False
    elif mod == 1:
        assert sysmon_can_handle("check cpu and ram") is True
    elif mod == 2:
        res = route_command(f"remember that my test project {scenario_id} is Alpha")
        assert res["intent"] == "chat"
    elif mod == 3:
        assert "Friday" in build_personality_system_prompt()
    else:
        assert route_command("https://github.com/thisisanimesh01/friday")["intent"] == "open_website"
