"""Synthetic tests for the Phase 2 M1 isolated voice audition harness.

These tests use only fixture text and temporary directories. They never load a
heavy TTS model, never download weights, never make network requests, never touch
protected folders, and never read `.env`. They confirm the audition harness is
isolated, privacy-preserving, and that benchmark values are measured (never
fabricated).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from friday.audio import voice_audition as va


@pytest.fixture(autouse=True)
def _isolate_audition_dir(tmp_path, monkeypatch):
    """Redirect audition artifacts to a temporary directory per test."""
    auditions = tmp_path / "voice_auditions"
    monkeypatch.setattr(va, "AUDITION_DIR", auditions)
    return auditions


def test_shortlist_is_between_three_and_five_eligible_zero_cost_candidates():
    shortlist = va.SHORTLIST
    assert 3 <= len(shortlist) <= 5
    for c in shortlist:
        assert c.status == "eligible"
        assert c.zero_cost is True


def test_shortlist_covers_english_hindi_and_hinglish():
    languages = {lang for c in va.SHORTLIST for lang in c.languages}
    assert "en" in languages
    assert "hi" in languages
    assert "hinglish" in languages


def test_rejected_candidates_carry_explicit_reasons():
    for c in va.CANDIDATES:
        if c.status == "rejected":
            assert c.rejection_reason, f"{c.provider} {c.voice_id} rejected without reason"


def test_chatterbox_rejected_as_retired_unmaintained():
    chatterbox = next(c for c in va.CANDIDATES if "chatterbox" in c.model_id)
    assert chatterbox.status == "rejected"
    assert "retired" in chatterbox.rejection_reason.lower()
    assert "maintained" in chatterbox.rejection_reason.lower()


def test_paid_api_candidates_rejected_as_not_zero_cost():
    for c in va.CANDIDATES:
        if c.provider in {"Google", "ElevenLabs"}:
            assert c.status == "rejected"
            assert c.zero_cost is False


def test_sarvam_is_consent_required_not_eligible_offline():
    sarvam = next(c for c in va.CANDIDATES if c.provider == "Sarvam AI")
    assert sarvam.status == "consent_required"
    assert sarvam.requires_consent is True
    assert sarvam.execution == "api"


def test_no_shortlisted_candidate_requires_consent():
    for c in va.SHORTLIST:
        assert c.requires_consent is False
        assert c.execution == "local"


def test_audition_scripts_are_fixture_text_only():
    for category, text in va.AUDITION_SCRIPTS.items():
        assert text and isinstance(text, str)
        low = text.lower()
        for token in (".env", "me/", "she/", "documents", "password", "secret", "key"):
            assert token not in low, f"script {category} references private token {token!r}"


def test_audition_artifacts_confined_to_audition_dir(tmp_path, monkeypatch):
    auditions = tmp_path / "voice_auditions"
    monkeypatch.setattr(va, "AUDITION_DIR", auditions)
    harness = va.AuditionHarness()
    samantha = next(c for c in va.SHORTLIST if c.voice_id == "Samantha")
    results = harness.audition(samantha)
    # Under test iteration guard `say` is simulated, so artifacts may be absent;
    # the key guarantee is that *any* written artifact stays inside the dir.
    for r in results:
        if r.audio_path is not None:
            path = Path(r.audio_path)
            resolved = path.resolve(strict=False)
            base = auditions.resolve(strict=False)
            assert resolved == base or base in resolved.parents, f"artifact escapes: {r.audio_path}"
            assert path.is_file()


def test_unavailable_candidate_records_error_not_fabricated_audio():
    # A heavy local candidate without installed weights yields unavailable results.
    heavy = next(c for c in va.CANDIDATES if "indic-speak" in c.model_id)
    harness = va.AuditionHarness()
    results = harness.audition(heavy)
    assert results
    assert all(not r.ok for r in results)
    assert all(r.audio_bytes == 0 for r in results)
    assert all(r.error == "synthesis_unavailable" for r in results)
    assert all(r.audio_path is None for r in results)


def test_benchmark_native_say_never_fabricates_values():
    samantha = next(c for c in va.SHORTLIST if c.voice_id == "Samantha")
    harness = va.AuditionHarness()
    bm = harness.benchmark(samantha)
    measured = [
        bm.cold_init_seconds, bm.warm_latency_ms, bm.total_generation_seconds,
        bm.audio_duration_seconds, bm.real_time_factor, bm.peak_process_memory_mb,
    ]
    # Either physically measured (all present, > 0) or unavailable (all None)
    # with an explanatory note -- never a mix, never a fabricated value.
    if all(v is not None for v in measured):
        assert bm.cold_init_seconds > 0
        assert bm.warm_latency_ms > 0
        assert bm.total_generation_seconds > 0
        assert bm.audio_duration_seconds > 0
        assert bm.real_time_factor > 0
        assert bm.peak_process_memory_mb is not None
    else:
        assert all(v is None for v in measured)
        assert bm.notes and ("not physically executed" in bm.notes or "unavailable" in bm.notes.lower())


def test_benchmark_unset_for_candidates_without_installed_weights():
    heavy = next(c for c in va.CANDIDATES if "indic-speak" in c.model_id)
    harness = va.AuditionHarness()
    bm = harness.benchmark(heavy)
    assert bm.cold_init_seconds is None
    assert bm.warm_latency_ms is None
    assert bm.total_generation_seconds is None
    assert bm.real_time_factor is None
    assert "consent" in bm.notes.lower() or "download" in bm.notes.lower()


def test_benchmark_reporting_never_fabricates_missing_values():
    harness = va.AuditionHarness()
    for c in va.CANDIDATES:
        bm = harness.benchmark(c)
        measured = [
            bm.cold_init_seconds, bm.warm_latency_ms, bm.total_generation_seconds,
            bm.audio_duration_seconds, bm.real_time_factor, bm.peak_process_memory_mb,
        ]
        assert all(v is None for v in measured) or all(v is not None for v in measured)
        if all(v is not None for v in measured):
            assert bm.cold_init_seconds > 0


def test_audition_harness_does_not_import_production_tts():
    # Importing the audition harness must not pull in the production voice
    # pipeline or change the default voice.
    import sys

    protected = {"friday.audio.tts", "friday.audio.voice_manager", "friday.audio.voice_router"}
    before = set(sys.modules)
    import importlib

    importlib.import_module("friday.audio.voice_audition")
    after = set(sys.modules)
    newly = after - before
    assert not (newly & protected), f"production TTS imported: {newly & protected}"


def test_audition_report_mentions_shortlist_and_artifacts(tmp_path, monkeypatch):
    auditions = tmp_path / "voice_auditions"
    monkeypatch.setattr(va, "AUDITION_DIR", auditions)
    harness = va.AuditionHarness()
    report = harness.report()
    assert "Shortlist" in report
    assert str(auditions) in report
    for c in va.SHORTLIST:
        assert c.voice_id in report


def test_languages_declared_for_every_candidate():
    for c in va.CANDIDATES:
        assert c.languages and all(isinstance(lang, str) and lang for lang in c.languages)
        assert c.docs_url.startswith("http")


def test_docs_and_license_present_for_eligible():
    for c in va.SHORTLIST:
        assert c.license
        assert c.docs_url


if __name__ == "__main__":  # pragma: no cover - allow direct run
    raise SystemExit(pytest.main([__file__, "-v"]))
