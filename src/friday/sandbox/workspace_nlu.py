"""Deterministic parsing for natural-language workspace operations.

This module contains no model or network calls. It converts supported English
sentences into arguments for the existing sandboxed workspace operations. The
parser is intentionally conservative: unmatched input falls through to the
normal conversation path instead of being guessed at.
"""

from __future__ import annotations

import re

from friday.security import privacy_guard

_FILENAME = r"(?:[A-Za-z0-9._-]+/)*[A-Za-z0-9._-]+\.(?:txt|md|csv|json|log)"
_LEAD = r"(?:please\s+|kindly\s+)?"
_END = r"[.?!।]?\s*$"
_ADJECTIVES = r"(?:(?:test|sample|new|draft|temp|temporary|simple|small|my|the)\s+)*"

_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("mkdir", re.compile(
        rf"^{_LEAD}(?:create|make|add|new)\s+(?:a\s+|an\s+)?{_ADJECTIVES}?(?:folder|directory)\s+(?:called|named|as)\s+"
        rf"(?P<path>[A-Za-z0-9._-]+(?:/[A-Za-z0-9._-]+)*){_END}",
        re.IGNORECASE,
    )),
    ("read", re.compile(
        rf"^{_LEAD}(?:read|show|open|display)\s+(?:the\s+)?(?:contents?\s+of\s+)?"
        rf"(?:the\s+)?(?:workspace\s+)?(?:file\s+)?(?P<path>{_FILENAME}){_END}",
        re.IGNORECASE,
    )),
    ("read", re.compile(
        rf"^{_LEAD}(?:what\s+does|what(?:'s|\s+is)\s+in|show\s+me\s+the\s+contents\s+of|"
        rf"read\s+the\s+contents\s+of)\s+(?:the\s+)?(?P<path>{_FILENAME}){_END}",
        re.IGNORECASE,
    )),
    ("list", re.compile(
        rf"^{_LEAD}(?:list|show|display)\s+(?:all\s+)?(?:the\s+)?(?:files?\s+in\s+)?"
        rf"(?:my\s+|the\s+|authorized\s+|approved\s+)?workspace(?:\s+files?)?{_END}",
        re.IGNORECASE,
    )),
    ("list", re.compile(
        rf"^{_LEAD}(?:what\s+files?\s+are\s+in|list\s+of\s+files\s+in|show\s+me\s+(?:all\s+)?"
        rf"(?:the\s+)?(?:files|contents)\s+in)\s+(?:my\s+|the\s+|authorized\s+|approved\s+)?workspace{_END}",
        re.IGNORECASE,
    )),
    ("list", re.compile(rf"^{_LEAD}(?:ls|dir)\s+(?:the\s+)?workspace{_END}", re.IGNORECASE)),
    ("append", re.compile(
        rf"^{_LEAD}(?:append|add)\s+(?P<content>.+?)\s+(?:to|at\s+the\s+end\s+of|into)\s+"
        rf"(?:the\s+)?(?:file|note|document)\s+(?:called\s+|named\s+)?(?P<path>{_FILENAME}){_END}",
        re.IGNORECASE | re.DOTALL,
    )),
    ("append", re.compile(
        rf"^{_LEAD}(?:append|add)\s+(?P<content>.+?)\s+to\s+(?P<path>{_FILENAME}){_END}",
        re.IGNORECASE | re.DOTALL,
    )),
    ("update", re.compile(
        rf"^{_LEAD}(?:update|replace|overwrite|change)\s+(?:the\s+)?(?:file|note|document)\s+"
        rf"(?:called\s+|named\s+)?(?P<path>{_FILENAME})\s+"
        rf"(?:with|to|by\s+setting\s+it\s+to)\s*(?::|=)?\s*(?P<content>.+?){_END}",
        re.IGNORECASE | re.DOTALL,
    )),
    ("update", re.compile(
        rf"^{_LEAD}update\s+(?P<path>{_FILENAME})\s+with\s+(?P<content>.+?){_END}",
        re.IGNORECASE | re.DOTALL,
    )),
    ("write", re.compile(
        rf"^{_LEAD}(?:write|save|put|add)\s+(?P<content>.+?)\s+(?:to|into|in)\s+"
        rf"(?:the\s+)?(?:file|note|document)\s+(?:called\s+|named\s+)?(?P<path>{_FILENAME}){_END}",
        re.IGNORECASE | re.DOTALL,
    )),
    ("write", re.compile(
        rf"^{_LEAD}(?:create|make|write|add|save|put)\s+(?:a\s+|an\s+)?{_ADJECTIVES}"
        rf"(?:text\s+)?(?:file|note|document|txt)\s+(?:called\s+|named\s+|as\s+|headed\s+)?"
        rf"(?P<path>{_FILENAME})\s+"
        rf"(?:containing|with(?:\s+(?:content|text|body))?|having|that\s+contains|including|comprising)\s*"
        rf"(?::|=)?\s*(?P<content>.+?){_END}",
        re.IGNORECASE | re.DOTALL,
    )),
    ("write", re.compile(
        rf"^{_LEAD}(?:create|make|write|add|save|put)\s+(?:a\s+|an\s+)?{_ADJECTIVES}"
        rf"(?:text\s+)?(?:file|note|document|txt)\s+(?:called\s+|named\s+|as\s+|headed\s+)?"
        rf"(?P<path>{_FILENAME})\s*(?::|—|-)\s*(?P<content>.+?){_END}",
        re.IGNORECASE | re.DOTALL,
    )),
    ("write", re.compile(
        rf"^{_LEAD}(?:create|make|write|add|save|put)\s+(?:a\s+|an\s+)?{_ADJECTIVES}"
        rf"(?:text\s+)?(?:file|note|document|txt)\s+(?:called\s+|named\s+|as\s+|headed\s+)?"
        rf"(?P<path>{_FILENAME}){_END}",
        re.IGNORECASE,
    )),
    ("write", re.compile(
        rf"^{_LEAD}(?:create|make|write|add|save|put)\s+(?P<path>{_FILENAME}){_END}",
        re.IGNORECASE,
    )),
]


def _clean_content(content: str) -> str:
    value = content.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        value = value[1:-1]
    value = re.sub(r"^(?:the\s+following\s+content\s*[:=-]\s*)", "", value, flags=re.IGNORECASE)
    location = re.search(
        r"(?:\s+(?:inside|in|within)\s+(?:your\s+|the\s+)?"
        r"(?:authorized\s+|approved\s+)?workspace)\s*[.?!]?\s*$",
        value,
    )
    if location:
        value = value[: location.start()].rstrip()
    return value


def parse_workspace_command(text: str) -> tuple[str, dict[str, str]] | None:
    """Return (operation, args) for a supported workspace request, else None."""
    if not isinstance(text, str):
        return None
    cleaned = re.sub(r"(?i)^friday[, ]+\s*", "", text.strip())
    if not cleaned:
        return None
    if privacy_guard.references_protected_location(cleaned):
        return None
    if len(cleaned) >= 2 and cleaned[0] == cleaned[-1] and cleaned[0] in "\"'":
        return None
    for operation, pattern in _PATTERNS:
        match = pattern.fullmatch(cleaned)
        if match is None:
            continue
        groups = match.groupdict()
        if operation == "list":
            return operation, {"path": "."}
        path = (groups.get("path") or "").strip()
        if not path:
            continue
        content = groups.get("content")
        args: dict[str, str] = {"path": path}
        if content is not None:
            args["content"] = _clean_content(content)
        elif operation == "write":
            args["content"] = ""
        return operation, args
    return None
