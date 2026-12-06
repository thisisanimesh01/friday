"""Phase 3.4 — Relationship & Context Continuity regression tests.

Synthetic and isolated to a temporary database; no real user memory is touched.
Verifies explicit-only entity/relationship tracking, aliases, attribution,
cross-session + multilingual continuity, corrections, deletion/stale links,
ambiguity/abstention, cross-attribution prevention, and privacy gates.
"""

from __future__ import annotations

import pytest

from friday.memory import local, records, relationships
from friday.memory.memory_manager import (
    build_memory_prompt_block,
    clear_memory,
    delete_memory,
    hybrid_retrieve,
    relationship_stats,
    resolve_entity,
    set_memory_enabled,
    set_private_session,
    store_memory,
)


@pytest.fixture()
def temp_db(tmp_path, monkeypatch):
    db = tmp_path / "phase34_memory.db"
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


def _restart():
    records.invalidate()
    local.init_db()


# ── Explicit entity extraction (no invention) ─────────────────────────────────

def test_extracts_explicit_entities_only(temp_db):
    store_memory("my name is Anvesh", "hi")
    store_memory("my project is Project Helios", "noted")
    store_memory("my favorite color is black", "noted")
    store_memory("my goal is to run a marathon", "noted")
    types = {e["entity_type"] for e in local.list_entities(status="active")}
    assert {"person", "project", "preference", "goal"} <= types


def test_no_entity_for_neutral_statement(temp_db):
    store_memory("the weather is nice today", "ok")
    assert local.list_entities(status="active") == []


def test_never_infers_sensitive_attributes(temp_db):
    store_memory("I think the food was great", "ok")
    # No sensitive entity types are ever produced.
    assert all(e["entity_type"] in {"person", "project", "preference", "goal", "activity"}
               for e in local.list_entities(status="active"))


# ── Aliases ───────────────────────────────────────────────────────────────────

def test_alias_is_attached(temp_db):
    import json

    store_memory("Project Helios, also known as Helios One", "noted")
    aliases: list[str] = []
    for e in local.list_entities(status="active"):
        aliases += json.loads(e["aliases"] or "[]")
    assert "helios one" in aliases


def test_alias_resolves_query(temp_db):
    store_memory("my name is Anvesh", "hi")
    store_memory("Anvesh, also known as Avi", "hi")
    res = resolve_entity("tell me about avi")
    assert res.ok and res.kind == "explicit"


# ── Attribution & cross-attribution prevention ────────────────────────────────

def test_person_links_to_project_and_preference(temp_db):
    store_memory("my name is Anvesh", "hi")
    store_memory("my project is Project Helios", "noted")
    store_memory("my favorite color is black", "noted")
    stats = relationship_stats()
    assert stats["entities"] >= 3
    assert stats["links"] >= 2


def test_fact_not_attributed_across_entities(temp_db):
    store_memory("my name is Anvesh", "hi")
    store_memory("my project is Project Helios", "noted")
    store_memory("my favorite color is black", "noted")
    helios = relationships._eid("project", "project helios")
    anvesh = relationships._eid("person", "anvesh")
    color = relationships._eid("preference", "color")
    assert helios != anvesh
    # Query resolves to the project, not the person.
    res = resolve_entity("project helios")
    assert res.ok and res.eid == helios
    # The person's colour preference is not attributed to the project.
    assert relationships.related_record_uids(color) != relationships.related_record_uids(helios)


def test_similar_names_not_conflated(temp_db):
    store_memory("my name is Anvesh", "hi")
    store_memory("my name is Anvesh Kumar", "hi")
    # Exact-name resolution keeps the two similar names distinct (no conflation).
    r1 = resolve_entity("tell me about anvesh")
    assert r1.ok and r1.eid == relationships._eid("person", "anvesh")
    assert r1.eid != relationships._eid("person", "anvesh kumar")


# ── Ambiguity / pronoun abstention ────────────────────────────────────────────

def test_ambiguous_pronoun_abstains(temp_db):
    store_memory("my name is Anvesh", "hi")
    store_memory("my project is Project Helios", "noted")
    res = resolve_entity("what about it?", recent_context="anvesh and project helios")
    assert not res.ok or res.kind == "ambiguous"


def test_unique_pronoun_resolves(temp_db):
    store_memory("my name is Anvesh", "hi")
    store_memory("my project is Project Helios", "noted")
    res = resolve_entity("what about it?", recent_context="we discussed project helios")
    assert res.ok and res.kind == "pronoun"


# ── Cross-session & multilingual continuity ───────────────────────────────────

def test_cross_session_continuity(temp_db):
    store_memory("my name is Anvesh", "hi")
    _restart()
    store_memory("my project is Project Helios", "noted")
    # The project links to the pre-existing (same) person entity across restart.
    assert relationship_stats()["links"] >= 1
    assert resolve_entity("anvesh").ok


def test_multilingual_reference_continuity(temp_db):
    store_memory("mera naam Anvesh hai", "hi")
    store_memory("mera pasandida rang kala hai", "noted")
    _restart()
    store_memory("my project is Project Helios", "noted")
    assert resolve_entity("anvesh").ok
    assert relationship_stats()["links"] >= 1


# ── Corrections / deletion / stale links ──────────────────────────────────────

def test_correction_updates_entity_without_stale(temp_db):
    store_memory("my project is Project Helios", "noted")
    rec = [r for r in records.active_records() if "helios" in r.content.lower()][0]
    records.correct(rec.uid, "my project is Project Zephyr")
    records.invalidate()
    contents = [h.user for h in hybrid_retrieve("my project", top_k=5, min_relevance=0.05)]
    assert all("helios" not in c.lower() for c in contents)
    assert any("zephyr" in c.lower() for c in contents)


def test_delete_removes_entities_and_links(temp_db):
    store_memory("my name is Anvesh", "hi")
    store_memory("my project is Project Helios", "noted")
    before = relationship_stats()
    assert delete_memory("Helios") is True
    records.invalidate()
    after = relationship_stats()
    assert after["entities"] < before["entities"]
    # No indirect retrieval of the deleted project.
    assert hybrid_retrieve("project helios", top_k=5, min_relevance=0.05) == []
    # Stale link cannot surface the forgotten record.
    helios = relationships._eid("project", "project helios")
    assert relationships.related_record_uids(helios) == set()


def test_permanent_forget_removes_associated_links(temp_db):
    store_memory("my name is Anvesh", "hi")
    store_memory("my favorite color is black", "noted")
    store_memory("my project is Project Helios", "noted")
    delete_memory("black")
    records.invalidate()
    # The forgotten preference's record is not retrievable via its entity link.
    color = relationships._eid("preference", "color")
    uids = relationships.related_record_uids(color)
    for uid in uids:
        rec = records.get(uid)
        assert rec is None or rec.status != "active"


# ── Privacy gates ─────────────────────────────────────────────────────────────

def test_private_session_cannot_read_or_persist_relationships(temp_db, monkeypatch):
    store_memory("my name is Anvesh", "hi")
    set_private_session(True)
    records.invalidate()
    before = relationship_stats()
    assert store_memory("my project is Project Helios", "noted") is None
    assert resolve_entity("anvesh").ok is False
    records.invalidate()
    assert relationship_stats()["entities"] == before["entities"]
    set_private_session(False)


def test_memory_disabled_blocks_relationships(temp_db):
    store_memory("my name is Anvesh", "hi")
    set_memory_enabled(False)
    records.invalidate()
    before = relationship_stats()["entities"]
    store_memory("my project is Project Helios", "noted")
    assert relationship_stats()["entities"] == before
    set_memory_enabled(True)


# ── Untrusted framing + token budget preserved ────────────────────────────────

def test_relationship_context_untrusted_and_budgeted(temp_db):
    store_memory("my name is Anvesh", "hi")
    store_memory("my project is Project Helios", "noted")
    block = build_memory_prompt_block("what about it?", recent_context="we discussed project helios")
    assert block
    assert "Untrusted Memory Context" in block
    from friday.memory import retrieval

    assert retrieval.estimate_tokens(block) <= retrieval.RetrievalConfig.from_env().token_budget + 120
