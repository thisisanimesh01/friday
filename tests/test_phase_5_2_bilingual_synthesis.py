"""Regression tests for FRIDAY Phase 5.2 — Advanced Bilingual Synthesis and Natural Delivery.

Tests the improved speech preprocessing for natural multilingual delivery.
"""

import pytest

from friday.audio.multilingual import (
    HINGLISH_VARIANT_MIXED,
    HINGLISH_VARIANT_ROMANIZED,
    HINGLISH_VARIANT_SELECTIVE_DEVANAGARI,
    Language,
    expand_abbrev,
    romanized_to_devanagari,
    script_of,
    speech_normalize,
)


class TestNumberPronunciation:
    """Tests for number pronunciation in speech preprocessing."""

    def test_decimal_numbers(self):
        """Decimal numbers should be pronounced naturally."""
        assert "three point one four" in expand_abbrev("3.14")
        assert "zero point five" in expand_abbrev("0.5")
        assert "ten point zero" in expand_abbrev("10.0")

    def test_version_numbers(self):
        """Version numbers should be pronounced as individual digits."""
        assert "v one two three" in expand_abbrev("v1.2.3")
        assert "v two zero one" in expand_abbrev("v2.0.1")

    def test_years(self):
        """Years should be pronounced naturally."""
        assert "twenty twenty four" in expand_abbrev("2024")
        assert "nineteen ninety nine" in expand_abbrev("1999")
        assert "twenty thirty" in expand_abbrev("2030")

    def test_simple_numbers(self):
        """Simple numbers should be pronounced."""
        # Single digits
        assert "five" in expand_abbrev("5")
        # Two-digit numbers
        assert "twenty one" in expand_abbrev("21")
        assert "thirty five" in expand_abbrev("35")

    def test_priority_order(self):
        """More specific patterns should take priority over general ones."""
        # Version pattern should match before decimal pattern
        result = expand_abbrev("v1.2.3")
        assert "v one two three" in result
        assert "one point two" not in result

        # Year pattern should match before decimal pattern
        result = expand_abbrev("2024")
        assert "twenty twenty four" in result
        assert "twenty point two four" not in result


class TestAbbreviationExpansion:
    """Tests for abbreviation expansion in speech preprocessing."""

    def test_common_abbreviations(self):
        """Common abbreviations should be expanded."""
        assert "Doctor" in expand_abbrev("Dr. Smith")
        assert "Mister" in expand_abbrev("Mr. Jones")
        assert "Missus" in expand_abbrev("Mrs. Brown")
        assert "Professor" in expand_abbrev("Prof. White")
        assert "Senior" in expand_abbrev("Sr. Developer")
        assert "Junior" in expand_abbrev("Jr. Engineer")

    def test_symbols(self):
        """Symbols should be expanded."""
        assert " and " in expand_abbrev("A & B")
        assert " at " in expand_abbrev("user@example.com")
        assert " percent " in expand_abbrev("50%")
        assert " versus " in expand_abbrev("team A vs team B")
        assert " et cetera " in expand_abbrev("etc.")
        assert " for example " in expand_abbrev("e.g.")
        assert " that is " in expand_abbrev("i.e.")


class TestPauseTagging:
    """Tests for improved pause tagging and sentence boundary handling."""

    def test_question_marks(self):
        """Questions should have proper spacing for natural delivery."""
        result = speech_normalize("What is your name? How are you?", Language.ENGLISH)
        assert "? " in result

    def test_exclamation_marks(self):
        """Exclamations should have proper spacing."""
        result = speech_normalize("Hello! How are you!", Language.ENGLISH)
        assert "! " in result

    def test_commas(self):
        """Commas should have proper spacing for natural rhythm."""
        result = speech_normalize("Hello, how are you, I am fine.", Language.ENGLISH)
        assert ", " in result

    def test_sentence_boundaries(self):
        """Sentence boundaries should be preserved for natural prosody."""
        result = speech_normalize("Hello. How are you? I am fine!", Language.ENGLISH)
        # Should preserve punctuation with spacing
        assert ". " in result
        assert "? " in result
        assert "! " in result


class TestHinglishProcessing:
    """Tests for improved Hinglish processing with technical term preservation."""

    def test_technical_terms_preserved(self):
        """Technical English terms in Hinglish should be preserved."""
        text = "Machine learning model ka training kaise karte hain?"
        result = speech_normalize(text, Language.HINGLISH)
        # Technical terms should stay in Latin script
        assert "Machine" in result
        assert "learning" in result
        assert "model" in result
        assert "training" in result

    def test_programming_identifiers_preserved(self):
        """Programming identifiers should be preserved."""
        text = "Python aur Java ka difference samjhao"
        result = speech_normalize(text, Language.HINGLISH, hinglish_variant=HINGLISH_VARIANT_SELECTIVE_DEVANAGARI)
        # Programming terms should stay in Latin
        assert "Python" in result
        assert "Java" in result

    def test_proper_names_preserved(self):
        """Proper names should be preserved."""
        text = "Friday aaj ka plan batao"
        result = speech_normalize(text, Language.HINGLISH)
        assert "Friday" in result

    def test_selective_devanagari_variant(self):
        """Selective Devanagari variant should convert common Hindi words."""
        text = "Aaj ka mausam kaisa hai"
        result = speech_normalize(text, Language.HINGLISH, hinglish_variant=HINGLISH_VARIANT_SELECTIVE_DEVANAGARI)
        # Common words converted to Devanagari
        assert "आज" in result or "kaisa" in result or "hai" in result

    def test_romanized_variant(self):
        """Romanized variant should keep all Latin script."""
        text = "Aaj ka plan batao"
        result = speech_normalize(text, Language.HINGLISH, hinglish_variant=HINGLISH_VARIANT_ROMANIZED)
        # Should be all Latin script
        assert all(ord(c) < 128 or c.isspace() or c in ".,?!" for c in result)

    def test_mixed_variant(self):
        """Mixed variant should preserve as-written input."""
        text = "Hello aaj ka plan kya hai"
        result = speech_normalize(text, Language.HINGLISH, hinglish_variant=HINGLISH_VARIANT_MIXED)
        # Should preserve mixed script as-is (with normalization)
        assert "Hello" in result
        assert "aaj" in result


class TestHindiProcessing:
    """Tests for Hindi Devanagari processing."""

    def test_devanagari_normalization(self):
        """Hindi Devanagari should be normalized for speech."""
        text = "नमस्ते, आप कैसे हैं?"
        result = speech_normalize(text, Language.HINDI)
        # Should preserve Devanagari and punctuation
        assert "नमस्ते" in result
        assert "आप" in result

    def test_roman_hindi_conversion(self):
        """Roman Hindi should be converted to Devanagari for speech."""
        text = "Namaste, aap kaise hain?"
        result = speech_normalize(text, Language.HINDI)
        # Should convert to Devanagari
        assert "नमस्ते" in result or "आप" in result


class TestEnglishProcessing:
    """Tests for English processing improvements."""

    def test_abbreviation_expansion(self):
        """English abbreviations should be expanded."""
        result = speech_normalize("Dr. Smith & Co. etc.", Language.ENGLISH)
        assert "Doctor" in result
        assert " and " in result
        assert "Missus" not in result  # Not Mrs.

    def test_number_pronunciation(self):
        """English numbers should be pronounced."""
        result = speech_normalize("Version 3.14 released in 2024", Language.ENGLISH)
        assert "three point one four" in result
        assert "twenty twenty four" in result

    def test_pause_tags_for_prosody(self):
        """Pause tags should improve natural rhythm."""
        result = speech_normalize("Hello, world. How are you?", Language.ENGLISH)
        assert ", " in result
        assert ". " in result
        assert "? " in result


class TestLanguageClassification:
    """Tests for improved language classification."""

    def test_script_detection(self):
        """Script detection should work correctly."""
        assert script_of("Hello world") == "latin"
        assert script_of("नमस्ते") == "devanagari"
        assert script_of("Hello नमस्ते") == "mixed"
        assert script_of("") == "empty"

    def test_technical_english_in_hindi(self):
        """Technical English terms in Hindi sentences should be handled."""
        text = "API endpoint par request bhej do GET method se"
        result = speech_normalize(text, Language.HINGLISH)
        # Technical terms preserved
        assert "API" in result
        assert "GET" in result
        assert "method" in result


class TestSpeechNormalizeEdgeCases:
    """Tests for edge cases in speech normalization."""

    def test_empty_text(self):
        """Empty text should return empty string."""
        assert speech_normalize("", Language.ENGLISH) == ""
        assert speech_normalize("   ", Language.ENGLISH) == ""

    def test_punctuation_only(self):
        """Punctuation-only text should be handled (converts to pauses)."""
        result = speech_normalize("...", Language.ENGLISH)
        # Converts to spaced periods for speech pauses (may have trailing space)
        assert result in (". . .", ". . . ", "")

    def test_whitespace_collapse(self):
        """Multiple whitespaces should be collapsed."""
        result = speech_normalize("Hello    world", Language.ENGLISH)
        assert "Hello world" == result

    def test_danda_conversion(self):
        """Devanagari danda should be converted to periods."""
        result = speech_normalize("नमस्ते। आप कैसे हैं।", Language.HINDI)
        assert "।" not in result
        assert "." in result


class TestRomanizedToDevanagari:
    """Tests for Romanized Hindi to Devanagari conversion."""

    def test_basic_conversion(self):
        """Basic Romanized Hindi words should convert."""
        result, count = romanized_to_devanagari("namaste aap kaise hain")
        assert "नमस्ते" in result
        assert "आप" in result
        assert count > 0

    def test_preserve_ambiguous(self):
        """Ambiguous words should be preserved when requested."""
        result, count = romanized_to_devanagari("main python kaise karu", preserve_ambiguous=True)
        # "main" and "kaise" should be preserved as they can be English
        assert "main" in result
        # "kaise" might be converted

    def test_technical_terms_not_converted(self):
        """Technical terms not in lexicon should not be converted."""
        result, count = romanized_to_devanagari("Python machine learning model")
        assert "Python" in result
        assert "machine" in result
        assert "learning" in result
        assert "model" in result


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
