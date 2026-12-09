"""FRIDAY Phase 4.2 — Intelligent voice & language routing.

One deterministic router decides, for a single response, *which* voice profile
speaks and *how* it is synthesized. It consolidates the previously scattered
language checks in ``app.py`` / ``multilingual.py`` behind one authority, without
adding any parallel language-detection or voice system and without any extra LLM
call.

Design contract
---------------
* Classify the **actual response text** (English, Devanagari Hindi, Roman Hindi,
  natural Hinglish, or ambiguous) using deterministic, technical-term-aware
  signals. English technical terms / code / proper nouns embedded in a Hindi
  sentence are **not** treated as a language switch.
* Resolve the final language from the response classification, an explicit user
  preference, and session context (in that order of authority, with the response
  text winning when it is unambiguous).
* Select **one** compatible, approved, usable profile and **lock** it for the
  whole response (including streamed chunks). Mid-sentence speaker switching is
  impossible because exactly one profile is chosen per response.
* Verify profile usability, required assets, backend availability, authorization
  and supported languages **before** synthesis. If the selected profile is not
  usable, fall back to the honest text fallback — never a silent substitution of
  an incompatible or unapproved voice.
* Preserve the original response text; pronunciation normalization stays
  TTS-specific and never rewrites meaning.
* Invalidate cached decisions / voice handles when a profile is removed,
  registered, activated or rolled back (via the registry listener).

The default routing preserves the approved production behaviour:
English → Hinata neural (1.14x); Devanagari Hindi → approved Hindi voice
(``hf_beta``); Roman Hindi / Hinglish → honest text fallback.
"""

from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass
from enum import Enum
from typing import Optional

from friday.audio.voice_profile import VoiceProfile, VoiceRegistry, backend_available

logger = logging.getLogger(__name__)


class ResponseLanguage(str, Enum):
    """Detected language of a response (voice-routing granularity)."""

    ENGLISH = "en"
    HINDI_DEVANAGARI = "hi"
    HINDI_ROMAN = "hi-roman"
    HINGLISH = "hinglish"
    AMBIGUOUS = "ambiguous"


class RoutingMode(str, Enum):
    """How a response is synthesized."""

    NEURAL = "neural"                # approved neural voice (Hinata / Hindi voice)
    MULTILINGUAL = "multilingual"    # approved multilingual synthesis path
    TEXT_FALLBACK = "text_fallback"  # honest text fallback (no rejected speech)


@dataclass(frozen=True)
class RoutingDecision:
    """A single, locked routing decision for one entire response."""

    language: ResponseLanguage
    mode: RoutingMode
    profile_id: str
    language_code: Optional[str]   # "en-us" | "hi" | None
    reason: str
    text: str = ""                 # original response text, never modified
    locked: bool = True            # one profile for the whole response
    profile: Optional[VoiceProfile] = None

    @property
    def is_text_fallback(self) -> bool:
        return self.mode is RoutingMode.TEXT_FALLBACK


# --- deterministic, technical-term-aware classification -------------------------

_FENCE = re.compile(r"```.*?```", re.S)
_INLINE = re.compile(r"`[^`]*`")
_URL = re.compile(r"https?://\S+|www\.\S+")
_EMAIL = re.compile(r"\S+@\S+\.\S+")
_PATH = re.compile(r"(?:/[\w.-]+){2,}|[\w.-]+\.(?:py|js|ts|tsx|json|md|txt|yaml|yml|toml|csv|sh)\b")
_VERSION = re.compile(r"\bv?\d+(?:\.\d+)+\b")
_ACRONYM = re.compile(r"\b[A-Z]{2,}\b")
_IDENT = re.compile(r"\b[a-z]+_[a-z_]+\b|\b[a-z]+[A-Z][A-Za-z]*\b")
_DEVANAGARI = re.compile(r"[\u0900-\u097F]")
_LATIN_WORD = re.compile(r"[A-Za-z]+(?:'[A-Za-z]+)?")

# Romanized Hindi markers (general vocabulary, high-precision; deliberately
# excludes words that are also common English, e.g. "the"/"to"/"main"/"do", so
# an English sentence is never mistaken for Hindi). Covers pronouns, question
# words, postpositions, common verbs/nouns/adjectives, time and kinship terms,
# plus common transliteration variants. This is a general lexicon, not tuned to
# any particular test sentence.
_ROMAN_HINDI = frozenset(
    {
        # pronouns / demonstratives
        "mera", "meri", "mere", "maine", "tumhara", "tumhari", "tumhare", "tera",
        "teri", "tere", "hamara", "hamari", "hamare", "aapka", "aapki", "aapke",
        "uska", "uski", "uske", "unka", "unki", "unke", "iska", "iski", "iske",
        "unhone", "humko", "tumko", "usko", "isko", "tujhe", "mujhe", "apna",
        "apni", "apne", "tum", "aap", "hum", "woh", "yeh", "ye", "vo", "jo",
        "jis", "jise", "jinka", "jinki", "jinke", "koi", "kuch", "sab", "sabhi",
        "kisi", "kis", "kisne", "kisko",
        # question words
        "kya", "kyun", "kyu", "kaise", "kaisa", "kaisi", "kaun", "kab", "kahan",
        "kahaan", "kitna", "kitni", "kitne", "kaunsa", "kaunsi",
        # postpositions / particles / auxiliaries
        "hai", "hain", "hi", "hoga", "hogi", "hoge", "honge", "hota", "hoti",
        "hote", "hona", "tha", "thi", "ho", "hoon", "hun", "hu", "raha",
        "rahi", "rahe", "raho", "gaya", "gayi", "gaye", "aaya", "aayi", "aaye",
        "kar", "karo", "karein", "karte", "karta", "karti", "kiya", "kiye",
        "ki", "ka", "ke", "ko", "se", "mein", "par", "ya", "toh", "bhi", "tak",
        "talak", "wala", "wali", "wale", "saath", "liye",
        # common nouns
        "kaam", "naam", "mausam", "din", "subah", "shaam", "raat", "samay",
        "paani", "chai", "khana", "ghar", "bazaar", "kitaab", "rang", "bhai",
        "behen", "dost", "maa", "baap", "beta", "beti", "log", "baat", "baatein",
        "zindagi", "duniya", "desh", "sheher", "gaon", "raasta", "gaadi", "dhoop",
        # verbs (incl. transliteration variants)
        "dekh", "dekho", "dekha", "dekhi", "dekhe", "suno", "sun", "suna", "suni",
        "lo", "lao", "liya", "ja", "jao", "jaana", "jao", "chalo", "chalein",
        "khao", "khana", "peena", "piyo", "socho", "soch", "samjho", "samjha",
        "samajh", "batao", "bata", "batayega", "bana", "banao", "banana",
        "likho", "likha", "padho", "padha", "bhejo", "bhej", "bheja", "utho",
        "baitho", "kholo", "band", "diya", "hua", "hui", "bola", "kaha",
        "karne", "karna", "jaye", "aaye", "aana", "dena", "lena", "lagta",
        "lagti", "laga", "lagi", "lage", "mila", "mili", "mile", "milna",
        "milenge", "ruka", "ruko", "rukna", "shuru", "khatam", "chahiye",
        "chahie", "chahta", "chahti", "sakta", "sakti", "sakte", "karega",
        "karegi", "karenge", "karunga", "karungi", "jayega", "jayegi", "aayega",
        "aayegi", "rahega", "rahegi", "padhega", "likhega", "samjhega",
        "dekhega", "sunega", "sochega", "banayega",
        # adjectives / adverbs
        "accha", "acchi", "acche", "acha", "bura", "buri", "bure", "theek",
        "thik", "bahut", "jyada", "zyada", "kam", "thoda", "thodi", "thode",
        "sirf", "bas", "abhi", "ab", "phir", "kabhi", "hamesha", "jaldi",
        "dheere", "aasan", "mushkil", "sahi", "galat", "sach", "naya", "nayi",
        "purana", "purani", "bada", "badi", "chhota", "chhoti", "garam",
        "thanda", "meetha", "tez", "pasandida", "bhookh", "garmi", "thak", "kharab",
        "aapne", "khaya", "chalte", "chaiye", "nikla", "nikli", "pahucha", "pahuchi",
        # time / kinship / greetings / misc
        "aaj", "kal", "parso", "dopahar", "pehle", "baad", "turant", "haan",
        "nahi", "nahin", "ji", "arey", "yaar", "bilkul", "shukriya",
        "dhanyavaad", "kripya", "maaf", "shabaash", "mubarak", "namaste",
        "namaskar", "alvida", "madad", "sahayata",
    }
)

# Conservative technical/domain tokens ignored for language scoring (embedded terms).
_TECHNICAL = frozenset(
    {
        "api", "apis", "config", "server", "client", "code", "data", "file", "files",
        "json", "xml", "http", "https", "url", "uri", "cpu", "ram", "gpu", "db", "sql",
        "git", "repo", "commit", "branch", "merge", "lint", "build", "deploy", "runtime",
        "framework", "library", "function", "method", "class", "object", "string", "int",
        "bool", "none", "null", "true", "false", "error", "bug", "feature", "release",
        "version", "install", "terminal", "shell", "script", "package", "module", "import",
        "export", "request", "response", "endpoint", "database", "cache", "process",
        "thread", "async", "await", "python", "javascript", "typescript", "macos", "linux",
        "windows", "app", "id", "ok", "update", "message", "messages", "laptop",
        "wifi", "internet", "email", "hang", "crash", "busy", "meeting", "presentation",
        "review", "schedule", "reschedule", "discuss",
    }
)


def _strip_technical(text: str) -> str:
    """Remove code/URLs/identifiers/technical tokens so they never look like a switch."""
    cleaned = _FENCE.sub(" ", text)
    cleaned = _INLINE.sub(" ", cleaned)
    cleaned = _URL.sub(" ", cleaned)
    cleaned = _EMAIL.sub(" ", cleaned)
    cleaned = _PATH.sub(" ", cleaned)
    cleaned = _VERSION.sub(" ", cleaned)
    cleaned = _ACRONYM.sub(" ", cleaned)
    cleaned = _IDENT.sub(" ", cleaned)

    def _drop(match: re.Match) -> str:
        return " " if match.group(0).lower() in _TECHNICAL else match.group(0)

    return _LATIN_WORD.sub(_drop, cleaned)


def classify_response(text: str) -> ResponseLanguage:
    """Classify ``text`` into a :class:`ResponseLanguage` (deterministic, no LLM).

    Rules (technical/code/proper-noun tokens are ignored, so an English technical
    term inside a Hindi sentence is never a language switch):

    * any substantial English content (>=2 words) alongside Devanagari → Hinglish;
      a single embedded foreign/technical word stays Hindi (Devanagari);
    * Devanagari only → Hindi (Devanagari);
    * all-Latin with Roman-Hindi markers and no English content → Roman Hindi;
    * all-Latin mixing Roman-Hindi markers and English content → Hinglish;
    * all-Latin with no Roman-Hindi markers → English;
    * empty / only technical tokens → Ambiguous.
    """
    if not text or not text.strip():
        return ResponseLanguage.AMBIGUOUS

    cleaned = _strip_technical(text)
    devanagari = len(_DEVANAGARI.findall(cleaned))
    latin = [w.lower() for w in _LATIN_WORD.findall(cleaned)]
    roman_hindi = sum(1 for w in latin if w in _ROMAN_HINDI)
    english = sum(1 for w in latin if w not in _ROMAN_HINDI and w not in _TECHNICAL)

    if devanagari == 0 and not latin:
        return ResponseLanguage.AMBIGUOUS

    if devanagari > 0:
        if english >= 2:
            return ResponseLanguage.HINGLISH
        return ResponseLanguage.HINDI_DEVANAGARI

    # All-Latin response.
    if roman_hindi == 0:
        return ResponseLanguage.ENGLISH if english > 0 else ResponseLanguage.AMBIGUOUS
    # Any Roman-Hindi marker makes this non-English: prefer an honest fallback
    # over the English voice when the language is uncertain. Hinglish when
    # English content is also present, Roman Hindi when it is not.
    return ResponseLanguage.HINGLISH if english > 0 else ResponseLanguage.HINDI_ROMAN


def _coerce_language(value) -> Optional[ResponseLanguage]:
    """Best-effort map a hint (Language enum / str / ResponseLanguage) to a language."""
    if value is None:
        return None
    if isinstance(value, ResponseLanguage):
        return value
    raw = getattr(value, "value", value)
    raw = str(raw).strip().lower()
    if raw in ("en", "en-us", "en_us", "english"):
        return ResponseLanguage.ENGLISH
    if raw in ("hi", "hi-in", "hi_in", "hindi", "devanagari"):
        return ResponseLanguage.HINDI_DEVANAGARI
    if raw in ("hinglish", "mixed", "hi-roman", "roman", "romanized"):
        return ResponseLanguage.HINGLISH
    return None


class VoiceRouter:
    """Single authority for per-response voice & language routing."""

    # Default language → profile map. ``None`` means "no approved speech" → text
    # fallback. A future Hindi/Hinglish profile (or one authorized human voice for
    # all three languages) is configured here without changing routing logic.
    DEFAULT_MAP = {
        ResponseLanguage.ENGLISH: "hinata",
        ResponseLanguage.HINDI_DEVANAGARI: "hinata",  # Hindi voice (hf_beta) of the approved profile
        ResponseLanguage.HINDI_ROMAN: None,
        ResponseLanguage.HINGLISH: None,
        ResponseLanguage.AMBIGUOUS: "hinata",
    }

    # Online TTS profile map (used when TTS_PROVIDER=sarvam and CLOUD_TTS_AUTHORIZED=true)
    # Simran (simran_enhi_customer) is the approved default female voice for all languages.
    # Language changes NEVER switch speakers — one voice across EN/HI/Hinglish.
    SARVAM_MAP = {
        ResponseLanguage.ENGLISH: "sarvam-simran",
        ResponseLanguage.HINDI_DEVANAGARI: "sarvam-simran",
        ResponseLanguage.HINDI_ROMAN: "sarvam-simran",
        ResponseLanguage.HINGLISH: "sarvam-simran",
        ResponseLanguage.AMBIGUOUS: "sarvam-simran",
    }

    def __init__(
        self,
        registry: Optional[VoiceRegistry] = None,
        *,
        language_profile_map: Optional[dict] = None,
        tts=None,
        base_dir=None,
        check_backend: bool = True,
    ):
        from friday.runtime_mode import external_network_allowed

        self.registry = registry or VoiceRegistry()
        self.tts = tts
        self.base_dir = base_dir
        self.check_backend = check_backend

        # Select profile map based on TTS provider
        tts_provider = os.getenv("TTS_PROVIDER", "local").lower()
        if tts_provider == "sarvam" and external_network_allowed():
            # Online TTS requires explicit cloud authorization
            if os.getenv("CLOUD_TTS_AUTHORIZED", "false").lower() in ("1", "true", "yes"):
                self._map = {**self.SARVAM_MAP, **(language_profile_map or {})}
            else:
                logger.warning("Sarvam TTS requested but CLOUD_TTS_AUTHORIZED not set; using local map")
                self._map = {**self.DEFAULT_MAP, **(language_profile_map or {})}
        else:
            self._map = {**self.DEFAULT_MAP, **(language_profile_map or {})}

        self._handles: dict[str, VoiceProfile] = {}
        self._decisions: dict[str, RoutingDecision] = {}
        # Optional unified temporary voice (e.g. Libra-TTS Nina) across all
        # languages. Config-gated so default routing is unchanged; Hinata stays
        # the rollback target. Unusable/unauthorized → honest text fallback.
        unified = (os.getenv("FRIDAY_UNIFIED_VOICE", "").strip() or None)
        if unified and language_profile_map is None:
            try:
                self.registry.get_profile(unified)
                for lang in (
                    ResponseLanguage.ENGLISH,
                    ResponseLanguage.HINDI_DEVANAGARI,
                    ResponseLanguage.HINDI_ROMAN,
                    ResponseLanguage.HINGLISH,
                ):
                    self._map[lang] = unified
            except Exception:  # noqa: BLE001 - unknown unified id → default map
                logger.warning("FRIDAY_UNIFIED_VOICE '%s' not registered; using default map", unified)
        try:
            self.registry.add_listener(self.invalidate)
        except Exception:  # noqa: BLE001 - listener wiring is best-effort
            logger.debug("could not attach router to registry", exc_info=True)

    # -- invalidation ---------------------------------------------------------

    def invalidate(self, profile_id: Optional[str] = None) -> None:
        """Drop cached handles/decisions for ``profile_id`` (or all when ``None``)."""
        if profile_id is None:
            self._handles.clear()
            self._decisions.clear()
            return
        self._handles.pop(profile_id, None)
        self._decisions = {
            key: decision
            for key, decision in self._decisions.items()
            if decision.profile_id != profile_id
        }

    def _profile(self, profile_id: str) -> VoiceProfile:
        profile = self._handles.get(profile_id)
        if profile is None:
            profile = self.registry.get_profile(profile_id)
            self._handles[profile_id] = profile
        return profile

    # -- language resolution --------------------------------------------------

    def _resolve_language(
        self,
        text: str,
        language_hint,
        user_language,
        session_context,
    ) -> ResponseLanguage:
        classified = classify_response(text)
        if classified is not ResponseLanguage.AMBIGUOUS:
            return classified
        # Ambiguous: explicit user preference, then session hint, then context.
        user = _coerce_language(user_language)
        if user is not None and user is not ResponseLanguage.AMBIGUOUS:
            return user
        hint = _coerce_language(language_hint)
        if hint is not None and hint is not ResponseLanguage.AMBIGUOUS:
            return hint
        ctx = _coerce_language(session_context)
        if ctx is not None and ctx is not ResponseLanguage.AMBIGUOUS:
            return ctx
        return ResponseLanguage.ENGLISH

    # -- usability / authorization -------------------------------------------

    def _profile_supports(self, profile: VoiceProfile, language: ResponseLanguage) -> bool:
        if language is ResponseLanguage.ENGLISH:
            return profile.supports_language("en")
        if language is ResponseLanguage.HINDI_DEVANAGARI:
            return profile.supports_language("hi")
        return profile.supports_language("hinglish") or profile.supports_language("hi")

    def _is_authorized(self, profile: VoiceProfile) -> bool:
        # Built-in profiles are approved. A custom profile must carry consent.
        if not profile.is_custom:
            return True
        return bool((profile.consent_reference or "").strip())

    def _is_usable(self, profile: VoiceProfile, language: ResponseLanguage) -> bool:
        if not self._profile_supports(profile, language):
            return False
        if not self._is_authorized(profile):
            return False
        try:
            return bool(self.registry.is_usable(profile.profile_id, base_dir=self.base_dir))
        except Exception:  # noqa: BLE001 - fail closed
            return False

    # -- routing --------------------------------------------------------------

    def route(
        self,
        text: str,
        *,
        language_hint=None,
        user_language=None,
        session_context=None,
    ) -> RoutingDecision:
        """Return one locked :class:`RoutingDecision` for the entire ``text``."""
        language = self._resolve_language(text, language_hint, user_language, session_context)
        profile_id = self._map.get(language)

        if profile_id is None:
            return RoutingDecision(
                language, RoutingMode.TEXT_FALLBACK, "hinata", None,
                f"no approved speech for {language.value}; honest text fallback",
                text=text, profile=self._profile("hinata"),
            )

        profile = self._profile(profile_id)
        if profile.profile_id != profile_id:
            # The mapped profile is no longer registered (removed/revoked); never
            # silently substitute the registry's fallback profile.
            return RoutingDecision(
                language, RoutingMode.TEXT_FALLBACK, "hinata", None,
                f"profile '{profile_id}' is not registered; text fallback",
                text=text, profile=self._profile("hinata"),
            )
        if not self._is_usable(profile, language):
            return RoutingDecision(
                language, RoutingMode.TEXT_FALLBACK, "hinata", None,
                f"profile '{profile_id}' not usable/authorized for {language.value}; text fallback",
                text=text, profile=self._profile("hinata"),
            )

        if language is ResponseLanguage.ENGLISH:
            return RoutingDecision(
                language, RoutingMode.NEURAL, profile_id, "en-us",
                "approved English neural voice", text=text, profile=profile,
            )
        if language is ResponseLanguage.HINDI_DEVANAGARI:
            # Built-in approved voices rely on the runtime engine's own availability
            # check (it returns an honest None → text fallback). A future *custom*
            # backend is verified here so an unavailable custom voice never speaks.
            if self.check_backend and profile.is_custom and not backend_available(
                profile.resolved_backend
            ):
                return RoutingDecision(
                    language, RoutingMode.TEXT_FALLBACK, "hinata", None,
                    f"backend '{profile.resolved_backend}' unavailable; text fallback",
                    text=text, profile=self._profile("hinata"),
                )
            return RoutingDecision(
                language, RoutingMode.MULTILINGUAL, profile_id, "hi",
                "approved Hindi multilingual voice", text=text, profile=profile,
            )
        # Any other configured-but-non-default language uses the multilingual path.
        return RoutingDecision(
            language, RoutingMode.MULTILINGUAL, profile_id, "hi",
            f"configured multilingual voice for {language.value}", text=text, profile=profile,
        )
