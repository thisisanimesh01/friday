"""FRIDAY H.3 — Bounded multilingual memory parsing and handling.

Language-independent memory (H.3 §3): an equivalent fact expressed in English,
Romanized Hinglish or Hindi (Devanagari) must resolve to the same canonical
memory key, while the user's original value, names and meaningful spelling are
preserved verbatim.

This module provides a *general* (non exact-sentence) parser for common
multilingual memory statements:

  * assertion  — "mera pasandida rang kaala hai" / "मेरा पसंदीदा रंग काला है"
  * recall     — "mera pasandida rang kya hai" / "मेरा पसंदीदा रंग क्या है"
  * forget     — "mera pasandida rang bhool jao" / "भूल जाओ"
  * remember   — "yaad rakho ki ..." / "याद रखो ..."

It performs **verified database readback** before acknowledging any write,
update or delete, requests clarification for incomplete statements (never
creating malformed records), and preserves the previous valid value when an
update cannot be stored. It is disabled-aware and private-session aware through
the memory manager primitives it calls.

The parser never transliterates values and never merges distinct entities: only
the fact *label* is canonicalized (via :func:`friday.memory.normalize.canonical_fact_key`).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

from friday.memory.normalize import canonical_fact_key

# Possessive / copula / postposition fillers (label side only).
_POSSESSIVE = r"(?:mera|meri|mere|मेरा|मेरी|मेरे)"
_COPULA = r"(?:hai|है|hoon|हूँ)"
_LABEL_TOKEN = r"[A-Za-z\u0900-\u097F]+"

# yaad rakho / याद रखो (remember)
_REMEMBER_RE = re.compile(
    rf"^\s*(?:friday\s*,?\s*)?(?:mujhe\s+)?(?:yaad\s+rakho|yaad\s+rakhe|"
    rf"yaad\s+rakhna|याद\s+रखो|याद\s+रखना)\s*(?:ki\s+|कि\s+)?(?P<fact>.+?)\s*[?!.]*$",
    re.IGNORECASE,
)
# bhool jao / भूल जाओ (forget a specific label)
_FORGET_RE = re.compile(
    rf"^\s*(?:friday\s*,?\s*)?{_POSSESSIVE}\s+(?P<label>{_LABEL_TOKEN}(?:\s+{_LABEL_TOKEN}){{0,3}}?)"
    rf"\s+(?:bhool\s+jao|bhul\s+jao|भूल\s+जाओ|भुल\s+जाओ)\s*[?!.]*$",
    re.IGNORECASE,
)
# <possessive> <label...> kya hai / क्या है (recall)
_RECALL_RE = re.compile(
    rf"^\s*(?:friday\s*,?\s*)?{_POSSESSIVE}\s+(?P<label>{_LABEL_TOKEN}(?:\s+{_LABEL_TOKEN}){{0,3}}?)"
    rf"\s+(?:kya|kyaa|क्या)\s+(?:hai|है)\s*[?!.]*$",
    re.IGNORECASE,
)
# <possessive> <label...> <copula> (assertion); value captured non-greedily.
_ASSERT_RE = re.compile(
    rf"^\s*(?:friday\s*,?\s*)?{_POSSESSIVE}\s+(?P<body>{_LABEL_TOKEN}(?:\s+{_LABEL_TOKEN}){{0,5}}?)"
    rf"\s+{_COPULA}\s*[?!.]*$",
    re.IGNORECASE,
)
# <possessive> <label...> with no value/copula/question -> incomplete assertion.
_INCOMPLETE_ASSERT_RE = re.compile(
    rf"^\s*(?:friday\s*,?\s*)?{_POSSESSIVE}\s+(?P<label>{_LABEL_TOKEN}(?:\s+{_LABEL_TOKEN}){{0,3}}?)"
    rf"\s*[?!.]*$",
    re.IGNORECASE,
)

# Tokens that belong to the label side (lexicon handled separately).
_FILLER_TOKENS = frozenset({
    "mera", "meri", "mere", "मेरा", "मेरी", "मेरे",
    "pasandida", "pasandeeda", "pasand", "पसंदीदा", "पसंद",
    "favourite", "favorite", "preferred",
})

_INCOMPLETE_VALUES = frozenset({
    "something", "stuff", "thing", "things", "n/a", "na", "none", "nothing",
    "tbd", "todo", "xxx", "...", "…", "-", "--", "kuch", " kuch", "koi",
})


@dataclass
class ParsedMemory:
    """A parsed multilingual memory statement (never executed)."""

    kind: str                 # assert | recall | forget | remember
    label: str = ""           # canonical English label (assert/recall/forget)
    value: str = ""           # original, verbatim value (assert) or fact (remember)
    raw: str = ""             # original user text


def _is_incomplete(value: str) -> bool:
    v = (value or "").strip()
    if not v:
        return True
    if re.fullmatch(r"[\s.,?…\-–—_,;:!]+", v):
        return True
    return v.casefold() in _INCOMPLETE_VALUES


def _split_label_value(body: str) -> tuple[str, str]:
    """Split an assertion body into (label tokens, value tokens).

    The label is the leading run of tokens that are fillers or known label
    lexicon words; the value is the remainder (preserved verbatim).
    """
    from friday.memory.normalize import _MULTILINGUAL_LABEL

    tokens = body.split()
    label_tokens: list[str] = []
    idx = 0
    while idx < len(tokens):
        tok = tokens[idx]
        if tok.casefold() in _FILLER_TOKENS or tok.casefold() in _MULTILINGUAL_LABEL:
            label_tokens.append(tok)
            idx += 1
        else:
            break
    value_tokens = tokens[idx:]
    return " ".join(label_tokens), " ".join(value_tokens)


def parse_multilingual(text: str) -> Optional[ParsedMemory]:
    """Parse a multilingual memory statement, or return ``None``.

    General patterns only (no exact-sentence exceptions). English statements are
    handled by the existing English memory path; this returns ``None`` for them.
    """
    if not text or not isinstance(text, str):
        return None
    raw = text.strip()
    cleaned = raw.rstrip(".?!").strip()
    if not cleaned:
        return None

    m = _REMEMBER_RE.match(raw)
    if m:
        fact = m.group("fact").strip()
        if not fact or _is_incomplete(fact):
            return ParsedMemory("remember", raw=raw)
        return ParsedMemory("remember", value=fact, raw=raw)

    m = _FORGET_RE.match(raw)
    if m:
        label = canonical_fact_key(m.group("label"))
        if not label:
            return None
        return ParsedMemory("forget", label=label, raw=raw)

    m = _RECALL_RE.match(raw)
    if m:
        label = canonical_fact_key(m.group("label"))
        if not label:
            return None
        return ParsedMemory("recall", label=label, raw=raw)

    m = _ASSERT_RE.match(raw)
    if m:
        label_part, value_part = _split_label_value(m.group("body"))
        label = canonical_fact_key(label_part)
        if not label:
            return None
        return ParsedMemory("assert", label=label, value=value_part.strip(), raw=raw)

    m = _INCOMPLETE_ASSERT_RE.match(raw)
    if m:
        label = canonical_fact_key(m.group("label"))
        if not label:
            return None
        return ParsedMemory("assert", label=label, value="", raw=raw)

    return None


def handle_multilingual_memory(text: str) -> Optional[str]:
    """Handle a multilingual memory statement with verified readback.

    Returns a response string, or ``None`` if ``text`` is not a multilingual
    memory statement (so the caller can fall through to the English path).
    """
    parsed = parse_multilingual(text)
    if parsed is None:
        return None

    from friday.memory.intelligence import should_store_memory
    from friday.memory.memory_manager import (
        get_user_preferences,
        is_memory_enabled,
        lookup_preference,
        store_memory,
    )
    from friday.memory.local import delete_preference, set_preference

    if not is_memory_enabled():
        return "Persistent memory is disabled for this session."

    if parsed.kind == "remember":
        fact = parsed.value
        if not fact or _is_incomplete(fact):
            return "I didn't catch what I should remember — could you tell me the full fact?"
        if len(fact) > 200 or not should_store_memory(fact, "Recorded.")[0]:
            return "I couldn't store that memory."
        response = f"I'll remember that {fact}."
        if store_memory(fact, response, deduplicate=False) is not None:
            return response
        return "I couldn't store that memory."

    key = f"fact:personal:{parsed.label}"

    if parsed.kind == "assert":
        value = parsed.value
        if _is_incomplete(value):
            return f"I didn't catch what your {parsed.label} is — could you tell me the value?"
        if len(value) > 200 or not should_store_memory(value, "Recorded.")[0]:
            return "I couldn't store that as a personal fact."
        if set_preference(key, value) and get_user_preferences().get(key) == value:
            return f"I'll remember that your {parsed.label} is {value}."
        return "I couldn't store that as a personal fact."

    if parsed.kind == "recall":
        value = lookup_preference(get_user_preferences(), key)
        if value:
            return f"Your {parsed.label} is {value}."
        return f"I don't know your {parsed.label}."

    if parsed.kind == "forget":
        existed = key in get_user_preferences()
        delete_preference(key)
        if key not in get_user_preferences():
            return f"I've forgotten your {parsed.label}."
        return f"I couldn't forget your {parsed.label}."

    return None