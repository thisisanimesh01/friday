"""Select bounded conversational reference data without rewriting commands.

H.3 extends the reference/follow-up/correction/topic-change recognition to
English, Hindi (Devanagari) and Romanized Hinglish so one continuous
conversation is maintained across language switches. Only the immediate prior
exchange is ever used, and only for a genuinely contextual turn, so stale context
from unrelated topics cannot leak into a new request.
"""

from __future__ import annotations

import re

_FOLLOW_UP = re.compile(
    r"^(?:why[?!.]*$|how so[?!.]*$|continue\b|go on\b|what else\b|"
    r"another example\b|tell me more\b|give (?:me )?another example\b|"
    r"can you elaborate\b|continue\s+karo\b|jari\s+rakho\b|aage\s+badho\b|"
    r"aage\s+batao\b|aur\s+batao\b|phir\s+se\b|dobara\b|aur[?!.]*$)"
)
# A follow-up only when the *object* of the request is itself a reference
# ("explain it", "describe that more simply"). A real subject such as
# "explain photosynthesis ... why it matters" is a standalone question.
_FOLLOWUP_OBJECT = re.compile(
    r"^(?:(?:can|could|would) you\s+)?(?:compare|describe|explain|"
    r"tell me more about|elaborate on|samjhao|batao|samjhaao)\s+"
    r"(?:it|that|this|them|those|these|the former|the latter|"
    r"the first one|the second one|the previous answer|"
    r"usko|usko|isme|ismein|usme|usmein|inhe|unhe)\b"
    r"(?:\s+(?:more|simply|again|better|fully|further|in detail|once more|"
    r"aur|phir|dobara))?",
    re.IGNORECASE,
)
_CORRECTION = re.compile(
    r"^(?:actually[ ,]+|sorry[ ,]+i meant\b|i meant\b|no[ ,]+i meant\b|"
    r"correction\b|make that\b|instead[ ,]|matlab[ ,]+|mujhe\s+laga\b|"
    r"galat\s+hai|sahi\s+karo|theek\s+karo)"
)
_REFERENCE = re.compile(
    r"\b(?:it|its|that|this|they|them|those|these|he|she|there|"
    r"the former|the latter|the first one|the second one|the previous answer|"
    r"woh|wo|voh|wahi|uska|uski|uske|usme|usmein|isme|ismein|inme|unme|"
    r"usko|unse|unhone|usne|inhe|unhe)\b"
)
_TOPIC_CHANGE = re.compile(
    r"^(?:new topic\b|change (?:the )?topic\b|switch(?:ing)? topics?\b|"
    r"unrelated(?: question)?\b|on another note\b|"
    r"naya\s+topic\b|topic\s+badlo\b|topic\s+change\b|alag\s+baat\b|"
    r"kisi\s+aur\s+cheez\b|ab\s+alag\b|other\s+topic\b)"
)
_ACTION_REFERENCE = re.compile(
    r"^(?:(?:can|could|would|will) you |please )*"
    r"(?:open|launch|close|quit|delete|remove|move|run|execute|send|play|"
    r"kholo|band\s+karo|chalao|roko|delete\s+karo|remove\s+karo)\s+"
    r"(?:it|that|this|them|those|these|the (?:same|previous) one|"
    r"usko|isme|usme|inhe|unhe)\b"
)
_CONTEXT_FREE = re.compile(r"^(?:hi|hey|hello|good morning|thanks|thank you|okay)[!?. ]*$")


def needs_action_target(text: str) -> bool:
    """A conversational reference cannot supply an executable action target."""
    return bool(_ACTION_REFERENCE.match(text.casefold().strip()))


def select_context(text: str, history: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Use at most the immediate exchange, and only for a contextual request."""
    query = text.casefold().strip().rstrip("?.!")
    if not history or starts_new_topic(query):
        return []
    question, answer = history[-1]
    if not answer.strip() or _CONTEXT_FREE.fullmatch(question.casefold().strip()):
        return []
    if _FOLLOW_UP.match(query) or _CORRECTION.match(query) or _REFERENCE.search(query):
        return [(question, answer)]
    generic = {"about", "could", "describe", "explain", "please", "should", "tell", "what", "would"}
    current_words = set(re.findall(r"[^\W\d_]{4,}", query)) - generic
    previous_words = set(re.findall(r"[^\W\d_]{4,}", question.casefold()))
    return [(question, answer)] if len(current_words & previous_words) >= 2 else []


def is_conversational_followup(text: str) -> bool:
    """Recognize language-only follow-ups that may otherwise look ambiguous."""
    query = text.casefold().strip()
    return bool(_FOLLOW_UP.match(query) or _FOLLOWUP_OBJECT.match(query))


_ACTION_CLAUSE = re.compile(
    r"^(?:(?:can|could|would|will) you |please )*"
    r"(?:open|launch|close|quit|delete|remove|move|run|execute|send|play|"
    r"sleep|restart|shut down|empty|forget|remember)\b"
)


def has_action_clause(clauses: list[str]) -> bool:
    """Keep mixed action clauses out of the legacy single-action path."""
    return any(_ACTION_CLAUSE.match(clause.casefold().strip()) for clause in clauses)


def starts_new_topic(text: str) -> bool:
    return bool(_TOPIC_CHANGE.match(text.casefold().strip()))


def is_correction(text: str) -> bool:
    return bool(_CORRECTION.match(text.casefold().strip()))
