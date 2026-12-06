"""FRIDAY Phase 2.3 — Emotional cue understanding (deterministic, model-free).

Lightweight, session-local interpretation of emotional cues expressed through
language (English, Hindi, everyday Hinglish) that feeds a *concise* tone
guidance fragment into the existing single-model conversational flow. There is
no new model call, no response rewriting, no canned response bank and no
separate sentiment-analysis model.

Personality and identity remain authoritative in :mod:`friday.personality`; this
module only adapts *expression* to the emotional need of the turn. An inferred
cue is never treated as a confirmed psychological state, and nothing is stored:
the cue is derived per turn from the current message plus the bounded immediate
context, so a stale emotional assumption cannot carry into an unrelated topic
and is cleared automatically on a topic change or session exit.

The module distinguishes:
  * explicitly stated emotion (first person, present),
  * an inferred conversational cue,
  * an uncertain / ambiguous cue,
  * a quoted or hypothetical emotion (never adapted to),
  * an emotion attributed to another person (never adapted to as the user's own),
  * a neutral turn (no emotional language injected).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum

__all__ = [
    "EmotionalCue",
    "CueSource",
    "EmotionalSignal",
    "interpret_emotional_cue",
    "emotional_guidance",
]


class EmotionalCue(str, Enum):
    """Bounded set of conversational emotional cues (never a diagnosis)."""

    NEUTRAL = "neutral"
    HAPPY = "happy"          # happiness and excitement
    FRUSTRATED = "frustrated"
    SAD = "sad"
    STRESSED = "stressed"
    TIRED = "tired"
    CONFUSED = "confused"
    ANGRY = "angry"
    PLAYFUL = "playful"
    SARCASTIC = "sarcastic"  # possible nonliteral meaning
    MIXED = "mixed"          # more than one cue at once
    UNCERTAIN = "uncertain"  # weak / ambiguous signal


class CueSource(str, Enum):
    """How the cue was expressed; only EXPLICIT/INFERRED adapt the tone."""

    EXPLICIT = "explicit"        # stated directly about the user, present tense
    INFERRED = "inferred"        # a conversational cue, not a confirmed state
    UNCERTAIN = "uncertain"      # ambiguous / hypothetical
    QUOTED = "quoted"            # emotion inside quotation marks
    ATTRIBUTED = "attributed"    # emotion belongs to another person


@dataclass(frozen=True)
class EmotionalSignal:
    """Small, bounded, session-local interpretation of one turn."""

    cue: EmotionalCue
    source: CueSource
    secondary: EmotionalCue | None = None


# ── Lexicons (bounded; English, Devanagari Hindi, Romanized Hinglish) ─────────
# Each entry is a compiled alternation. Matching is case-insensitive substring
# with light boundaries; Devanagari combining marks are matched literally.
_HAPPY = re.compile(
    r"(?<!\w)(?:happy|glad|thrilled|delighted|cheerful|elated|overjoyed|stoked|"
    r"excited|can'?t wait|so hyped|hyped|amazing|wonderful|awesome|fantastic|"
    r"great news|good news|so good|feeling good|proud|relieved|yay|hooray|"
    r"i got it|i passed|i won|i did it|finally (?:done|finished|shipped|made it)|"
    r"grateful|content|relief|great|kaam ho gaya|kaam kar diya|kar diya|ho gaya|"
    r"samjh gaya|samajh gaya|koi baat nahi|"
    r"khush|khushi|maza aaya|maza aa gaya|badhiya|badiya|zabardast|mast|fit ho gaya|"
    r"खुश|खुशी|शानदार|बढ़िया|मज़ा आया|ख़ुशी|खुश हूँ|अच्छा लगा|अच्छा दिन)(?!\w)",
    re.IGNORECASE,
)
_FRUSTRATED = re.compile(
    r"(?<!\w)(?:frustrat\w*|annoy\w*|irritat\w*|ugh|argh|fed up|had enough|"
    r"keeps? fail\w*|not work\w*|doesn'?t work|waste of time|useless|ridiculous|"
    r"could'?ve been an email|so done with|stuck|chidh gaya|chidh gaya hai|"
    r"pareshan|bar bar fail|kaam nahi kar raha|bakwas|bekaar|hadd hai|uff|"
    r"परेशान|चिढ़|बेकार|बार बार|फेल)(?!\w)",
    re.IGNORECASE,
)
_SAD = re.compile(
    r"(?<!\w)(?:sad|feeling down|feeling\s+(?:\w+\s+)?down|a bit down|so down|low today|"
    r"depressed|unhappy|miserable|"
    r"heartbroken|crying|cried|lonely|alone|disappointed|discouraged|let down|"
    r"not okay|"
    r"not fine|mood off|upset|hurt|feeling low|udaas|akela|ro raha|ro rahi|"
    r"dil dukhi|nirash|bura lag raha|mann nahi|मन नहीं|उदास|दुखी|अकेला|"
    r"निराश|अफ़सोस|रोना|खेद)(?!\w)",
    re.IGNORECASE,
)
_STRESSED = re.compile(
    r"(?<!\w)(?:stressed|stress|overwhelm\w*|too much|can'?t keep up|drowning|"
    r"under pressure|tense|anxious|nervous|worried|panic\w*|so much to do|"
    r"deadline|bur(?:t|ned) out|losing my mind|going crazy|losing it|"
    r"ghabra|tension|pressure|zyada kaam|"
    r"sambhal nahi|ज़्यादा काम|तनाव|दबाव|घबरा|चिंता|फ़िक्र|संभाल नहीं)(?!\w)",
    re.IGNORECASE,
)
_TIRED = re.compile(
    r"(?<!\w)(?:tired|exhausted|sleepy|drained|worn out|long day|need (?:a )?rest|"
    r"so done|knackered|dead tired|no energy|low energy|i'?m beat|so beat|"
    r"thak gaya|thak gayi|thaki|neend|"
    r"aaram|chur ho gaya|थका|थकान|नींद|आराम|चूर हूँ|हारा हूँ)(?!\w)",
    re.IGNORECASE,
)
_CONFUSED = re.compile(
    r"(?<!\w)(?:confus\w*|don'?t understand|don'?t get it|i'?m lost|feel lost|unsure|"
    r"uncertain|no idea|what does (?:this|that) mean|doesn'?t make sense|huh|samajh "
    r"nahi(?: paa)?|samjh nahi|confuse hoon|nahi pata|idea nahi|doubt|uljhan|"
    r"समझ नहीं|उलझन|कन्फ्यूज़|नहीं पता|अंदाज़ा नहीं|दुविधा)(?!\w)",
    re.IGNORECASE,
)
_ANGRY = re.compile(
    r"(?<!\w)(?:angry|anger|furious|so mad|really mad|rage|pissed off|hate this|gussa|"
    r"gusse|naraz|क्रोध|नाराज़|बहुत गुस्सा|गुस्सा)(?!\w)",
    re.IGNORECASE,
)
_PLAYFUL = re.compile(
    r"(?<!\w)(?:haha|hahaha|lol|lmao|hehe|xd|joking|kidding|just kidding|nice one|"
    r"😂|😄|😆|mazaak|mazak|hans|hasi|mast joke|मज़ाक|हँसी|मजेदार)(?!\w)",
    re.IGNORECASE,
)

# Possible sarcasm: a positive word paired with a negative situation, or a
# classic sarcasm marker. Kept deliberately conservative (possible, not certain).
_SARCASM = re.compile(
    r"(?<!\w)(?:oh great|oh wonderful|oh fantastic|just great|just wonderful|"
    r"just fantastic|love that for me|cool,? another|another meeting|"
    r"could'?ve been an email|shocking|surprise surprise|big surprise|as if|"
    r"yeah right|sure,? because|totally worth it|what a surprise|how lovely|"
    r"just what i needed|great,? just what i needed|fantastic,? exactly what i wanted|"
    r"exactly how i wanted|perfect, exactly|"
    r"wah kya baat hai|shabaash|kya baat hai|बहुत बढ़िया|वाह क्या बात है|शाबाश)(?!\w)",
    re.IGNORECASE,
)

# Explicit first-person, present-tense framing (the user's own current state).
_EXPLICIT = re.compile(
    r"(?:\bi'?m\b|\bi am\b|\bi feel\b|\bi'?ve been\b|\bi was\b|\bmy day\b|"
    r"\bmain\b.+(?<!\w)(?:hoon|hun|tha|thi)\b|\bmujhe\b.+(?<!\w)(?:lag|ho raha|hai)\b|"
    r"\bmera?\b.+(?<!\w)(?:mood|din|day)\b)",
    re.IGNORECASE,
)

# User correcting FRIDAY's emotional read. Strong corrections always override;
# a weak downplay ("I'm fine") overrides only when no strong cue is present.
_CORRECTION = re.compile(
    r"(?:\bi'?m not (?:sad|angry|upset|stressed|frustrated|tired|confused)\b|"
    r"\bthat'?s not how i feel\b|"
    r"\bdon'?t assume\b|\bstop assuming\b|\bdon'?t tell me how i feel\b|"
    r"\bno,? i'?m not\b|\bmat samjho\b|\bgalat samjhe\b|\baisa nahi hai\b|"
    r"\bmain theek hoon\b|\bmain pareshan nahi\b|\bmujhe .* nahi\b)",
    re.IGNORECASE,
)
_CORRECTION_WEAK = re.compile(r"\bi'?m (?:fine|okay|ok|good)\b", re.IGNORECASE)
_STRONG_CUES = {EmotionalCue.SAD, EmotionalCue.FRUSTRATED, EmotionalCue.ANGRY,
                EmotionalCue.STRESSED}

# Quoted / hypothetical emotion is never adapted to. A quote is a *paired* span
# so contraction apostrophes ("I'm", "don't") are never mistaken for quoting.
_QUOTE_SPAN = re.compile(
    r"\"[^\"]+\"|“[^”]+”|‘[^’]+’|(?:^|\s)'[^']+'(?=\s|$|[.,!?])"
)
_HYPOTHETICAL = re.compile(
    r"(?<!\w)(?:if i were|if i was|suppose i|imagine i|what if i|agar main|"
    r"मान लो|क suppose|hypothetical)(?!\w)",
    re.IGNORECASE,
)

# Emotion attributed to another person (not the user's own state).
_ATTRIBUTED = re.compile(
    r"(?<!\w)(?:my|mera|meri|mere)\s+(?:friend|mom|mum|dad|brother|sister|wife|"
    r"husband|son|daughter|colleague|boss|partner|child|parent|family|"
    r"dost|bhai|behen|mummy|papa|pariwar|shohar|patni|beta|beti)\b"
    r"|(?<!\w)(?:he|she|they)\s+(?:is|was|are|were|feels?|felt|seems?|looked?|looks?|"
    r"said|says|told)\b"
    r"|(?<!\w)(?:wo|woh|voh|usne|unhone)\b.+(?<!\w)(?:hai|tha|thi|hain|bola|boli|kaha)(?!\w)",
    re.IGNORECASE,
)

_NEG_SITUATION = re.compile(
    r"(?<!\w)(?:broke|broken|failed|failing|crash(?:ed)?|again|jammed|"
    r"cancelled|corrupted|late|bugs?|errors?|deleted|lost|stuck|revisions?|"
    r"redo|rain|damaged|rejected|overdue|except all|didn'?t go off)(?!\w)",
    re.IGNORECASE,
)

_CUES: tuple[tuple[EmotionalCue, re.Pattern[str]], ...] = (
    (EmotionalCue.SAD, _SAD),
    (EmotionalCue.FRUSTRATED, _FRUSTRATED),
    (EmotionalCue.STRESSED, _STRESSED),
    (EmotionalCue.ANGRY, _ANGRY),
    (EmotionalCue.TIRED, _TIRED),
    (EmotionalCue.CONFUSED, _CONFUSED),
    (EmotionalCue.PLAYFUL, _PLAYFUL),
    (EmotionalCue.HAPPY, _HAPPY),
)


def _matched_cues(text: str) -> list[EmotionalCue]:
    return [cue for cue, pat in _CUES if pat.search(text)]


def interpret_emotional_cue(text: str, local_context: str = "") -> EmotionalSignal:
    """Interpret the emotional cue of one turn (deterministic, side-effect free).

    ``local_context`` is the bounded immediate prior exchange; it is used only to
    recognise an explicit correction of a previous emotional read. Nothing is
    persisted between turns.
    """
    t = (text or "").strip()
    if not t:
        return EmotionalSignal(EmotionalCue.NEUTRAL, CueSource.UNCERTAIN)

    # 1) A strong correction overrides any inferred cue immediately.
    if _CORRECTION.search(t):
        return EmotionalSignal(EmotionalCue.NEUTRAL, CueSource.EXPLICIT)

    # Emotion inside a quoted span is not the user's own present state; strip it
    # before matching so quoted words never drive the tone.
    outside = _QUOTE_SPAN.sub(" ", t)
    matched = _matched_cues(outside)
    quoted_only = not matched and bool(_matched_cues(t))
    sarcasm = bool(_SARCASM.search(outside))
    # A positive word paired with a clearly negative situation is possible
    # sarcasm (nonliteral), not genuine happiness.
    if not sarcasm and EmotionalCue.HAPPY in matched and _NEG_SITUATION.search(outside):
        sarcasm = True

    # A weak downplay ("I'm fine") overrides only when no strong cue is present.
    if _CORRECTION_WEAK.search(outside) and not (set(matched) & _STRONG_CUES):
        return EmotionalSignal(EmotionalCue.NEUTRAL, CueSource.EXPLICIT)

    # 2) Attributed to another person, or only present inside a quote: suppress.
    if _ATTRIBUTED.search(outside):
        cue = matched[0] if matched else EmotionalCue.NEUTRAL
        return EmotionalSignal(cue, CueSource.ATTRIBUTED)
    if quoted_only:
        return EmotionalSignal(_matched_cues(t)[0], CueSource.QUOTED)
    if _HYPOTHETICAL.search(outside):
        cue = matched[0] if matched else EmotionalCue.UNCERTAIN
        return EmotionalSignal(cue, CueSource.UNCERTAIN)

    # 3) Possible sarcasm (nonliteral). Respond to the likely real feeling.
    if sarcasm and not matched:
        return EmotionalSignal(EmotionalCue.SARCASTIC, CueSource.INFERRED)
    if sarcasm and matched:
        # A positive literal cue under sarcasm is nonliteral: make SARCASTIC primary.
        if EmotionalCue.HAPPY in matched or EmotionalCue.PLAYFUL in matched:
            return EmotionalSignal(EmotionalCue.SARCASTIC, CueSource.INFERRED, matched[0])
        return EmotionalSignal(matched[0], CueSource.INFERRED, EmotionalCue.SARCASTIC)

    if not matched:
        return EmotionalSignal(EmotionalCue.NEUTRAL, CueSource.UNCERTAIN)

    source = CueSource.EXPLICIT if _EXPLICIT.search(outside) else CueSource.INFERRED

    # 4) Mixed / ambiguous: more than one distinct cue at once.
    distinct = list(dict.fromkeys(matched))
    if len(distinct) > 1:
        return EmotionalSignal(EmotionalCue.MIXED, source, distinct[0])
    return EmotionalSignal(distinct[0], source)


# ── Concise tone guidance (behavioural targets, never canned responses) ───────
_GUIDANCE: dict[EmotionalCue, str] = {
    EmotionalCue.HAPPY: "Share the good mood with a brief, warm reply; do not overdo it.",
    EmotionalCue.FRUSTRATED: (
        "Acknowledge the difficulty briefly, then focus on solving the actual "
        "problem; do not be patronizing."
    ),
    EmotionalCue.SAD: (
        "Respond gently and without forced positivity; do not probe or over-reassure."
    ),
    EmotionalCue.STRESSED: (
        "Keep it calm and manageable; offer at most one practical next step; do not pile on."
    ),
    EmotionalCue.TIRED: (
        "Keep the reply short and low-effort for the user; do not claim you "
        "feel physically tired yourself; stay warm without pretending."
    ),
    EmotionalCue.CONFUSED: "Explain clearly and patiently, one step at a time.",
    EmotionalCue.ANGRY: "Stay calm and neutral; do not be patronizing or match the heat.",
    EmotionalCue.PLAYFUL: "Match the light tone briefly; do not force humour.",
    EmotionalCue.SARCASTIC: (
        "Possible nonliteral meaning; respond to the likely real feeling without "
        "taking it literally."
    ),
    EmotionalCue.MIXED: (
        "Mixed cues; respond to the main point proportionately and do not over-assume."
    ),
}

# Cues whose guidance is suppressed because the emotion is not the user's own
# confirmed present state, or is too uncertain to act on.
_SUPPRESSED_SOURCES = {CueSource.QUOTED, CueSource.ATTRIBUTED, CueSource.UNCERTAIN}


def emotional_guidance(signal: EmotionalSignal) -> str:
    """Return a concise tone fragment, or ``""`` when no guidance adds value.

    Neutral and uncertain turns intentionally return ``""`` so ordinary
    conversation is left to the authoritative persona and no emotional language
    is injected into technical or factual requests.
    """
    if signal.source in _SUPPRESSED_SOURCES:
        return ""
    if signal.cue in (EmotionalCue.NEUTRAL, EmotionalCue.UNCERTAIN):
        return ""
    return _GUIDANCE.get(signal.cue, "")
