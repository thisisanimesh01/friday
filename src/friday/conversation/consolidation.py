"""FRIDAY Phase 2.5 — Conversational consolidation (deterministic, model-free).

Phase 2.5 is the final *Human-like Personality* milestone. It does not add a new
capability; it **consolidates** the previously implemented conversational
behaviour (expression, emotional cues, humour/wit, honourific control,
preferences, negative-feedback and humour continuity) and closes the remaining
gaps called out by Phase 2.4/2.4.1:

  * repetitive phrasing and robotic acknowledgements across turns;
  * unnecessary reflexive follow-up questions;
  * a *consistency* gap where the non-streaming path received less guidance than
    the streaming path.

This module adds one small, bounded, **session-local** helper that inspects the
bounded earlier replies (never a persisted history) and, **only when a real
repetition / robotic-acknowledgement signal is present**, returns a concise
guidance fragment. On ordinary turns it returns ``""`` so there is **zero**
prompt-token overhead and no dilution of the authoritative personality.

There is no new model call, no response rewriting, no canned response bank, no
classifier model and no download. Nothing is persisted: the signal is derived
per turn from the current message plus the bounded immediate context, so a stale
assumption cannot carry into an unrelated topic.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

__all__ = [
    "RepetitionReport",
    "detect_repetition",
    "consolidation_guidance",
]


# Split the bounded local context into earlier FRIDAY replies (shared format with
# friday.conversation.feedback / humour: "Earlier reply:" / "Friday:").
_REPLY_SPLIT = re.compile(r"(?:Earlier reply:|Friday:)\s*", re.IGNORECASE)

# Canned / robotic acknowledgements and customer-service openers that read as
# non-human. Kept conservative: only clear, well-known filler phrases.
_ROBOTIC = re.compile(
    r"(?<!\w)(?:"
    r"how (?:can|may) i help(?: you)?(?: today)?"
    r"|anything else(?: i can help with)?"
    r"|is there anything else"
    r"|as an ai(?: language model)?"
    r"|i'?d be (?:happy|glad) to (?:help|assist)"
    r"|i'?m here to (?:help|assist)"
    r"|let me know if (?:you|there)"
    r"|great question"
    r"|certainly\b|of course\b|absolutely\b|sure thing\b"
    r"|बिल्कुल|ज़रूर|निश्चित रूप से"
    r")(?!\w)",
    re.IGNORECASE,
)

# The user explicitly complaining about repetition (respected immediately).
_REPEAT_COMPLAINT = re.compile(
    r"(?<!\w)(?:"
    r"stop repeating|don'?t repeat|do not repeat|stop repeating yourself"
    r"|you(?:'re| are) repeating|you already said|you keep saying"
    r"|same (?:thing|answer|joke) again|repeating yourself"
    r"|that'?s the same|you said that already"
    r"|بار بار|یہی بات|wahi baat|same baat"
    r")(?!\w)",
    re.IGNORECASE,
)

# Common filler openers whose repetition across consecutive replies is robotic.
_FILLER_OPENERS = {
    "great", "certainly", "of", "course", "absolutely", "sure", "okay", "ok",
    "well", "so", "nice", "awesome", "perfect", "excellent", "good",
}

# A long shared prefix between two replies indicates a near-duplicate.
_PREFIX_LEN = 40


@dataclass(frozen=True)
class RepetitionReport:
    """Bounded, session-local interpretation of repetition in recent replies."""

    repeated: bool = False
    reason: str = ""                       # robotic | repeated_opener | duplicate | complaint | ""
    recent: list[str] = field(default_factory=list)


def _earlier_replies(local_context: str) -> list[str]:
    """Return the bounded earlier FRIDAY replies from ``local_context``."""
    if not local_context:
        return []
    parts = _REPLY_SPLIT.split(local_context)
    return [p.split("\n")[0].strip() for p in parts[1:] if p.strip()]


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().casefold())


def _first_word(text: str) -> str:
    m = re.match(r"[A-Za-z\u0900-\u097F]+", (text or "").strip())
    return m.group(0).casefold() if m else ""


def detect_repetition(text: str, local_context: str = "") -> RepetitionReport:
    """Detect repetition / robotic acknowledgement in the bounded recent replies.

    Returns a :class:`RepetitionReport`. ``repeated`` is ``True`` only when a
    concrete signal is present, so ordinary turns return ``repeated=False`` and
    the caller emits no guidance (zero token overhead).
    """
    t = (text or "").strip()
    replies = _earlier_replies(local_context)

    # 1) An explicit complaint about repetition is honoured immediately.
    if t and _REPEAT_COMPLAINT.search(t):
        return RepetitionReport(True, "complaint", replies)

    if len(replies) < 2:
        # A single robotic acknowledgement is still worth softening.
        if replies and _ROBOTIC.search(replies[-1]):
            return RepetitionReport(True, "robotic", replies)
        return RepetitionReport(False, "", replies)

    last, prev = replies[-1], replies[-2]

    # 2) Robotic / canned acknowledgement in the most recent reply.
    if _ROBOTIC.search(last):
        return RepetitionReport(True, "robotic", replies)

    # 3) Near-duplicate consecutive replies (same long prefix / identical).
    if _normalize(last) and _normalize(last) == _normalize(prev):
        return RepetitionReport(True, "duplicate", replies)
    if len(_normalize(last)) >= _PREFIX_LEN and \
            _normalize(last)[:_PREFIX_LEN] == _normalize(prev)[:_PREFIX_LEN]:
        return RepetitionReport(True, "duplicate", replies)

    # 4) Same filler opener repeated across consecutive replies.
    fw_last, fw_prev = _first_word(last), _first_word(prev)
    if fw_last and fw_last == fw_prev and fw_last in _FILLER_OPENERS:
        return RepetitionReport(True, "repeated_opener", replies)

    return RepetitionReport(False, "", replies)


def consolidation_guidance(report: RepetitionReport | None) -> str:
    """Return a concise consolidation fragment, or ``""`` when nothing to fix.

    The fragment is emitted **only** when ``report.repeated`` is ``True``; it is a
    behavioural target (vary wording, drop robotic acknowledgements, no reflexive
    follow-up), never a canned response.
    """
    if report is None or not report.repeated:
        return ""
    return (
        "Vary your wording from the previous replies; do not repeat a recent "
        "phrase or a robotic acknowledgement, and do not add a reflexive "
        "follow-up question unless the user asked one."
    )
