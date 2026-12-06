"""FRIDAY Phase 2.4.1 — Bounded, session-local conversational preferences.

The Phase 2.4 evaluation found that FRIDAY would *acknowledge* a request to stop
using "Boss"/"Sir" and then use it in the very next reply. Root cause: honourific
control was derived only from the current turn (or a bounded context string that
the non-streaming path never populated), so an explicit preference was not
sustained across turns.

This module adds a small, **bounded, session-local** preference store. It is:

* **session-local** — a single active session's preferences, held in memory only;
* **bounded** — a fixed, small set of preference fields (no unbounded history);
* **never persisted** — nothing is written to disk or to the memory subsystem, so
  it is automatically inert when memory is disabled or private mode is active;
* **corrected by later turns** — a later explicit correction overrides an earlier
  preference (e.g. "actually, boss is fine" re-enables honourifics).

It distinguishes *reduce* from *suppress* honourifics, and covers formality
(formal / casual) and tone (serious / playful / stop joking). It never rewrites
the approved personality; it only emits a concise guidance fragment and, for an
explicit *suppress* request, drives the deterministic honourific output filter.
"""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass

from friday.conversation.expression import StyleFeedback, detect_style_feedback

__all__ = [
    "ConversationalPreferences",
    "get_preferences",
    "reset_preferences",
    "apply_turn",
    "preference_guidance",
]


@dataclass
class ConversationalPreferences:
    """Bounded, session-local expression preferences (never persisted)."""

    honorific: str = "default"   # default | reduce | suppress
    formality: str = "default"   # default | formal | casual
    tone: str = "default"        # default | serious | playful
    stop_joking: bool = False

    def is_default(self) -> bool:
        return (
            self.honorific == "default"
            and self.formality == "default"
            and self.tone == "default"
            and not self.stop_joking
        )


_LOCK = threading.Lock()
_SESSION = ConversationalPreferences()


def get_preferences() -> ConversationalPreferences:
    """Return the current session's preferences (a copy)."""
    with _LOCK:
        return ConversationalPreferences(
            honorific=_SESSION.honorific,
            formality=_SESSION.formality,
            tone=_SESSION.tone,
            stop_joking=_SESSION.stop_joking,
        )


def reset_preferences() -> None:
    """Reset the session preferences (new session / test isolation)."""
    global _SESSION
    with _LOCK:
        _SESSION = ConversationalPreferences()


# ── Explicit preference detection ────────────────────────────────────────────
# Later matches override earlier ones (corrections win), applied in list order.

_REDUCE_HONORIFIC = (
    r"(?:stop|reduce|less|fewer|cut down on|don'?t use so much|don'?t overuse|"
    r"not so much|kam|thoda kam)\b.{0,24}\b(?:boss|sir|honorifics?)\b"
    r"|\b(?:boss|sir|honorifics?)\b.{0,16}\b(?:too much|every time|all the time|"
    r"so much|a lot)\b"
    r"|\b(?:boss|sir)\s+(?:mat|nahi|band|kam|bekaar|chhodo)\b"
    r"|bina (?:boss|sir) (?:nahi|mat| kam)|boss/sir kam"
)
_REDUCE = re.compile(_REDUCE_HONORIFIC, re.IGNORECASE)

_RESTORE_HONORIFIC = (
    r"\b(?:boss|sir|honorifics?)\b.{0,16}\b(?:is|are) (?:fine|okay|ok|allowed)\b"
    r"|\b(?:you can|go ahead and) (?:use|call me) (?:boss|sir|honorifics?)\b"
    r"|\b(?:revert|undo) (?:that|the) (?:honorific|boss|sir)?\b"
    r"|\bboss is (?:fine|okay|ok)\b|\bsir is (?:fine|okay|ok)\b"
    r"|\b(?:use|call) (?:boss|sir) (?:again|is fine|is ok)\b"
)
_RESTORE = re.compile(_RESTORE_HONORIFIC, re.IGNORECASE)

_FORMAL = re.compile(
    r"\b(?:be |more |a bit )?formal\b|\bformal (?:tone|register|way)\b|"
    r"\bprofessional (?:tone|register)\b|\bseedha formal\b", re.IGNORECASE)
_CASUAL = re.compile(
    r"\b(?:be |more |a bit )?casual\b|\bcasual (?:tone|register|way)\b|"
    r"\b(?:less|not) formal\b|\brelaxed (?:tone|register)\b|\bchill (?:tone|mode)\b",
    re.IGNORECASE)
_SERIOUS_TONE = re.compile(
    r"\b(?:be |more )?serious\b|\bserious (?:tone|now|please)\b|\bno (?:more )?jokes?\b|"
    r"\bstop (?:joking|kidding)\b|\bnot (?:the time|funny)\b", re.IGNORECASE)
_PLAYFUL_TONE = re.compile(
    r"\b(?:be |more )?playful\b|\bmore (?:fun|humou?r)\b|\byou can joke\b|"
    r"\bjoke (?:again|more)\b|\blighten up\b", re.IGNORECASE)
_RESTORE_PLAYFUL = re.compile(
    r"\b(?:okay|ok|fine|alright)[,. ]{0,3}(?:you can )?joke\b|\bjoke again\b|"
    r"\bstop being serious\b|\byou can be (?:playful|funny)\b", re.IGNORECASE)


def apply_turn(text: str) -> ConversationalPreferences:
    """Update the session preferences from explicit feedback in ``text``.

    Later explicit corrections override earlier preferences. Returns a copy of
    the resulting preferences. Never persists anything.
    """
    global _SESSION
    t = (text or "").strip()
    if not t:
        return get_preferences()
    with _LOCK:
        prefs = _SESSION
        # Honourific suppression (strongest, from expression style feedback).
        if StyleFeedback.NO_HONORIFIC in detect_style_feedback(t):
            prefs.honorific = "suppress"
        # Explicit restore overrides a prior suppress/reduce.
        if _RESTORE.search(t):
            prefs.honorific = "default"
        # Reduce (only if not explicitly suppressed/restored in this turn).
        if _REDUCE.search(t) and prefs.honorific == "default":
            prefs.honorific = "reduce"
        # Formality.
        if _FORMAL.search(t):
            prefs.formality = "formal"
        elif _CASUAL.search(t):
            prefs.formality = "casual"
        # Tone / stop joking.
        if _SERIOUS_TONE.search(t):
            prefs.tone = "serious"
            prefs.stop_joking = True
        elif _RESTORE_PLAYFUL.search(t):
            prefs.tone = "playful"
            prefs.stop_joking = False
        elif _PLAYFUL_TONE.search(t):
            prefs.tone = "playful"
            prefs.stop_joking = False
        _SESSION = prefs
        return ConversationalPreferences(
            honorific=prefs.honorific,
            formality=prefs.formality,
            tone=prefs.tone,
            stop_joking=prefs.stop_joking,
        )


def preference_guidance(prefs: ConversationalPreferences | None = None) -> str:
    """Return a concise guidance fragment for the current preferences, or ``""``."""
    prefs = prefs or get_preferences()
    if prefs.is_default():
        return ""
    parts: list[str] = []
    if prefs.honorific == "suppress":
        parts.append("Do not use 'Sir' or 'Boss' at all in this reply.")
    elif prefs.honorific == "reduce":
        parts.append("Use at most one honorific, only if natural; prefer none.")
    if prefs.formality == "formal":
        parts.append("Use a more formal, polished register.")
    elif prefs.formality == "casual":
        parts.append("Use a relaxed, casual register.")
    if prefs.stop_joking or prefs.tone == "serious":
        parts.append("Keep a serious, sincere tone; no jokes.")
    elif prefs.tone == "playful":
        parts.append("A light, playful tone is welcome.")
    return " ".join(parts)
