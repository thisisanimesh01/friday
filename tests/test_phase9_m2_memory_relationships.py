"""Phase 9 M2 — Behavioral tests for memory relationship extraction.

Covers the previously untested production paths in
``friday.memory.relationships`` (explicit entity/alias/relation extraction and
conservative query resolution).
"""

from __future__ import annotations

from friday.memory import relationships as rel


def test_extract_entities_name():
    result = rel.extract_entities("my name is Alice")
    assert result == [("person", "alice", [])]


def test_extract_entities_project():
    result = rel.extract_entities("my project is Acme")
    assert result == [("project", "acme", [])]


def test_extract_entities_preference():
    result = rel.extract_entities("my favorite color is blue")
    assert len(result) == 1
    assert result[0][0] == rel.EntityType.PREFERENCE


def test_extract_entities_goal():
    result = rel.extract_entities("my goal is to ship the release")
    assert len(result) == 1
    assert result[0][0] == rel.EntityType.GOAL


def test_extract_entities_activity():
    result = rel.extract_entities("i work at Acme")
    assert result == [("activity", "acme", [])]


def test_extract_entities_ignores_plain_text():
    assert rel.extract_entities("hello there") == []


def test_extract_alias():
    assert rel.extract_alias("Alice also known as Al") == ("alice", "al")


def test_extract_alias_none_for_non_alias_text():
    assert rel.extract_alias("hello there") is None


def test_extract_relation():
    assert rel.extract_relation("Alice is my friend Bob") == ("alice", "friend", "bob")


def test_extract_relation_none_for_non_relation_text():
    assert rel.extract_relation("hello there") is None


def test_resolve_query_entity_abstains_when_memory_disabled(monkeypatch):
    monkeypatch.setattr(rel, "_enabled", lambda: False)
    resolution = rel.resolve_query_entity("who is Alice")
    assert resolution.ok is False
    assert resolution.kind == "none"
    assert resolution.candidates == []
