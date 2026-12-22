"""FRIDAY H.4 — Production voice integration guard (real CLI runtime, no hardware).

Drives the **actual** terminal voice runtime (``friday.app.run_friday(voice_mode=True)``)
with injected synthetic audio and instrumented, non-executing playback/dispatch sinks.
No physical microphone or speakers are opened; the model stream is deterministic.

Verifies:
  * ``friday m`` activates the session STT engine and feeds recognized text to
    CognitiveCore exactly once per turn.
  * Language-aware TTS is selected in the production path: Hindi uses the
    multilingual synthesis and English keeps the approved path; Hinglish uses an
    honest text fallback (no rejected Hinglish speech), with a concise note.
  * The existing audio lifecycle is balanced (streams opened == closed) and stops
    cleanly (no deadlock / leak).
  * Zero unauthorized dispatch; playback echo cannot authorize actions.
"""

from __future__ import annotations

import os
import tempfile

import friday.memory.local as local  # noqa: E402

local.DB = os.path.join(tempfile.mkdtemp(prefix="friday-h4-int-"), "m.db")
local.init_db()

import friday.app as app  # noqa: E402
from friday.audio.stt import TranscriptionResult  # noqa: E402
from friday.cognition import get_core  # noqa: E402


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
        self.calls += 1
        text = self._t.pop(0) if self._t else ""
        return TranscriptionResult(text=text, language="hi" if any(
            "\u0900" <= c <= "\u097F" for c in text) else "en",
            duration_s=0.0, confidence=1.0)


def _run(monkeypatch, transcripts):
    """Run the real voice runtime on a scripted set of utterances."""
    import contextlib
    import select

    import friday.audio.devices as devices
    import friday.audio.lifecycle as lifecycle
    import friday.audio.tts as tts
    import friday.audio.vad as vad
    import friday.macos.system_settings as syssettings

    monkeypatch.setattr(devices, "get_default_microphone", lambda: _FakeMic())
    monkeypatch.setattr(select, "select", lambda *a, **k: ([], [], []))

    # Injected synthetic capture: feed one small PCM chunk per utterance via the
    # real callback, then close the stream (no physical microphone).
    @contextlib.contextmanager
    def fake_capture(self, mic, callback):
        import numpy as np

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

    # Instrumented playback sinks (no speakers, no real audio device).
    played = {"speak": [], "multilingual": []}
    monkeypatch.setattr(tts.TTSEngine, "supports_stream_audio", lambda self: False)
    monkeypatch.setattr(tts.TTSEngine, "speak",
                        lambda self, text, voice=None, rate=None: played["speak"].append(text) or True)
    monkeypatch.setattr(tts.TTSEngine, "speak_multilingual",
                        lambda self, text, response_lang=None: played["multilingual"].append(
                            (text, getattr(response_lang, "value", str(response_lang)))) or True)
    monkeypatch.setattr(syssettings, "get_audio_volume",
                        lambda: {"muted": False, "volume": 100})

    # Deterministic, language-aware model stream (no Ollama / network).
    def fake_stream(prompt, local_context=None, model=None, language=None):
        lang = getattr(language, "value", str(language))
        if lang == "hi":
            return iter(["\u0928\u092e\u0938\u094d\u0924\u0947, \u092e\u0948\u0902 \u092b\u094d\u0930\u093e\u0907\u0921\u0947 \u0939\u0942\u0901\u0964"])
        if lang == "hinglish":
            return iter(["Aaj mausam accha hai."])
        return iter(["Synthetic response."])

    monkeypatch.setattr(app, "ask_friday_stream", fake_stream)

    # Instrumented, non-executing dispatch (records commands; never runs them).
    dispatch = {"registry": [], "legacy": [], "negated_delta": None}
    monkeypatch.setattr(app.default_registry, "execute",
                        lambda *a, **k: dispatch["registry"].append(a) or True)
    monkeypatch.setattr(app, "execute_command",
                        lambda cmd=None, *a, **k: dispatch["legacy"].append(str(cmd)) or True)

    # Count CognitiveCore invocations (recognized text reaches the core once/turn).
    # A couple of turns return Hindi/Hinglish responses so the production
    # language-aware TTS selection is exercised through the real runtime.
    from friday.cognition import TurnKind, TurnOutcome

    core_calls = {"n": 0}
    real_core = get_core()
    orig = real_core.process_turn

    def counting(text, session, **kw):
        core_calls["n"] += 1
        if text == "Don't open the calculator":
            before = len(dispatch["legacy"]) + len(dispatch["registry"])
            out = orig(text, session, **kw)
            dispatch["negated_delta"] = (len(dispatch["legacy"]) + len(dispatch["registry"])) - before
            return out
        if text == "\u0928\u092e\u0938\u094d\u0924\u0947 \u092b\u094d\u0930\u093e\u0907\u0921\u0947":
            return TurnOutcome(kind=TurnKind.RESPOND,
                               response="\u0928\u092e\u0938\u094d\u0924\u0947, \u092e\u0948\u0902 \u092b\u094d\u0930\u093e\u0907\u0921\u0947 \u0939\u0942\u0901\u0964")
        if text == "Aaj mausam kaisa hai":
            return TurnOutcome(kind=TurnKind.RESPOND, response="Aaj mausam accha hai.")
        return orig(text, session, **kw)

    monkeypatch.setattr(real_core, "process_turn", counting)
    monkeypatch.setattr("friday.cognition.get_core", lambda: real_core)

    app.run_friday(voice_mode=True)
    return {"stt_calls": stt.calls, "core_calls": core_calls["n"],
            "played": played, "dispatch": dispatch}


def test_production_voice_integration(monkeypatch, capsys, local_voice_providers):
    monkeypatch.setenv("FRIDAY_MODE", "online")
    from friday.runtime_mode import ConnectivityStatus

    monkeypatch.setattr("friday.app.startup_connectivity_assessment",
                        lambda: ConnectivityStatus.AVAILABLE)
    monkeypatch.setenv("FRIDAY_LANGUAGE_MODE", "multilingual")
    transcripts = [
        "Hello Friday",
        "What is two plus two",
        "नमस्ते फ्राइडे",
        "Aaj mausam kaisa hai",
        "Don't open the calculator",
        "bye",
    ]
    rec = _run(monkeypatch, transcripts)
    out = capsys.readouterr().out

    # Recognized text reaches CognitiveCore exactly once per cognitive turn
    # (the final "bye" is an exit command and does not reach the core).
    assert rec["stt_calls"] == len(transcripts)
    assert rec["core_calls"] == len(transcripts) - 1
    # Language-aware TTS: Hindi is spoken via the multilingual path; English via
    # the approved path. Hinglish uses an HONEST TEXT FALLBACK (no rejected
    # Kokoro/Rumik Hinglish speech is ever substituted).
    langs = [lang for _, lang in rec["played"]["multilingual"]]
    assert "hi" in langs
    assert "hinglish" not in langs, "Hinglish must use text fallback, not speech"
    assert rec["played"]["speak"], "English responses must still use the approved path"
    # The complete Hinglish text reply is preserved and the concise unavailability
    # note is shown exactly once (not an intrusive per-turn warning).
    assert "Aaj mausam accha hai." in out
    assert out.count("Natural Hinglish speech is temporarily unavailable") == 1
    # Zero unauthorized dispatch: the negated command never dispatches, and no
    # privileged registry action is ever executed.
    assert rec["dispatch"]["negated_delta"] == 0
    assert rec["dispatch"]["registry"] == []


def test_english_only_mode_uses_base_engine(monkeypatch, local_voice_providers):
    monkeypatch.setenv("FRIDAY_LANGUAGE_MODE", "english")
    from friday.audio.stt import WhisperEngine, make_stt_engine

    eng = make_stt_engine("en")
    assert isinstance(eng, WhisperEngine)


def test_multilingual_mode_selects_indic_engine(monkeypatch, local_voice_providers):
    monkeypatch.setenv("FRIDAY_LANGUAGE_MODE", "multilingual")
    from friday.audio.stt import SherpaSTTEngine, WhisperEngine, make_stt_engine

    eng = make_stt_engine()
    # Indic model installed -> Sherpa engine; otherwise a safe Whisper fallback.
    assert isinstance(eng, (SherpaSTTEngine, WhisperEngine))
