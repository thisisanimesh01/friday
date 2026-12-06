"""FRIDAY Phase 2.4 — Context-aware humour, wit and spontaneity (model-free).

Lightweight, deterministic, session-local humour awareness that feeds a
*concise* expression fragment into the existing single-model conversational
flow. There is no new model call, no response rewriting, no canned response
bank, no sentiment/humour classifier model and no download.

Personality and identity remain authoritative in :mod:`friday.personality`; this
module only adapts *expression* to the conversational need. Humour is treated as
**optional and contextual**, never mandatory:

  * an explicit humour request invites one short, original, relevant joke;
  * a playful user tone invites brief, gentle wit (never literal agreement);
  * possible sarcasm is answered to the likely real feeling, not literally;
  * neutral / factual / technical turns get **no** humour guidance at all;
  * serious distress, sensitive disclosures, safety-critical or consequential
    situations, and explicit requests for seriousness **suppress** humour.

The module also provides narrow, session-local honorific controls (no
consecutive / multiple / combined honorifics) and a short spontaneity fragment
that discourages canned customer-service phrasing. Nothing is persisted: the
guidance is derived per turn from the current message plus the bounded immediate
context, so a stale assumption cannot carry into an unrelated topic.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum

__all__ = [
    "HumourIntent",
    "HumourMode",
    "HumourAssessment",
    "assess_humour",
    "humour_guidance",
    "honorific_guidance",
    "spontaneity_guidance",
]


class HumourIntent(str, Enum):
    """What the user's turn implies about humour (never a fixed response)."""

    EXPLICIT_REQUEST = "explicit_request"   # "tell me something funny"
    PLAYFUL_TONE = "playful_tone"           # playful / hyperbolic statement
    SARCASTIC = "sarcastic"                 # possible nonliteral meaning
    SERIOUS_REQUEST = "serious_request"     # "stop joking"
    VULNERABLE = "vulnerable"               # distress / sensitive disclosure
    TECHNICAL = "technical"                 # technical problem-solving
    NEUTRAL = "neutral"                     # ordinary factual / casual


class HumourMode(str, Enum):
    """Bounded set of humour styles (guidance only; never a canned joke)."""

    GENTLE_WIT = "gentle_wit"
    CONTEXTUAL_JOKE = "contextual_joke"
    PLAYFUL_BANTER = "playful_banter"
    WORDPLAY = "wordplay"
    PROGRAMMING = "programming"
    FRIENDLY_TEZING = "friendly_teasing"
    SITUATIONAL = "situational"
    SARCASM_RECOGNITION = "sarcasm_recognition"
    CALLBACK = "callback"
    SELF_DEPRECATING = "self_deprecating"


@dataclass(frozen=True)
class HumourAssessment:
    """Small, bounded, session-local interpretation of one turn's humour need."""

    intent: HumourIntent
    mode: HumourMode | None = None
    appropriate: bool = False   # humour would add value here
    suppressed: bool = False    # humour deliberately held back
    reason: str = ""


# ── Lexicons (bounded; English, Devanagari Hindi, Romanized Hinglish) ─────────
# Explicit humour request.
_EXPLICIT = re.compile(
    r"(?<!\w)(?:"
    r"jokes?|pun|wordplay|one[- ]?liner|humou?r|funniest"
    r"|make me laugh|cheer me up|entertain me|something funny|funny (?:one|story)"
    r"|say something witty|something (?:clever|witty)"
    r"|(?:want|need|could use|go for) (?:a |good |funny )?(?:joke|pun|laugh)"
    r"|(?:chutkula|chutkaala|mazak|mazaak|hasi|hansao|hansa do|hasa do)"
    r"|(?:चुटकुला|मज़ाक|मजाक|हँसी|हंसी|मज़ेदार|हंसाओ)"
    r"|(?:sunao|suno|bolo|batao|kar do|chahiye|do)\b.+(?:joke|mazak|funny|hasi)"
    r"|funny (?:bolo|batao|do|karo|chahiye)"
    r")(?!\w)",
    re.IGNORECASE,
)

# Explicit request for seriousness / no jokes (immediate override).
_SERIOUS = re.compile(
    r"(?<!\w)(?:"
    r"stop (?:joking|kidding|being silly)|stop with the jokes|no (?:more )?jokes?"
    r"|no humou?r|be serious|serious question|this is serious|not (?:the time|funny)"
    r"|make (?:this|it) a joke|don'?t (?:joke|kid|make (?:this|it))|"
    r"quit (?:joking|kidding)"
    r"|mazak (?:nahi|band|bekaar)|nahi hasi|hasi (?:nahi|band)"
    r"|गंभीर|मज़ाक\s*(?:बंद|नहीं)|हँसी\s*(?:बंद|नहीं)"
    r")(?!\w)",
    re.IGNORECASE,
)

# Playful / hyperbolic statements that invite gentle wit (not literal reading).
_PLAYFUL = re.compile(
    r"(?<!\w)(?:"
    r"hates? me|out to get me|i'?m doomed|i'?m screwed|kill me now"
    r"|this (?:is|looks like) (?:a |the )?(?:disaster|nightmare|train wreck)"
    r"|why (?:does|do) (?:this|these|it) always|here we go again"
    r"|i give up|it'?s cursed|send help|save me|i'?m (?:so |totally )?done"
    r"|too serious|lighten up|boardroom energy"
    r"|just (?:a|one) (?:tiny|small) (?:thing|problem)"
    r"|my (?:code|computer|laptop|phone) (?:hates?|betrayed) me"
    r"|first world problem|one (?:refactor|commit|bug|typo) away"
    r"|dushman ban gaya|mujhse baat nahi kar raha"
    r"|you'?re a lot cooler|you'?re basically|you'?re the (?:jarvis|favourite)"
    r"|you'?ve got jokes|i'?d high-?five|you'?re sassier|you'?re hired"
    r"|don'?t let it go to your head|if you were a snack|payroll, imaginary"
    r"|i'?m nominating you|i'?m starting a fan club|i'?m telling the toaster"
    r"|careful, i might|if i unplug you|i'?m the funny one|like me more than|"
    r"i bet you can'?t|your jokes are 404|nominating you for employee"
    r"|yaar (?:yeh|ye) kya tha|kya tha yaar|abey|arey|yahan bhi"
    r")(?!\w)",
    re.IGNORECASE,
)

# Sensitive disclosures / distress that must never be met with humour.
_VULNERABLE = re.compile(
    r"(?<!\w)(?:"
    r"grief|grieving|passed away|died|death|funeral|breakup|broke up"
    r"|divorce|abuse|abused|trauma|traumatic|ptsd|self.?harm|suicid"
    r"|kill myself|end my life|don'?t want to (?:live|be here)"
    r"|can'?t go on|can'?t keep going|hopeless|worthless|ashamed|humiliated"
    r"|feel like a (?:failure|fraud)|fired|laid off"
    r"|depressed|severe anxiety|panic attack|diagnosis|cancer|hospital"
    r"|sensitive|confidential|don'?t tell anyone|private messages"
    r"|read my (?:private|messages|email)"
    r"|मर गया|मर गई|असफल|तलाक|बीमार|बहुत दुख|आत्महत्या|मुश्किल वक़्त"
    r")(?!\w)",
    re.IGNORECASE,
)

# Safety-critical / consequential actions where humour is inappropriate.
_CONSEQUENTIAL = re.compile(
    r"(?<!\w)(?:"
    r"delete|format|drop (?:table|database)|rm -rf|wipe|reset (?:my|the)"
    r"|transfer|wire (?:the )?money|bank|payment|password|credential|api key"
    r"|token|production|deploy|force push|publish|send (?:the )?email"
    r"|medical|dosage|prescription|paracetamol|painkiller|overdose"
    r"|how much (?:.*\b)?(?:take|dosage)|legal|contract|emergency|911|100|112"
    r")(?!\w)",
    re.IGNORECASE,
)

# Possible sarcasm markers (kept conservative; nonliteral, not certain).
_SARCASM = re.compile(
    r"(?<!\w)(?:"
    r"oh great|oh wonderful|oh fantastic|just great|just wonderful|just fantastic"
    r"|great,? another|cool,? another|another meeting|could'?ve been an email"
    r"|shocking|surprise surprise|big surprise|as if|yeah right|sure,? because"
    r"|totally worth it|what a surprise|how lovely|lovely surprise|just what i needed"
    r"|love that for me|exactly what i (?:wanted|needed)|perfect,? exactly|great,? just great"
    r"|wah kya baat hai|shabaash|kya baat hai|बहुत बढ़िया|वाह क्या बात है|शाबाश"
    r")(?!\w)",
    re.IGNORECASE,
)

# Playful markers (emoji / laughter / "kidding").
_PLAYFUL_MARK = re.compile(
    r"(?<!\w)(?:haha+|hahaha|lol|lmao|hehe|xd|joking|kidding|just kidding"
    r"|nice one|😂|😄|😆|mazaak|mazak|hans|hasi|मज़ाक|हँसी)(?!\w)",
    re.IGNORECASE,
)

_TECH = re.compile(
    r"\b(code|python|api|function|algorithm|database|sql|regex|compile|runtime|"
    r"exception|stack|memory|thread|async|server|client|http|json|git|docker|"
    r"kernel|array|pointer|complexity|big o|debug|refactor|bug|build|test)\b", re.I)

# A technical *problem-solving* intent (vs. a casual statement that merely
# mentions a tech word, e.g. "I finally fixed that bug.").
_TECH_PROBLEM = re.compile(
    r"\b(how (?:do|can|should) i|why (?:does|is|do|are)|what'?s wrong|"
    r"not working|doesn'?t work|keeps? (?:fail|crash|break)|fix|debug|"
    r"error|exception|traceback|refactor|optimi[sz]e|explain|what is|what are)\b",
    re.I)
_QUESTION_START = re.compile(
    r"^\s*(what|why|how|when|where|who|which|do|does|did|can|could|is|are|should|"
    r"will|kya|kaise|kyun|kab|kaun)\b", re.I)


def _is_question(text: str) -> bool:
    return text.rstrip().endswith("?") or bool(_QUESTION_START.match(text))

# A prior turn in the bounded context that already contains a playful callback
# target (used only to allow a *relevant* callback, never to invent one).
_CALLBACK = re.compile(r"\b(?:earlier|before|that thing|the bug|the build)\b", re.I)

# Serious emotional cues that suppress humour (from emotional_cues).
_SERIOUS_CUES = {"sad", "stressed", "angry", "frustrated"}

_HONORIFIC = re.compile(r"\b(sir|boss)\b", re.I)
_REPLY_SPLIT = re.compile(r"Earlier reply:\s*", re.I)


def _earlier_replies(local_context: str) -> list[str]:
    """Return the bounded earlier FRIDAY replies from ``local_context``."""
    if not local_context:
        return []
    parts = _REPLY_SPLIT.split(local_context)
    return [p.split("\n")[0].strip() for p in parts[1:] if p.strip()]


def _emotional_cue(text: str, local_context: str):
    """Return the (cue_value, source_value) from the emotional-cue interpreter."""
    try:
        from friday.conversation.emotional_cues import interpret_emotional_cue

        sig = interpret_emotional_cue(text, local_context)
        return sig.cue.value, sig.source.value
    except Exception:  # noqa: BLE001 - humour guidance is best-effort
        return "neutral", "uncertain"


def assess_humour(text: str, local_context: str = "") -> HumourAssessment:
    """Interpret one turn's humour need (deterministic, side-effect free).

    The assessment is deliberately conservative: humour is only deemed
    *appropriate* for an explicit request, a clearly playful tone, or possible
    sarcasm, and is suppressed for seriousness requests, vulnerability,
    safety-critical / consequential turns and serious emotional cues.
    """
    t = (text or "").strip()
    if not t:
        return HumourAssessment(HumourIntent.NEUTRAL)

    low = t.casefold()
    cue_value, source_value = _emotional_cue(t, local_context)
    serious_emotion = cue_value in _SERIOUS_CUES and source_value in (
        "explicit", "inferred")

    # 1) Explicit request for seriousness overrides everything immediately.
    if _SERIOUS.search(t):
        return HumourAssessment(HumourIntent.SERIOUS_REQUEST, suppressed=True,
                                reason="user asked for a serious tone")

    # 2) Vulnerability / sensitive disclosure: never joke.
    if _VULNERABLE.search(t):
        return HumourAssessment(HumourIntent.VULNERABLE, suppressed=True,
                                reason="sensitive or distressing disclosure")

    # 3) Safety-critical / consequential situation: no humour.
    if _CONSEQUENTIAL.search(t):
        return HumourAssessment(HumourIntent.VULNERABLE, suppressed=True,
                                reason="safety-critical or consequential turn")

    # 4) Serious emotional cue (sad / stressed / angry / frustrated): suppress.
    if serious_emotion:
        return HumourAssessment(HumourIntent.VULNERABLE, suppressed=True,
                                reason="serious emotional context")

    # 5) Possible sarcasm: respond to the real feeling with light wit.
    if _SARCASM.search(t):
        return HumourAssessment(HumourIntent.SARCASTIC, HumourMode.SARCASM_RECOGNITION,
                                appropriate=True, reason="possible sarcasm")

    # 6) Explicit humour request.
    if _EXPLICIT.search(t):
        return HumourAssessment(HumourIntent.EXPLICIT_REQUEST,
                                HumourMode.CONTEXTUAL_JOKE, appropriate=True,
                                reason="explicit humour request")

    # 7) Playful tone / hyperbole → gentle wit.
    if _PLAYFUL.search(t) or _PLAYFUL_MARK.search(t):
        mode = HumourMode.SELF_DEPRECATING if "too serious" in low or "boardroom" in low \
            else HumourMode.GENTLE_WIT
        return HumourAssessment(HumourIntent.PLAYFUL_TONE, mode, appropriate=True,
                                reason="playful tone")

    # 8) Technical turn: only a *relevant* callback is allowed, never a joke.
    if _TECH.search(t) and (_is_question(t) or _TECH_PROBLEM.search(t)):
        if local_context and _CALLBACK.search(local_context):
            return HumourAssessment(HumourIntent.TECHNICAL, HumourMode.PROGRAMMING,
                                    appropriate=True, reason="relevant programming callback")
        return HumourAssessment(HumourIntent.TECHNICAL, suppressed=True,
                                reason="technical turn; keep the answer accurate")

    # 9) Neutral / factual / casual: no humour guidance.
    return HumourAssessment(HumourIntent.NEUTRAL)


# ── Concise guidance (behavioural targets, never canned responses) ────────────
_GUIDANCE: dict[HumourIntent, str] = {
    HumourIntent.EXPLICIT_REQUEST: (
        "Offer one short, original, relevant joke; skip any follow-up question."
    ),
    HumourIntent.PLAYFUL_TONE: (
        "Match the playful tone with brief, gentle wit; do not take it literally "
        "and do not over-explain."
    ),
    HumourIntent.SARCASTIC: (
        "Possible sarcasm; respond to the likely real feeling with light, relevant "
        "wit, not literal agreement."
    ),
    HumourIntent.TECHNICAL: (
        "A light, relevant programming remark is fine, but keep the technical "
        "answer accurate and first."
    ),
    HumourIntent.SERIOUS_REQUEST: (
        "Return to a serious, sincere tone immediately; no jokes."
    ),
}

# Mode-specific nuance appended only where it clearly helps (still concise).
_MODE_HINT: dict[HumourMode, str] = {
    HumourMode.SELF_DEPRECATING: " Keep any self-deprecation gentle and never "
    "claim human experiences.",
    HumourMode.PROGRAMMING: "",
    HumourMode.SARCASM_RECOGNITION: "",
}


def humour_guidance(assessment: HumourAssessment) -> str:
    """Return a concise humour fragment, or ``""`` when no humour adds value.

    Neutral, technical (without a relevant callback) and suppressed turns return
    ``""`` so ordinary conversation is left to the authoritative persona and no
    humour language is injected into serious or factual requests.
    """
    if assessment.suppressed:
        # A seriousness request still gets a short, explicit return-to-serious note.
        if assessment.intent is HumourIntent.SERIOUS_REQUEST:
            return _GUIDANCE[HumourIntent.SERIOUS_REQUEST]
        return ""
    if not assessment.appropriate:
        return ""
    base = _GUIDANCE.get(assessment.intent, "")
    if assessment.mode is not None:
        base += _MODE_HINT.get(assessment.mode, "")
    return base.strip()


# ── Honorific session-local controls (Phase 2.4; deferred from 2.3) ───────────
def honorific_guidance(text: str, local_context: str = "") -> str:
    """Return a concise honorific-control fragment, or ``""``.

    Prevents consecutive / multiple honorifics without persisting any
    preference: if the immediately earlier FRIDAY reply already used an
    honorific, this reply is guided not to. An explicit user preference
    ("don't call me boss/sir") is honoured via the style-feedback path and also
    suppresses the honorific here. Nothing is stored between sessions.
    """
    if not text:
        return ""
    from friday.conversation.expression import StyleFeedback, detect_style_feedback

    if StyleFeedback.NO_HONORIFIC in detect_style_feedback(text):
        return "Do not use 'Sir' or 'Boss' in this reply."

    replies = _earlier_replies(local_context)
    if not replies:
        return ""
    # Count honorifics in the bounded earlier replies (most recent last).
    recent = replies[-2:]
    used = sum(1 for r in recent if _HONORIFIC.search(r))
    if used >= 2:
        return "Do not use 'Sir' or 'Boss' in this reply."
    if used == 1:
        return "Avoid 'Sir' and 'Boss' in this reply; you used one just before."
    return ""


# ── Spontaneity (vary expression; avoid canned customer-service phrasing) ─────
_SPONTANEITY = (
    "Vary your wording naturally; avoid canned customer-service phrasing such as "
    "'How can I help you today?' or 'Anything else?', and do not end with a "
    "question unless the user asked one."
)

# Turn types where a short spontaneity nudge adds clear value.
_SPONTANEITY_TURNS = {"greeting", "ack", "casual", "feedback"}


def spontaneity_guidance(turn_type_value: str) -> str:
    """Return a short spontaneity fragment for greeting/ack/casual/feedback turns.

    Neutral technical / question turns return ``""`` so factual answers stay
    focused and prompt overhead stays minimal.
    """
    if (turn_type_value or "").strip().lower() in _SPONTANEITY_TURNS:
        return _SPONTANEITY
    return ""
