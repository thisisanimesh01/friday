"""Phase 9.3.5 female voice discovery and evaluation harness tests."""

from __future__ import annotations

from friday.audio.voice_evaluation import (
    EVALUATION_SCRIPT,
    ORIGINAL_MARVEL_FRIDAY_AUTHORIZED,
    VOICE_CANDIDATES,
    VoiceCandidate,
    VoiceEvaluationHarness,
)


def test_original_marvel_friday_voice_not_claimed() -> None:
    assert ORIGINAL_MARVEL_FRIDAY_AUTHORIZED is False


def test_evaluation_script_has_all_ten_categories() -> None:
    expected = {
        "startup",
        "greeting",
        "casual",
        "task_confirmation",
        "technical",
        "warning",
        "empathy",
        "humour",
        "urgent",
        "farewell",
    }
    assert set(EVALUATION_SCRIPT.keys()) == expected


def test_harness_evaluates_candidate_without_playback() -> None:
    harness = VoiceEvaluationHarness(synthesizer=lambda cand, text: b"RIFF" + text.encode("utf-8"))
    results = harness.evaluate_candidate(VOICE_CANDIDATES[0])
    assert len(results) == 10
    assert all(r.ok and r.audio_bytes > 4 for r in results)


def test_harness_rejects_retired_sarvam_and_handles_errors() -> None:
    harness = VoiceEvaluationHarness(synthesizer=lambda cand, text: b"")
    sarvam = VoiceCandidate("sarvam", "sarvam-simran", "api", False, True, True, "retired")
    sarvam_res = harness.evaluate_candidate(sarvam)
    assert all(not r.ok and r.error == "sarvam_retired" for r in sarvam_res)

    empty_res = harness.evaluate_candidate(VOICE_CANDIDATES[0])
    assert all(not r.ok and r.error == "empty_audio" for r in empty_res)
