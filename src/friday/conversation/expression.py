"""FRIDAY Phase 2.2 — Natural conversation expression (deterministic, model-free).

Lightweight, rule-based turn-type classification and explicit style-feedback
detection that feed a **concise** expression guidance fragment into the existing
single-model conversational flow. No new model calls, no response rewriting, no
canned response banks. Personality/identity remain authoritative in
``friday.personality``; this module only adapts *expression* to the actual
conversational need.
"""

from __future__ import annotations

import re
from enum import Enum

__all__ = [
    "TurnType",
    "StyleFeedback",
    "classify_turn",
    "detect_style_feedback",
    "scan_feedback",
    "expression_guidance",
    "fix_honorific_expressions",
]


class TurnType(str, Enum):
    GREETING = "greeting"
    FAREWELL = "farewell"
    CASUAL = "casual"
    QUESTION = "question"
    TECHNICAL = "technical"
    FEEDBACK = "feedback"
    ACK = "ack"
    TOPIC_CHANGE = "topic_change"
    FOLLOWUP = "followup"


class StyleFeedback(str, Enum):
    KEEP_SHORT = "keep_short"
    ANSWER_DIRECTLY = "answer_directly"
    NO_HONORIFIC = "no_honorific"
    EXPLAIN_DETAIL = "explain_detail"
    TALK_NORMALLY = "talk_normally"
    STOP_QUESTIONS = "stop_questions"


_WORD = re.compile(r"[A-Za-z\u0900-\u097F]+")
_STOP = {
    "the", "a", "an", "and", "or", "but", "is", "are", "was", "to", "of", "in",
    "on", "i", "you", "we", "it", "my", "your", "me", "do", "so", "kya", "hai",
    "hain", "main", "tum", "aap", "hum", "ye", "vo",
}
_TECH = re.compile(
    r"\b(code|python|api|function|algorithm|database|sql|regex|compile|runtime|"
    r"exception|stack|memory|thread|async|server|client|http|json|git|docker|"
    r"kernel|array|pointer|complexity|big o|debug|refactor)\b", re.I)
_QUESTION_START = re.compile(
    r"^\s*(what|why|how|when|where|who|which|do|does|did|can|could|is|are|should|"
    r"will|kya|kaise|kyun|kab|kaun|kya hal)\b", re.I)
_GREETING = re.compile(
    r"^\s*(hi|hey|hello|yo|good morning|good evening|good afternoon|namaste|"
    r"namaskar|hola)\b", re.I)
_FAREWELL = re.compile(
    r"\b(bye|goodbye|good ?night|see you|see ya|later|take care)\b", re.I)
# Devanagari tokens (no reliable \b boundaries for combining marks).
_GREETING_DV = ("नमस्ते", "नमस्कार", "हैलो", "सुप्रभात")
_FAREWELL_DV = ("अलविदा", "फिर मिलेंगे", "शुभ रात", "फिर मिलता", "बाय")
_ACK = re.compile(r"^\s*(ok|okay|k|kk|hmm|mm|yes|yeah|yep|no|nope|sure|thanks|"
    r"thank you|great|cool|nice|awesome|right|got it|समझ गया|ठीक|हाँ|धन्यवाद)\b", re.I)

# Explicit style feedback (applied immediately, in-session).
_FEEDBACK = {
    StyleFeedback.KEEP_SHORT: re.compile(r"\b(short|brief|concise|chhota|chhota sa|संक्षिप्त)\b", re.I),
    StyleFeedback.ANSWER_DIRECTLY: re.compile(r"\b(direct|directly|seedha|just answer|answer directly)\b", re.I),
    StyleFeedback.NO_HONORIFIC: re.compile(
        r"(don'?t (?:call me |use )?(?:'?(?:boss|sir)'?|honorifics?)"
        r"|no (?:honorifics?|boss|sir)|bina (?:boss|sir)|boss/sir mat"
        r"|don'?t (?:'boss'|'sir'|boss|sir) me)", re.I),
    StyleFeedback.EXPLAIN_DETAIL: re.compile(r"\b(detail|detailed|explain more|elaborate|vistaar|विस्तार)\b", re.I),
    StyleFeedback.TALK_NORMALLY: re.compile(r"\b(talk normally|normal baat|natural|normally|seedhi baat)\b", re.I),
    StyleFeedback.STOP_QUESTIONS: re.compile(r"(stop asking|don'?t ask (so many|more)|no questions|kam sawaal|सवाल मत)", re.I),
}

_FEEDBACK_STRONG = re.compile(
    r"(keep it short|just answer|don'?t call me|stop asking|talk normally|"
    r"answer directly|no questions|bina boss|seedha bata)", re.I)


def _content_words(text: str) -> set[str]:
    return {w for w in _WORD.findall(text.casefold()) if w not in _STOP and len(w) > 2}


def detect_style_feedback(text: str) -> list[StyleFeedback]:
    """Return explicit style-feedback directives found in ``text``."""
    out: list[StyleFeedback] = []
    for fb, pat in _FEEDBACK.items():
        if pat.search(text):
            out.append(fb)
    return out


def scan_feedback(local_context: str) -> list[StyleFeedback]:
    """Return style feedback expressed in recent turns (sustained in-session)."""
    if not local_context:
        return []
    found: list[StyleFeedback] = []
    for fb, pat in _FEEDBACK.items():
        if pat.search(local_context) and fb not in found:
            found.append(fb)
    return found


def _is_question(text: str) -> bool:
    return text.rstrip().endswith("?") or bool(_QUESTION_START.match(text))


def classify_turn(text: str, local_context: str = "") -> TurnType:
    """Deterministically classify a user turn for expression adaptation."""
    t = (text or "").strip()
    low = t.casefold()
    if not t:
        return TurnType.CASUAL
    # 1) Explicit style feedback dominates.
    if _FEEDBACK_STRONG.search(t) or detect_style_feedback(t):
        return TurnType.FEEDBACK
    # 2) Farewell (word-boundary; quoted/hypothetical handled by caller safeguards).
    if ((_FAREWELL.search(low) or any(tok in t for tok in _FAREWELL_DV))
            and len(t) <= 40):
        return TurnType.FAREWELL
    # 3) Greeting (short).
    if ((_GREETING.match(t) or any(tok in t for tok in _GREETING_DV))
            and len(t) <= 40 and not _is_question(t)):
        return TurnType.GREETING
    # 4) Question / technical.
    if _is_question(t):
        return TurnType.TECHNICAL if _TECH.search(t) else TurnType.QUESTION
    # 5) Short acknowledgement.
    if len(t) <= 20 and _ACK.match(t):
        return TurnType.ACK
    # 6) Continuity: topic change vs follow-up (needs prior context).
    if local_context:
        prev = " ".join(re.findall(r"Earlier question:\s*(.*)", local_context))
        if prev:
            overlap = _content_words(t) & _content_words(prev)
            if not overlap and len(t) > 12:
                return TurnType.TOPIC_CHANGE
            return TurnType.FOLLOWUP
    return TurnType.CASUAL


def expression_guidance(turn_type: TurnType, feedbacks: list[StyleFeedback] | None = None) -> str:
    """Return a concise expression fragment for the turn (personality-neutral).

    Guidance is emitted **only** for turn types where it adds clear value
    (feedback, greeting, farewell, topic change, acknowledgement). Casual /
    question / technical / follow-up turns are left to the authoritative persona
    to avoid diluting the prompt and distracting small models (which reduced
    relevance when over-guided).
    """
    base = {
        TurnType.GREETING: "Reply briefly and warmly; do not ask a question.",
        TurnType.FAREWELL: "Give a brief, warm goodbye; do not invent plans.",
        TurnType.FEEDBACK: "Apply the user's style feedback now; keep it natural.",
        TurnType.ACK: "Acknowledge briefly; do not over-explain or ask a question.",
        TurnType.TOPIC_CHANGE: "Respond to the new topic; do not drag in the old one.",
    }.get(turn_type, "")
    overrides = {
        StyleFeedback.KEEP_SHORT: "Keep it short.",
        StyleFeedback.ANSWER_DIRECTLY: "Answer directly, no preamble.",
        StyleFeedback.NO_HONORIFIC: "Do not use 'Sir' or 'Boss'.",
        StyleFeedback.EXPLAIN_DETAIL: "Explain in more detail.",
        StyleFeedback.TALK_NORMALLY: "Talk normally and naturally.",
        StyleFeedback.STOP_QUESTIONS: "Do not ask any questions in this reply.",
    }
    parts = [base] + [overrides[f] for f in (feedbacks or []) if f in overrides]
    return " ".join(p for p in parts if p)


# ── Honorific formatting (Phase 2.3 minor correction) ────────────────────────
# Prevent malformed honorific expressions ("You boss.", "Sir/Boss.", "You sir.")
# while preserving occasional, natural use of the approved honorifics.
_HONORIFIC_SLASH = re.compile(r"\b(sir|boss)\s*/\s*(?:sir|boss)\b", re.IGNORECASE)
# Sentence-initial malformed address only ("You boss." / "You sir."); a mid-sentence
# "thank you boss" is natural and intentionally left untouched.
_YOU_HONORIFIC = re.compile(r"(?im)((?:^|(?<=[.!?]))\s*)you\s+(boss|sir)\b")


def fix_honorific_expressions(text: str) -> str:
    """Return ``text`` with malformed honorific expressions corrected.

    Collapses doubled forms such as ``Sir/Boss`` to a single honorific and drops
    a sentence-initial ``You`` before ``boss`` / ``sir``. Natural honorific use
    elsewhere is preserved; this is not a personality rewrite.
    """
    if not text:
        return text
    text = _HONORIFIC_SLASH.sub(lambda m: m.group(1), text)
    text = _YOU_HONORIFIC.sub(lambda m: m.group(1) + m.group(2), text)
    return text
