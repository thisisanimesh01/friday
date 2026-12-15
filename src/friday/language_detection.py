"""FRIDAY H.2 — Context-aware language understanding.

Bounded, deterministic language interpretation for English, Hindi (Devanagari),
Romanized Hindi (Hinglish) and mixed-script conversation.

Design goals (H.2 §3):
  * Support English, Hindi (Devanagari), Romanized Hindi, Hinglish and mixed
    script sentences without depending solely on Unicode script detection
    (Hinglish is Latin script).
  * Use conversational context to disambiguate short / ambiguous follow-ups.
  * Honour explicit language instructions; they override automatic detection.
  * Preserve the user's requested language and script.
  * No model calls, no translation chains, no exact-sentence patches.

The detector is deterministic and side-effect free so the unified cognitive
core can call it on every turn without adding latency or a parallel pipeline.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from typing import Optional


class Language(str, Enum):
    """Supported conversational languages."""

    ENGLISH = "en"
    HINDI = "hi"            # Devanagari script
    HINGLISH = "hinglish"   # Romanized Hindi (Latin script)
    MIXED = "mixed"         # genuinely mixed within one turn


class Script(str, Enum):
    """Writing system used by a turn."""

    LATIN = "latin"
    DEVANAGARI = "devanagari"
    MIXED = "mixed"


@dataclass
class LanguageDetection:
    """The bounded language interpretation for a single turn."""

    language: Language
    script: Script
    explicit: bool = False
    confidence: float = 0.0
    reason: str = ""
    requested: Optional[Language] = None

    @property
    def is_hindi_script(self) -> bool:
        return self.script == Script.DEVANAGARI


_DEVANAGARI = re.compile(r"[\u0900-\u097F]")
_LATIN = re.compile(r"[A-Za-z]")
_WORD = re.compile(r"[A-Za-z\u0900-\u097F]+")

# Explicit language-instruction phrases (override automatic detection).
# Covers English, Hindi (Devanagari) and Romanized Hinglish requests.
_EXPLICIT_PATTERNS: tuple[tuple[re.Pattern[str], Language, Script], ...] = (
    # Romanized / Devanagari Hindi requests.
    (re.compile(r"\b(?:in|into)\s+roman(?:ized)?\s+hindi\b", re.IGNORECASE), Language.HINGLISH, Script.LATIN),
    (re.compile(r"\b(?:in|into)\s+hindi\b", re.IGNORECASE), Language.HINDI, Script.DEVANAGARI),
    (re.compile(r"\bhinglish\s+mein\b", re.IGNORECASE), Language.HINGLISH, Script.LATIN),
    (re.compile(r"\bhindi\s+mein\b", re.IGNORECASE), Language.HINDI, Script.DEVANAGARI),
    (re.compile(r"\benglish\s+mein\b", re.IGNORECASE), Language.ENGLISH, Script.LATIN),
    (re.compile(r"हिंदी\s+में|हिन्दी\s+में|देवनागरी\s+में|रोमन\s+में"), Language.HINDI, Script.DEVANAGARI),
    # English requests.
    (re.compile(r"\b(?:in|into)\s+english\b", re.IGNORECASE), Language.ENGLISH, Script.LATIN),
    (re.compile(r"अंग्रेज़ी\s+में|अंग्रेजी\s+में"), Language.ENGLISH, Script.LATIN),
    # Generic "answer / respond / reply in <lang>" and "switch / talk / speak to <lang>".
    (re.compile(
        r"\b(?:answer|respond|reply|speak|talk|write|say|switch)\b[^.?!]*\b(?:in|to)\s+"
        r"(?:roman(?:ized)?\s+hindi|hinglish)\b", re.IGNORECASE), Language.HINGLISH, Script.LATIN),
    (re.compile(
        r"\b(?:answer|respond|reply|speak|talk|write|say|switch)\b[^.?!]*\b(?:in|to)\s+hindi\b",
        re.IGNORECASE), Language.HINDI, Script.DEVANAGARI),
    (re.compile(
        r"\b(?:answer|respond|reply|speak|talk|write|say|switch)\b[^.?!]*\b(?:in|to)\s+english\b",
        re.IGNORECASE), Language.ENGLISH, Script.LATIN),
    (re.compile(
        r"\b(?:answer|respond|reply|speak|talk|write|say|switch)\b[^.?!]*\b(?:in|to)\s+devanagari\b",
        re.IGNORECASE), Language.HINDI, Script.DEVANAGARI),
)

# Romanized-Hindi function/content words. Strong markers are unambiguous Hindi
# tokens; weak markers are shared with English and only count partially.
_STRONG_HINGLISH: frozenset[str] = frozenset({
    "hai", "hain", "hoon", "nahi", "nahin", "mat", "kya", "kyaa", "kaisa",
    "kaisi", "kaise", "kaun", "kab", "kahan", "kitna", "kitni", "aap", "tum",
    "mujhe", "mujh", "mera", "meri", "mere", "tera", "teri", "apna", "apni",
    "hume", "hum", "aaj", "kal", "abhi", "kabhi", "hamesha", "bahut", "bohot",
    "thoda", "thodi", "accha", "acchha", "bura", "pyara", "pyaar", "chai",
    "khana", "khaana", "paani", "pani", "ghar", "kaam", "din", "raat", "subah",
    "shaam", "mausam", "garmi", "sardi", "barish", "kitaab", "kitab", "padhna",
    "padha", "likhna", "likha", "bolna", "bola", "kaha", "kaho", "batao",
    "bata", "suno", "sun", "chalo", "karo", "karna", "kiya", "hua", "hui",
    "raha", "rahi", "gaya", "gayi", "aaya", "aayi", "chahiye", "chaahiye",
    "pasand", "theek", "haan", "han", "shukriya", "dhanyavaad", "alvida",
    "namaste", "namaskar", "madad", "sakte", "sakta", "sakri", "kar", "de",
    "do", "mein", "se", "ko", "ka", "ke", "ki", "par", "aur", "lekin", "ya",
    "bahut", "zyada", "kam", "accha", "theek", "thik", "kuch", "sab", "koi",
})
_WEAK_HINGLISH: frozenset[str] = frozenset({
    "main", "ho", "tu", "din", "raat", "kar", "hota", "hoti", "chahiye",
})

# Short, context-dependent tokens that carry no language signal on their own.
_CONTEXT_TOKENS: frozenset[str] = frozenset({
    "and", "you", "so", "ok", "okay", "yes", "no", "yeah", "yep", "nope",
    "aur", "haan", "han", "theek", "thik", "accha", "achha",
})


def _script_counts(text: str) -> tuple[int, int]:
    dev = len(_DEVANAGARI.findall(text))
    lat = len(_LATIN.findall(text))
    return dev, lat


def _words(text: str) -> list[str]:
    return [w.casefold() for w in _WORD.findall(text)]


def _hinglish_score(words: list[str]) -> float:
    score = 0.0
    seen: set[str] = set()
    for w in words:
        if w in seen:
            continue
        if w in _STRONG_HINGLISH:
            score += 1.0
            seen.add(w)
        elif w in _WEAK_HINGLISH:
            score += 0.5
            seen.add(w)
    return score


def _explicit(text: str) -> Optional[tuple[Language, Script]]:
    for pattern, lang, script in _EXPLICIT_PATTERNS:
        if pattern.search(text):
            return lang, script
    return None


def _context_language(history: Optional[list[tuple[str, str]]]) -> Optional[Language]:
    """Infer the language of the ongoing conversation from recent turns."""
    if not history:
        return None
    for question, answer in reversed(history):
        for candidate in (question, answer):
            if not candidate:
                continue
            det = _detect_standalone(candidate)
            if det is not None and det.language != Language.MIXED:
                return det.language
    return None


def _detect_standalone(text: str) -> Optional[LanguageDetection]:
    """Detect language from the text alone (no context, no explicit override)."""
    dev, lat = _script_counts(text)
    words = _words(text)
    if not words and dev == 0:
        return None

    # Devanagari present.
    if dev > 0 and lat == 0:
        return LanguageDetection(Language.HINDI, Script.DEVANAGARI, confidence=0.95,
                                 reason="devanagari-only")
    if dev > 0 and lat > 0:
        if dev >= 2 * lat:
            return LanguageDetection(Language.HINDI, Script.DEVANAGARI, confidence=0.8,
                                     reason="devanagari-dominant-mixed")
        if re.search(r"(?:^|\s)(?:समझाओ|बताओ|कैसे|क्यों|क्या|समझाइए)(?=\s|[?.!।]|$)", text):
            return LanguageDetection(Language.MIXED, Script.MIXED, confidence=0.8,
                                     reason="mixed-hindi-request")
        if lat >= 2 * dev:
            sub = _detect_latin(words)
            return sub
        return LanguageDetection(Language.MIXED, Script.MIXED, confidence=0.6,
                                 reason="balanced-mixed-script")

    # Latin only.
    return _detect_latin(words)


def _detect_latin(words: list[str]) -> LanguageDetection:
    if {"samjhao", "samjhaao", "samjhaiye", "bataiye", "samjhana"} & set(words):
        return LanguageDetection(Language.HINGLISH, Script.LATIN, confidence=0.85,
                                 reason="roman-hindi-request")
    score = _hinglish_score(words)
    strong = sum(1 for w in set(words) if w in _STRONG_HINGLISH)
    if score >= 1.5 or (strong >= 1 and len(words) <= 2):
        return LanguageDetection(Language.HINGLISH, Script.LATIN,
                                 confidence=min(0.95, 0.6 + 0.1 * score),
                                 reason="hinglish-lexicon")
    return LanguageDetection(Language.ENGLISH, Script.LATIN, confidence=0.7,
                             reason="latin-no-hinglish-markers")


def detect_language(
    text: str,
    history: Optional[list[tuple[str, str]]] = None,
    *,
    session_language: Optional[Language] = None,
) -> LanguageDetection:
    """Return the bounded language interpretation for ``text``.

    Order of precedence:
      1. Explicit in-message language instruction (highest).
      2. Strong script / lexicon evidence in the message.
      3. Session-level requested language (set by an earlier explicit request).
      4. Conversational context for short / ambiguous follow-ups.
      5. English default (preserves the English-first baseline).
    """
    if not text or not text.strip():
        return LanguageDetection(Language.ENGLISH, Script.LATIN, confidence=0.5,
                                 reason="empty-default")

    explicit = _explicit(text)
    if explicit is not None:
        lang, script = explicit
        return LanguageDetection(lang, script, explicit=True, confidence=1.0,
                                 reason="explicit-instruction", requested=lang)

    standalone = _detect_standalone(text)
    words = _words(text)
    is_short = len(words) <= 3

    # A short, low-signal follow-up ("and you?", "aur?", "haan") relies on context.
    low_signal = is_short and (not words or all(w in _CONTEXT_TOKENS for w in words))
    if low_signal or (standalone is None and is_short):
        ctx = session_language or _context_language(history)
        if ctx is not None:
            return LanguageDetection(ctx, Script.DEVANAGARI if ctx == Language.HINDI else Script.LATIN,
                                     confidence=0.6, reason="context-followup")
        if standalone is not None:
            return standalone
        return LanguageDetection(Language.ENGLISH, Script.LATIN, confidence=0.5,
                                 reason="ambiguous-default")

    if standalone is not None:
        return standalone

    # Session language and context as a final fallback for unusual shapes.
    ctx = session_language or _context_language(history)
    if ctx is not None:
        return LanguageDetection(ctx, Script.DEVANAGARI if ctx == Language.HINDI else Script.LATIN,
                                 confidence=0.5, reason="context-fallback")
    return LanguageDetection(Language.ENGLISH, Script.LATIN, confidence=0.5,
                             reason="default")


def requested_language(text: str) -> Optional[Language]:
    """Return an explicit in-message language request, if any."""
    explicit = _explicit(text)
    return explicit[0] if explicit else None
