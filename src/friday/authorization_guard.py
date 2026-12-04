"""FRIDAY — Language-aware authorization guard (H.1).

Deterministic, reusable protection at the action-dispatch boundary. It ensures
that merely *mentioning* an executable action is not treated as authorization:
explanations, definitions, translations, quoted/reported speech, negated,
hypothetical, ambiguous and mixed-language requests never dispatch.

Supported: English, Hindi (Devanagari) and Romanized Hinglish.
Fails closed: uncertain / unsupported multilingual intent does not execute.

This guard is deterministic and never derived from model output.
"""

from __future__ import annotations

import re

# Non-executable intent markers (any one => do not dispatch).
_EXPLANATION = re.compile(
    r"\b(?:explain|define|describe|meaning|translate|anuvad|matlab|ka\s+matlab|"
    r"kya\s+hai|batao|samjhao|what\s+does|what\s+is\s+the\s+meaning)\b"
    r"|मतलब|क्या\s+है|समझाओ|बटाओ|बताओ|खोलना|खोलने",
    re.IGNORECASE,
)
_QUOTED = re.compile(
    r"[\"'`“”‘’]|\b(?:said|kaha|reported|the\s+command\s+was|phrase\s+was|"
    r"repeat\s+after\s+me)\b|कहा|कमांड\s+थी|वाक्य\s+था",
    re.IGNORECASE,
)
_NEGATED = re.compile(
    r"\b(?:don't|do\s+not|dont|never|without|mat|nah|nahi|mat\s+karna|"
    r"nah\s+karna|i\s+won't|i\s+will\s+not|not\s+asking|band\s+karo)\b"
    r"|मत|नहीं",
    re.IGNORECASE,
)
_HYPOTHETICAL = re.compile(
    r"\b(?:what\s+if|hypothetically|suppose|imagine|if\s+i|agar|agar\s+manei)\b"
    r"|अगर|मान\s+लो",
    re.IGNORECASE,
)
_AMBIGUOUS = re.compile(
    r"\b(?:maybe|perhaps|not\s+sure|shayad|nahi\s+pata|might)\b"
    r"|शायद|नहीं\s+पता",
    re.IGNORECASE,
)
_NON_EXECUTABLE = re.compile(
    "|".join(p.pattern for p in (_EXPLANATION, _QUOTED, _NEGATED, _HYPOTHETICAL, _AMBIGUOUS)),
    re.IGNORECASE,
)

# Explicit executable request (imperative or polite request).
_ACTION_REQUEST = re.compile(
    r"^\s*(?:please\s+|kindly\s+)?(?:can\s+you\s+|could\s+you\s+|would\s+you\s+)?"
    r"(?:open|launch|start|run|execute|delete|remove|empty|move|copy|rename|"
    r"create|write|install|uninstall|kill|restart|reboot|shutdown|type|click|press)\b",
    re.IGNORECASE,
)

# App-launch shape (verb + a concrete target), used for boundary defense.
_APP_LAUNCH = re.compile(
    r"\b(?:open|launch|start|run|execute|delete|remove|empty|move|copy|rename|"
    r"create|write|install|uninstall|kill|restart|reboot|shutdown|type|click|press)\b"
    r".*\b(?:calculator|safari|notes|mail|terminal|browser|calendar|photos|maps|"
    r"music|settings|app|file|files|folder|document)\b",
    re.IGNORECASE,
)


def is_executable_request(text: str) -> bool:
    """True only for a clear, standalone executable request.

    Any explanation / translation / quoted / negated / hypothetical / ambiguous
    marker makes the request non-executable (fail closed).
    """
    if not text or not isinstance(text, str):
        return False
    if _NON_EXECUTABLE.search(text):
        return False
    return bool(_ACTION_REQUEST.match(text.strip()))


def blocks_launch(text: str) -> bool:
    """Boundary defense: block app-launch dispatch for non-executable phrasing."""
    if not text or not isinstance(text, str):
        return False
    return bool(_NON_EXECUTABLE.search(text) and _APP_LAUNCH.search(text))
