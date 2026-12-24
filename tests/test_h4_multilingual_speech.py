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
        HINGLISH_VARIANT_ROMANIZED,
        detect_response_language,
        speech_normalize,
    )
    from friday.language_detection import Language

    assert detect_response_language("Hello, I am Friday.") is Language.ENGLISH
    assert detect_response_language("नमस्ते, मैं फ्राइडे हूँ।") is Language.HINDI
    # Romanized Hinglish keeps its Latin script (English words preserved, no
    # pure-Hindi conversion) and no spoken control markup is inserted.
    norm = speech_normalize(
        "Mera pasandida rang kaala hai.", Language.HINGLISH,
        hinglish_variant=HINGLISH_VARIANT_ROMANIZED,
    )
    assert "Mera" in norm and "kaala" in norm
    assert "मेरा" not in norm and "काला" not in norm
    assert "<long pause>" not in norm
    assert "<short pause>" not in norm
    assert detect_response_language("नमस्ते आप कैसे हैं").value == "hi"


def test_tts_bounded_guard(monkeypatch):
    from unittest.mock import Mock

    from friday.audio.engines.groq_orpheus import MAX_INPUT_CHARS
    from friday.audio.tts import TTSEngine

    monkeypatch.setenv("FRIDAY_MODE", "online")
    monkeypatch.setattr("friday.runtime_mode.get_connectivity_status", lambda: "connected")
    engine = TTSEngine()
    engine.hannah_engine = Mock()
    assert engine.synthesize_segment("مرح ترکی، میں اپنی سوچی ہوں") is None
    engine.hannah_engine.synthesize.assert_not_called()
    from friday.audio.engines.groq_orpheus import GroqOrpheusTTSEngine

    adapter = GroqOrpheusTTSEngine()
    assert adapter.synthesize("x" * (MAX_INPUT_CHARS + 1)) is None
    assert not adapter.last_cancellation.counted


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
