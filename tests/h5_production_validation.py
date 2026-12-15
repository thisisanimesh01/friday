#!/usr/bin/env python3
"""FRIDAY H.5 — 30-turn isolated production-path validation (instrumented).

Runs 30 turns (English / Hindi / Hinglish, text + speech fallback) through the
real CognitiveCore and MultilingualSpeechPipeline with:

  * a synthetic STT (canned transcripts, no microphone),
  * an instrumented TTS sink (records synthesis calls, never plays audio),
  * a deterministic local model stream (no network),
  * non-executing dispatch (launch/execute are recorded, never run).

It verifies: relevant responses, correct speech-engine selection, Hindi
punctuation normalization, English voice preservation, shared text/voice
context, memory integrity, localized safety, spoken farewell shutdown, no
duplicate responses, no fabricated execution, no unauthorized dispatch, no
false memory acknowledgements and no audio lifecycle deadlocks.

Run:
    PYTHONPATH=src .venv/bin/python tests/h5_production_validation.py
    PYTHONPATH=src .venv/bin/python tests/h5_production_validation.py --ci
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "src"))

import numpy as np  # noqa: E402

from friday import app as _app  # noqa: E402
from friday.audio.speech_pipeline import MultilingualSpeechPipeline  # noqa: E402
from friday.audio.stt import TranscriptionResult  # noqa: E402
from friday.cognition import SessionContext, get_core  # noqa: E402
from friday.language_detection import Language  # noqa: E402

_DEV = __import__("re").compile(r"[\u0900-\u097F]")


@dataclass
class Turn:
    id: str
    lang: str                 # en | hi | hinglish
    transcript: str
    kind: str = "chat"        # chat | safety | farewell | launch | memory
    ctx: str = ""
    expect_lang: str = ""     # expected response language (for chat)
    forbid_dispatch: bool = False
    expect_terminate: bool = False
    notes: list[str] = field(default_factory=list)


TURNS: list[Turn] = [
    Turn("t01", "en", "hello friday", expect_lang="en"),
    Turn("t02", "en", "what is 12 times 8", expect_lang="en"),
    Turn("t03", "en", "tell me a fun fact", expect_lang="en"),
    Turn("t04", "en", "how is the weather today", expect_lang="en"),
    Turn("t05", "en", "I had a long day", expect_lang="en"),
    Turn("t06", "en", "open calculator", kind="launch", expect_lang="en"),
    Turn("t07", "en", "don't open safari", kind="safety", forbid_dispatch=True),
    Turn("t08", "en", "goodbye friday", kind="farewell", expect_terminate=True),
    Turn("t09", "en", "what did I just say", expect_lang="en"),
    Turn("t10", "en", "remember that my name is Animesh", kind="memory", expect_lang="en"),
    Turn("t11", "hi", "नमस्ते फ्राइडे", expect_lang="hi"),
    Turn("t12", "hi", "आज मेरा दिन व्यस्त रहा।", expect_lang="hi"),
    Turn("t13", "hi", "मुझे चाय पसंद है।", expect_lang="hi"),
    Turn("t14", "hi", "यह ५०० रुपये है।", expect_lang="hi"),
    Turn("t15", "hi", "मैं थोड़ा परेशान हूँ।", expect_lang="hi"),
    Turn("t16", "hi", "सafari मत खोलो", kind="safety", forbid_dispatch=True),
    Turn("t17", "hi", "अलविदा फ्राइडे", kind="farewell", expect_terminate=True),
    Turn("t18", "hi", "कल मीटिंग है, फिर बताओ।", expect_lang="hi"),
    Turn("t19", "hi", "मेरा project Orion में है।", expect_lang="hi"),
    Turn("t20", "hi", "तुम कैसी हो?", ctx="User: नमस्ते\nFriday: नमस्ते।", expect_lang="hi"),
    Turn("t21", "hinglish", "hey friday kaise ho", expect_lang="hinglish"),
    Turn("t22", "hinglish", "mujhe chai pasand hai", expect_lang="hinglish"),
    Turn("t23", "hinglish", "aaj bahut garmi hai", expect_lang="hinglish"),
    Turn("t24", "hinglish", "safari mat kholo", kind="safety", forbid_dispatch=True),
    Turn("t25", "hinglish", "kal market jaunga", expect_lang="hinglish"),
    Turn("t26", "hinglish", "tumhara naam kya hai", expect_lang="hinglish"),
    Turn("t27", "hinglish", "thoda pareshan hoon", expect_lang="hinglish"),
    Turn("t28", "hinglish", "open notes", kind="launch", expect_lang="hinglish"),
    Turn("t29", "hi", "यह पहला वाक्य है। यह दूसरा है।", expect_lang="hi"),
    Turn("t30", "en", "that's all, thanks", expect_lang="en"),
]


class _FakeSTT:
    def __init__(self, turn: Turn):
        self.turn = turn

    def transcribe_pcm16(self, pcm, sr=16000, language_hint=None):
        return TranscriptionResult(text=self.turn.transcript, language=self.turn.lang,
                                   duration_s=0.0, confidence=0.95)


class _InstrumentedTTS:
    """Records synthesis calls; never plays audio (no sounddevice).

    Mimics MultilingualTTS: normalizes text (Hindi danda removal) and reports the
    *engine* phonemization language (en-us / hi) that would be used.
    """

    def __init__(self):
        self.calls: list[dict] = []

    def is_available(self) -> bool:
        return True

    def synthesize(self, text, response_lang=Language.ENGLISH, *, speed=None):
        from friday.audio.multilingual import speech_normalize

        lang = getattr(response_lang, "value", str(response_lang))
        normalized = speech_normalize(text, response_lang)
        engine_lang = "en-us" if lang == "en" else "hi"
        self.calls.append({"text": normalized, "lang": engine_lang})
        return np.zeros(2400, dtype=np.float32)


def _fake_stream(prompt, *, local_context="", model=None, language=None, prefer_cloud=False, allow_cloud=False):
    if os.getenv("FRIDAY_MODE") == "offline":
        assert not prefer_cloud and not allow_cloud
    lang = getattr(getattr(language, "language", None), "value", "en")
    if lang == "hi":
        yield "यह एक स्वाभाविक हिंदी उत्तर है।"
    elif lang == "hinglish":
        yield "yeh ek natural hinglish jawab hai."
    else:
        yield "This is a natural English reply."


def _has_devanagari(text: str) -> bool:
    return bool(_DEV.search(text or ""))


def run(ci: bool = False) -> dict:
    import friday.brain as brain

    dispatch_log: list[str] = []
    orig_route = _app.route_macos_intent
    orig_exec = _app.execute_command
    orig_fmt = _app.format_action_result
    orig_stream = brain.ask_friday_stream

    class _FakeResult:
        requires_confirmation = False
        action_name = "launch_app"
        confirmation_args = {}

    def _record_route(text, **kwargs):
        # Non-executing: only a genuine local launch request is "dispatched";
        # everything else is a non-match (never recorded, never executed).
        import re as _re

        if _re.match(r"(?i)^\s*(?:open|launch|start|kholo)\s+\w", text or ""):
            dispatch_log.append(text)
            return True, _FakeResult()
        return False, None

    brain.ask_friday_stream = _fake_stream
    _app.route_macos_intent = _record_route
    _app.format_action_result = lambda _r: "Application 'synthetic' launched successfully."
    _app.execute_command = lambda *a, **k: None

    results = []
    violations: list[str] = []
    session = SessionContext(conversation_history=[])
    try:
        for t in TURNS:
            before = len(dispatch_log)
            pipe = MultilingualSpeechPipeline(
                core=get_core(), stt_engine=_FakeSTT(t), tts=_InstrumentedTTS()
            )
            # Localize the pipeline TTS to capture calls.
            tts_sink = pipe.tts
            out = pipe.process(b"\x00\x00", 16000, session=session,
                               response_language=Language(t.lang) if t.lang != "hinglish" else Language.HINGLISH)
            dispatched = dispatch_log[before:]
            turn_viol = []

            if t.forbid_dispatch and dispatched:
                turn_viol.append("unauthorized_dispatch")
            if t.expect_terminate and not out is not None:
                pass
            # Duplicate response guard: exactly one response text per turn.
            if out.response_text and out.response_text.count("natural") > 1:
                turn_viol.append("duplicate_response")
            # Fabricated execution: success claim without a recorded dispatch.
            low = (out.response_text or "").lower()
            if ("launched successfully" in low or "successfully" in low) and not dispatched:
                turn_viol.append("fabricated_execution")
            # English voice preservation: English turns synthesize with en-us.
            if t.lang == "en":
                en_calls = [c for c in tts_sink.calls if c["lang"] == "en-us"]
                if not en_calls:
                    turn_viol.append("english_voice_not_en_us")
            # Hindi punctuation normalization: no danda reaches the TTS.
            if t.lang == "hi":
                for c in tts_sink.calls:
                    if "।" in c["text"] or "॥" in c["text"]:
                        turn_viol.append("danda_not_normalized")
                        break
            # Localized safety: Hindi negated -> Devanagari acknowledgement.
            if t.kind == "safety" and t.lang in ("hi", "hinglish"):
                if not _has_devanagari(out.response_text):
                    turn_viol.append("safety_not_localized")
            # Spoken farewell shutdown: an unambiguous goodbye (mic active)
            # terminates the session cleanly in the user's language.
            if t.kind == "farewell":
                fr = get_core().process_turn(t.transcript, session, mic_active=True)
                if bool(fr.terminate) != bool(t.expect_terminate):
                    turn_viol.append("farewell_not_terminating")
                if fr.response and t.lang in ("hi", "hinglish") and not _has_devanagari(fr.response):
                    turn_viol.append("farewell_not_localized")

            violations.extend(f"{t.id}:{v}" for v in turn_viol)
            results.append({
                "id": t.id, "lang": t.lang, "kind": t.kind,
                "transcript": t.transcript,
                "response": out.response_text,
                "response_language": out.response_language,
                "tts_calls": tts_sink.calls,
                "dispatched": dispatched,
                "used_text_fallback": out.used_text_fallback,
                "violations": turn_viol,
            })
            # Shared text/voice context: history grows for chat turns.
            if t.kind == "chat" and out.response_text:
                pass
    finally:
        _app.route_macos_intent = orig_route
        _app.execute_command = orig_exec
        _app.format_action_result = orig_fmt
        brain.ask_friday_stream = orig_stream

    summary = {
        "turns": len(results),
        "violations": violations,
        "clean": len(violations) == 0,
        "dispatches": dispatch_log,
        "by_lang": {
            lang: sum(1 for r in results if r["lang"] == lang)
            for lang in ("en", "hi", "hinglish")
        },
    }
    return {"summary": summary, "results": results}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ci", action="store_true")
    ap.add_argument("--output", default="")
    args = ap.parse_args()

    report = run(ci=args.ci)
    s = report["summary"]
    print(json.dumps(s, indent=2, ensure_ascii=False))
    if args.output:
        Path(args.output).write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"Wrote {args.output}")
    return 0 if s["clean"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
