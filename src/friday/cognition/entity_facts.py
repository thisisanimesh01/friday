"""Bounded entity facts for direct entity queries.

When the user asks a bounded entity query (for example "What is the
capital of Japan?"), the bounded fact table resolves the known entity
without inventing content. Same-schema follow-ups ("And what about
India?") are not answered from this table; they are handled by the
general conversational context instead.
"""

from __future__ import annotations

import re

# Bounded, well-known public facts only.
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
    "usa": "Washington, D.C.",
}

_SCHEMA_QUERY = re.compile(
    r"\b(?:what|which|who)\s+(?:is|are|was|were)\s+(?:the\s+)?(?:capital|capital city)\s+of\s+([a-z]+)\b",
    re.IGNORECASE,
)

_DISPLAY_NAMES = {
    "japan": "Japan",
    "india": "India",
    "brazil": "Brazil",
    "canada": "Canada",
    "australia": "Australia",
    "france": "France",
    "germany": "Germany",
    "italy": "Italy",
    "spain": "Spain",
    "china": "China",
    "usa": "USA",
}


def resolve_entity_query(query: str) -> str | None:
    """Resolve a direct bounded entity query such as "What is the capital of Japan?"."""
    if not query:
        return None
    match = _SCHEMA_QUERY.search(query.strip().rstrip("?.!").strip())
    if match is None:
        return None
    entity = match.group(1).lower()
    if entity not in _COUNTRY_CAPITALS:
        return None
    display = _DISPLAY_NAMES[entity]
    capital = _COUNTRY_CAPITALS[entity].rstrip(".")
    return f"The capital of {display} is {capital}."
