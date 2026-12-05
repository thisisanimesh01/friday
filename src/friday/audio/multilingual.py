"""FRIDAY H.4 — Multilingual speech helpers and Hindi TTS path.

This module adds multilingual *speech* support on top of the existing audio
stack without modifying the approved English voice assets or the English
synthesis path:

  * Recognition language (STT) is resolved separately from the conversational
    response language (``resolve_stt_language`` vs ``detect_response_language``).
  * English synthesis is untouched: ``en-us`` + the approved Hinata embedding +
    the approved 1.14x speed (handled by the existing engine defaults).
  * Hindi / natural Hinglish uses a **separate** ``lang="hi"`` phonemization path
    with a native Kokoro Hindi female voice (``hf_beta`` preferred). No approved
    English asset is modified or substituted.
  * Romanized Hinglish is handled by bounded, **speech-only** normalization
    (``speech_normalize``); the displayed response text and stored memory are
    never altered.

All helpers are deterministic and side-effect free. ``MultilingualTTS`` reuses
the shared Kokoro engine (lazy, single instance) and returns raw audio; it never
plays audio or touches the microphone.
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


class MultilingualTTS:
    """Hindi/English synthesis reusing the shared Kokoro engine (no playback).

    English is unchanged (en-us + approved Hinata vector + approved speed).
    Hindi / natural Hinglish uses a separate ``lang="hi"`` path with a native
    Kokoro Hindi female voice (``hf_beta`` preferred). Returns ``None`` (honest
    failure) when the engine is unavailable, so callers can fall back to text.
    """

    def __init__(self, engine=None, *, gap_ms: int = 120, hindi_voice: str | None = None):
        from friday.audio.tts import get_shared_neural_engine

        self.engine = engine or get_shared_neural_engine()
        self.gap_ms = max(0, int(gap_ms))
        self.hindi_voice = (hindi_voice or HINDI_VOICE).strip() or "hf_beta"
        self._hinglish = None
        self._hinglish_checked = False

    def _hinglish_engine(self):
        """Lazily resolve the optional native bilingual (rumik) engine.

        Returns ``None`` when Hinglish synthesis is disabled (``FRIDAY_HINGLISH_ENGINE=off``)
        or the MLX runtime / weights are unavailable, so callers fall back to
        honest text rather than the rejected Kokoro Hinglish path.
        """
        if not self._hinglish_checked:
            self._hinglish_checked = True
            if os.getenv("FRIDAY_HINGLISH_ENGINE", "auto").strip().lower() == "off":
                self._hinglish = None
            else:
                try:
                    from friday.audio.engines.rumik import get_shared_rumik_engine

                    self._hinglish = get_shared_rumik_engine()
                except Exception:  # noqa: BLE001 - optional engine
                    self._hinglish = None
        return self._hinglish

    def is_available(self) -> bool:
        try:
            return bool(self.engine.is_available())
        except Exception:
            return False

    @property
    def approved_speed(self) -> float:
        return float(getattr(self.engine, "speed", 1.14) or 1.14)

    def synthesize(
        self,
        text: str,
        response_lang: Language | str = Language.ENGLISH,
        *,
        speed: float | None = None,
        softness: float | None = None,
    ) -> Optional[np.ndarray]:
        """Synthesize ``text`` to float32 samples, or ``None`` on any failure.

        ``speed`` / ``softness`` are optional H.5 refinements. For Hinglish /
        Mixed they override the bilingual (rumik) engine's configured values; for
        English / Hindi ``speed`` maps to the approved Kokoro speed control and
        ``softness`` is ignored (the approved English/Hindi assets are unchanged).
        """
        # Bounded guard: skip synthesis (honest text fallback) for over-long text
        # or text dominated by an unsupported script (e.g. Arabic/Urdu), which
        # can otherwise stall the phonemizer.
        if not text or len(text) > _MAX_SYNTH_CHARS:
            return None
        if _ARABIC.search(text) and not _DEVANAGARI.search(text):
            return None
        lang = response_lang.value if isinstance(response_lang, Language) else str(response_lang)
        # Hinglish / mixed responses use the native bilingual engine (rumik) when
        # available. If it is not, we return ``None`` (honest text fallback) — the
        # rejected Kokoro Hinglish phonemization is never silently substituted.
        if lang in (Language.HINGLISH.value, Language.MIXED.value):
            engine = self._hinglish_engine()
            if engine is None or not engine.is_available():
                return None
            normalized = speech_normalize(text, response_lang)
            if not normalized:
                return None
            kwargs: dict = {}
            if speed is not None:
                kwargs["speed"] = speed
            if softness is not None:
                kwargs["softness"] = softness
            return engine.synthesize(normalized, **kwargs)
        # English / Hindi keep the approved Kokoro path unchanged.
        if not self.is_available():
            return None
        normalized = speech_normalize(text, response_lang)
        segments = plan_tts_segments(normalized, response_lang)
        if not segments:
            return None
        target_speed = float(speed) if speed is not None else self.approved_speed
        gap = np.zeros(int(24000 * self.gap_ms / 1000.0), dtype=np.float32)
        pieces: list[np.ndarray] = []
        for seg in segments:
            # English keeps the approved Hinata embedding (voice_vector=None).
            # Hindi uses the native Kokoro Hindi voice (provisional, H.5).
            voice = self.hindi_voice if seg.lang == TTS_LANG_HI else None
            samples = self.engine.synthesize(
                seg.text, speed=target_speed, voice_vector=voice, lang=seg.lang
            )
            if samples is None:
                return None
            pieces.append(np.asarray(samples, dtype=np.float32))
            if seg is not segments[-1]:
                pieces.append(gap)
        return np.concatenate(pieces) if pieces else None

    def synthesize_segment(self, text: str, lang: str, *, speed: float | None = None):
        """Synthesize one pre-planned segment (used by streaming paths)."""
        if not self.is_available():
            return None
        target_speed = float(speed) if speed is not None else self.approved_speed
        voice = self.hindi_voice if lang == TTS_LANG_HI else None
        return self.engine.synthesize(text, speed=target_speed, voice_vector=voice, lang=lang)
