"""Tests and 40 validation scenarios for Phase 10.3 Contextual Awareness & Suggestions."""

from __future__ import annotations

import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from friday.macos.registry import default_registry
from friday.memory.memory_manager import (
    is_memory_enabled,
    is_private_session,
    set_memory_enabled,
    set_private_session,
)
from friday.proactive import (
    ContextEngine,
    ProactiveManager,
    ProactiveSecurityError,
    ReminderService,
    TaskPriority,
    TriggerSpec,
    TriggerType,
    detect_local_timezone,
    parse_schedule_text,
)

_REPO_ROOT = Path(__file__).resolve().parent.parent
_MAIN_PY = str(_REPO_ROOT / "main.py")


def test_local_timezone_detection_and_asia_kolkata(monkeypatch):
    monkeypatch.setenv("TZ", "Asia/Kolkata")
    assert detect_local_timezone() == "Asia/Kolkata"
    parsed = parse_schedule_text("standup tomorrow at 9am")
    assert parsed.timezone_name == "Asia/Kolkata"
    assert "+05:30" in (parsed.run_at_iso or "")


def test_context_engine_disabled_by_default_and_advisory_only(tmp_path: Path):
    now = [datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc)]
    mgr = ProactiveManager(db_path=tmp_path / "c.db", clock=lambda: now[0])
    eng = ContextEngine()
    assert eng.enabled is False
    with pytest.raises(ProactiveSecurityError):
        eng.evaluate_context(mgr)

    eng.enable()
    mgr.schedule_task(
        "overdue_job",
        "noop",
        trigger=TriggerSpec(TriggerType.TIME, run_at_iso=(now[0] - timedelta(minutes=10)).isoformat()),
    )
    suggestions = eng.evaluate_context(mgr, authorized_projects=["/ws/app"], recent_topics=["refactoring"])
    assert len(suggestions) >= 3
    assert all(s.advisory_only is True for s in suggestions)
    assert suggestions[0].category == "overdue_task"


def test_quiet_hours_cooldown_dismissal_and_private_session(tmp_path: Path):
    now = [datetime(2026, 12, 2, 23, 0, tzinfo=timezone.utc)]
    mgr = ProactiveManager(db_path=tmp_path / "c.db", clock=lambda: now[0])
    eng = ContextEngine(cooldown_seconds=300.0, timezone_name="UTC")
    eng.enable()
    eng.set_quiet_hours(22, 7)

    # Quiet hours suppress suggestions
    assert eng.evaluate_context(mgr, recent_topics=["python"]) == []

    # Outside quiet hours
    now[0] = datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc)
    s1 = eng.evaluate_context(mgr, recent_topics=["python"])
    assert len(s1) == 1

    # Cooldown suppresses duplicate
    assert eng.evaluate_context(mgr, recent_topics=["python"]) == []

    # After cooldown, dismissal still suppresses
    now[0] += timedelta(seconds=301)
    eng.dismiss(s1[0].suggestion_id)
    assert eng.evaluate_context(mgr, recent_topics=["python"]) == []

    # Private session suppresses
    was_priv = is_private_session()
    try:
        set_private_session(True)
        assert eng.evaluate_context(mgr, recent_topics=["other"]) == []
    finally:
        set_private_session(was_priv)


def test_cli_timezone_and_registry_status(monkeypatch):
    res = default_registry.execute(name="context_suggestions_status")
    assert res.success is True
    assert res.data["advisory_only"] is True

    proc = subprocess.run(
        [sys.executable, _MAIN_PY, "--parse-reminder", "kal subah 9 baje standup"],
        cwd=str(_REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert proc.returncode == 0
    assert "Reminder Preview" in proc.stdout


@pytest.mark.parametrize("scenario_id", range(1, 41))
def test_40_contextual_suggestion_scenarios(tmp_path: Path, monkeypatch, scenario_id: int):
    """40 validation scenarios for Phase 10.3 Contextual Awareness & Timezones."""
    now = [datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc)]
    mgr = ProactiveManager(db_path=tmp_path / f"c_{scenario_id}.db", clock=lambda: now[0])
    eng = ContextEngine(cooldown_seconds=60.0, timezone_name="UTC")
    eng.enable()

    if scenario_id == 1:
        monkeypatch.setenv("TZ", "Asia/Kolkata")
        assert "+05:30" in (parse_schedule_text("at 9am", now=now[0]).run_at_iso or "")
    elif scenario_id == 2:
        monkeypatch.setenv("TZ", "America/New_York")
        assert "-05:00" in (parse_schedule_text("at 9am", now=now[0]).run_at_iso or "")
    elif scenario_id == 3:
        monkeypatch.setenv("TZ", "Europe/London")
        assert detect_local_timezone() == "Europe/London"
    elif scenario_id == 4:
        # Schedule conflict detection
        mgr.schedule_task("t1", "a", trigger=TriggerSpec(TriggerType.TIME, run_at_iso=(now[0] + timedelta(minutes=10)).isoformat()))
        mgr.schedule_task("t2", "a", trigger=TriggerSpec(TriggerType.TIME, run_at_iso=(now[0] + timedelta(minutes=15)).isoformat()))
        sugs = eng.evaluate_context(mgr)
        assert any(s.category == "schedule_conflict" for s in sugs)
    elif scenario_id == 5:
        was_mem = is_memory_enabled()
        try:
            set_memory_enabled(False)
            assert eng.evaluate_context(mgr, recent_topics=["secret"]) == []
        finally:
            set_memory_enabled(was_mem)
    elif scenario_id == 6:
        sugs = eng.evaluate_context(mgr, recent_topics=["me and she"])
        assert "me and she" not in sugs[0].title.lower()
    elif scenario_id == 7:
        sugs = eng.evaluate_context(mgr, recent_topics=["test\x00\x01"])
        assert "\x00" not in sugs[0].title
    elif scenario_id == 8:
        sugs = eng.evaluate_context(mgr, authorized_projects=["/ws/myproj"])
        assert sugs[0].category == "project_continuation"
    elif scenario_id == 9:
        sugs = eng.evaluate_context(mgr, recent_topics=["topicA"])
        eng.record_feedback(sugs[0].suggestion_id, useful=False)
        now[0] += timedelta(seconds=120)
        assert eng.evaluate_context(mgr, recent_topics=["topicA"]) == []
    elif scenario_id == 10:
        eng.set_quiet_hours(9, 11)
        assert eng.evaluate_context(mgr, recent_topics=["topicA"]) == []
    else:
        mgr.schedule_task(
            f"od_{scenario_id}",
            "noop",
            trigger=TriggerSpec(TriggerType.TIME, run_at_iso=(now[0] - timedelta(minutes=5)).isoformat()),
            priority=TaskPriority.HIGH,
        )
        sugs = eng.evaluate_context(mgr, reminder_service=ReminderService(mgr))
        assert len(sugs) >= 1 and sugs[0].advisory_only is True


def test_quiet_hours_are_local_and_suggestion_detail_uses_sanitized_names(tmp_path):
    now = [datetime(2026, 12, 2, 17, 0, tzinfo=timezone.utc)]
    manager = ProactiveManager(db_path=tmp_path / "synthetic.db", clock=lambda: now[0])
    engine = ContextEngine(timezone_name="Asia/Kolkata")
    engine.enable()
    engine.set_quiet_hours(22, 7)
    manager.schedule_task(
        "Synthetic task\x00", "noop",
        trigger=TriggerSpec(TriggerType.TIME, run_at_iso=(now[0] - timedelta(minutes=10)).isoformat()),
    )
    assert engine.evaluate_context(manager) == []
    now[0] += timedelta(hours=9)
    suggestions = engine.evaluate_context(manager)
    assert len(suggestions) == 1
    assert "\x00" not in suggestions[0].detail
