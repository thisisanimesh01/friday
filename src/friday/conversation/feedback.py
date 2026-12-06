"""FRIDAY Phase 2.4.1 — Negative-feedback understanding & humour continuity.

Two deterministic, model-free helpers that feed a concise guidance fragment into
the existing single-model flow (no new model call, no canned replies):

* :func:`detect_negative_feedback` / :func:`negative_feedback_guidance` stop
  FRIDAY from reading negative feedback ("that was a terrible joke", "you missed
  the point") as praise, and instead acknowledge it and improve the previous
  response without becoming excessively apologetic.
* :func:`detect_humour_followup` / :func:`humour_followup_guidance` recognise a
  follow-up that asks for a *better / different* joke ("do better", "make it
  funnier", "too predictable") so FRIDAY improves on the previous joke instead of
  restarting the conversation, and avoids repeating a recently generated joke.

The target of feedback is resolved from the immediately relevant context (the
bounded ``local_context``), never from a hardcoded reply.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

__all__ = [
    "NegativeFeedback",
    "detect_negative_feedback",
    "negative_feedback_guidance",
    "detect_humour_followup",
    "humour_followup_guidance",
    "recent_replies",
]

_REPLY_SPLIT = re.compile(r"(?:Earlier reply:|Friday:)\s*", re.IGNORECASE)

# Explicit negative evaluation of the previous turn.
_NEGATIVE = re.compile(
    r"(?<!\w)(?:"
    r"that (?:was|is) (?:a |really |so |very )?(?:terrible|awful|horrible|bad|poor|"
    r"weak|lame|stupid|dumb|useless|boring|predictable|not funny|unfunny)"
    r"|that (?:was|is) (?:just |totally )?bad"
    r"|(?:wasn'?t|was not|didn'?t|did not|not) (?:really )?funny"
    r"|didn'?t (?:like|love|enjoy) (?:that|it|the (?:joke|answer|explanation|response))"
    r"|you (?:missed|got) the point"
    r"|that (?:explanation|answer|response|reply) (?:was|is) (?:bad|wrong|poor|useless|not helpful)"
    r"|(?:bad|poor|wrong|useless|unhelpful) (?:answer|explanation|response|reply)"
    r"|that (?:sucked|sucks)"
    r"|not (?:helpful|useful)"
    r"|you can do better"
    r"|that'?s (?:not|never) (?:going to|gon'?na) (?:work|help)"
    r"|this is (?:wrong|bad|useless)"
    r")(?!\w)",
    re.IGNORECASE,
)

# Humour follow-up asking for a better / different joke.
_FOLLOWUP = re.compile(
    r"(?<!\w)(?:"
    r"try (?:another|again|one more)"
    r"|another (?:one|joke)"
    r"|do better"
    r"|come on[, ]*(?:you can )?do better"
    r"|make it (?:funnier|funnier|better|wittier|cleverer)"
    r"|(?:too|very) predictable"
    r"|something (?:more )?(?:clever|witty|funny|original)"
    r"|make it about (?:programming|code|coding|python)"
    r"|(?:that|it) (?:was|is) (?:weak|lame|predictable)"
    r"|go again"
    r"|one more"
    r")(?!\w)",
    re.IGNORECASE,
)

_JOKE_TARGET = re.compile(r"\b(?:joke|funny|humou?r|pun|laugh|witty)\b", re.IGNORECASE)
_EXPL_TARGET = re.compile(r"\b(?:explanation|explain|clarify|confus)\b", re.IGNORECASE)
_ANSWER_TARGET = re.compile(r"\b(?:answer|response|reply)\b", re.IGNORECASE)

# A prior FRIDAY reply that reads like a joke (used only to resolve the target).
_JOKE_MARK = re.compile(
    r"\b(?:why|what do you call|knock knock|i told my|there are \w+ types|"
    r"what'?s the difference|here'?s a joke)\b", re.IGNORECASE)


@dataclass(frozen=True)
class NegativeFeedback:
    target: str  # "joke" | "explanation" | "answer" | "previous"


def recent_replies(local_context: str) -> list[str]:
    """Return the bounded earlier FRIDAY replies from ``local_context``."""
    if not local_context:
        return []
    parts = _REPLY_SPLIT.split(local_context)
    return [p.split("\n")[0].strip() for p in parts[1:] if p.strip()]


def _resolve_target(text: str, local_context: str) -> str:
    if _JOKE_TARGET.search(text):
        return "joke"
    if _EXPL_TARGET.search(text):
        return "explanation"
    if _ANSWER_TARGET.search(text):
        return "answer"
    # Fall back to the previous reply's nature.
    replies = recent_replies(local_context)
    if replies and _JOKE_MARK.search(replies[-1]):
        return "joke"
    return "previous"


def detect_negative_feedback(text: str, local_context: str = "") -> NegativeFeedback | None:
    """Return the negative-feedback target, or ``None`` if the turn is not feedback."""
    t = (text or "").strip()
    if not t or not _NEGATIVE.search(t):
        return None
    return NegativeFeedback(_resolve_target(t, local_context))


def negative_feedback_guidance(nf: NegativeFeedback | None) -> str:
    """Concise guidance for a negative-feedback turn (never a canned reply)."""
    if nf is None:
        return ""
    target = nf.target
    return (
        f"Read this as negative feedback about the previous {target}, not as praise. "
        f"Briefly acknowledge it and improve the previous {target} instead of repeating "
        "it; do not over-apologise."
    )


def detect_humour_followup(text: str, local_context: str = "") -> str | None:
    """Return a short kind ("better"/"funnier"/"cleverer"/"programming") or ``None``.

    A follow-up only makes sense when a prior FRIDAY reply exists in the bounded
    context; with no context the turn is a fresh request (handled by
    :func:`friday.conversation.humour.assess_humour`), not a follow-up.
    """
    t = (text or "").strip()
    if not t or not _FOLLOWUP.search(t):
        return None
    if not recent_replies(local_context):
        return None
    low = t.lower()
    if "programming" in low or " about code" in low or "coding" in low:
        return "programming"
    if "funnier" in low:
        return "funnier"
    if "clever" in low or "witty" in low or "original" in low:
        return "cleverer"
    return "better"


def humour_followup_guidance(kind: str | None, local_context: str = "") -> str:
    """Concise guidance to improve on the previous joke without restarting."""
    if not kind:
        return ""
    if kind == "programming":
        want = "make it about programming or code"
    elif kind == "funnier":
        want = "make it funnier"
    elif kind == "cleverer":
        want = "make it more clever or original"
    else:
        want = "give a better one"
    avoid = ""
    replies = recent_replies(local_context)
    if replies:
        snippet = replies[-1][:48].strip()
        if snippet:
            avoid = f" Do not repeat the recent joke ('{snippet}...')."
    return (
        "The user wants a better or different joke building on the previous one; "
        f"do not restart the conversation — {want}.{avoid}"
    )
