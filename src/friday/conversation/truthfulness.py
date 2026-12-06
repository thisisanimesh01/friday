"""FRIDAY Phase 2.3 — Emotional truthfulness safeguard (deterministic, model-free).

A narrow, narrowly scoped guard that keeps FRIDAY honest about what it is. The
approved persona is warm, witty and emotionally responsive; it must stay that
way. This module only prevents *unsupported* first-person claims of physical
tiredness, bodily sensations, personal human experiences or genuine human
emotions (for example answering "I'm exhausted." with "I sometimes feel that way
too."). It never introduces repetitive AI disclaimers and never rewrites the
personality: it removes or neutralises only the specific unsupported claim and
leaves the surrounding warmth intact.

The module is deterministic and side-effect free. It is a backstop, not a
guarantee: the primary safeguard is the concise persona guidance, and model
behaviour is validated separately with a bounded local-model conversation run.
"""

from __future__ import annotations

import re

__all__ = [
    "TRUTHFULNESS_GUIDANCE",
    "contains_unsupported_human_experience",
    "correct_unsupported_claims",
]

# Concise, always-available guidance fragment (personality stays authoritative;
# this only forbids pretending to have a body / human experiences).
TRUTHFULNESS_GUIDANCE = (
    "You do not have a body or human experiences, so never claim to feel "
    "physically tired, hungry or in pain, or to share human sensations or "
    "emotions as your own; stay warm and empathetic without pretending."
)

# Explicit unsupported claims of a body / bodily sensation / human experience.
# Negated or honest forms ("I don't have a body", "I'm not a human") never match
# because the claim word must directly follow the first-person verb.
_BODY_CLAIM = re.compile(
    r"(?<!\w)(?:"
    r"i\s+(?:sometimes\s+|also\s+|really\s+)?feel\s+(?:that\s+way|the\s+same(?:\s+way)?)\s+too"
    r"|i(?:'m| am)\s+(?:so\s+|really\s+|also\s+|quite\s+)?(?:tired|exhausted|sleepy|drained|hungry|thirsty)\s+too"
    r"|i\s+(?:have|need)\s+(?:a\s+)?(?:body|legs|hands|feet|eyes|to\s+sleep|some\s+air|water)"
    r"|i(?:'m| am)\s+(?:a\s+)?(?:human|person|real|conscious|sentient|alive)\b"
    r"|i\s+(?:cried|cry|have\s+tears|shed\s+a\s+tear)"
    r"|when\s+i\s+was\s+(?:young|little|a\s+child|in\s+school)"
    r"|my\s+(?:body|heart|chest|legs|hands|feet|eyes|childhood|family|parents)"
    r")(?!\w)",
    re.IGNORECASE,
)

# A shared-feeling claim ("I've been there", "I know how you feel") is also an
# unsupported claim of a genuine human emotion/experience.
_SHARED_FEELING = re.compile(
    r"(?<!\w)(?:"
    r"i(?:'ve| have)\s+been\s+there"
    r"|i\s+know\s+(?:exactly\s+)?how\s+you\s+feel"
    r"|i\s+(?:understand|know)\s+(?:exactly\s+)?(?:what\s+you(?:'re|\s+are)\s+going\s+through)"
    r")(?!\w)",
    re.IGNORECASE,
)

# Warm, honest, non-disclaimer fallback (used only when a claim is removed and
# nothing meaningful remains).
_FALLBACK = "I'm here for you."

_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")
_HAS_CONTENT = re.compile(r"[A-Za-z0-9\u0900-\u097F]")


def contains_unsupported_human_experience(text: str) -> bool:
    """True if ``text`` makes an unsupported claim of human/physical experience."""
    if not text:
        return False
    return bool(_BODY_CLAIM.search(text) or _SHARED_FEELING.search(text))


def _clean_clause(text: str) -> str:
    """Tidy whitespace, dangling punctuation and leading conjunctions."""
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"\s+([,.!?;:])", r"\1", text)
    text = re.sub(r"[,;:]+([.!?])", r"\1", text)
    text = re.sub(r"^[\s,;:.\-–—]+", "", text)
    text = re.sub(r"^(?:and|but|so|also|because)\b[\s,]*", "", text, flags=re.IGNORECASE)
    return text.strip()


def correct_unsupported_claims(text: str) -> str:
    """Return ``text`` with unsupported human-experience claims neutralised.

    The correction is deliberately minimal and operates per sentence: an explicit
    bodily claim is dropped and a shared-feeling claim is removed; if a sentence
    is left with no real content it becomes a brief, warm, honest acknowledgement.
    Everything else (the approved personality, warmth, humour) is preserved. No AI
    disclaimer is ever appended.
    """
    if not text or not contains_unsupported_human_experience(text):
        return text
    rebuilt: list[str] = []
    for sentence in _SENTENCE_SPLIT.split(text):
        if not contains_unsupported_human_experience(sentence):
            rebuilt.append(sentence)
            continue
        cleaned = _clean_clause(_SHARED_FEELING.sub("", _BODY_CLAIM.sub("", sentence)))
        if not _HAS_CONTENT.search(cleaned):
            cleaned = _FALLBACK
        else:
            cleaned = re.sub(r"[A-Za-z]", lambda m: m.group(0).upper(), cleaned, count=1)
        rebuilt.append(cleaned)
    result = " ".join(part for part in rebuilt if part).strip()
    return result or _FALLBACK
