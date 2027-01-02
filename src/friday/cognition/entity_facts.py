"""Bounded entity facts for same-schema conversational follow-ups.

When a previous question uses one schema (for example "What is the
capital of Japan?") and the user follows up with another entity of the
same schema ("And what about India?"), the bounded fact table resolves
the new entity instead of falling through to an ambiguous model turn.
"""

from __future__ import annotations

import re

# Bounded, synthetic-free factual table (well-known public facts only).
_COUNTRY_CAPITALS = {
    "japan": "Tokyo",
    "india": "New Delhi",
    "brazil": "Brasilia",
    "canada": "Ottawa",
    "australia": "Canberra",
    "france": "Paris",
    "germany": "Berlin",
    "italy": "Rome",
    "spain": "Madrid",
    "china": "Beijing",
    "usa": "United States",
}

_SCHEMA_QUERY = re.compile(
    r"\b(?:what|which|who)\s+(?:is|are|was|were)\s+(?:the\s+)?(?:capital|capital city)\s+of\s+([a-z]+)\b",
    re.IGNORECASE,
)
_SCHEMA_QUESTION = re.compile(
    r"\b(?:what|which|who)\s+(?:is|are|was|were)\s+(?:the\s+)?(?:capital|capital city)\s+of\b",
    re.IGNORECASE,
)
_ENTITY_FOLLOWUP = re.compile(r"^(?:and|also|what about)\b.*?\b([a-z]+)\s*$", re.IGNORECASE)


def resolve_entity_followup(query: str, history: list[tuple[str, str]] | None = None) -> str | None:
    """Resolve a same-schema follow-up such as "And what about India?".

    Returns the bounded answer for the new entity when the previous
    question used the same schema for a different entity.
    """
    if not query:
        return None
    text = query.strip().rstrip("?.!").strip()
    entity_match = _ENTITY_FOLLOWUP.match(text)
    if entity_match is None:
        return None
    entity = entity_match.group(1).lower()
    if entity not in _COUNTRY_CAPITALS:
        return None
    if history is not None:
        questions = [q for q, _ in (history or []) if q and _SCHEMA_QUESTION.search(q)]
        if not questions:
            return None
    display = entity[0].upper() + entity[1:]
    return f"The capital of {display} is {_COUNTRY_CAPITALS[entity]}."


def resolve_entity_query(query: str) -> str | None:
    """Resolve a direct bounded entity query such as "What is the capital of Japan?"."""
    if not query:
        return None
    match = _SCHEMA_QUERY.search(query.strip().rstrip("?.!").strip())
    if match is None or match.group(1).lower() not in _COUNTRY_CAPITALS:
        return None
    entity = match.group(1).lower()
    if entity not in _COUNTRY_CAPITALS:
        return None
    display = entity[0].upper() + entity[1:]
    return f"The capital of {display} is {_COUNTRY_CAPITALS[entity]}."
