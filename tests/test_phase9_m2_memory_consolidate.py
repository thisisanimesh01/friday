"""Phase 9 M2 — Behavioral tests for the memory consolidation module.

Covers the previously untested production path in
``friday.memory.consolidate`` (``consolidate``, ``verify_counts`` and
``permanent_forget_all`` fail-closed behavior) using a disposable database.
"""

from __future__ import annotations

import pytest

from friday.memory import local, records
from friday.memory.consolidate import consolidate as consolidate_module_fn
from friday.memory.consolidate import permanent_forget_all, verify_counts
from friday.memory.memory_manager import (
    clear_memory,
    set_memory_enabled,
    set_private_session,
)


@pytest.fixture()
def temp_db(tmp_path, monkeypatch):
    db = tmp_path / "phase9_m2_memory.db"
    monkeypatch.setattr(local, "DB", str(db))
    local.init_db()
    records.invalidate()
    set_memory_enabled(True)
    set_private_session(False)
    clear_memory()
    records.invalidate()
    yield str(db)
    set_private_session(False)
    set_memory_enabled(True)
    records.invalidate()


def test_consolidate_without_records_reports_zeroes(temp_db):
    result = consolidate_module_fn()
    assert result == {"groups": 0, "superseded": 0, "kept": 0}


def test_verify_counts_reports_all_stores(temp_db):
    counts = verify_counts()
    assert set(counts) == {"conversations", "preferences", "records", "entities", "links"}
    assert all(value == 0 for value in counts.values())


def test_permanent_forget_all_fails_closed_when_disabled(monkeypatch):
    monkeypatch.setattr("friday.memory.consolidate._enabled", lambda: False)
    result = permanent_forget_all()
    assert result["ok"] is False
    assert "reason" in result


def test_consolidate_fails_closed_when_disabled(monkeypatch):
    monkeypatch.setattr("friday.memory.consolidate._enabled", lambda: False)
    assert consolidate_module_fn() == {"groups": 0, "superseded": 0, "kept": 0}
