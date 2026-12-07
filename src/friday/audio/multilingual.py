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

import os
import re
from dataclasses import dataclass
from typing import Optional

import numpy as np

from friday.language_config import active_stt_language
from friday.language_detection import Language, detect_language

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
# Scripts the existing espeak-ng/Kokoro path can phonemize for our supported
# languages. Text dominated by other scripts (e.g. Arabic/Urdu) is not
# synthesized (honest text fallback) rather than spending unbounded time.
_ARABIC = re.compile(r"[\u0600-\u06FF\u0750-\u077F]")
_MAX_SYNTH_CHARS = 600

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
)

_ROMANIZED_RE = re.compile(
    r"\b(" + "|".join(sorted(_ROMANIZED_HI, key=len, reverse=True)) + r")\b",
    re.IGNORECASE,
)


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


def expand_abbrev(text: str) -> str:
    """Apply bounded speech-only abbreviation/symbol expansion."""
    if not text:
        return text
    out = text
    for pattern, repl in _ABBREV:
        out = pattern.sub(repl, out)
    return out


def romanized_to_devanagari(text: str) -> tuple[str, int]:
    """Return ``(text, replacements)`` with Romanized Hindi words mapped to
    Devanagari for *speech only*. Latin words that are not in the bounded
    lexicon are left untouched."""
    if not text:
        return text, 0
    count = 0

    def _sub(match: re.Match[str]) -> str:
        nonlocal count
        count += 1
        return _ROMANIZED_HI[match.group(1).casefold()]

    return _ROMANIZED_RE.sub(_sub, text), count


def speech_normalize(text: str, response_lang: Language | str) -> str:
    """Bounded, speech-only normalization of ``text`` for synthesis.

    Never mutates the input's displayed form or stored memory — callers keep the
    original response text for display/storage and pass this only to the TTS.

    English keeps the approved path unchanged (abbreviation expansion + whitespace
    collapse). Hindi / Hinglish / mixed responses additionally run the H.5 Hindi
    speech normalization (danda pauses, numerals, currency, markdown, emoji).
    """
    if not text:
        return ""
    lang = response_lang.value if isinstance(response_lang, Language) else str(response_lang)
    if lang in (Language.HINDI.value, Language.HINGLISH.value, Language.MIXED.value):
        from friday.audio.hindi_normalization import normalize_hindi_for_speech

        out, _ = romanized_to_devanagari(text)
        return normalize_hindi_for_speech(out)
    out = expand_abbrev(text)
    out = re.sub(r"\s+", " ", out).strip()
    return out


@dataclass(frozen=True)
class TTSSegment:
    """One bounded synthesis segment and its phonemization language."""

    text: str
    lang: str


def _primary_tts_lang(text: str, response_lang: Language | str) -> str:
    """Choose one synthesis language for the whole response (no switching)."""
    lang = response_lang.value if isinstance(response_lang, Language) else str(response_lang)
    if lang == Language.ENGLISH.value:
        return TTS_LANG_EN
    if lang in (Language.HINDI.value, Language.HINGLISH.value):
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
        from friday.audio.engines.neural import LibraTTSEngine

        # A caller-supplied engine is used as-is (a dummy / missing engine means
        # "no usable backend" → honest None). Otherwise default to Libra-TTS Nina.
        if engine is not None:
            self.engine = engine
        else:
            self.engine = LibraTTSEngine()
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
    ) -> Optional[np.ndarray]:
        """Synthesize ``text`` to float32 samples with Libra Nina, or ``None``.

        English uses ``lang="en"``; Hindi and Hinglish/mixed responses use
        ``lang="hi"`` after speech-only Devanagari normalization. The same Nina
        voice is used for all languages. Hinglish is synthesized as real audio
        (not a text fallback); callers that prefer text output can still ignore
        the returned samples.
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
        lang = response_lang.value if isinstance(response_lang, Language) else str(response_lang)
        tts_lang = "en" if lang == Language.ENGLISH.value else "hi"
        normalized = speech_normalize(text, response_lang)
        if not normalized or not normalized.strip():
            return None
        samples = self.engine.synthesize(
            normalized,
            voice=self.engine.VOICE_NAME,
            lang=tts_lang,
            speed=speed,
        )
        return samples

    def synthesize_segment(self, text: str, lang: str, *, speed: float | None = None):
        """Synthesize one pre-planned segment (used by streaming paths)."""
        if not self.is_available():
            return None
        target_speed = float(speed) if speed is not None else self.approved_speed
        tts_lang = "en" if lang == Language.ENGLISH.value else "hi"
        return self.engine.synthesize(
            text, voice=self.engine.VOICE_NAME, lang=tts_lang, speed=target_speed
        )
