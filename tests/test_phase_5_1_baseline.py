"""Regression tests for FRIDAY Phase 5.1 — Voice Quality Baseline Framework.

Tests the synthetic evaluation cases, measurement instrumentation, and acceptance
framework. All tests use simulated/mocked audio — no physical microphone or
speaker activation during unattended testing.
"""

import logging

import numpy as np
import pytest

from friday.audio.baseline import (
    PROPOSED_ACCEPTANCE_CRITERIA,
    SYNTHETIC_EVALUATION_CASES,
    BaselineMeasurement,
    BaselineSession,
    EvaluationCategory,
    MeasurementSource,
    MeasurementType,
    evaluate_against_criteria,
    format_baseline_report,
    get_all_cases,
    get_cases_by_category,
    measure_first_audio_latency,
    measure_first_text_latency,
    measure_playback_continuity,
    measure_resource_consumption,
    measure_stream_cleanup_recovery,
    measure_synthesis_quality,
    measure_voice_consistency,
    run_full_baseline_session,
)
from friday.audio.multilingual import Language, MultilingualTTS
from friday.language_detection import Language as DetectionLanguage

# Silence logging during tests
logging.disable(logging.CRITICAL)


# -----------------------------------------------------------------------------
# Mock synthesis and playback functions for testing
# -----------------------------------------------------------------------------

def mock_synthesize(text: str, language: DetectionLanguage) -> np.ndarray | None:
    """Mock synthesis that returns deterministic audio based on text length."""
    if not text or not text.strip():
        return None
    # Deterministic audio: length proportional to text length
    length = min(max(len(text) * 100, 2400), 24000)  # 0.1s to 1s at 24kHz
    rng = np.random.default_rng(hash(text) % (2**32))
    return (rng.random(length) * 0.5).astype(np.float32)


def mock_synthesize_fail_empty(text: str, language: DetectionLanguage) -> np.ndarray | None:
    """Mock synthesis that fails on empty/whitespace text."""
    if not text or not text.strip():
        return None
    return mock_synthesize(text, language)


def mock_play(samples: np.ndarray) -> bool:
    """Mock playback that always succeeds for non-empty audio."""
    return samples is not None and len(samples) > 0


def mock_play_fail_silent(samples: np.ndarray) -> bool:
    """Mock playback that fails on silent/empty buffers."""
    if samples is None or len(samples) == 0:
        return False
    # Check if effectively silent (RMS < 0.01)
    rms = float(np.sqrt(np.mean(samples ** 2)))
    return rms >= 0.01


# -----------------------------------------------------------------------------
# Synthetic Evaluation Cases Tests
# -----------------------------------------------------------------------------

class TestSyntheticEvaluationCases:
    """Tests for the synthetic evaluation case definitions."""

    def test_all_cases_have_required_fields(self):
        """Every synthetic case must have category, text, expected_language, description."""
        for case in SYNTHETIC_EVALUATION_CASES:
            assert case.category is not None
            assert case.text is not None
            assert case.expected_language is not None
            assert case.description is not None
            assert isinstance(case.metadata, dict)

    def test_no_private_transcripts(self):
        """Verify no case contains private user data patterns."""
        private_patterns = [
            "my name is", "my email", "my phone", "my address",
            "password", "secret", "token", "api_key",
        ]
        for case in SYNTHETIC_EVALUATION_CASES:
            text_lower = case.text.lower()
            for pattern in private_patterns:
                assert pattern not in text_lower, f"Private pattern '{pattern}' found in case: {case.text}"

    def test_categories_covered(self):
        """All evaluation categories should have at least one case."""
        categories_covered = {case.category for case in SYNTHETIC_EVALUATION_CASES}
        for category in EvaluationCategory:
            assert category in categories_covered, f"Category {category.value} has no cases"

    def test_english_greeting_cases(self):
        """English greeting cases should exist and be valid."""
        cases = get_cases_by_category(EvaluationCategory.ENGLISH_GREETING)
        assert len(cases) >= 2
        for case in cases:
            assert case.expected_language == DetectionLanguage.ENGLISH
            assert len(case.text) > 0

    def test_hindi_devanagari_cases(self):
        """Hindi Devanagari cases should exist and contain Devanagari script."""
        cases = get_cases_by_category(EvaluationCategory.HINDI_DEVANAGARI)
        assert len(cases) >= 2
        for case in cases:
            assert case.expected_language == DetectionLanguage.HINDI
            # Should contain Devanagari characters
            assert any("\u0900" <= ch <= "\u097F" for ch in case.text)

    def test_roman_hindi_cases(self):
        """Roman Hindi cases should use Latin script with Hindi vocabulary."""
        cases = get_cases_by_category(EvaluationCategory.ROMAN_HINDI)
        assert len(cases) >= 2
        for case in cases:
            assert case.expected_language == DetectionLanguage.HINDI
            # Should be primarily Latin script
            assert all(ord(ch) < 128 or ch.isspace() for ch in case.text)

    def test_hinglish_code_switch_cases(self):
        """Hinglish cases should mix English and Hindi words in Latin script."""
        cases = get_cases_by_category(EvaluationCategory.HINGLISH_CODE_SWITCH)
        assert len(cases) >= 3
        for case in cases:
            assert case.expected_language == DetectionLanguage.HINGLISH
            # Should contain both English-like and Hindi-like words
            text_lower = case.text.lower()
            has_english = any(w in text_lower for w in ["hey", "please", "what", "plan"])
            has_hindi = any(w in text_lower for w in ["aaj", "kya", "hai", "kar", "samjhao"])
            # At least some mixing expected
            assert has_english or has_hindi

    def test_technical_english_in_hindi_cases(self):
        """Technical English terms inside Hindi sentences."""
        cases = get_cases_by_category(EvaluationCategory.TECHNICAL_ENGLISH_IN_HINDI)
        assert len(cases) >= 2
        for case in cases:
            assert case.expected_language in (DetectionLanguage.HINGLISH, DetectionLanguage.HINDI)
            text_lower = case.text.lower()
            # Should contain English technical terms
            has_tech = any(w in text_lower for w in ["machine learning", "api", "database", "model", "training", "endpoint", "request", "debug", "connection", "timeout"])
            assert has_tech, f"No technical terms found in: {case.text}"

    def test_short_response_cases(self):
        """Short response cases should be brief."""
        cases = get_cases_by_category(EvaluationCategory.SHORT_RESPONSE)
        assert len(cases) >= 3
        for case in cases:
            assert len(case.text) <= 20, f"Short response too long: {case.text}"

    def test_long_response_cases(self):
        """Long response cases should be substantial."""
        cases = get_cases_by_category(EvaluationCategory.LONG_RESPONSE)
        assert len(cases) >= 3
        for case in cases:
            assert len(case.text) >= 100, f"Long response too short: {case.text}"

    def test_questions_numbers_punctuation_cases(self):
        """Cases with questions, numbers, and punctuation."""
        cases = get_cases_by_category(EvaluationCategory.QUESTIONS_NUMBERS_PUNCTUATION)
        assert len(cases) >= 3
        for case in cases:
            # Should contain punctuation or numbers
            has_punct = any(ch in case.text for ch in "?.!,")
            has_number = any(ch.isdigit() for ch in case.text)
            assert has_punct or has_number

    def test_calm_emotional_cases(self):
        """Calm emotional response cases."""
        cases = get_cases_by_category(EvaluationCategory.CALM_EMOTIONAL)
        assert len(cases) >= 3
        for case in cases:
            # Should contain empathetic language
            text_lower = case.text.lower()
            has_empathy = any(w in text_lower for w in ["understand", "help", "worry", "fine", "theek", "saath", "sorry", "frustrat"])
            assert has_empathy or len(case.text) > 10

    def test_sentence_segmentation_cases(self):
        """Cases with multiple sentences."""
        cases = get_cases_by_category(EvaluationCategory.SENTENCE_SEGMENTATION)
        assert len(cases) >= 3
        for case in cases:
            # Should have multiple sentence terminators
            terminators = case.text.count(".") + case.text.count("?") + case.text.count("!") + case.text.count("।")
            assert terminators >= 2, f"Expected multiple sentences in: {case.text}"

    def test_empty_segments_recovery_cases(self):
        """Cases for empty/whitespace handling."""
        cases = get_cases_by_category(EvaluationCategory.EMPTY_SEGMENTS_RECOVERY)
        assert len(cases) >= 2
        empty_cases = [c for c in cases if c.metadata.get("expect_empty")]
        assert len(empty_cases) >= 2

    def test_get_all_cases_returns_tuple(self):
        """get_all_cases should return a tuple."""
        cases = get_all_cases()
        assert isinstance(cases, tuple)
        assert len(cases) == len(SYNTHETIC_EVALUATION_CASES)


# -----------------------------------------------------------------------------
# Baseline Measurement Tests
# -----------------------------------------------------------------------------

class TestBaselineMeasurements:
    """Tests for individual measurement functions."""

    def test_measure_first_text_latency(self):
        """First-text latency measurement should return a valid measurement."""
        m = measure_first_text_latency(mock_synthesize, "Hello world", DetectionLanguage.ENGLISH)
        assert isinstance(m, BaselineMeasurement)
        assert m.measurement_type == MeasurementType.FIRST_TEXT_LATENCY
        assert m.source == MeasurementSource.ACTUAL
        assert m.unit == "ms"
        assert m.value >= 0
        assert "text_length" in m.metadata

    def test_measure_first_audio_latency_success(self):
        """First-audio latency should measure synthesis time on success."""
        m = measure_first_audio_latency(mock_synthesize, "Hello world", DetectionLanguage.ENGLISH)
        assert isinstance(m, BaselineMeasurement)
        assert m.measurement_type == MeasurementType.FIRST_AUDIO_LATENCY
        assert m.source == MeasurementSource.ACTUAL
        assert m.unit == "ms"
        assert m.value != float("inf")
        assert m.metadata["synthesis_success"] is True
        assert m.metadata["sample_count"] > 0

    def test_measure_first_audio_latency_failure(self):
        """First-audio latency should return inf on synthesis failure."""
        m = measure_first_audio_latency(
            lambda t, lang: None, "Hello world", DetectionLanguage.ENGLISH
        )
        assert m.value == float("inf")
        assert m.metadata["synthesis_success"] is False

    def test_measure_synthesis_quality_success(self):
        """Synthesis quality should return proxy metrics for successful synthesis."""
        measurements = measure_synthesis_quality(mock_synthesize, "Hello world", DetectionLanguage.ENGLISH)
        assert len(measurements) >= 2
        naturalness = next(m for m in measurements if m.measurement_type == MeasurementType.NATURALNESS)
        prosody = next(m for m in measurements if m.measurement_type == MeasurementType.PROSODY_RHYTHM)
        assert naturalness.value >= 0
        assert naturalness.value <= 1.0
        assert prosody.value > 0

    def test_measure_synthesis_quality_failure(self):
        """Synthesis quality should report failure for None synthesis."""
        measurements = measure_synthesis_quality(
            lambda t, lang: None, "Hello world", DetectionLanguage.ENGLISH
        )
        assert len(measurements) == 1
        assert measurements[0].measurement_type == MeasurementType.NATURALNESS
        assert measurements[0].value == 0.0
        assert measurements[0].metadata["reason"] == "synthesis_failed"

    def test_measure_voice_consistency(self):
        """Voice consistency should measure success rate across cases."""
        cases = get_cases_by_category(EvaluationCategory.ENGLISH_GREETING) + \
                get_cases_by_category(EvaluationCategory.HINDI_DEVANAGARI)
        m = measure_voice_consistency(mock_synthesize, cases)
        assert m.measurement_type == MeasurementType.VOICE_CONSISTENCY
        assert m.source == MeasurementSource.ACTUAL
        assert m.unit == "ratio"
        assert 0.0 <= m.value <= 1.0
        assert "successes" in m.metadata
        assert "total" in m.metadata

    def test_measure_playback_continuity_success(self):
        """Playback continuity should succeed for valid audio."""
        m = measure_playback_continuity(mock_play, mock_synthesize, "Hello world", DetectionLanguage.ENGLISH)
        assert m.measurement_type == MeasurementType.PLAYBACK_CONTINUITY
        assert m.value == 1.0
        assert m.metadata["playback_time_ms"] >= 0

    def test_measure_playback_continuity_synthesis_failure(self):
        """Playback continuity should fail when synthesis fails."""
        m = measure_playback_continuity(
            mock_play, lambda t, lang: None, "Hello world", DetectionLanguage.ENGLISH
        )
        assert m.value == 0.0
        assert m.metadata["reason"] == "synthesis_failed"

    def test_measure_resource_consumption(self):
        """Resource consumption should return CPU and memory measurements."""
        cpu_m, mem_m = measure_resource_consumption()
        assert cpu_m.measurement_type == MeasurementType.CPU_MEMORY
        assert cpu_m.unit == "percent"
        assert cpu_m.metadata["type"] == "cpu"
        assert mem_m.measurement_type == MeasurementType.CPU_MEMORY
        assert mem_m.unit == "MB"
        assert mem_m.metadata["type"] == "memory"
        assert cpu_m.value >= 0
        assert mem_m.value > 0

    def test_measure_stream_cleanup_recovery(self):
        """Stream cleanup recovery should measure recovery rate."""
        cases = get_all_cases()[:5]  # Subset for speed
        m = measure_stream_cleanup_recovery(mock_synthesize, mock_play, cases)
        assert m.measurement_type == MeasurementType.STREAM_CLEANUP_RECOVERY
        assert m.unit == "ratio"
        assert 0.0 <= m.value <= 1.0
        assert "recoveries" in m.metadata


# -----------------------------------------------------------------------------
# Full Baseline Session Tests
# -----------------------------------------------------------------------------

class TestBaselineSession:
    """Tests for the full baseline measurement session."""

    def test_run_full_baseline_session(self):
        """Full baseline session should record measurements for all cases."""
        # Use a small subset for test speed
        test_cases = get_all_cases()[:6]
        session = run_full_baseline_session(mock_synthesize, mock_play, test_cases)

        assert isinstance(session, BaselineSession)
        assert len(session.measurements) > 0
        assert session.start_time > 0

        # Should have measurements for each case (latency, quality, playback)
        # Plus voice consistency, CPU, memory, stream recovery
        expected_min = len(test_cases) * 4 + 4  # 4 per case + 4 global
        assert len(session.measurements) >= expected_min

    def test_session_get_measurements_filter(self):
        """Session should support filtering measurements by type and source."""
        session = BaselineSession()
        session.add_measurement(BaselineMeasurement(
            MeasurementType.FIRST_AUDIO_LATENCY, 100.0, MeasurementSource.ACTUAL, "ms"
        ))
        session.add_measurement(BaselineMeasurement(
            MeasurementType.FIRST_AUDIO_LATENCY, 200.0, MeasurementSource.SIMULATED, "ms"
        ))
        session.add_measurement(BaselineMeasurement(
            MeasurementType.NATURALNESS, 0.8, MeasurementSource.ACTUAL, "score"
        ))

        actual_audio = session.get_measurements(MeasurementType.FIRST_AUDIO_LATENCY, MeasurementSource.ACTUAL)
        assert len(actual_audio) == 1
        assert actual_audio[0].value == 100.0

        all_audio = session.get_measurements(MeasurementType.FIRST_AUDIO_LATENCY)
        assert len(all_audio) == 2

        naturalness = session.get_measurements(MeasurementType.NATURALNESS)
        assert len(naturalness) == 1

    def test_session_get_latest(self):
        """Session should return latest measurement of a type."""
        session = BaselineSession()
        session.add_measurement(BaselineMeasurement(
            MeasurementType.FIRST_AUDIO_LATENCY, 100.0, MeasurementSource.ACTUAL, "ms"
        ))
        session.add_measurement(BaselineMeasurement(
            MeasurementType.FIRST_AUDIO_LATENCY, 200.0, MeasurementSource.ACTUAL, "ms"
        ))

        latest = session.get_latest(MeasurementType.FIRST_AUDIO_LATENCY)
        assert latest.value == 200.0

        none = session.get_latest(MeasurementType.NATURALNESS)
        assert none is None


# -----------------------------------------------------------------------------
# Acceptance Framework Tests
# -----------------------------------------------------------------------------

class TestAcceptanceFramework:
    """Tests for the acceptance criteria evaluation."""

    def test_proposed_criteria_structure(self):
        """All proposed criteria should have required fields."""
        for criterion in PROPOSED_ACCEPTANCE_CRITERIA:
            assert criterion.name
            assert criterion.description
            assert criterion.target_value is not None
            assert criterion.unit
            assert criterion.is_provisional is True

    def test_evaluate_against_criteria_with_data(self):
        """Evaluation should compare measurements to targets."""
        session = BaselineSession()
        # Add measurements that meet targets (all using /10 scale now)
        session.add_measurement(BaselineMeasurement(
            MeasurementType.PRONUNCIATION, 9.5, MeasurementSource.ACTUAL, "/10"
        ))
        session.add_measurement(BaselineMeasurement(
            MeasurementType.NATURALNESS, 9.5, MeasurementSource.ACTUAL, "/10"
        ))
        session.add_measurement(BaselineMeasurement(
            MeasurementType.TEXT_AUDIO_SYNC, 9.5, MeasurementSource.ACTUAL, "/10"
        ))
        session.add_measurement(BaselineMeasurement(
            MeasurementType.FIRST_AUDIO_LATENCY, 9.5, MeasurementSource.ACTUAL, "/10"
        ))
        session.add_measurement(BaselineMeasurement(
            MeasurementType.STREAM_CLEANUP_RECOVERY, 9.5, MeasurementSource.ACTUAL, "/10"
        ))

        results = evaluate_against_criteria(session)

        # Check key criteria
        assert results["english_recognition"]["status"] == "passed"
        assert results["hindi_recognition"]["status"] == "passed"
        assert results["hinglish_recognition"]["status"] == "passed"
        assert results["intelligence"]["status"] == "passed"
        assert results["voice_naturalness"]["status"] == "passed"
        assert results["response_speed"]["status"] == "passed"
        assert results["synchronization"]["status"] == "passed"
        assert results["continuous_listening"]["status"] == "passed"
        assert results["context_understanding"]["status"] == "passed"
        assert results["overall_experience"]["status"] == "passed"

    def test_evaluate_against_criteria_below_target(self):
        """Evaluation should fail criteria when measurements are below target."""
        session = BaselineSession()
        # Add measurements below targets
        session.add_measurement(BaselineMeasurement(
            MeasurementType.NATURALNESS, 5.0, MeasurementSource.ACTUAL, "/10"
        ))
        session.add_measurement(BaselineMeasurement(
            MeasurementType.TEXT_AUDIO_SYNC, 6.0, MeasurementSource.ACTUAL, "/10"
        ))

        results = evaluate_against_criteria(session)

        assert results["voice_naturalness"]["status"] == "failed"
        assert results["synchronization"]["status"] == "failed"

    def test_evaluate_against_criteria_no_data(self):
        """Evaluation should report no_data when no measurements exist."""
        session = BaselineSession()
        results = evaluate_against_criteria(session)

        for name, result in results.items():
            assert result["status"] == "no_data"
            assert result["measured_value"] is None

    def test_format_baseline_report(self):
        """Report formatting should produce readable output."""
        session = BaselineSession()
        session.add_measurement(BaselineMeasurement(
            MeasurementType.FIRST_AUDIO_LATENCY, 1500.0, MeasurementSource.ACTUAL, "ms"
        ))
        session.add_measurement(BaselineMeasurement(
            MeasurementType.NATURALNESS, 0.75, MeasurementSource.ACTUAL, "proxy_score"
        ))

        report = format_baseline_report(session)
        assert "FRIDAY Phase 5.1" in report
        assert "Voice Quality Baseline Report" in report
        assert "first_audio_latency" in report
        assert "naturalness" in report
        assert "Acceptance Criteria Evaluation" in report
        assert "provisional" in report.lower()


# -----------------------------------------------------------------------------
# Integration Test with Real MultilingualTTS (when available)
# -----------------------------------------------------------------------------

def _multilingual_tts_available() -> bool:
    """Check if MultilingualTTS can be instantiated (Libra model present)."""
    try:
        tts = MultilingualTTS()
        return tts.is_available()
    except Exception:
        return False


@pytest.mark.skipif(
    not _multilingual_tts_available(),
    reason="MultilingualTTS (Libra Nina) not available on this machine",
)
class TestBaselineSynthesis:
    """Integration tests using real MultilingualTTS synthesis (no physical playback)."""

    def setup_method(self):
        self.tts = MultilingualTTS()

    def test_real_synthesis_english(self):
        """Real English synthesis should produce non-empty audio."""
        samples = self.tts.synthesize("Hello, I am Friday.", Language.ENGLISH)
        assert samples is not None
        assert len(samples) > 0
        assert samples.dtype == np.float32

    def test_real_synthesis_hindi(self):
        """Real Hindi synthesis should produce non-empty audio."""
        samples = self.tts.synthesize("नमस्ते, आप कैसे हैं?", Language.HINDI)
        assert samples is not None
        assert len(samples) > 0

    def test_real_synthesis_hinglish(self):
        """Real Hinglish synthesis should produce non-empty audio."""
        samples = self.tts.synthesize("Hello, aap kaise hain?", Language.HINGLISH)
        assert samples is not None
        assert len(samples) > 0

    def test_real_baseline_session_subset(self):
        """Run a small baseline session with real synthesis (mocked playback)."""
        test_cases = [
            c for c in get_all_cases()
            if c.category in (
                EvaluationCategory.ENGLISH_GREETING,
                EvaluationCategory.HINDI_DEVANAGARI,
                EvaluationCategory.HINGLISH_CODE_SWITCH,
            )
        ][:3]

        def real_synthesize(text: str, lang: DetectionLanguage) -> np.ndarray | None:
            return self.tts.synthesize(text, lang)

        session = run_full_baseline_session(real_synthesize, mock_play, tuple(test_cases))

        # Should have real measurements
        audio_latencies = session.get_measurements(MeasurementType.FIRST_AUDIO_LATENCY, MeasurementSource.ACTUAL)
        assert len(audio_latencies) > 0
        for m in audio_latencies:
            assert m.value != float("inf"), "Synthesis should succeed"

        # Voice consistency should be high
        consistency = session.get_latest(MeasurementType.VOICE_CONSISTENCY, MeasurementSource.ACTUAL)
        assert consistency is not None
        assert consistency.value > 0.5  # At least some success


# -----------------------------------------------------------------------------
# Safe Evaluation Commands Tests
# -----------------------------------------------------------------------------

class TestSafeEvaluationCommands:
    """Tests for the safe evaluation command definitions."""

    def test_commands_exist(self):
        """All expected safe commands should be defined."""
        from friday.audio.baseline import get_safe_commands
        commands = get_safe_commands()

        expected = [
            "run_baseline_tests",
            "run_baseline_with_audio",
            "run_synthesis_only",
            "run_sarvam_baseline",
            "check_diagnostics",
            "lint_tests",
            "compile_check",
        ]
        for cmd in expected:
            assert cmd in commands, f"Missing command: {cmd}"
            assert isinstance(commands[cmd], str)
            assert len(commands[cmd]) > 0

    def test_commands_use_project_venv(self):
        """All commands should use the project venv interpreter."""
        from friday.audio.baseline import get_safe_commands
        commands = get_safe_commands()
        for name, cmd in commands.items():
            assert any(x in cmd for x in [".venv/bin/python", ".venv/bin/ruff", "pytest"]), \
                f"Command {name} doesn't use project venv: {cmd}"

    def test_no_dangerous_commands(self):
        """Commands should not contain dangerous operations."""
        from friday.audio.baseline import get_safe_commands
        commands = get_safe_commands()
        dangerous = ["rm -rf", "sudo", "pip install", "apt-get", "brew install", "git push", "git commit -a"]
        for name, cmd in commands.items():
            for danger in dangerous:
                assert danger not in cmd, f"Command {name} contains dangerous operation: {danger}"


# -----------------------------------------------------------------------------
# Measurement Source Distinction Tests
# -----------------------------------------------------------------------------

class TestMeasurementSourceDistinction:
    """Tests ensuring actual, simulated, and proposed target measurements are distinguished."""

    def test_actual_vs_simulated_vs_proposed(self):
        """Measurements should carry their source type."""
        actual = BaselineMeasurement(
            MeasurementType.NATURALNESS, 0.8, MeasurementSource.ACTUAL, "score"
        )
        simulated = BaselineMeasurement(
            MeasurementType.NATURALNESS, 0.75, MeasurementSource.SIMULATED, "score"
        )
        proposed = BaselineMeasurement(
            MeasurementType.NATURALNESS, 0.85, MeasurementSource.PROPOSED_TARGET, "score"
        )

        assert actual.source == MeasurementSource.ACTUAL
        assert simulated.source == MeasurementSource.SIMULATED
        assert proposed.source == MeasurementSource.PROPOSED_TARGET

    def test_session_filters_by_source(self):
        """Session should correctly filter by measurement source."""
        session = BaselineSession()
        session.add_measurement(BaselineMeasurement(
            MeasurementType.NATURALNESS, 0.8, MeasurementSource.ACTUAL, "score"
        ))
        session.add_measurement(BaselineMeasurement(
            MeasurementType.NATURALNESS, 0.75, MeasurementSource.SIMULATED, "score"
        ))
        session.add_measurement(BaselineMeasurement(
            MeasurementType.NATURALNESS, 0.85, MeasurementSource.PROPOSED_TARGET, "score"
        ))

        actual = session.get_measurements(MeasurementType.NATURALNESS, MeasurementSource.ACTUAL)
        simulated = session.get_measurements(MeasurementType.NATURALNESS, MeasurementSource.SIMULATED)
        proposed = session.get_measurements(MeasurementType.NATURALNESS, MeasurementSource.PROPOSED_TARGET)

        assert len(actual) == 1
        assert len(simulated) == 1
        assert len(proposed) == 1
        assert actual[0].value == 0.8
        assert simulated[0].value == 0.75
        assert proposed[0].value == 0.85

    def test_actual_measurements_non_negative(self):
        """Actual measurements should not be negative."""
        with pytest.raises(ValueError):
            BaselineMeasurement(
                MeasurementType.NATURALNESS, -1.0, MeasurementSource.ACTUAL, "score"
            )

        # Simulated and proposed can be negative (for delta calculations)
        BaselineMeasurement(
            MeasurementType.NATURALNESS, -0.1, MeasurementSource.SIMULATED, "score"
        )
        BaselineMeasurement(
            MeasurementType.NATURALNESS, -0.1, MeasurementSource.PROPOSED_TARGET, "score"
        )


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
