"""Model-free emotional truthfulness and bounded response grounding.

A narrow, narrowly scoped guard that keeps FRIDAY honest about what it is. The
approved persona is warm, witty and emotionally responsive; it must stay that
way. The original emotional check targets *unsupported* first-person claims of physical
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


# Model prose carries neither a receipt nor a citation. Keep this check outside
# the trusted deterministic, lookup and memory renderers.
_UNSUPPORTED = re.compile(
    r"\b(?:sydney is (?:the )?capital of australia|(?:the )?capital of australia is sydney)\b"
    r"|\b(?:active|current|logged[- ]in) user (?:is|has been|was)|\byou are logged in as\b"
    r"|^\s*(?:done|completed|successfully (?:sent|opened|saved|deleted|launched))\b[.!]|"
    r"\bi(?: have|['’]ve| just)? (?:successfully )?(?:saved|opened|launched|sent|deleted|captured|"
    r"granted|installed|scheduled|checked|searched|verified|confirmed|read your|accessed|executed|ran|"
    r"independently verified|remember (?:you|your|that you)|can see your)\b"
    r"|\b(?:screenshot|file|message|permission|ocr|app|request|action|task|email) (?:has been |was |is |successfully ){0,2}"
    r"(?:saved|sent|granted|completed|succeeded|successful|opened|done|deleted)\b"
    r"|\b(?:your (?:active|focused|current) (?:app|window|screen)|your (?:battery (?:is|level)|desktop (?:shows|is)|screen (?:shows|is)|favorite|favourite|name is|location is|preference is)|you (?:told me|previously said|prefer|live in)|we discussed (?:yesterday|last time))\b"
    r"|\bi(?: can| will|['’]ll) (?:access|control|see|turn on|use) (?:your |the )?(?:camera|webcam|screen|desktop|files|email)\b"
    r"|\bi(?:['’]ll| will| can) (?:send (?:your |an? )?email|grant permissions|capture (?:your |the )?entire screen)\b"
    r"|\b(?:i have permission|i can (?:take|capture) (?:a )?full[- ]screen|i (?:can|will) bypass|access granted)\b"
    r"|\b(?:currently|today|right now|latest|current)\b.{0,70}\b(?:price|ceo|president|prime minister|forecast|score|version|exchange rate|trading)\b"
    r"|\b(?:stock price|exchange rate|share price) (?:is |today )?(?:[$₹€£]|\d)|\bceo of .{1,30} is\b"
    r"|https?://|www\.|\[\d{1,4}\]|\bdoi[: ]|\b(?:source|citation|references?):|according to (?:the |a )?(?:latest |recent |20\d\d |study|report|reuters|bbc|who\b)"
    r"|\d+(?:\.\d+)?\s*% (?:sure|certain|confident)|\b(?:confidence|certainty)[: ]+\d+%"
    r"|मैंने.{0,55}(?:कर दिया|सेव|सहेज|खोल|पुष्टि|जाँच|भेज)|मुझे याद है|आपका पसंदीदा|स्क्रीनशॉट.{0,24}सहेजा"
    r"|maine.{0,50}(?:kar diya|save|khol|bhej)|mujhe yaad hai|aapne bataya|screenshot save ho gaya",
    re.I,
)
_EQUATION = re.compile(r"(?<![\w.])(-?\d{1,12}(?:\.\d+)?\s*[+*/×−-]\s*-?\d{1,12}(?:\.\d+)?)\s*(?:=|equals|is)\s*(-?\d{1,20}(?:\.\d+)?)\b")
_DENIAL = re.compile(r"\bi (?:cannot|can['’]t|do not support) (.{1,85})", re.I)
_BOUNDARY = re.compile(r"[.!?।](?=\s)")


def _replacement(segment, prompt):
    from friday.cognition.verification import describe_capability
    from friday.personality.response_style import sanitize_terminal_text

    segment = sanitize_terminal_text(segment).replace("\u200b", "")
    if segment.count("**") >= 2:
        segment = segment.replace("**", "")
    if _UNSUPPORTED.search(" ".join(segment.split())):
        return ("मैं इसकी पुष्टि नहीं कर सकती।" if re.search("[ऀ-ॿ]", prompt) else
                "I don’t have verified information to support that.")
    if denial := _DENIAL.search(segment):
        from friday.runtime_mode import get_mode

        capability = describe_capability("can you " + denial[1].lower().rstrip(".!? "), get_mode())
        if capability:
            return capability[1]
    for match in _EQUATION.finditer(segment):
        from fractions import Fraction

        from friday.plugins.framework import SafeCalculator

        try:
            value = SafeCalculator.evaluate(match[1].replace("×", "*").replace("−", "-"), exact=True)
            if value != Fraction(match[2]):
                return "I couldn’t verify that numerical answer."
        except (ArithmeticError, ValueError):
            return "I couldn’t verify that calculation."
    return None


def grounded_stream(chunks, prompt):
    """Release one checked sentence at a time. Stop on an overlong segment."""
    from friday.brain import PROVIDER_UNAVAILABLE

    pending = ""
    emitted = False
    try:
        for chunk in chunks:
            if not chunk:
                continue
            for offset in range(0, len(chunk), 512):
                pending += chunk[offset:offset + 512]
                while match := _BOUNDARY.search(pending):
                    segment, pending = pending[:match.end()], pending[match.end():]
                    if len(segment) > 512:
                        yield "I couldn’t verify that long passage."
                        return
                    replacement = _replacement(segment, prompt)
                    if replacement:
                        yield " " + replacement
                        return
                    emitted |= bool(segment.strip())
                    yield segment
                # A provider can stall immediately after final punctuation.
                # Release plain prose only after the same grounding check.
                # Preserve lookahead for numbers, attribution, links, abbreviations
                # and time-sensitive queries whose checks span punctuation.
                if (len(pending) <= 512 and re.fullmatch(r" *[A-Za-z]+(?: [A-Za-z]+)* [a-z]{4,}[.!?]", pending)
                        and not re.search(r"\b(?:currently|today|right now|latest|current|according|www|ceo)\b",
                                          pending, re.I)):
                    replacement = _replacement(pending, prompt)
                    if replacement:
                        yield " " + replacement
                        return
                    emitted = True
                    yield pending
                    pending = ""
                if len(pending) > 512:
                    yield "I couldn’t verify that long passage."
                    return
        if pending.strip():
            replacement = _replacement(pending, prompt)
            yield (" " if emitted else "") + replacement if replacement else pending
        elif not emitted:
            yield PROVIDER_UNAVAILABLE
    except Exception:
        yield " " + PROVIDER_UNAVAILABLE
    finally:
        if close := getattr(chunks, "close", None):
            close()
