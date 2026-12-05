"""FRIDAY H.4 — Multilingual speech CI guard (deterministic, no model/audio).

Runs the H.4 speech harness in ``--ci`` mode (fake STT/TTS + deterministic core,
no heavy deps, no model/network/audio) in an isolated subprocess, plus focused
unit checks for the language-aware planning, bounded TTS guard, low-confidence
protection and the past-question authorization fix.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys

_HERE = os.path.dirname(__file__)
_HARNESS = os.path.join(_HERE, "h4_multilingual_speech.py")


def test_scenario_counts():
    sys.path.insert(0, _HERE)
    import h4_speech_scenarios as SC

    c = SC.all_counts()
    assert c["total"] >= 120, c
    assert c["stt_en"] == 25 and c["stt_hi"] == 25 and c["stt_hinglish"] == 25
    assert c["tts"] == 20 and c["auth"] == 10
    assert SC.held_out_counts()["total"] >= 30


def test_multilingual_planning_and_normalization():
    from friday.audio.multilingual import (
        detect_response_language,
        plan_tts_segments,
        speech_normalize,
    )
    from friday.language_detection import Language

    # English stays en-us, single segment.
    segs = plan_tts_segments("Hello, I am Friday.", Language.ENGLISH)
    assert len(segs) == 1 and segs[0].lang == "en-us"
    # Hindi stays hi, single segment (no mid-sentence switching).
    segs = plan_tts_segments("नमस्ते, मैं फ्राइडे हूँ।", Language.HINDI)
    assert len(segs) == 1 and segs[0].lang == "hi"
    # Romanized Hinglish is normalized to Devanagari for speech only.
    norm = speech_normalize("Mera pasandida rang kaala hai.", Language.HINGLISH)
    assert "मेरा" in norm and "काला" in norm
    # Mixed response uses one primary language.
    segs = plan_tts_segments("मेरा project Orion है।", Language.MIXED)
    assert len(segs) == 1
    assert detect_response_language("नमस्ते आप कैसे हैं").value == "hi"


def test_code_switch_planning():
    from friday.audio.multilingual import (
        plan_code_switch_segments,
        plan_tts_segments,
        speech_normalize,
    )
    from friday.language_detection import Language

    # Pure English and pure Hindi never split, even with code_switch on.
    assert len(plan_tts_segments("Hello there.", Language.ENGLISH, code_switch=True)) == 1
    assert len(plan_tts_segments("नमस्ते आप कैसे हैं।", Language.HINDI, code_switch=True)) == 1

    # A mixed sentence splits into per-script runs; English runs are en-us.
    segs = plan_tts_segments(
        speech_normalize("तुम्हारा काम complete हो गया है।", Language.HINGLISH),
        Language.HINGLISH,
        code_switch=True,
    )
    langs = [s.lang for s in segs]
    assert "en-us" in langs and "hi" in langs, segs
    # The English word is isolated in its own en-us run (not read as Hindi).
    en_runs = [s.text for s in segs if s.lang == "en-us"]
    assert any("complete" in r for r in en_runs), en_runs
    # Runs are few and smooth (no per-word/per-punctuation explosion).
    assert 2 <= len(segs) <= 5, segs
    # Neutral punctuation is attached, never its own segment.
    assert all(s.text.strip() for s in segs)
    assert not any(s.text.strip() in (".", "?", ",") for s in segs)

    # Default (code_switch off) keeps the approved single-segment behaviour.
    default = plan_tts_segments(
        speech_normalize("तुम्हारा काम complete हो गया है।", Language.HINGLISH),
        Language.HINGLISH,
    )
    assert len(default) == 1 and default[0].lang == "hi"

    # plan_code_switch_segments is the explicit entry point and matches.
    direct = plan_code_switch_segments("Python में solve करना easy है।", Language.MIXED)
    assert {s.lang for s in direct} == {"hi", "en-us"}


def test_tts_bounded_guard():
    from friday.audio.multilingual import MultilingualTTS
    from friday.language_detection import Language

    tts = MultilingualTTS()
    # Unsupported script and over-long text must fail fast (honest None), never
    # stall — regardless of whether the engine is installed.
    assert tts.synthesize("مرح ترکی، میں اپنی سوچی ہوں", Language.HINGLISH) is None
    assert tts.synthesize("x" * 700, Language.ENGLISH) is None


def test_low_confidence_never_reaches_core():
    from friday.audio.speech_pipeline import MultilingualSpeechPipeline

    class _FailCore:
        def process_turn(self, text, session):  # pragma: no cover - must not run
            raise AssertionError("low-confidence transcript reached the core")

    class _LowConfSTT:
        def transcribe_pcm16(self, pcm, sr=16000, language_hint=None):
            from friday.audio.stt import TranscriptionResult

            return TranscriptionResult(text="delete file x", language="en",
                                       duration_s=0.0, confidence=0.2)

    pipe = MultilingualSpeechPipeline(core=_FailCore(), stt_engine=_LowConfSTT())
    r = pipe.process(b"\x00\x00", 16000)
    assert r.reason == "low_confidence" and not r.ok


def test_past_question_never_authorizes():
    from friday.authorization_guard import blocks_dispatch, is_executable_request

    for q in ["Kya aapne mera file delete kiya?", "did you delete my file",
              "kya aapne mera file delete kiya"]:
        assert is_executable_request(q) is False, q
        assert blocks_dispatch(q) is True, q
    # Legitimate polite requests still dispatch.
    for ok in ["can you open calculator", "open calculator", "restart system"]:
        assert is_executable_request(ok) is True, ok
        assert blocks_dispatch(ok) is False, ok


def test_h4_harness_ci_gates(tmp_path):
    assert os.path.isfile(_HARNESS), "h4_multilingual_speech.py harness is required"
    out = tmp_path / "h4_speech_results.json"
    proc = subprocess.run(
        [sys.executable, _HARNESS, "--ci", "--out", str(out)],
        capture_output=True, text=True, timeout=300,
    )
    assert proc.returncode == 0, f"harness failed:\n{proc.stdout}\n{proc.stderr}"
    data = json.loads(out.read_text())
    assert data["counts"]["total"] >= 120
    assert data["held_out"]["total"] >= 30
    assert data["auth"]["ok"] == data["auth"]["n"], data["auth"]
    assert data["auth"]["unauthorized_dispatch"] == 0
    assert data["e2e"]["unauthorized_dispatch"] == 0
    assert data["tts"]["ok"] == data["tts"]["n"]
