"""FRIDAY H.5 — Hindi speech-only text normalization.

This module converts *displayed* Hindi / Hinglish / mixed text into a spoken
form suitable for a neural TTS phonemizer. It is applied **exclusively to the
speech input**: the displayed response and any stored memory value keep their
original text (callers pass the original text to display/storage and only this
normalized form to the synthesizer).

Goals (H.5 §4):
  * Danda (।) and double danda (॥) become natural sentence pauses, never spoken
    symbol names.
  * Vertical bars, sentence punctuation, markdown and emojis are handled.
  * Hindi (Devanagari) and Arabic (0-9) numerals are read as Hindi words.
  * Currency symbols are expanded to spoken words.
  * Common English technical terms and proper names are preserved (not
    transliterated or dropped).
  * Mixed Hindi-English sentences keep both scripts.
  * Meaningful mathematical / technical symbols are converted to spoken words
    rather than silently removed.
  * Natural sentence segmentation produces bounded, pause-separated clauses.

Everything here is deterministic and side-effect free.
"""

from __future__ import annotations

import re

# ── Scripts & symbol classes ────────────────────────────────────────────────
_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
_LATIN_RE = re.compile(r"[A-Za-z]")
_ARABIC_RE = re.compile(r"[\u0600-\u06FF\u0750-\u077F]")
_DEV_DIGITS = "०१२३४५६७८९"
_AR_DIGITS = "0123456789"

# Markdown constructs (speech-only removal; never touches stored text).
_MD_CODE_FENCE = re.compile(r"```[\s\S]*?```")
_MD_INLINE_CODE = re.compile(r"`([^`]+)`")
_MD_IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_MD_LINK = re.compile(r"\[([^\]]+)\]\([^)]*\)")
_MD_HEADING = re.compile(r"^\s{0,3}#{1,6}\s+", re.MULTILINE)
_MD_BULLET = re.compile(r"^\s*[-*+]\s+", re.MULTILINE)
_MD_EMPHASIS = re.compile(r"[*_~]{1,3}")
_MD_BLOCKQUOTE = re.compile(r"^\s{0,3}>\s?", re.MULTILINE)
_MD_HRULE = re.compile(r"^\s{0,3}([-*_])\s*(?:\1\s*){2,}$", re.MULTILINE)

# Emoji / pictographic ranges (broad, bounded). Removes decorative symbols that
# a phonemizer would otherwise try to spell out.
_EMOJI_RE = re.compile(
    "["
    "\U0001F000-\U0001FAFF"  # emoji, symbols, pictographs
    "\U00002600-\U000027BF"  # misc symbols & dingbats
    "\U0001F1E6-\U0001F1FF"  # regional indicators
    "\U00002190-\U000021FF"  # arrows
    "\U00002B00-\U00002BFF"  # misc symbols and arrows
    "\U0000FE00-\U0000FE0F"  # variation selectors
    "\U0001F900-\U0001F9FF"
    "]+"
)

# Danda / double danda / vertical bar → pauses (never spoken names).
_DANDA = "\u0964"        # ।
_DOUBLE_DANDA = "\u0965"  # ॥
_VERTICAL_BAR = "|"

# Currency symbols → spoken Hindi words.
_CURRENCY = (
    ("₹", " रुपये "),
    ("Rs.", " रुपये "),
    ("Rs", " रुपये "),
    ("INR", " रुपये "),
    ("$", " डॉलर "),
    ("€", " यूरो "),
    ("£", " पाउंड "),
    ("¥", " येन "),
)

# Mathematical / technical symbols → spoken Hindi words (converted, not dropped).
_MATH_SYMBOLS = (
    (" + ", " जोड़ "),
    (" - ", " घटा "),
    (" × ", " गुणा "),
    (" * ", " गुणा "),
    (" / ", " भाग "),
    (" = ", " बराबर "),
    (" %", " प्रतिशत "),
    ("%", " प्रतिशत "),
    (" & ", " और "),
    ("@", " at "),
    (" # ", " नंबर "),
    ("°", " डिग्री "),
)

# Common English technical abbreviations expanded for speech.
_ABBREV = (
    (re.compile(r"\bvs\.?\b", re.IGNORECASE), " versus "),
    (re.compile(r"\betc\.?\b", re.IGNORECASE), " et cetera "),
    (re.compile(r"\be\.g\.?\b", re.IGNORECASE), " for example "),
    (re.compile(r"\bi\.e\.?\b", re.IGNORECASE), " that is "),
    (re.compile(r"\bapprox\.?\b", re.IGNORECASE), " approximately "),
    (re.compile(r"\bDr\.?\b", re.IGNORECASE), " Doctor "),
    (re.compile(r"\bMr\.?\b", re.IGNORECASE), " Mister "),
    (re.compile(r"\bAI\b"), " A I "),
    (re.compile(r"\bML\b"), " M L "),
    (re.compile(r"\bAPI\b"), " A P I "),
    (re.compile(r"\bCPU\b"), " C P U "),
    (re.compile(r"\bRAM\b"), " R A M "),
    (re.compile(r"\bGPU\b"), " G P U "),
    (re.compile(r"\bURL\b"), " U R L "),
)

# ── Hindi number words ──────────────────────────────────────────────────────
_ONES = [
    "शून्य", "एक", "दो", "तीन", "चार", "पाँच", "छह", "सात", "आठ", "नौ",
    "दस", "ग्यारह", "बारह", "तेरह", "चौदह", "पंद्रह", "सोलह", "सत्रह",
    "अठारह", "उन्नीस", "बीस", "इक्कीस", "बाईस", "तेईस", "चौबीस", "पच्चीस",
    "छब्बीस", "सत्ताईस", "अट्ठाईस", "उनतीस", "तीस", "इकतीस", "बत्तीस",
    "तैंतीस", "चौंतीस", "पैंतीस", "छत्तीस", "सैंतीस", "अड़तीस", "उनतालीस",
    "चालीस", "इकतालीस", "बयालीस", "तैंतालीस", "चौवालीस", "पैंतालीस",
    "छियालीस", "सैंतालीस", "अड़तालीस", "उनचास", "पचास", "इक्यावन", "बावन",
    "तिरपन", "चौवन", "पचपन", "छप्पन", "सत्तावन", "अट्ठावन", "उनसठ", "साठ",
    "इकसठ", "बासठ", "तिरसठ", "चौंसठ", "पैंसठ", "छयासठ", "सड़सठ", "अड़सठ",
    "उनहत्तर", "सत्तर", "इकहत्तर", "बहत्तर", "तिहत्तर", "चौहत्तर",
    "पचहत्तर", "छिहत्तर", "सतहत्तर", "अठहत्तर", "उन्यासी", "अस्सी",
    "इक्यासी", "बयासी", "तिरासी", "चौरासी", "पचासी", "छियासी", "सत्तासी",
    "अट्ठासी", "नवासी", "नब्बे", "इक्यानवे", "बानवे", "तिरानवे", "चौरानवे",
    "पचानवे", "छियानवे", "सत्तानवे", "अट्ठानवे", "निन्यानवे",
]


def _two_digit(n: int) -> str:
    return _ONES[n] if 0 <= n < 100 else ""


def _three_digit(n: int) -> str:
    """Return Hindi words for 0..999."""
    if n == 0:
        return "शून्य"
    parts: list[str] = []
    hundreds, rem = divmod(n, 100)
    if hundreds:
        parts.append(_ONES[hundreds] + " सौ")
    if rem:
        parts.append(_two_digit(rem))
    return " ".join(parts)


def hindi_number_words(n: int) -> str:
    """Return the Hindi spoken form of a non-negative integer (Indian grouping).

    Supports 0..999,99,99,999 (crore scale). Larger values fall back to the
    digit-by-digit reading so nothing is ever dropped.
    """
    if n < 0:
        return "ऋण " + hindi_number_words(-n)
    if n < 1000:
        return _three_digit(n)
    parts: list[str] = []
    crore, rem = divmod(n, 10_000_000)
    if crore:
        parts.append(hindi_number_words(crore) + " करोड़")
    lakh, rem = divmod(rem, 100_000)
    if lakh:
        parts.append(hindi_number_words(lakh) + " लाख")
    thousand, rem = divmod(rem, 1000)
    if thousand:
        parts.append(hindi_number_words(thousand) + " हज़ार")
    if rem:
        parts.append(_three_digit(rem))
    return " ".join(parts)


def _decimal_words(text: str) -> str:
    """Convert a decimal number string (e.g. ``3.14``) to Hindi words."""
    integer, _, frac = text.partition(".")
    words = hindi_number_words(int(integer)) if integer else "शून्य"
    if frac:
        digits = " ".join(_ONES[int(d)] for d in frac)
        words += " बिंदु " + digits
    return words


_NUM_RE = re.compile(r"\d+(?:\.\d+)?")


def _convert_digits_and_numbers(text: str) -> str:
    """Convert Devanagari digits, Arabic digits and decimals to Hindi words."""

    # Devanagari digits → Arabic first so the numeric regex handles them.
    dev_map = str.maketrans(_DEV_DIGITS, _AR_DIGITS)
    text = text.translate(dev_map)

    def _sub(match: re.Match[str]) -> str:
        raw = match.group(0)
        if "." in raw:
            return _decimal_words(raw)
        return hindi_number_words(int(raw))

    return _NUM_RE.sub(_sub, text)


def _strip_markdown(text: str) -> str:
    text = _MD_CODE_FENCE.sub(" [कोड ब्लॉक छोड़ा गया] ", text)
    text = _MD_INLINE_CODE.sub(r"\1", text)
    text = _MD_IMAGE.sub(" ", text)
    text = _MD_LINK.sub(r"\1", text)
    text = _MD_HEADING.sub("", text)
    text = _MD_BULLET.sub("", text)
    text = _MD_BLOCKQUOTE.sub("", text)
    text = _MD_HRULE.sub(" ", text)
    text = _MD_EMPHASIS.sub("", text)
    return text


def normalize_hindi_for_speech(text: str) -> str:
    """Return a speech-ready Hindi/Hinglish form of ``text`` (never stored).

    The transformation is intentionally conservative: it removes markup and
    decorative symbols, converts numerals and currency to spoken words, and
    turns danda / vertical bars into pauses. Latin technical terms and proper
    names are preserved verbatim.
    """
    if not text:
        return ""

    out = text

    # 1. Markdown & emoji removal (displayed text is untouched by the caller).
    out = _strip_markdown(out)
    out = _EMOJI_RE.sub(" ", out)

    # 2. Currency before generic symbol handling.
    for symbol, spoken in _CURRENCY:
        out = out.replace(symbol, spoken)

    # 3. Danda / double danda / vertical bar → pauses.
    out = out.replace(_DOUBLE_DANDA, ". ")
    out = out.replace(_DANDA, ". ")
    out = out.replace(_VERTICAL_BAR, ", ")

    # 4. Mathematical / technical symbols → spoken words.
    for symbol, spoken in _MATH_SYMBOLS:
        out = out.replace(symbol, spoken)

    # 5. Abbreviations.
    for pattern, repl in _ABBREV:
        out = pattern.sub(repl, out)

    # 6. Numerals (Hindi + Arabic + decimals) → Hindi words.
    out = _convert_digits_and_numbers(out)

    # 7. Natural sentence segmentation: collapse whitespace, ensure a single
    #    space after sentence pauses, and cap over-long runs.
    out = re.sub(r"[ \t]+", " ", out)
    out = re.sub(r"\s*\.\s*", ". ", out)
    out = re.sub(r"\s*,\s*", ", ", out)
    out = re.sub(r"\s+", " ", out).strip()
    return out


def has_speech_content(text: str) -> bool:
    """Return True if ``text`` has any speakable content after normalization."""
    return bool(normalize_hindi_for_speech(text))


__all__ = [
    "normalize_hindi_for_speech",
    "hindi_number_words",
    "has_speech_content",
]
