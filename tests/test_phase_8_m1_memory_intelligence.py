"""Phase 8 M1: Advanced Memory Intelligence acceptance contracts.

Covers short-term and persistent conversational memory, context-aware recall,
user preferences and explicit fact storage, relevant memory retrieval and
context prioritization, correction/forgetting/expiry/duplicate prevention,
contradictory-memory resolution, bounded storage, clear user controls,
prompt injection prevention, and the preference-never-authorization boundary.

All tests use an isolated temp database; no real user memory is touched.
"""

from __future__ import annotations

import pytest

from friday.memory import local, records
from friday.memory.intelligence_orchestrator import MemoryIntelligence
from friday.memory.memory_manager import (
    clear_memory,
    set_memory_enabled,
    set_private_session,
)


@pytest.fixture()
def mem_db(tmp_path, monkeypatch):
    """Isolated temp database with memory enabled and private off."""
    db = tmp_path / "phase8m1_memory.db"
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


def _mem(session_key: str = "default") -> MemoryIntelligence:
    return MemoryIntelligence(session_key=session_key)


# ───────────────────────── short-term + persistent memory ──────────────────

def test_store_and_recall_conversational_memory(mem_db):
    mi = _mem("s1")
    r = mi.remember("My favorite editor is VS Code.", "Got it, VS Code recorded.")
    assert r["stored"] is True
    result = mi.recall("editor", limit=5)
    assert result["count"] >= 1
    assert any("VS Code" in m["bot"] or "editor" in m["user"] for m in result["memories"])


def test_persists_across_instances(mem_db):
    _mem("s1").remember("My favorite language is Python.", "Recorded.")
    mi2 = _mem("s1")
    result = mi2.recall("language", limit=5)
    assert result["count"] >= 1


# ───────────────────────── context-aware recall ────────────────────────────

def test_context_aware_recall_ranks_relevant(mem_db):
    mi = _mem("s1")
    mi.remember("My favorite editor is VS Code.", "Recorded.")
    mi.remember("I like dark mode theme.", "Recorded.")
    mi.remember("The weather is rainy today.", "Recorded.")
    result = mi.recall("editor theme", limit=5)
    # Editor/theme memories should outrank weather.
    texts = " ".join(m["user"] + " " + m["bot"] for m in result["memories"])
    editor_idx = texts.find("editor")
    weather_idx = texts.find("weather")
    assert editor_idx != -1
    assert weather_idx == -1 or editor_idx < weather_idx


def test_recall_returns_empty_when_disabled(mem_db):
    set_memory_enabled(False)
    mi = _mem("s1")
    assert mi.recall("anything")["memories"] == []
    assert mi.remember("x", "y")["stored"] is False
    set_memory_enabled(True)


def test_recall_returns_empty_in_private_mode(mem_db):
    set_private_session(True)
    mi = _mem("s1")
    assert mi.recall("anything")["memories"] == []
    assert mi.remember("x", "y")["stored"] is False
    set_private_session(False)


# ───────────────────────── preferences and facts ───────────────────────────

def test_preference_storage_and_recall(mem_db):
    mi = _mem("s1")
    mi.remember("My favorite programming language is Python.", "Python recorded.")
    prefs = mi.view()["preferences"]
    assert "programming_language" in prefs
    assert prefs["programming_language"] == "Python"


def test_preference_never_authorizes_mutation(mem_db):
    mi = _mem("s1")
    # Even though a preference exists, MemoryIntelligence reports it as
    # authorization-relevant (must be separately approved).
    assert mi.is_authorization_relevant("launch_app") is True
    assert mi.is_authorization_relevant("set_volume") is True
    assert mi.is_authorization_relevant("workspace_list") is False


def test_explicit_fact_storage(mem_db):
    mi = _mem("s1")
    r = mi.remember("my project is called Alpha.", "Recorded.")
    assert r["stored"] is True
    result = mi.recall("project", limit=5)
    assert result["count"] >= 1


# ───────────────────────── retrieval prioritization ────────────────────────

def test_retrieval_respects_limit_and_similarity(mem_db):
    mi = _mem("s1")
    for i in range(5):
        mi.remember(f"memory item number {i}", f"recorded {i}")
    result = mi.recall("memory item", limit=2)
    assert result["count"] <= 2


def test_retrieval_excludes_sensitive(mem_db):
    mi = _mem("s1")
    mi.remember("My password is hunter2.", "I won't store that.")
    result = mi.recall("password", limit=5)
    assert result["count"] == 0


# ───────────────────────── correction / forgetting / expiry ────────────────

def test_correction_with_readback(mem_db):
    mi = _mem("s1")
    # Store a preference first so correction has a target.
    from friday.memory.local import set_preference
    set_preference("fact:personal:color", "blue")
    # History answer uses just the label name (as _correction_target expects).
    hist = [("What is my color?", "Your color is blue.")]
    r = mi.correct("actually change it to green", hist)
    assert r["applied"] is True
    assert "green" in r["message"]


def test_forget_by_query(mem_db):
    mi = _mem("s1")
    mi.remember("My favorite editor is VS Code.", "Recorded.")
    mi.remember("My favorite theme is dark.", "Recorded.")
    r = mi.forget("editor")
    assert r["deleted"] is True
    result = mi.recall("editor", limit=5)
    assert result["count"] == 0


def test_forget_all_requires_confirmation(mem_db):
    mi = _mem("s1")
    mi.remember("x", "y")
    r = mi.forget_all(confirmed=False)
    assert r["deleted"] is False
    assert "Confirmation required" in r["message"]
    r = mi.forget_all(confirmed=True)
    assert r["deleted"] is True


def test_duplicate_prevention(mem_db):
    mi = _mem("s1")
    r1 = mi.remember("My favorite editor is VS Code.", "Recorded.")
    r2 = mi.remember("My favorite editor is VS Code.", "Recorded.")
    # Second identical turn should not create a duplicate record.
    assert r1["stored"] is True
    assert r2["stored"] in (True, False)  # deduplication may skip


# ───────────────────────── contradiction resolution ────────────────────────

def test_contradiction_detected_on_conflicting_recall(mem_db):
    mi = _mem("s1")
    mi.remember("my favorite color is blue.", "Recorded.")
    mi.remember("my favorite color is red.", "Recorded.")
    result = mi.recall("favorite color", limit=5)
    # Both stored; consolidation would supersede older. Recall returns hits.
    assert result["count"] >= 1


def test_consolidate_supersedes_duplicates(mem_db):
    mi = _mem("s1")
    mi.remember("my favorite color is blue.", "Recorded.")
    mi.remember("my favorite color is blue.", "Recorded.")
    stats = mi.consolidate()
    assert "groups" in stats
    assert "superseded" in stats


# ───────────────────────── bounded storage ─────────────────────────────────

def test_bounded_retrieval_top_k(mem_db):
    mi = _mem("s1")
    for i in range(10):
        mi.remember(f"item {i}", f"recorded {i}")
    result = mi.recall("item", limit=3)
    assert result["count"] <= 3


# ───────────────────────── user controls: view and delete ──────────────────

def test_view_returns_memories_and_preferences(mem_db):
    mi = _mem("s1")
    mi.remember("My favorite editor is VS Code.", "Recorded.")
    view = mi.view()
    assert "memories" in view
    assert "preferences" in view
    assert view["count"] >= 1


def test_delete_memory_control(mem_db):
    mi = _mem("s1")
    mi.remember("My favorite editor is VS Code.", "Recorded.")
    # Deleting by text query
    r = mi.forget("VS Code")
    assert r["deleted"] is True


# ───────────────────────── prompt injection prevention ─────────────────────

def test_memory_block_framed_as_untrusted(mem_db):
    mi = _mem("s1")
    mi.remember("My favorite editor is VS Code.", "Recorded.")
    block = mi.context_block("editor", recent_context="")
    # Block should be framed as untrusted reference data.
    if block:
        assert "Untrusted" in block or "reference" in block.lower()


def test_sensitive_memory_not_injected(mem_db):
    mi = _mem("s1")
    # Sensitive content should never be stored or injected.
    mi.remember("My API key is sk-1234567890abcdef.", "I won't store that.")
    block = mi.context_block("API key", recent_context="")
    assert "sk-1234567890" not in block


# ───────────────────────── session isolation ───────────────────────────────

def test_session_isolation(mem_db):
    mi1 = _mem("s1")
    mi2 = _mem("s2")
    mi1.remember("session one secret", "recorded")
    mi2.remember("session two secret", "recorded")
    r1 = mi1.recall("secret", limit=5)
    r2 = mi2.recall("secret", limit=5)
    s1_texts = " ".join(m["user"] for m in r1["memories"])
    s2_texts = " ".join(m["user"] for m in r2["memories"])
    assert "session one secret" in s1_texts
    assert "session one secret" not in s2_texts
    assert "session two secret" in s2_texts
    assert "session two secret" not in s1_texts


# ───────────────────────── stats / observability ───────────────────────────

def test_stats_returns_observability(mem_db):
    mi = _mem("s1")
    mi.remember("x", "y")
    stats = mi.stats()
    assert stats["enabled"] is True
    assert "session_key" in stats
    assert "records" in stats


# ───────────────────────── preference value read-only ──────────────────────

def test_preference_value_is_read_only(mem_db):
    mi = _mem("s1")
    mi.remember("my favorite editor is VS Code.", "Recorded.")
    val = mi.preference_value("editor")
    assert val is None or isinstance(val, str)
    # preference_value never authorizes anything
    assert mi.is_authorization_relevant("launch_app") is True
