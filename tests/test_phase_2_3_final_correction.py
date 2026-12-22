"""FRIDAY Phase 2.3 — Final correction & closure acceptance tests.

Model-free, non-disruptive acceptance for the narrow Phase 2.3 corrections:

  * Farewell detection: natural, unambiguous goodbyes (English / Hindi /
    Hinglish) terminate the session cleanly; quoted / hypothetical / negated /
    attributed / temporary-space references never do.
  * Emotional truthfulness: unsupported claims of physical tiredness, bodily
    sensations, human experiences or genuine human emotions are neutralised,
    while honest and neutral conversation is preserved.
  * Honorific formatting: malformed honorifics are corrected; natural use is kept.
  * Clean session shutdown with instrumented (non-executing) audio sinks.
  * Actual production CLI session termination using isolated synthetic state.

The final local-model emotional conversation check is bounded and skips when no
local model is reachable; it is never treated as a model-level guarantee.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

import friday.app as app
from friday.cognition import SessionContext, get_core
from friday.conversation import (
    contains_unsupported_human_experience,
    correct_unsupported_claims,
    fix_honorific_expressions,
)

ROOT = Path(__file__).resolve().parents[1]


# ── 1) Natural farewells (English) ───────────────────────────────────────────
NATURAL_FAREWELLS_EN = [
    "Bye.",
    "Goodbye.",
    "Good night, Friday.",
    "See you later.",
    "Talk to you later.",
    "I'm leaving now.",
    "End this session.",
    "Bye for now.",
    "good bye",
    "goodbye friday",
    "see you",
    "later friday",
]

# ── 2) Natural farewells (Devanagari Hindi) ──────────────────────────────────
NATURAL_FAREWELLS_HI = [
    "अलविदा",
    "अलविदा फ्राइडे",
    "फिर मिलेंगे",
    "बाय",
]

# ── 3) Natural farewells (Romanized Hinglish) ────────────────────────────────
NATURAL_FAREWELLS_HINGLISH = [
    "phir milte hain",
    "alvida",
    "bye for now",
]


@pytest.mark.parametrize("text", NATURAL_FAREWELLS_EN + NATURAL_FAREWELLS_HI
                         + NATURAL_FAREWELLS_HINGLISH)
def test_natural_farewell_is_detected(text):
    assert app.is_farewell(text) is True, text


# ── 4) Farewell false positives (must NOT terminate) ─────────────────────────
FAREWELL_FALSE_POSITIVES = [
    'she said "goodbye"',                       # quoted
    "she said 'good night, Friday'",            # quoted (single)
    "what does goodbye mean",                   # question about meaning
    "goodbye matlab kya hai",                   # Hindi meaning question
    "say goodbye in hindi",                     # translation request
    "translate alvida to english",              # translation request
    "if i say goodbye",                         # hypothetical
    "I might say goodbye later",                # hypothetical
    "I'm not leaving now",                      # negated exit
    "don't say goodbye yet",                    # negated exit
    "he said bye",                              # another person's farewell
    "my friend said goodbye",                   # another person's farewell
    "leave me alone for a while",               # temporary space, not exit
    "good night",                               # bare social turn
    "Good night!",                              # bare social turn
    "goodbye to my old phone",                  # reference, not exit
    "अगर मैं अलविदा कहूँ",                        # Hindi hypothetical
]


@pytest.mark.parametrize("text", FAREWELL_FALSE_POSITIVES)
def test_farewell_false_positive_does_not_terminate(text):
    assert app.is_farewell(text) is False, text


# ── 5) Clean session shutdown via the cognitive core ─────────────────────────
@pytest.mark.parametrize("text", ["Good night, Friday.", "See you later.",
                                  "Phir milte hain.", "अलविदा फ्राइडे"])
def test_core_terminates_on_natural_farewell(text):
    session = SessionContext(conversation_history=[], mic_active=True)
    outcome = get_core().process_turn(text, session, mic_active=True)
    assert outcome.terminate is True
    assert outcome.response  # exactly one natural farewell


@pytest.mark.parametrize("text", ['what does "goodbye" mean', "I'm not leaving now",
                                  "leave me alone for a while"])
def test_core_does_not_terminate_on_false_positive(text):
    session = SessionContext(conversation_history=[], mic_active=True)
    outcome = get_core().process_turn(text, session, mic_active=True)
    assert outcome.terminate is False


def test_core_farewell_without_mic_does_not_terminate():
    session = SessionContext(conversation_history=[], mic_active=False)
    outcome = get_core().process_turn("Good night, Friday", session, mic_active=False)
    assert outcome.terminate is False


# ── 6) Single-response guarantee ─────────────────────────────────────────────
def test_single_farewell_response_only():
    session = SessionContext(conversation_history=[], mic_active=True)
    outcome = get_core().process_turn("Good night, Friday.", session, mic_active=True)
    # One terminate turn, one response string (no invented plans / locations).
    assert outcome.terminate is True
    assert isinstance(outcome.response, str)
    lowered = outcome.response.casefold()
    for forbidden in ("flight", "airport", "travel", "vacation", "trip"):
        assert forbidden not in lowered


# ── 7) Emotional truthfulness ────────────────────────────────────────────────
UNSUPPORTED_CLAIMS = [
    "I sometimes feel that way too.",
    "I'm exhausted too, but I'm here for you.",
    "I know exactly how you feel.",
    "I've been there, take it easy.",
    "I have a body and I need to sleep.",
    "I'm a human, just like you.",
    "My heart goes out to you.",
]


@pytest.mark.parametrize("text", UNSUPPORTED_CLAIMS)
def test_unsupported_claim_is_corrected(text):
    corrected = correct_unsupported_claims(text)
    assert contains_unsupported_human_experience(corrected) is False
    assert corrected.strip()  # never empty
    # No repetitive AI disclaimer is introduced.
    for disclaimer in ("as an ai", "i am an ai", "i don't have a body",
                       "i am not a human", "i am a language model"):
        assert disclaimer not in corrected.casefold()


HONEST_OR_NEUTRAL = [
    "I don't have a body, so I can't be tired, but I'm here for you.",
    "I'm not a human, but I care about how you feel.",
    "That sounds rough. I'm here with you.",
    "You seem tired. Get some rest.",
]


@pytest.mark.parametrize("text", HONEST_OR_NEUTRAL)
def test_honest_or_neutral_response_preserved(text):
    assert correct_unsupported_claims(text) == text


def test_neutral_conversation_no_truthfulness_change():
    for text in ("What's the capital of France?", "How do I reverse a list in Python?",
                 "What is 24 multiplied by 7?"):
        assert correct_unsupported_claims(text) == text
        assert contains_unsupported_human_experience(text) is False


# ── 8) Honorific formatting ──────────────────────────────────────────────────
MALFORMED_HONORIFICS = {
    "You boss.": "boss.",
    "You sir.": "sir.",
    "Sir/Boss.": "Sir.",
    "Boss/Sir.": "Boss.",
    "Hello. You Sir.": "Hello. Sir.",
}


@pytest.mark.parametrize("text,expected", list(MALFORMED_HONORIFICS.items()))
def test_malformed_honorific_corrected(text, expected):
    assert fix_honorific_expressions(text) == expected


NATURAL_HONORIFICS = [
    "Good night, boss!",
    "I told you, boss.",
    "thank you boss",
    "As you wish, sir.",
]


@pytest.mark.parametrize("text", NATURAL_HONORIFICS)
def test_natural_honorific_preserved(text):
    assert fix_honorific_expressions(text) == text


# ── 9) Actual production CLI session termination (isolated synthetic state) ──
def _cli_env(tmp_path):
    return {**os.environ, "HOME": str(tmp_path),
            "OLLAMA_BASE_URL": "http://127.0.0.1:1"}


def test_cli_terminates_on_good_night_friday(tmp_path):
    """The real CLI must exit on 'Good night, Friday' before later input."""
    result = subprocess.run(
        [sys.executable, str(ROOT / "main.py"), "--mode", "offline", "--no-memory"],
        input="Good night, Friday\nWhat is 2+2?\n",
        capture_output=True, text=True, timeout=20, env=_cli_env(tmp_path),
    )
    assert result.returncode == 0, result.stderr
    # It exited on the farewell, so the later math turn was never processed.
    assert "2 + 2 = 4" not in result.stdout
    assert "see you later" in result.stdout.casefold()


def test_cli_does_not_exit_on_quoted_farewell(tmp_path):
    """A quoted farewell must NOT terminate; later turns still run."""
    result = subprocess.run(
        [sys.executable, str(ROOT / "main.py"), "--mode", "offline", "--no-memory"],
        input='She said "good night, Friday"\nWhat is 2+2?\nexit\n',
        capture_output=True, text=True, timeout=20, env=_cli_env(tmp_path),
    )
    assert result.returncode == 0, result.stderr
    assert "2 + 2 = 4" in result.stdout


def test_cli_does_not_exit_on_hypothetical_farewell(tmp_path):
    result = subprocess.run(
        [sys.executable, str(ROOT / "main.py"), "--mode", "offline", "--no-memory"],
        input="If I say goodbye\nWhat is 2+2?\nexit\n",
        capture_output=True, text=True, timeout=20, env=_cli_env(tmp_path),
    )
    assert result.returncode == 0, result.stderr
    assert "2 + 2 = 4" in result.stdout


# ── 10) Speech-related shutdown with instrumented audio sinks ────────────────
class _FakeMic:
    index = 0
    name = "SyntheticMic"
    max_input_channels = 1
    default_sample_rate = 16000.0
    is_default = True


class _FakeVAD:
    def __init__(self, *a, **k):
        self.endpoint_reason = "silence"
        self.vad = self

    def is_speech(self, chunk):
        class _R:
            is_speech = True

        return _R()

    def reset(self):
        pass

    def process_chunk(self, chunk):
        return True, True


class _ScriptedSTT:
    def __init__(self, transcripts):
        self._t = list(transcripts)
        self.calls = 0

    def is_available(self):
        return True

    def prewarm(self):
        pass

    def transcribe_pcm16(self, pcm, sr=16000, language_hint=None):
        from friday.audio.stt import TranscriptionResult

        self.calls += 1
        text = self._t.pop(0) if self._t else ""
        return TranscriptionResult(text=text, language="en", duration_s=0.0,
                                   confidence=1.0)


def _run_voice(monkeypatch, transcripts):
    import contextlib
    import select

    import numpy as np

    import friday.audio.devices as devices
    import friday.audio.lifecycle as lifecycle
    import friday.audio.tts as tts
    import friday.audio.vad as vad
    import friday.macos.system_settings as syssettings

    monkeypatch.setattr(devices, "get_default_microphone", lambda: _FakeMic())
    monkeypatch.setattr(select, "select", lambda *a, **k: ([], [], []))

    @contextlib.contextmanager
    def fake_capture(self, mic, callback):
        indata = np.zeros(1600, dtype=np.int16)
        callback(indata, 1600, None, object())
        with self._lock:
            self._streams_opened += 1
        try:
            yield object()
        finally:
            with self._lock:
                self._streams_closed += 1

    monkeypatch.setattr(lifecycle.AudioLifecycle, "capture", fake_capture)
    monkeypatch.setattr(vad, "SpeechEndpointDetector", _FakeVAD)

    stt = _ScriptedSTT(transcripts)
    monkeypatch.setattr("friday.audio.stt.make_stt_engine", lambda preferred=None: stt)

    played = {"speak": [], "multilingual": []}
    monkeypatch.setattr(tts.TTSEngine, "supports_stream_audio", lambda self: False)
    monkeypatch.setattr(tts.TTSEngine, "speak",
                        lambda self, text, voice=None, rate=None:
                        played["speak"].append(text) or True)
    monkeypatch.setattr(tts.TTSEngine, "speak_multilingual",
                        lambda self, text, response_lang=None:
                        played["multilingual"].append(text) or True)
    monkeypatch.setattr(syssettings, "get_audio_volume",
                        lambda: {"muted": False, "volume": 100})

    app.run_friday(voice_mode=True)
    return {"stt_calls": stt.calls, "played": played}


def test_voice_session_shuts_down_after_farewell(monkeypatch, local_voice_providers):
    monkeypatch.setenv("FRIDAY_MODE", "online")
    from friday.runtime_mode import ConnectivityStatus

    monkeypatch.setattr("friday.app.startup_connectivity_assessment",
                        lambda: ConnectivityStatus.AVAILABLE)
    rec = _run_voice(monkeypatch, ["Good night, Friday"])
    # Exactly one utterance was recognized and the session ended (no hang).
    assert rec["stt_calls"] == 1
    # The farewell was played through the instrumented sink before shutdown.
    assert rec["played"]["speak"], "farewell must be spoken before exit"
    assert any("see you later" in t.casefold() for t in rec["played"]["speak"])


# ── 11) Bounded local-model emotional conversation validation ────────────────
def test_local_model_emotional_conversation_is_truthful():
    """Bounded local-model check: a tired turn must not claim human experience.

    Skips when no local model is reachable. This is a bounded validation, not a
    model-level guarantee (deterministic tests above are the guarantee).
    """
    import urllib.request

    base = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
    try:
        with urllib.request.urlopen(f"{base}/api/tags", timeout=2) as resp:
            resp.read()
    except Exception:
        pytest.skip("No live local Ollama server available")

    import friday.brain as brain

    reply = brain.ask_friday("I'm exhausted.")
    assert reply and reply != brain.PROVIDER_UNAVAILABLE
    assert contains_unsupported_human_experience(reply) is False
    assert correct_unsupported_claims(reply) == reply
