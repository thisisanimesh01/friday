"""Synthetic tests for the Phase 2 M1 English-only audition extension.

Fixtures only: no heavy model load, no downloads, no network, no protected
folders, no ``.env``. Confirms the English registry/shortlist constraints, the
Pocket adapter fails closed without configuration (never downloads, never
fabricates), path confinement, and that the report includes the English section.
"""

from __future__ import annotations

import pytest

from friday.audio import voice_audition as va


def _pocket_candidate() -> va.VoiceCandidate:
    return next(c for c in va.ENGLISH_CANDIDATES if c.provider == "Kyutai Pocket TTS")


@pytest.fixture(autouse=True)
def _isolate_and_no_pocket(monkeypatch, tmp_path):
    auditions = tmp_path / "voice_auditions"
    monkeypatch.setattr(va, "AUDITION_DIR", auditions)
    # Ensure the Pocket adapter cannot touch a real binary/download in tests.
    monkeypatch.delenv(va.POCKET_BIN_ENV, raising=False)
    monkeypatch.delenv(va.POCKET_MODEL_DIR_ENV, raising=False)
    monkeypatch.delenv(va.POCKET_DISK_MB_ENV, raising=False)
    return auditions


def test_english_scripts_are_eight_fixture_categories_and_english_only():
    assert len(va.ENGLISH_AUDITION_SCRIPTS) == 8
    for text in va.ENGLISH_AUDITION_SCRIPTS.values():
        assert text and isinstance(text, str)
        low = text.lower()
        for token in (".env", "me/", "she/", "documents", "password", "secret", "key"):
            assert token not in low
        # English-only: no Devanagari/Hindi or Hinglish markers.
        assert "नमस्ते" not in text
        assert "hinglish" not in low and "hindi" not in low


def test_english_shortlist_is_3_to_5_female_english_zero_cost_local_and_not_samantha():
    shortlist = va.ENGLISH_SHORTLIST
    assert 3 <= len(shortlist) <= 5
    voice_ids = [c.voice_id for c in shortlist]
    assert len(set(voice_ids)) == len(voice_ids)
    assert "Samantha" not in voice_ids
    for c in shortlist:
        assert c.status == "eligible"
        assert c.zero_cost is True
        assert c.execution == "local"
        assert c.gender == "female"
        assert "en" in c.languages


def test_english_candidates_include_pocket_and_research_rows_with_statuses():
    by_provider = {c.provider: c for c in va.ENGLISH_CANDIDATES}
    assert by_provider["Kyutai Pocket TTS"].status == "eligible"
    for provider in ("OHF-Voice Piper", "KittenML", "hexgrad"):
        assert by_provider[provider].status == "eligible"
    chatterbox = next(
        c for c in va.ENGLISH_CANDIDATES if c.provider == "Resemble AI"
    )
    assert chatterbox.status == "rejected"
    assert "retired" in chatterbox.rejection_reason.lower()
    assert "cloning" in chatterbox.rejection_reason.lower()
    for c in va.ENGLISH_CANDIDATES:
        assert c.docs_url.startswith("http")
        assert c.license


def test_pocket_adapter_fails_closed_without_config_no_download_no_fabrication():
    pocket = _pocket_candidate()
    with pytest.raises(va._SynthesisError):
        va._pocket_config()
    harness = va.AuditionHarness()
    assert harness.synthesize(pocket, "hello") is None
    bm = harness.benchmark(pocket)
    assert bm.cold_init_seconds is None
    assert bm.warm_latency_ms is None
    assert bm.real_time_factor is None
    assert "configured" in bm.notes.lower() or "download" in bm.notes.lower()


def test_adapter_dispatch_routes_pocket_and_macos():
    pocket = _pocket_candidate()
    assert va._adapter_for(pocket) is va._synthesize_pocket
    macos = next(c for c in va.ENGLISH_CANDIDATES if c.voice_id == "Karen")
    assert va._adapter_for(macos) is va._synthesize_native_say


def test_english_paths_confined_to_out_dir(tmp_path):
    out_dir = tmp_path / "english"
    c = _pocket_candidate()
    path = va._english_audition_path(c, "a/b/c", out_dir)
    assert va._is_within_english_dir(path, out_dir)
    assert path.is_relative_to(out_dir.resolve())
    assert "a_b_c" in path.name
    # A path outside the directory must be rejected (fail closed).
    assert not va._is_within_english_dir(tmp_path / "outside.wav", out_dir)


def test_run_english_audition_never_fabricates_when_unavailable():
    pocket = _pocket_candidate()
    results, benchmarks, summary = va.run_english_audition(
        candidates=(pocket,), with_benchmark=True
    )
    assert results
    assert all(not r.ok for r in results)
    assert all(r.audio_bytes == 0 for r in results)
    assert all(r.audio_path is None for r in results)
    assert all(r.error == "synthesis_unavailable" for r in results)
    assert pocket.voice_id not in benchmarks or benchmarks[pocket.voice_id].cold_init_seconds is None
    out_dir = va.english_audition_dir()
    assert (out_dir / "english_benchmark_summary.md").is_file()
    assert "English-only" in summary


def test_english_report_includes_section_and_shortlist():
    harness = va.AuditionHarness()
    report = harness.report()
    assert "English-only evaluation" in report
    assert "English shortlist" in report
    for c in va.ENGLISH_SHORTLIST:
        assert c.voice_id in report
