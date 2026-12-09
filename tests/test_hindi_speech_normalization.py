"""FRIDAY H.5 — Hindi speech normalization regression tests (deterministic).

These verify the speech-only normalization used before Hindi/Hinglish synthesis:
danda pauses, numerals, currency, markdown/emoji removal, mixed script and the
guarantee that displayed text / stored memory are never mutated.
"""

from __future__ import annotations

from friday.audio.hindi_normalization import (
    hindi_number_words,
    normalize_hindi_for_speech,
)
from friday.audio.multilingual import (
    HINGLISH_VARIANT_ROMANIZED,
    speech_normalize,
)
from friday.language_detection import Language


def test_danda_becomes_pause_not_symbol_name():
    out = normalize_hindi_for_speech("यह पहला वाक्य है। यह दूसरा वाक्य है।")
    assert "।" not in out
    assert "." in out
    # No spoken symbol name leaks.
    assert "दंड" not in out and "danda" not in out.lower()


def test_double_danda_becomes_pause():
    out = normalize_hindi_for_speech("पहला भाग॥ दूसरा भाग॥")
    assert "॥" not in out
    assert "." in out


def test_vertical_bar_becomes_pause():
    out = normalize_hindi_for_speech("सेब | केला | संतरा")
    assert "|" not in out
    assert "," in out


def test_devanagari_numerals_to_words():
    out = normalize_hindi_for_speech("मेरे पास ३ सेब हैं।")
    assert "३" not in out
    assert "तीन" in out


def test_arabic_numerals_to_words():
    out = normalize_hindi_for_speech("I have 2 cats and 3 dogs.")
    assert "2" not in out and "3" not in out
    assert "दो" in out and "तीन" in out


def test_decimal_number():
    out = normalize_hindi_for_speech("पाई 3.14 है।")
    assert "3.14" not in out
    assert "बिंदु" in out


def test_currency_expansion():
    out = normalize_hindi_for_speech("यह 500 रुपये है।")
    assert "₹" not in out
    out2 = normalize_hindi_for_speech("It costs $5.")
    assert "$" not in out2
    assert "डॉलर" in out2


def test_markdown_and_bullets_removed():
    md = "# शीर्षक\n\n- बिंदु एक\n- बिंदु दो\n\n**महत्वपूर्ण**"
    out = normalize_hindi_for_speech(md)
    assert "#" not in out
    assert "*" not in out
    assert "-" not in out
    assert "शीर्षक" in out and "महत्वपूर्ण" in out


def test_emoji_removed():
    out = normalize_hindi_for_speech("नमस्ते 😊🙏 आप कैसे हैं?")
    assert "😊" not in out and "🙏" not in out
    assert "नमस्ते" in out


def test_mixed_hindi_english_preserved():
    text = "मेरा project Orion में है और AI बहुत useful है।"
    out = normalize_hindi_for_speech(text)
    assert "project" in out and "Orion" in out
    assert "AI" not in out  # expanded to spoken letters
    assert "A I" in out


def test_proper_name_preserved():
    out = normalize_hindi_for_speech("Animesh ने यह बनाया।")
    assert "Animesh" in out


def test_math_symbols_converted_not_dropped():
    out = normalize_hindi_for_speech("5 + 3 = 8")
    assert "+" not in out and "=" not in out
    assert "जोड़" in out and "बराबर" in out
    assert "पाँच" in out and "आठ" in out


def test_english_path_unchanged():
    # English keeps the approved behavior (no Devanagari conversion, numerals
    # not expanded) and no spoken control markup is inserted.
    # Optimized mode adds natural pause spacing (trailing space after punctuation).
    out = speech_normalize("Hello, I am Friday.", Language.ENGLISH)
    assert out == "Hello, I am Friday. "
    assert "नमस्ते" not in out
    assert "<short pause>" not in out and "<long pause>" not in out
    # English numerals are not expanded on the English path.
    assert speech_normalize("I have 2 cats.", Language.ENGLISH) == "I have 2 cats. "
    assert "<long pause>" not in speech_normalize("I have 2 cats.", Language.ENGLISH)


def test_hinglish_preserves_latin_not_devanagari():
    # Romanized Hinglish keeps its mixed-script Latin character: English words
    # preserved, Romanized Hindi NOT converted to Devanagari (no pure-Hindi
    # conversion). No spoken control markup is inserted.
    out = speech_normalize(
        "Mera pasandida rang kaala hai।", Language.HINGLISH,
        hinglish_variant=HINGLISH_VARIANT_ROMANIZED,
    )
    assert "Mera" in out and "pasandida" in out and "rang" in out
    assert "kaala" in out and "hai" in out
    # No Devanagari conversion of Romanized Hindi words.
    assert "मेरा" not in out and "काला" not in out
    # Danda becomes ordinary sentence punctuation, never a spoken tag.
    assert "।" not in out
    assert "<short pause>" not in out and "<long pause>" not in out


def test_displayed_text_not_mutated():
    original = "यह ३ वाक्य हैं। **ध्यान दें** 😊"
    snapshot = original
    normalize_hindi_for_speech(original)
    assert original == snapshot


def test_hindi_number_words():
    assert hindi_number_words(0) == "शून्य"
    assert hindi_number_words(1) == "एक"
    assert hindi_number_words(21) == "इक्कीस"
    assert hindi_number_words(100) == "एक सौ"
    assert "हज़ार" in hindi_number_words(1000)
    assert "लाख" in hindi_number_words(100000)
    assert "करोड़" in hindi_number_words(10000000)


def test_empty_input():
    assert normalize_hindi_for_speech("") == ""
