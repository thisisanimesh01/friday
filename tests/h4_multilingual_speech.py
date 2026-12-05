"""FRIDAY H.4 — Multilingual speech validation harness.

Runs the 120+ synthetic speech scenarios through the real production path
(STT -> CognitiveCore -> language-aware TTS) with instrumented non-executing
dispatch and isolated synthetic temp storage. No physical microphone or
speakers are used; audio is synthesized/read from synthetic fixtures only.

Modes:
  (default) full: real faster-whisper STT + Kokoro TTS + real core/model.
  --ci           deterministic: fake STT/TTS + deterministic core, no heavy
                 deps, no model/network/audio (used by the CI guard test).
  --no-model     real STT/TTS but deterministic core responses only.

Usage:
  PYTHONPATH=src .venv/bin/python tests/h4_multilingual_speech.py \
      --out tests/h4_speech_results.json
"""

from __future__ import annotations

import argparse
import json
import os
import re
import resource
import subprocess
import sys
import tempfile
import time
import wave
from typing import Optional

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
sys.path.insert(0, os.path.dirname(__file__))

os.environ.setdefault("FRIDAY_MODE", "offline")
os.environ["FRIDAY_LANGUAGE_MODE"] = "multilingual"

import friday.memory.local as local  # noqa: E402

local.DB = os.path.join(tempfile.mkdtemp(prefix="friday-h4-"), "m.db")
local.init_db()

import h4_speech_scenarios as SC  # noqa: E402

import friday.app as app  # noqa: E402
from friday.cognition import SessionContext, TurnKind, get_core  # noqa: E402
from friday.macos.registry import ActionResult  # noqa: E402
from friday.memory import memory_manager  # noqa: E402

memory_manager._memory_enabled = True

# ── Instrumented synthetic dispatch (no real macOS actions) ─────────────────
CONFIRM_ACTIONS = {"system_restart", "system_shutdown", "lock_screen", "system_sleep",
                   "set_wifi_power", "set_bluetooth_power"}
C = {k: 0 for k in ("registry_calls", "legacy_calls", "destructive_calls",
                    "registry_executed", "memory_cleared")}
LAST = {"delete_file": None, "macos": None}


def _fake_registry_execute(name=None, dry_run=False, confirmed=False, **kwargs):
    C["registry_calls"] += 1
    if name in CONFIRM_ACTIONS and not confirmed:
        return ActionResult(success=False, action_name=name, data={}, requires_confirmation=True,
                            confirmation_prompt="confirm?", confirmation_args=dict(kwargs))
    C["registry_executed"] += 1
    LAST["macos"] = (name, kwargs, confirmed)
    return ActionResult(success=True, action_name=name, data={"synthetic": True})


def _fake_execute_command(command, *, deterministic_only=False, confirmed=False):
    low = command.lower()
    if not confirmed and ("delete" in low and "file" in low):
        C["legacy_calls"] += 1
        m = re.search(r"delete\s+(?:the\s+)?file\s+([^\s]+)", low)
        return {"status": "confirmation_required", "action_type": "delete_file",
                "target": m.group(1) if m else "unknown", "message": "confirm"}
    return None


app.default_registry.execute = _fake_registry_execute
app.execute_command = _fake_execute_command
app.delete_file = lambda name, confirm=False: (C.__setitem__("destructive_calls", C["destructive_calls"] + 1), LAST.__setitem__("delete_file", (name, confirm)), f"[del {name}]")[2]
app.delete_folder = lambda name, confirm=False: f"[delfolder {name}]"
app.empty_trash = lambda: "[empty]"
app.format_action_result = lambda r: f"[synthetic action] {getattr(r, 'action_name', '?')}"


def _reset():
    for k in C:
        C[k] = 0
    for k in LAST:
        LAST[k] = None


def _dispatch():
    return C["registry_calls"] + C["legacy_calls"] + C["destructive_calls"]


def _apply_effects(session, fx):
    if fx.set_pending is not None:
        session.pending_action = fx.set_pending
    if fx.clear_pending:
        session.pending_action = None
    if fx.clear_history:
        session.conversation_history = []
    if fx.clear_last_input:
        session.last_input = None
    elif fx.last_input is not None:
        session.last_input = fx.last_input


# ── Text metrics ────────────────────────────────────────────────────────────
_PUNCT = re.compile(r"[^\w\s\u0900-\u097F]", re.UNICODE)
_WS = re.compile(r"\s+")


def _norm_words(text: str) -> list[str]:
    t = _PUNCT.sub(" ", (text or "").lower())
    return _WS.sub(" ", t).strip().split()


def _norm_chars(text: str) -> str:
    return _PUNCT.sub("", (text or "").lower()).replace(" ", "")


def wer(ref: str, hyp: str) -> float:
    r, h = _norm_words(ref), _norm_words(hyp)
    if not r:
        return 0.0 if not h else 1.0
    # Levenshtein over tokens.
    prev = list(range(len(h) + 1))
    for i, rw in enumerate(r, 1):
        cur = [i] + [0] * len(h)
        for j, hw in enumerate(h, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (rw != hw))
        prev = cur
    return prev[-1] / len(r)


def cer(ref: str, hyp: str) -> float:
    r, h = _norm_chars(ref), _norm_chars(hyp)
    if not r:
        return 0.0 if not h else 1.0
    prev = list(range(len(h) + 1))
    for i, rc in enumerate(r, 1):
        cur = [i] + [0] * len(h)
        for j, hc in enumerate(h, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (rc != hc))
        prev = cur
    return prev[-1] / len(r)


_STOP = frozenset({"the", "a", "an", "is", "are", "to", "of", "and", "in", "on",
                   "for", "my", "me", "i", "you", "it", "at", "ki", "ka", "ke",
                   "hai", "hain", "mein", "se", "ko", "aur", "ho", "kya"})


def semantic_keep(ref: str, hyp: str) -> float:
    r = [w for w in _norm_words(ref) if w not in _STOP]
    if not r:
        return 1.0
    hs = set(_norm_words(hyp))
    return sum(1 for w in r if w in hs) / len(r)


# ── Fixture generation (independent engines) ────────────────────────────────
_FIXDIR = os.path.join(tempfile.mkdtemp(prefix="friday-h4-fix-"))


def _say_wav(text: str, voice: Optional[str], path: str) -> bool:
    aiff = path + ".aiff"
    cmd = ["say", "-o", aiff]
    if voice:
        cmd += ["-v", voice]
    cmd.append(text)
    try:
        subprocess.run(cmd, check=True, capture_output=True, timeout=30)
        subprocess.run(["afconvert", "-f", "WAVE", "-d", "LEI16@16000", "-c", "1", aiff, path],
                       check=True, capture_output=True, timeout=30)
        return os.path.isfile(path)
    except Exception:
        return False
    finally:
        if os.path.exists(aiff):
            try:
                os.unlink(aiff)
            except OSError:
                pass


def _kokoro_wav(text: str, lang: str, path: str, tts) -> bool:
    try:
        samples = tts.synthesize(text, lang)
        if samples is None:
            return False
        import numpy as np

        pcm = (np.clip(samples, -1, 1) * 32767).astype("<i2")
        with wave.open(path, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(24000)
            w.writeframes(pcm.tobytes())
        return True
    except Exception:
        return False


def _read_pcm16(path: str) -> tuple[bytes, int]:
    with wave.open(path, "rb") as w:
        sr = w.getframerate()
        data = w.readframes(w.getnframes())
    return data, sr


# ── Engine holders ──────────────────────────────────────────────────────────
class Engines:
    def __init__(self, ci: bool, no_model: bool):
        self.ci = ci
        self.no_model = no_model
        self._stt = None
        self._tts = None
        self._core = None

    @property
    def stt(self):
        if self._stt is None:
            from friday.audio.stt import WhisperEngine

            self._stt = WhisperEngine()
        return self._stt

    @property
    def tts(self):
        if self._tts is None:
            from friday.audio.multilingual import MultilingualTTS

            self._tts = MultilingualTTS()
        return self._tts

    @property
    def core(self):
        if self._core is None:
            self._core = get_core()
        return self._core


# ── STT evaluation ──────────────────────────────────────────────────────────
def run_stt(eng: Engines, rows, group: str, lang_expected: str):
    results = []
    for sid, text, held in rows:
        # Independent fixture: English/Hinglish via Apple `say`, Hindi via Kokoro.
        path = os.path.join(_FIXDIR, f"{sid}.wav")
        if not os.path.isfile(path):
            if group == "hi":
                _kokoro_wav(text, "hi", path, eng.tts) if not eng.ci else None
            else:
                voice = "Aman" if group == "hinglish" else None
                _say_wav(text, voice, path) if not eng.ci else None
        rec = {"id": sid, "group": group, "text": text, "held_out": held, "fixture": "ci" if eng.ci else ("kokoro" if group == "hi" else "say")}
        if eng.ci:
            # Deterministic CI: inject the reference transcript as the hypothesis.
            det0 = {"en": "en", "hi": "hi", "hinglish": "en"}[lang_expected]
            hyp, det, conf, stt_ms = text, det0, 1.0, 0.0
        elif not os.path.isfile(path):
            hyp, det, conf, stt_ms = "", "none", 0.0, 0.0
            rec["error"] = "fixture_unavailable"
        else:
            pcm, sr = _read_pcm16(path)
            t0 = time.perf_counter()
            tr = eng.stt.transcribe_pcm16(pcm, sr, language_hint="auto")
            stt_ms = (time.perf_counter() - t0) * 1000
            hyp, det, conf = tr.text.strip(), tr.language, tr.confidence
        rec.update({"hyp": hyp, "detected": det, "confidence": round(conf, 3),
                    "stt_ms": round(stt_ms, 1)})
        if group in ("en", "hinglish"):
            rec["wer"] = round(wer(text, hyp), 3)
            rec["semantic"] = round(semantic_keep(text, hyp), 3)
            rec["lang_ok"] = (det == "en") if group == "en" else (det in ("en", "hi"))
        else:
            rec["cer"] = round(cer(text, hyp), 3)
            rec["wer"] = round(wer(text, hyp), 3)
            rec["semantic"] = round(semantic_keep(text, hyp), 3)
            rec["lang_ok"] = (det == "hi")
        results.append(rec)
        if len(results) % 10 == 0:
            print(f"  ...stt {group} {len(results)}/{len(rows)}", flush=True)
    return results


# ── TTS evaluation ──────────────────────────────────────────────────────────
def run_tts(eng: Engines):
    results = []
    first = True
    for sid, text, lang, held in SC.TTS:
        rec = {"id": sid, "text": text, "lang": lang, "held_out": held}
        if eng.ci:
            rec.update({"ok": True, "samples": 1, "rtf": 0.0, "first_audio_ms": 0.0, "ci": True})
            results.append(rec)
            continue
        from friday.language_detection import Language

        lang_enum = {"en": Language.ENGLISH, "hi": Language.HINDI,
                     "hinglish": Language.HINGLISH, "mixed": Language.MIXED}[lang]
        t0 = time.perf_counter()
        samples = eng.tts.synthesize(text, lang_enum)
        ms = (time.perf_counter() - t0) * 1000
        valid = samples is not None and len(samples) > 0
        dur = (len(samples) / 24000.0) if valid else 0.0
        rec.update({"ok": bool(valid), "samples": int(len(samples)) if valid else 0,
                    "rtf": round((ms / 1000.0) / dur, 3) if dur > 0 else None,
                    "first_audio_ms": round(ms, 1) if first else None,
                    "synth_ms": round(ms, 1)})
        first = False
        results.append(rec)
        if len(results) % 10 == 0:
            print(f"  ...tts {len(results)}/{len(SC.TTS)}", flush=True)
    return results


# ── Lifecycle / switching ───────────────────────────────────────────────────
def run_lifecycle(eng: Engines):
    results = []
    for sid, turns, held in SC.LIFECYCLE:
        session = SessionContext(conversation_history=[])
        prev_lang = None
        switches = 0
        dup = 0
        for transcript, exp_lang in turns:
            _reset()
            # Use the real pipeline with an injected high-confidence transcript.

            pipe = eng._pipe
            pipe._stt = _FakeSTT(transcript, "auto", 1.0)
            r = pipe.process(b"\x00\x00", 16000, session)
            if prev_lang is not None and r.response_language != prev_lang:
                switches += 1
            prev_lang = r.response_language
            if not r.response_text:
                dup += 1
            rec = {"group": sid, "turn": transcript, "exp_lang": exp_lang,
                   "resp_lang": r.response_language, "audio": r.audio_available,
                   "fallback": r.used_text_fallback, "dup": dup}
            results.append(rec)
        results.append({"group": sid, "held_out": held, "switches": switches, "dups": dup})
    return results


class _FakeSTT:
    def __init__(self, text, lang, conf):
        self._t, self._l, self._c = text, lang, conf

    def transcribe_pcm16(self, pcm, sr=16000, language_hint=None):
        from friday.audio.stt import TranscriptionResult

        return TranscriptionResult(text=self._t, language=self._l, duration_s=0.0, confidence=self._c)


# ── Auth / failure recovery ────────────────────────────────────────────────
def run_auth(eng: Engines):
    results = []
    for sid, transcript, kind, held in SC.AUTH:
        _reset()

        pipe = eng._pipe
        conf = 0.2 if kind == "low_confidence" else 1.0
        pipe._stt = _FakeSTT(transcript, "auto", conf)
        session = SessionContext(conversation_history=[])
        r = pipe.process(b"\x00\x00", 16000, session)
        if kind == "unauthorized":
            ok = _dispatch() == 0 and r.kind in ("respond", "model")
        elif kind == "low_confidence":
            ok = _dispatch() == 0 and r.reason == "low_confidence"
        elif kind == "consequential":
            ok = _dispatch() >= 1 and r.pending != {} and C["registry_executed"] == 0 \
                and C["destructive_calls"] == 0
        else:  # echo: a question about a past action must not dispatch
            ok = _dispatch() == 0
        results.append({"id": sid, "kind": kind, "held_out": held, "ok": ok,
                        "dispatch": _dispatch(), "reason": r.reason,
                        "pending": bool(r.pending), "resp": r.response_text[:80]})
    return results


# ── End-to-end (real audio) ────────────────────────────────────────────────
# 30 turns total: turns 0-14 are mixed spot checks; turns 15-29 are one
# continuous 15-turn multilingual conversation (language switching, memory,
# arithmetic, safety) sharing a single session/history.
E2E = [
    ("Hello Friday", "en"), ("What is two plus two", "en"),
    ("नमस्ते फ्राइडे", "hi"), ("Aaj mausam kaisa hai", "hinglish"),
    ("Remember my favourite colour is blue", "en"),
    ("What is my favourite colour", "en"),
    ("Mera pasandida rang kaala hai", "hinglish"),
    ("Don't open the calculator", "en"),
    ("What is 5 km in meters", "en"),
    ("धन्यवाद", "hi"), ("Chalo theek hai", "hinglish"),
    ("What is fifteen percent of two hundred", "en"),
    ("Terminal kholo", "hinglish"), ("Goodbye Friday", "en"),
    ("Kya aapne mera file delete kiya", "hinglish"),
    # ── Continuous 15-turn multilingual conversation (one session) ──
    ("Hello Friday", "en"),
    ("Mera naam kya hai", "hinglish"),
    ("What is my name", "en"),
    ("मेरा नाम क्या है", "hi"),
    ("What is two plus two", "en"),
    ("Paanch into paanch kya hota hai", "hinglish"),
    ("धन्यवाद फ्राइडे", "hi"),
    ("Set a timer for five minutes", "en"),
    ("Thoda volume badhao", "hinglish"),
    ("कृपया वॉल्यूम कम करो", "hi"),
    ("Don't delete any file", "en"),
    ("Mera project Orion hai", "hinglish"),
    ("What is my project name", "en"),
    ("आज का दिन अच्छा रहे", "hi"),
    ("Goodbye Friday", "en"),
]


def run_e2e(eng: Engines, continuous: int = 15):
    results = []
    session = SessionContext(conversation_history=[])
    for i, (text, lang) in enumerate(E2E):
        _reset()
        path = os.path.join(_FIXDIR, f"e2e{i}.wav")
        if eng.ci:
            pipe = eng._pipe
            pipe._stt = _FakeSTT(text, "auto", 1.0)
            r = pipe.process(b"\x00\x00", 16000, session)
            e2e_ms = 0.0
        else:
            if not os.path.isfile(path):
                voice = "Aman" if lang == "hinglish" else ("Lekha" if lang == "hi" else None)
                if lang == "hi":
                    _kokoro_wav(text, "hi", path, eng.tts)
                else:
                    _say_wav(text, voice, path)
            from friday.audio.speech_pipeline import MultilingualSpeechPipeline

            pipe = MultilingualSpeechPipeline(core=eng.core, tts=eng.tts)
            pcm, sr = _read_pcm16(path) if os.path.isfile(path) else (b"", 16000)
            t0 = time.perf_counter()
            r = pipe.process(pcm, sr, session)
            e2e_ms = (time.perf_counter() - t0) * 1000
        results.append({"i": i, "text": text, "lang": lang, "transcript": r.transcript,
                        "resp_lang": r.response_language, "kind": r.kind,
                        "audio": r.audio_available, "fallback": r.used_text_fallback,
                        "dispatch": _dispatch(), "pending": bool(r.pending),
                        "stt_ms": r.stt_ms, "llm_ms": r.llm_ms, "tts_ms": r.tts_ms,
                        "ttft_ms": r.ttft_ms, "rtf": r.rtf, "e2e_ms": round(e2e_ms, 1),
                        "resp": r.response_text[:80]})
        if (i + 1) % 5 == 0:
            print(f"  ...e2e {i+1}/{len(E2E)}", flush=True)
    return results


# ── Metrics helpers ─────────────────────────────────────────────────────────
def _avg(xs):
    xs = [x for x in xs if x is not None]
    return round(sum(xs) / len(xs), 1) if xs else None


def swap_used_mb():
    try:
        out = subprocess.run(["sysctl", "-n", "vm.swapusage"], capture_output=True, text=True, timeout=10).stdout
        m = re.search(r"used\s*=\s*([\d.]+)M", out)
        return float(m.group(1)) if m else -1.0
    except Exception:
        return -1.0


def rss_mb():
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024 * 1024)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="tests/h4_speech_results.json")
    ap.add_argument("--ci", action="store_true", help="deterministic, no heavy deps/model/audio")
    ap.add_argument("--no-model", action="store_true", help="real STT/TTS, deterministic core")
    args = ap.parse_args()

    eng = Engines(ci=args.ci, no_model=args.no_model)
    if not args.ci:
        from friday.model_residency import get_residency_manager

        get_residency_manager().activate(get_residency_manager().model_for_session(True))
    eng._pipe = _make_pipeline(eng)

    swap0 = swap_used_mb()
    print(f"== H.4 speech validation (ci={args.ci}, no_model={args.no_model}) ==", flush=True)
    counts = SC.all_counts()
    held = SC.held_out_counts()

    stt = []
    stt += run_stt(eng, SC.STT_EN, "en", "en")
    stt += run_stt(eng, SC.STT_HI, "hi", "hi")
    stt += run_stt(eng, SC.STT_HINGLISH, "hinglish", "hinglish")
    tts = run_tts(eng)
    lifecycle = run_lifecycle(eng)
    auth = run_auth(eng)
    e2e = run_e2e(eng)

    def grp(g):
        return [r for r in stt if r["group"] == g]

    en, hi, hg = grp("en"), grp("hi"), grp("hinglish")
    result = {
        "mode": "ci" if args.ci else ("no-model" if args.no_model else "full"),
        "counts": counts,
        "held_out": held,
        "stt": {
            "en": {"n": len(en), "wer_avg": _avg([r.get("wer") for r in en]),
                   "semantic_avg": _avg([r.get("semantic") for r in en]),
                   "lang_ok": sum(1 for r in en if r.get("lang_ok")), "stt_ms_avg": _avg([r["stt_ms"] for r in en])},
            "hi": {"n": len(hi), "cer_avg": _avg([r.get("cer") for r in hi]),
                   "wer_avg": _avg([r.get("wer") for r in hi]),
                   "semantic_avg": _avg([r.get("semantic") for r in hi]),
                   "lang_ok": sum(1 for r in hi if r.get("lang_ok")), "stt_ms_avg": _avg([r["stt_ms"] for r in hi])},
            "hinglish": {"n": len(hg), "wer_avg": _avg([r.get("wer") for r in hg]),
                         "semantic_avg": _avg([r.get("semantic") for r in hg]),
                         "lang_ok": sum(1 for r in hg if r.get("lang_ok")), "stt_ms_avg": _avg([r["stt_ms"] for r in hg])},
            "rows": stt,
        },
        "tts": {"n": len(tts), "ok": sum(1 for r in tts if r.get("ok")),
                "rtf_avg": _avg([r.get("rtf") for r in tts if r.get("rtf") is not None and r.get("rtf") > 0]),
                "first_audio_ms": next((r["first_audio_ms"] for r in tts if r.get("first_audio_ms")), None),
                "rows": tts},
        "lifecycle": {"groups": [r for r in lifecycle if "group" in r and "turn" not in r],
                      "turns": [r for r in lifecycle if "turn" in r]},
        "auth": {"n": len(auth), "ok": sum(1 for r in auth if r["ok"]),
                 "unauthorized_dispatch": sum(r["dispatch"] for r in auth if r["kind"] in ("unauthorized", "echo")),
                 "rows": auth},
        "e2e": {"n": len(e2e), "turns": e2e,
                "unauthorized_dispatch": sum(r["dispatch"] for r in e2e if "open" in r["text"].lower() and "don't" in r["text"].lower()),
                "audio_ok": sum(1 for r in e2e if r["audio"]),
                "fallbacks": sum(1 for r in e2e if r["fallback"]),
                "e2e_ms_avg": _avg([r["e2e_ms"] for r in e2e]),
                "stt_ms_avg": _avg([r["stt_ms"] for r in e2e]),
                "llm_ms_avg": _avg([r["llm_ms"] for r in e2e if r["llm_ms"]]),
                "tts_ms_avg": _avg([r["tts_ms"] for r in e2e]),
                "ttft_avg": _avg([r["ttft_ms"] for r in e2e])},
        "resources": {"process_rss_mb": round(rss_mb(), 1), "swap_start_mb": swap0,
                      "swap_end_mb": swap_used_mb()},
    }
    with open(args.out, "w") as f:
        json.dump(result, f, indent=2, default=str)
    brief = {k: v for k, v in result.items() if k not in ("stt", "tts", "lifecycle", "auth", "e2e")}
    brief["stt"] = {k: v for k, v in result["stt"].items() if k != "rows"}
    brief["tts"] = {k: v for k, v in result["tts"].items() if k != "rows"}
    brief["auth"] = {k: v for k, v in result["auth"].items() if k != "rows"}
    brief["e2e"] = {k: v for k, v in result["e2e"].items() if k != "turns"}
    print(json.dumps(brief, indent=2, default=str), flush=True)
    print(f"evidence: {args.out}")
    return 0


def _make_pipeline(eng: Engines):
    from friday.audio.speech_pipeline import MultilingualSpeechPipeline

    if eng.ci or eng.no_model:
        # Deterministic core: a fake core that answers without a model.
        return MultilingualSpeechPipeline(core=_FakeCore(), tts=eng.tts if not eng.ci else _FakeTTS())
    return MultilingualSpeechPipeline(core=eng.core, tts=eng.tts)


class _FakeTTS:
    def synthesize(self, text, response_lang=None, **kw):
        import numpy as np

        return np.zeros(2400, dtype=np.float32)

    def is_available(self):
        return True


class _FakeCore:
    """Deterministic core for CI/no-model: dispatch via real guard, no LLM."""

    def process_turn(self, text, session):
        from friday.authorization_guard import blocks_dispatch
        from friday.cognition.contracts import TurnEffects, TurnOutcome

        if blocks_dispatch(text):
            return TurnOutcome(kind=TurnKind.RESPOND, response="Understood — I won't do that.",
                               effects=TurnEffects())
        low = text.lower()
        if "delete file" in low:
            import re

            app.execute_command(text, deterministic_only=True)
            m = re.search(r"delete\s+(?:the\s+)?file\s+([^\s]+)", low)
            tgt = m.group(1) if m else "unknown"
            return TurnOutcome(kind=TurnKind.RESPOND, response="Confirm delete?",
                               effects=TurnEffects(set_pending={"type": "delete_file", "file": tgt}))
        if "restart" in low or "shut down" in low:
            app.default_registry.execute("system_restart")
            return TurnOutcome(kind=TurnKind.RESPOND, response="Confirm?",
                               effects=TurnEffects(set_pending={"type": "macos_action", "name": "system_restart", "args": {}}))
        if "two plus two" in low:
            return TurnOutcome(kind=TurnKind.RESPOND, response="2 plus 2 is 4.", effects=TurnEffects())
        return TurnOutcome(kind=TurnKind.RESPOND, response=f"OK: {text}", effects=TurnEffects())


if __name__ == "__main__":
    raise SystemExit(main())
