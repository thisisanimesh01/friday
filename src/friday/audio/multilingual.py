"""FRIDAY Phase 4.6 — Multilingual speech synthesis with the Libra Nina voice.

This module provides language-aware TTS on top of the genuine Libra-TTS MLX
backend. It does not modify the approved English voice assets or the English
neural path (Kokoro/Hinata) used by ``TTSEngine.speak``; it only owns the
multilingual synthesis path.

  * Recognition language (STT) is resolved separately from the conversational
    response language (``resolve_stt_language`` vs ``detect_response_language``).
  * English, Hindi (Devanagari) and Hinglish (Romanized Hindi) are all
    synthesized with the **same Libra Nina female voice** (``voice="nina"``),
    returning real float32 audio at 24 kHz. No Kokoro/Hinata asset is
    substituted for Nina.
  * Hinglish is normalized to Devanagari for *speech only* (the displayed
    response text and stored memory are never altered) and then read by Nina as
    Hindi. It is no longer a forced text fallback.
  * Romanized-Hindi lexicon and abbreviation expansion are bounded and
    deterministic; all helpers are side-effect free.

``MultilingualTTS`` reuses a single lazy Libra-TTS MLX engine and never opens
the microphone or plays audio; the caller owns playback.
"""

from __future__ import annotations

import logging
import os
import re
import threading
from dataclasses import dataclass
from typing import TYPE_CHECKING, Optional

import numpy as np

if TYPE_CHECKING:
    from friday.audio.engines.neural import LibraTTSEngine

from friday.language_config import active_stt_language
from friday.language_detection import Language, detect_language

logger = logging.getLogger(__name__)

# TTS phonemization languages understood by the existing Kokoro/espeak-ng path.
TTS_LANG_EN = "en-us"
TTS_LANG_HI = "hi"

# H.5: native Kokoro Hindi female voice. The approved Hinata embedding is an
# English style vector and is unsuitable for Hindi, so Hindi uses a *native*
# Kokoro Hindi voice (no asset is modified; the English path is untouched).
# The user prefers ``hf_beta`` over ``hf_alpha``, so ``hf_beta`` is the
# preferred default for natural Hinglish; ``hf_alpha`` is kept only as a
# matched audition reference. Override with FRIDAY_HINDI_VOICE. Selection stays
# provisional until the user's listening approval; the English voice is never
# changed.
HINDI_VOICE = os.getenv("FRIDAY_HINDI_VOICE", "hf_beta").strip() or "hf_beta"
HINDI_VOICE_CANDIDATES = ("hf_beta", "hf_alpha")

_DEVANAGARI = re.compile(r"[\u0900-\u097F]")
_LATIN = re.compile(r"[A-Za-z]")
# Devanagari sentence danda / double danda (used by Hinglish text that carries
# them); converted to pause tags, never spoken.
_DANDA = "\u0964"
_DOUBLE_DANDA = "\u0965"
# Scripts the existing espeak-ng/Kokoro path can phonemize for our supported
# languages. Text dominated by other scripts (e.g. Arabic/Urdu) is not
# synthesized (honest text fallback) rather than spending unbounded time.
_ARABIC = re.compile(r"[\u0600-\u06FF\u0750-\u077F]")
_MAX_SYNTH_CHARS = 1500

# Bounded Romanized-Hindi -> Devanagari lexicon for *speech only*. Word-boundary,
# case-insensitive. This never rewrites stored memory or the visible reply.
_ROMANIZED_HI: dict[str, str] = {
    "hai": "है", "hain": "हैं", "hoon": "हूँ", "ho": "हो", "nahi": "नहीं",
    "nahin": "नहीं", "mat": "मत", "kya": "क्या", "kyaa": "क्या",
    "kaisa": "कैसा", "kaisi": "कैसी", "kaise": "कैसे", "kaun": "कौन",
    "kab": "कब", "kahan": "कहाँ", "kitna": "कितना", "kitni": "कितनी",
    "aap": "आप", "tum": "तुम", "mujhe": "मुझे", "mujh": "मुझे",
    "mera": "मेरा", "meri": "मेरी", "mere": "मेरे", "tera": "तेरा",
    "teri": "तेरी", "apna": "अपना", "apni": "अपनी", "hum": "हम",
    "hume": "हमें", "main": "मैं", "aaj": "आज", "kal": "कल", "abhi": "अभी",
    "bahut": "बहुत", "bohot": "बहुत", "zyada": "ज़्यादा", "kam": "कम",
    "thoda": "थोड़ा", "thodi": "थोड़ी", "accha": "अच्छा", "acchha": "अच्छा",
    "bura": "बुरा", "pyara": "प्यारा", "pyaar": "प्यार", "theek": "ठीक",
    "thik": "ठीक", "haan": "हाँ", "han": "हाँ", "shukriya": "शुक्रिया",
    "dhanyavaad": "धन्यवाद", "namaste": "नमस्ते", "namaskar": "नमस्कार",
    "alvida": "अलविदा", "chahiye": "चाहिए", "chaahiye": "चाहिए",
    "pasand": "पसंद", "kuch": "कुछ", "sab": "सब", "koi": "कोई",
    "aur": "और", "lekin": "लेकिन", "ya": "या", "mein": "में", "se": "से",
    "ko": "को", "ka": "का", "ke": "के", "ki": "की", "par": "पर",
    "din": "दिन", "raat": "रात", "subah": "सुबह", "shaam": "शाम",
    "mausam": "मौसम", "ghar": "घर", "kaam": "काम", "pani": "पानी",
    "paani": "पानी", "khana": "खाना", "kitaab": "किताब", "kitab": "किताब",
    "samjhao": "समझाओ", "samjhaao": "समझाओ",
    "banao": "बनाओ", "batao": "बताओ", "bata": "बता", "karo": "करो",
    "karna": "करना", "kiya": "किया", "hua": "हुआ", "hui": "हुई",
    "raha": "रहा", "rahi": "रही", "gaya": "गया", "gayi": "गई",
    "gai": "गई", "aaya": "आया", "aayi": "आई", "chalo": "चलो",
    "suno": "सुनो", "sun": "सुन", "madad": "मदद", "sakta": "सकता",
    "sakte": "सकते", "naam": "नाम", "rang": "रंग", "kaala": "काला",
    "kala": "काला", "pasandida": "पसंदीदा",
    "bhool": "भूल", "bhul": "भूल", "samajh": "समझ", "liye": "लिए",
    "wala": "वाला", "wali": "वाली", "kitne": "कितने", "kaunsa": "कौनसा",
}

# Conservative, bounded speech-only abbreviation / symbol expansion.
_ABBREV: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"&"), " and "),
    (re.compile(r"@"), " at "),
    (re.compile(r"%"), " percent "),
    (re.compile(r"\bvs\.?\b", re.IGNORECASE), " versus "),
    (re.compile(r"\betc\.?\b", re.IGNORECASE), " et cetera "),
    (re.compile(r"\be\.g\.?\b", re.IGNORECASE), " for example "),
    (re.compile(r"\bi\.e\.?\b", re.IGNORECASE), " that is "),
    (re.compile(r"\bapprox\.?\b", re.IGNORECASE), " approximately "),
    (re.compile(r"\bDr\.?\b", re.IGNORECASE), " Doctor "),
    (re.compile(r"\bMr\.?\b", re.IGNORECASE), " Mister "),
    (re.compile(r"\bMrs\.?\b", re.IGNORECASE), " Missus "),
    (re.compile(r"\bMs\.?\b", re.IGNORECASE), " Miss "),
    (re.compile(r"\bProf\.?\b", re.IGNORECASE), " Professor "),
    (re.compile(r"\bSr\.?\b", re.IGNORECASE), " Senior "),
    (re.compile(r"\bJr\.?\b", re.IGNORECASE), " Junior "),
    (re.compile(r"\bSt\.?\b", re.IGNORECASE), " Street "),
    (re.compile(r"\bAve\.?\b", re.IGNORECASE), " Avenue "),
    (re.compile(r"\bBlvd\.?\b", re.IGNORECASE), " Boulevard "),
    (re.compile(r"\bRd\.?\b", re.IGNORECASE), " Road "),
)

# Number pronunciation patterns for speech
# Order matters: more specific patterns first (versions, years) before general decimals
_NUMBER_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    # Version numbers: "v1.2.3" -> "v one two three"
    (re.compile(r"\bv(\d+(?:\.\d+)+)\b", re.IGNORECASE), lambda m: "v " + " ".join(_pronounce_number(d) for d in m.group(1).split("."))),
    # Years: "2024" -> "twenty twenty four"
    (re.compile(r"\b(19|20)\d{2}\b"), lambda m: _pronounce_year(m.group(0))),
    # Decimal numbers: "3.14" -> "three point one four"
    (re.compile(r"\b(\d+)\.(\d+)\b"), lambda m: _pronounce_decimal(m.group(1), m.group(2))),
    # Two-digit numbers (10-99): "21" -> "twenty one"
    (re.compile(r"\b(\d{2})\b"), lambda m: _pronounce_number(m.group(1))),
    # Single digits (not already spaced): "5" -> "five"
    (re.compile(r"(?<!\s)(\d)(?!\s)"), lambda m: _DIGIT_WORDS.get(m.group(1), m.group(1))),
)

_ROMANIZED_RE = re.compile(
    r"\b(" + "|".join(sorted(_ROMANIZED_HI, key=len, reverse=True)) + r")\b",
    re.IGNORECASE,
)

# Number word mappings for pronunciation
_DIGIT_WORDS = {
    "0": "zero", "1": "one", "2": "two", "3": "three", "4": "four",
    "5": "five", "6": "six", "7": "seven", "8": "eight", "9": "nine",
}

_TEEN_WORDS = {
    "10": "ten", "11": "eleven", "12": "twelve", "13": "thirteen",
    "14": "fourteen", "15": "fifteen", "16": "sixteen",
    "17": "seventeen", "18": "eighteen", "19": "nineteen",
}

_TENS_WORDS = {
    "20": "twenty", "30": "thirty", "40": "forty", "50": "fifty",
    "60": "sixty", "70": "seventy", "80": "eighty", "90": "ninety",
}

# Hinglish normalization variants for controlled comparison (4.6.4).
# romanized:         all Latin script, natural code-switching (lang="en")
# selective_devanagari: common Hindi words -> Devanagari, English terms kept Latin (lang="hi")
# mixed:             as-written input, dominant script decides lang
HINGLISH_VARIANT_ROMANIZED = "romanized"
HINGLISH_VARIANT_SELECTIVE_DEVANAGARI = "selective_devanagari"
HINGLISH_VARIANT_MIXED = "mixed"

_SUPPORTED_HINGLISH_VARIANTS = frozenset({
    HINGLISH_VARIANT_ROMANIZED,
    HINGLISH_VARIANT_SELECTIVE_DEVANAGARI,
    HINGLISH_VARIANT_MIXED,
})

# Emotional delivery styles offered for refinement (4.6.4). Only these plus
# None (default) are used; unsupported styles fall back to default delivery.
SUPPORTED_EMOTIONAL_STYLES = frozenset({"warm", "tender", "calm", "cheerful"})


def _pronounce_decimal(whole: str, fractional: str) -> str:
    """Pronounce a decimal number (e.g., '3.14' -> 'three point one four')."""
    whole_words = _pronounce_number(whole)
    fractional_words = " ".join(_DIGIT_WORDS[d] for d in fractional if d in _DIGIT_WORDS)
    return f"{whole_words} point {fractional_words}"


def _pronounce_year(year: str) -> str:
    """Pronounce a year (e.g., '2024' -> 'twenty twenty four')."""
    if len(year) == 4:
        first = year[:2]
        second = year[2:]
        return f"{_pronounce_number(first)} {_pronounce_number(second)}"
    return _pronounce_number(year)


def _pronounce_number(num: str) -> str:
    """Pronounce a number up to 99."""
    if num in _TEEN_WORDS:
        return _TEEN_WORDS[num]
    if num in _TENS_WORDS:
        return _TENS_WORDS[num]
    if len(num) == 2 and num[0] in "23456789":
        tens = num[0] + "0"
        ones = num[1]
        if ones == "0":
            return _TENS_WORDS[tens]
        return f"{_TENS_WORDS[tens]} {_DIGIT_WORDS[ones]}"
    # Single digit or fallback
    return " ".join(_DIGIT_WORDS.get(d, d) for d in num)


def expand_abbrev(text: str) -> str:
    """Apply bounded speech-only abbreviation/symbol expansion and number pronunciation."""
    if not text:
        return text
    out = text
    for pattern, repl in _ABBREV:
        out = pattern.sub(repl, out)
    # Apply number pronunciation patterns
    for pattern, repl_func in _NUMBER_PATTERNS:
        out = pattern.sub(repl_func, out)
    return out


def _selective_devanagari_normalize(text: str) -> str:
    """Convert common Romanized-Hindi words to Devanagari, keep English terms.

    Selective Devanagari: only words in the bounded Romanized-Hindi lexicon are
    converted to Devanagari; English technical/proper terms and other words stay
    in Latin script. Produces mixed-script text read as Hindi (lang="hi").
    """
    if not text:
        return ""
    out, _ = romanized_to_devanagari(text)
    out = re.sub(r"\s+", " ", out).strip()
    return out


def _validate_emotional_style(style: Optional[str]) -> Optional[str]:
    """Return ``style`` if supported, else None (default delivery).

    Never invents or fabricates unsupported emotion/prosody controls.
    """
    if style is None or style in SUPPORTED_EMOTIONAL_STYLES:
        return style
    logger.warning("Unsupported emotional style '%s'; using default delivery.", style)
    return None


# Devanagari danda / double danda (used by Hinglish text that carries them);
# converted to ordinary sentence punctuation, never spoken as markup.
_DANDA = "\u0964"
_DOUBLE_DANDA = "\u0965"


# Shared Libra-TTS MLX engine (model loaded once, reused across calls). Without
# this, every MultilingualTTS() constructed a fresh LibraTTSEngine and reloaded
# the ~1 GB MLX model on every synthesis (~5 s of the ~13 s turn latency).
_SHARED_LIBRA_ENGINE: Optional["LibraTTSEngine"] = None
_SHARED_LIBRA_LOCK = threading.Lock()


def _get_shared_libra_engine():
    """Return a lazily-created, shared LibraTTSEngine (model loaded once)."""
    from friday.audio.engines.neural import LibraTTSEngine

    global _SHARED_LIBRA_ENGINE
    if _SHARED_LIBRA_ENGINE is None:
        with _SHARED_LIBRA_LOCK:
            if _SHARED_LIBRA_ENGINE is None:
                _SHARED_LIBRA_ENGINE = LibraTTSEngine()
    return _SHARED_LIBRA_ENGINE


def _latin_pause_tags(text: str) -> str:
    """Normalize Latin-script speech text without spoken control markup.

    Ordinary punctuation is preserved so the phonemizer creates natural
    sentence boundaries. No ``<short pause>``/``<long pause>`` tags are
    inserted: the Libra-TTS backend would pronounce them as literal words.
    """
    if not text:
        return text
    out = text.replace(_DANDA, ". ")
    out = out.replace(_DOUBLE_DANDA, ". ")
    # Add slight pause after commas for natural rhythm
    out = re.sub(r",\s*", ", ", out)
    # Ensure proper spacing after sentence endings
    out = re.sub(r"\.\s*", ". ", out)
    out = re.sub(r"\?\s*", "? ", out)
    out = re.sub(r"!\s*", "! ", out)
    # Collapse internal whitespace but preserve trailing space after punctuation
    out = re.sub(r"[ \t]+", " ", out)
    # Don't strip trailing space after sentence-ending punctuation
    # Only strip leading/trailing whitespace that's not after punctuation
    out = out.rstrip()
    # If the string ends with sentence punctuation, ensure it has a trailing space
    if out and out[-1] in ".?!":
        out = out + " "
    return out


def _latin_speech_normalize(text: str) -> str:
    """Speech-only normalization for Latin-script text (English / Hinglish).

    Expands abbreviations, adds pause tags, and collapses whitespace. It does
    NOT convert Romanized Hindi to Devanagari — Hinglish keeps its mixed-script
    character and English words are preserved, which is what makes Hinglish
    sound natural rather than like pure Hindi.
    """
    if not text:
        return ""
    out = expand_abbrev(text)
    out = _latin_pause_tags(out)
    return out


def _baseline_speech_normalize(text: str, lang: str) -> str:
    """Baseline (4.6.1) speech-only normalization.

    Hinglish / mixed responses are converted to Devanagari for speech only and
    read as Hindi. English keeps abbreviation expansion without pause tags.
    Never mutates the displayed form or stored memory.
    """
    if lang == Language.HINDI.value or lang == Language.HINGLISH.value:
        from friday.audio.hindi_normalization import normalize_hindi_for_speech

        out, _ = romanized_to_devanagari(text)
        return normalize_hindi_for_speech(out)
    if lang == Language.MIXED.value:
        dev = len(_DEVANAGARI.findall(text or ""))
        lat = len(_LATIN.findall(text or ""))
        if dev >= lat and dev > 0:
            from friday.audio.hindi_normalization import normalize_hindi_for_speech

            out, _ = romanized_to_devanagari(text)
            return normalize_hindi_for_speech(out)
    out = expand_abbrev(text)
    out = re.sub(r"\s+", " ", out).strip()
    return out


def time_stretch_ola(samples: np.ndarray, speed_factor: float) -> np.ndarray:
    """Pitch-preserving time stretch via overlap-add (OLA).

    Changes duration without changing pitch, so speaker identity, pronunciation
    and emotional style are preserved; only the tempo changes.
    ``speed_factor > 1`` shortens the audio (faster); ``speed_factor < 1``
    lengthens it (slower); ``speed_factor == 1`` returns the input unchanged.

    Implemented in pure numpy (no scipy/librosa dependency) so it works on
    Apple Silicon without extra installs.
    """
    if speed_factor == 1.0 or samples.size == 0:
        return samples
    samples = np.asarray(samples, dtype=np.float32)
    n = len(samples)
    frame_size = 1024
    analysis_hop = 256
    synthesis_hop = max(1, int(round(analysis_hop / speed_factor)))
    window = np.hanning(frame_size).astype(np.float32)

    n_frames = max(1, (n - frame_size) // analysis_hop + 1)
    frames = np.empty((n_frames, frame_size), dtype=np.float32)
    for i in range(n_frames):
        start = i * analysis_hop
        frames[i] = samples[start:start + frame_size] * window

    out_len = (n_frames - 1) * synthesis_hop + frame_size
    out = np.zeros(out_len, dtype=np.float32)
    for i in range(n_frames):
        start = i * synthesis_hop
        out[start:start + frame_size] += frames[i] * window

    w2 = window * window
    norm = np.zeros(out_len, dtype=np.float32)
    for i in range(n_frames):
        start = i * synthesis_hop
        norm[start:start + frame_size] += w2
    norm[norm < 1e-6] = 1.0
    out = out / norm

    return np.clip(out, -1.0, 1.0).astype(np.float32)


def has_devanagari(text: str) -> bool:
    """Return True if ``text`` contains any Devanagari character."""
    return bool(_DEVANAGARI.search(text or ""))


def script_of(text: str) -> str:
    """Classify the dominant script of ``text``: devanagari/latin/mixed/empty."""
    dev = len(_DEVANAGARI.findall(text or ""))
    lat = len(_LATIN.findall(text or ""))
    if dev and lat:
        return "mixed"
    if dev:
        return "devanagari"
    if lat:
        return "latin"
    return "empty"


def resolve_stt_language(preferred: str | None = None) -> str:
    """Resolve the *recognition* language hint for the active mode.

    English-only mode pins ``"en"`` (no auto-detect drift); multilingual mode
    honours the caller preference (``"auto"`` by default) so Hindi / Hinglish
    stay available. This is the recognition language and is intentionally
    distinct from the conversational response language.
    """
    return active_stt_language(preferred)


def detect_response_language(
    text: str,
    history: Optional[list[tuple[str, str]]] = None,
    *,
    session_language: Optional[Language] = None,
) -> Language:
    """Resolve the *conversational response* language for ``text``.

    Reuses the H.2 context-aware detector so explicit requests, script and
    conversational context all apply. Recognition language never leaks here.
    """
    return detect_language(text, history, session_language=session_language).language


def romanized_to_devanagari(
    text: str, *, preserve_ambiguous: bool = False
) -> tuple[str, int]:
    """Return ``(text, replacements)`` with Romanized Hindi words mapped to
    Devanagari for *speech only*. Latin words that are not in the bounded
    lexicon are left untouched."""
    if not text:
        return text, 0
    count = 0

    def _sub(match: re.Match[str]) -> str:
        nonlocal count
        word = match.group(1).casefold()
        if preserve_ambiguous and (word in {"main", "mat", "par", "ya", "ho"}
                                   or match.group(1).isupper()):
            return match.group(1)
        count += 1
        return _ROMANIZED_HI[word]

    return _ROMANIZED_RE.sub(_sub, text), count


def speech_normalize(
    text: str,
    response_lang: Language | str,
    *,
    baseline: bool = False,
    hinglish_variant: str = HINGLISH_VARIANT_SELECTIVE_DEVANAGARI,
) -> str:
    """Bounded, speech-only normalization of ``text`` for synthesis.

    Never mutates the input's displayed form or stored memory — callers keep the
    original response text for display/storage and pass this only to the TTS.

    With ``baseline=False`` (optimized, 4.6.2): English and Hinglish keep their
    Latin script (English words preserved, Romanized Hindi read as natural
    code-switching) and gain pause tags for rhythm. Hindi (Devanagari) uses the
    H.5 normalization. Mixed responses follow the dominant script.

    With ``baseline=True`` (4.6.1): Hinglish / mixed responses are converted to
    Devanagari for speech only and read as Hindi (pure-Hindi sound). English
    keeps abbreviation expansion without pause tags.

    ``hinglish_variant`` controls how Hinglish text is normalized (only applies
    when ``response_lang`` is Hinglish/Mixed and ``baseline`` is False):
      * ``selective_devanagari`` (default): common Hindi words -> Devanagari,
        English terms kept Latin; read as Hindi.
      * ``romanized``: all Latin script, natural code-switching.
      * ``mixed``: as-written input, dominant script decides lang.
    """
    if not text:
        return ""
    lang = response_lang.value if isinstance(response_lang, Language) else str(response_lang)
    if baseline:
        return _baseline_speech_normalize(text, lang)
    if lang == Language.HINDI.value:
        from friday.audio.hindi_normalization import normalize_hindi_for_speech

        out, _ = romanized_to_devanagari(text)
        return normalize_hindi_for_speech(out)
    if lang == Language.HINGLISH.value:
        if hinglish_variant not in _SUPPORTED_HINGLISH_VARIANTS:
            logger.warning(
                "Unsupported Hinglish variant '%s'; using selective_devanagari.", hinglish_variant
            )
            hinglish_variant = HINGLISH_VARIANT_SELECTIVE_DEVANAGARI
        if hinglish_variant == HINGLISH_VARIANT_SELECTIVE_DEVANAGARI:
            return _selective_devanagari_normalize(text)
        if hinglish_variant == HINGLISH_VARIANT_MIXED:
            return re.sub(r"\s+", " ", text or "").strip()
        # romanized: natural code-switching, all Latin.
        return _latin_speech_normalize(text)
    if lang == Language.MIXED.value:
        dev = len(_DEVANAGARI.findall(text or ""))
        lat = len(_LATIN.findall(text or ""))
        if dev >= lat and dev > 0:
            from friday.audio.hindi_normalization import normalize_hindi_for_speech

            out, _ = romanized_to_devanagari(text)
            return normalize_hindi_for_speech(out)
        return _latin_speech_normalize(text)
    # English (and any other): optimized path with pause tags.
    out = expand_abbrev(text)
    out = _latin_pause_tags(out)
    # Collapse internal whitespace but preserve trailing space after punctuation
    out = re.sub(r"[ \t]+", " ", out)
    out = out.rstrip()
    if out and out[-1] in ".?!":
        out = out + " "
    return out


@dataclass(frozen=True)
class TTSSegment:
    """One bounded synthesis segment and its phonemization language."""

    text: str
    lang: str


def _primary_tts_lang(text: str, response_lang: Language | str) -> str:
    """Choose one synthesis language for the whole response (no switching).

    Hinglish (Romanized Hindi, Latin script) is read as ``en`` so English words
    are preserved and Nina reads the Romanized Hindi words as natural code
    switching. Devanagari Hindi is read as ``hi``. Mixed responses follow the
    dominant script.
    """
    lang = response_lang.value if isinstance(response_lang, Language) else str(response_lang)
    if lang == Language.ENGLISH.value or lang == Language.HINGLISH.value:
        return TTS_LANG_EN
    if lang == Language.HINDI.value:
        return TTS_LANG_HI
    # Mixed: use Devanagari if it dominates the letters, else English.
    dev = len(_DEVANAGARI.findall(text))
    lat = len(_LATIN.findall(text))
    return TTS_LANG_HI if dev >= lat and dev > 0 else TTS_LANG_EN


def plan_tts_segments(text: str, response_lang: Language | str) -> list[TTSSegment]:
    """Return a single bounded synthesis segment for the whole response.

    The whole response is synthesized in one primary language so there is **no
    intra-sentence voice switching** (which sounds disjointed and multiplies
    engine calls). Mixed Hindi/English sentences are read with the dominant
    language's phonemizer; embedded technical terms are a documented limitation
    (H.5), not a reason to switch voices mid-sentence.
    """
    if not text or not text.strip():
        return []
    return [TTSSegment(text.strip(), _primary_tts_lang(text, response_lang))]


def tts_language_for_response(response_lang: Language | str) -> str:
    """Return the *primary* TTS language for a response (for reporting)."""
    lang = response_lang.value if isinstance(response_lang, Language) else str(response_lang)
    if lang == Language.HINGLISH.value:
        return TTS_LANG_EN
    return TTS_LANG_HI if lang in (Language.HINDI.value, Language.MIXED.value) else TTS_LANG_EN


# Honest, concise indication that natural Hinglish speech is temporarily
# unavailable (H.5 conditional closure). Shown at most once per session; the
# complete Hinglish text response is always preserved.
HINGLISH_SPEECH_UNAVAILABLE_NOTE = (
    "[Natural Hinglish speech is temporarily unavailable; showing the full text reply.]"
)


def is_hinglish_response(response_lang: Language | str) -> bool:
    """Return True for Hinglish / mixed responses (which use text fallback)."""
    lang = response_lang.value if isinstance(response_lang, Language) else str(response_lang)
    return lang in (Language.HINGLISH.value, Language.MIXED.value)


class MultilingualTTS:
    """Libra-TTS MLX synthesis for English, Hindi and Hinglish with the Nina voice.

    English, Devanagari Hindi and Romanized Hinglish are all synthesized with the
    same Libra Nina female voice (``voice="nina"``), returning real float32 audio
    at 24 kHz. Hinglish text is normalized to Devanagari for *speech only* before
    synthesis so Nina reads it as Hindi; the displayed text and stored memory are
    never modified.

    Returns ``None`` on guard failure or when the Libra backend is unavailable
    (honest fallback / fail closed). It never substitutes Kokoro or Hinata
    assets, and it never plays audio or touches the microphone (the caller owns
    playback).
    """

    def __init__(self, engine=None, *, gap_ms: int = 120):
        # A caller-supplied engine is used as-is (a dummy / missing engine means
        # "no usable backend" → honest None). Otherwise default to the shared
        # Libra-TTS Nina engine so the MLX model loads once and is reused.
        if engine is not None:
            self.engine = engine
        else:
            self.engine = _get_shared_libra_engine()
        self.gap_ms = max(0, int(gap_ms))

    def is_available(self) -> bool:
        try:
            return bool(self.engine.is_available())
        except Exception:
            return False

    @property
    def approved_speed(self) -> float:
        return float(getattr(self.engine, "speed", 1.0) or 1.0)

    def synthesize(
        self,
        text: str,
        response_lang: Language | str = Language.ENGLISH,
        *,
        speed: float | None = None,
        style: Optional[str] = None,
        baseline: bool = False,
        hinglish_variant: str = HINGLISH_VARIANT_SELECTIVE_DEVANAGARI,
    ) -> Optional[np.ndarray]:
        """Synthesize ``text`` to float32 samples with Libra Nina, or ``None``.

        English and Hinglish (Romanized, Latin script) use ``lang="en"`` so
        English words are preserved and Hinglish sounds like natural code
        switching. Hindi (Devanagari) and devanagari-dominant mixed responses
        use ``lang="hi"``. The same Nina voice is used for all languages.
        Hinglish is synthesized as real audio (not a text fallback); callers
        that prefer text output can still ignore the returned samples.

        ``style`` selects a supported Libra-TTS emotional delivery (warm,
        tender, calm, cheerful). Unsupported styles fall back to default
        delivery; the emotional style is never changed merely to alter speed.

        ``speed`` applies pitch-preserving time stretching (overlap-add) after
        synthesis, so pitch, speaker identity, pronunciation and emotional style
        are preserved while only the tempo changes. The default speed is 1.00x;
        no time stretching is applied at 1.00x.

        ``baseline`` restores the 4.6.1 normalization (Hinglish converted to
        Devanagari and read as Hindi; English without pause tags).

        ``hinglish_variant`` controls how Hinglish text is normalized (only
        applies when ``response_lang`` is Hinglish/Mixed and ``baseline`` is
        False): ``selective_devanagari`` (default, common Hindi words ->
        Devanagari, English terms kept Latin), ``romanized`` (all Latin), or
        ``mixed`` (as-written input).
        """
        # Bounded guard: skip synthesis (honest text fallback) for over-long text
        # or text dominated by an unsupported script (e.g. Arabic/Urdu), which
        # can otherwise stall the phonemizer.
        if not text or len(text) > _MAX_SYNTH_CHARS:
            return None
        if _ARABIC.search(text) and not _DEVANAGARI.search(text):
            return None
        if not self.is_available():
            return None
        style = _validate_emotional_style(style)
        # Normalize first (honors baseline vs optimized), then choose the
        # phonemization language from the *normalized* script so that baseline
        # Hinglish (converted to Devanagari) is read as Hindi while optimized
        # Hinglish (kept in Latin) is read as English.
        normalized = speech_normalize(
            text, response_lang, baseline=baseline,
            hinglish_variant=hinglish_variant,
        )
        if not normalized or not normalized.strip():
            return None
        tts_lang = "hi" if _DEVANAGARI.search(normalized) else "en"
        # Synthesize at the approved baseline speed (1.00x) with the requested
        # emotional style. ``speed`` is NOT passed to the backend because
        # Libra-TTS pace requires a style and would alter the emotional
        # delivery. Instead we stretch in the time domain to preserve pitch
        # and style. No stretching is applied at 1.00x.
        samples = self.engine.synthesize(
            normalized,
            voice=self.engine.VOICE_NAME,
            lang=tts_lang,
            style=style,
        )
        if samples is None:
            return None
        target_speed = float(speed) if speed is not None else 1.0
        if target_speed != 1.0:
            samples = time_stretch_ola(samples, target_speed)
        return samples

    def synthesize_segment(
        self,
        text: str,
        lang: str,
        *,
        speed: float | None = None,
        style: Optional[str] = None,
        baseline: bool = False,
        hinglish_variant: str = HINGLISH_VARIANT_ROMANIZED,
    ):
        """Synthesize one pre-planned segment (used by streaming paths)."""
        if not self.is_available():
            return None
        style = _validate_emotional_style(style)
        target_speed = float(speed) if speed is not None else self.approved_speed
        tts_lang = "hi" if lang == Language.HINDI.value else "en"
        samples = self.engine.synthesize(
            text,
            voice=self.engine.VOICE_NAME,
            lang=tts_lang,
            style=style,
        )
        if samples is None:
            return None
        if target_speed != 1.0:
            samples = time_stretch_ola(samples, target_speed)
        return samples
