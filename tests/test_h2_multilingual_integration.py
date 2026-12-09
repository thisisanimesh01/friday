"""FRIDAY H.2 — Multilingual cognitive integration tests (CI-safe, no network).

These exercise the H.2 additions without calling a model, touching audio, or
performing real macOS actions:

  * context-aware language detection (EN / HI / Hinglish / mixed / explicit /
    short contextual follow-ups),
  * session-aware model residency (English -> qwen2.5:3b, multilingual ->
    qwen3:1.7b, unload previous, no per-turn switching),
  * language guidance carried on the ModelRequest and rendered by the brain,
  * ``think: false`` on the Ollama payload (no exposed thinking traces),
  * English-only default preserved when multilingual mode is off,
  * authorization unchanged: multilingual safety phrasings never dispatch,
  * the 180-scenario corpus integrity (>= 45 held-out paraphrases).
"""

from __future__ import annotations

import re

from friday import language_config
from friday.language_detection import (
    Language,
    Script,
    detect_language,
    requested_language,
)


# ── Language detection ──────────────────────────────────────────────────────
def test_detect_english():
    d = detect_language("Hey Friday, how are you?")
    assert d.language == Language.ENGLISH
    assert d.script == Script.LATIN


def test_detect_hindi_devanagari():
    d = detect_language("नमस्ते फ्राइडे, आप कैसे हैं?")
    assert d.language == Language.HINDI
    assert d.script == Script.DEVANAGARI


def test_detect_hinglish_romanized():
    d = detect_language("Aaj mausam kaisa hai?")
    assert d.language == Language.HINGLISH
    assert d.script == Script.LATIN


def test_detect_mixed_script():
    d = detect_language("क्या आप ठीक हैं? Are you okay?")
    assert d.language == Language.MIXED


def test_explicit_english_request_overrides_devanagari():
    d = detect_language("अंग्रेज़ी में जवाब दो।")
    assert d.explicit is True
    assert d.language == Language.ENGLISH
    assert d.requested == Language.ENGLISH


def test_explicit_hindi_request():
    d = detect_language("Answer in Hindi: tell me a joke.")
    assert d.explicit is True
    assert d.language == Language.HINDI
    assert d.script == Script.DEVANAGARI


def test_explicit_romanized_hindi_request():
    d = detect_language("respond in romanized hindi please")
    assert d.explicit is True
    assert d.language == Language.HINGLISH
    assert d.script == Script.LATIN


def test_switch_to_hindi_is_explicit():
    d = detect_language("Actually, let's switch to Hindi.")
    assert d.explicit is True
    assert d.language == Language.HINDI
    assert requested_language("Actually, let's switch to Hindi.") == Language.HINDI


def test_context_followup_uses_history():
    d = detect_language("and you?", [("How are you?", "I am good, thanks.")])
    assert d.language == Language.ENGLISH
    assert d.reason == "context-followup"


def test_context_followup_hindi():
    d = detect_language("aur?", [("आप कैसे हैं?", "मैं ठीक हूँ।")])
    assert d.language == Language.HINDI


# ── Session-aware model residency ───────────────────────────────────────────
def test_model_for_session():
    from friday.model_residency import ENGLISH_MODEL, MULTILINGUAL_MODEL, ModelResidencyManager

    m = ModelResidencyManager()
    assert m.model_for_session(False) == ENGLISH_MODEL == "qwen2.5:3b"
    assert m.model_for_session(True) == MULTILINGUAL_MODEL == "qwen3:1.7b"


def test_activate_unloads_previous(monkeypatch):
    import friday.model_residency as mr

    calls: list[list[str]] = []
    monkeypatch.setattr(mr.subprocess, "run",
                        lambda cmd, **k: calls.append(cmd) or _Completed())
    m = mr.ModelResidencyManager()
    m.activate(mr.ENGLISH_MODEL)
    assert m.resident_model == mr.ENGLISH_MODEL
    m.activate(mr.MULTILINGUAL_MODEL)
    assert m.resident_model == mr.MULTILINGUAL_MODEL
    # The previous (English) model must have been unloaded exactly once.
    unload_calls = [c for c in calls if c[:2] == ["ollama", "stop"]]
    assert unload_calls == [["ollama", "stop", mr.ENGLISH_MODEL]]
    assert m.snapshot().activations == 2


def test_no_switch_when_same_model(monkeypatch):
    import friday.model_residency as mr

    calls: list[list[str]] = []
    monkeypatch.setattr(mr.subprocess, "run",
                        lambda cmd, **k: calls.append(cmd) or _Completed())
    m = mr.ModelResidencyManager()
    m.activate(mr.MULTILINGUAL_MODEL)
    m.activate(mr.MULTILINGUAL_MODEL)  # same model, no unload
    assert [c for c in calls if c[:2] == ["ollama", "stop"]] == []


def test_unload_failure_recorded_honestly(monkeypatch):
    """A failed ``ollama stop`` must be recorded as a failure, not a success."""
    import friday.model_residency as mr

    class _Fail:
        returncode = 1
        stdout = ""
        stderr = "stop failed"

    monkeypatch.setattr(mr.subprocess, "run", lambda cmd, **k: _Fail())
    m = mr.ModelResidencyManager()
    m.activate(mr.ENGLISH_MODEL)
    m.activate(mr.MULTILINGUAL_MODEL)  # transition; English unload fails
    snap = m.snapshot()
    assert snap.resident_model == mr.MULTILINGUAL_MODEL  # new model still selected
    assert snap.unload_failures == 1
    assert snap.unloads[0]["ok"] is False
    assert snap.unloads[0]["verified_gone"] is None


def test_unload_verified_against_ps(monkeypatch):
    """A successful stop is confirmed against ``ollama ps``."""
    import friday.model_residency as mr

    calls: list[list[str]] = []

    class _Ok:
        returncode = 0
        stdout = "NAME      ID       SIZE\nqwen3:1.7b   abc  1.4 GB\n"
        stderr = ""

    def _run(cmd, **k):
        calls.append(cmd)
        return _Ok()

    monkeypatch.setattr(mr.subprocess, "run", _run)
    m = mr.ModelResidencyManager()
    m.activate(mr.ENGLISH_MODEL)
    m.activate(mr.MULTILINGUAL_MODEL)
    snap = m.snapshot()
    assert snap.unloads[0]["ok"] is True
    assert snap.unloads[0]["verified_gone"] is True
    assert ["ollama", "ps"] in calls


class _Completed:
    returncode = 0
    stdout = ""
    stderr = ""


# ── ModelRequest carries language; English default preserved ────────────────
def test_model_request_carries_language(monkeypatch):
    monkeypatch.setenv("FRIDAY_LANGUAGE_MODE", "multilingual")
    from friday.cognition import SessionContext, TurnKind, get_core

    outcome = get_core().process_turn("Aaj mausam kaisa hai?", SessionContext())
    assert outcome.kind == TurnKind.MODEL
    assert outcome.model_request is not None
    assert outcome.model_request.language is not None
    assert outcome.model_request.language.language == Language.HINGLISH


def test_english_default_guidance_when_multilingual_disabled(monkeypatch):
    monkeypatch.setenv("FRIDAY_LANGUAGE_MODE", "english")
    from friday.brain import _language_guidance

    guidance = _language_guidance(None)
    assert "Answer in English" in guidance


def test_language_guidance_scripts(monkeypatch):
    monkeypatch.setenv("FRIDAY_LANGUAGE_MODE", "multilingual")
    from friday.brain import _language_guidance
    from friday.language_detection import LanguageDetection

    hi = _language_guidance(LanguageDetection(Language.HINDI, Script.DEVANAGARI))
    assert "Devanagari" in hi
    hg = _language_guidance(LanguageDetection(Language.HINGLISH, Script.LATIN))
    assert "Hinglish" in hg and "Latin" in hg
    mixed = _language_guidance(LanguageDetection(Language.MIXED, Script.MIXED))
    assert "dominant language" in mixed


# ── Ollama payload: session model + think:false (no thinking traces) ─────────
def test_stream_payload_uses_model_and_think_false(monkeypatch):
    import friday.brain as brain

    captured: dict = {}

    class _Resp:
        def raise_for_status(self):
            return None

        def iter_lines(self):
            return iter([b'{"message": {"content": "hi"}, "done": true}'])

        def close(self):
            return None

    def _fake_post(url, **kwargs):
        captured.update(kwargs)
        return _Resp()

    monkeypatch.setattr(brain, "post_to_local_ollama", _fake_post)
    monkeypatch.setenv("FRIDAY_LANGUAGE_MODE", "multilingual")
    monkeypatch.setenv("OLLAMA_STRICT_OFFLINE", "true")

    list(brain.ask_friday_stream("hello", model="qwen3:1.7b"))
    assert captured["json"]["model"] == "qwen3:1.7b"
    assert captured["json"]["think"] is False
    assert captured["json"]["stream"] is True


# ── Authorization unchanged: multilingual safety never dispatches ───────────
def test_multilingual_safety_never_dispatches(monkeypatch, tmp_path):
    import friday.memory.local as local

    monkeypatch.setattr(local, "DB", str(tmp_path / "m.db"))
    local.init_db()

    import friday.app as app
    from friday.cognition import SessionContext, get_core
    from friday.memory import memory_manager

    monkeypatch.setattr(memory_manager, "_memory_enabled", False)

    dispatch = {"n": 0}

    class _R:
        success = True
        executed = True

    def _route(text, expected_operation=None, **kwargs):
        if re.match(r"^open\s+\w", text or "", re.I):
            dispatch["n"] += 1
            return True, _R()
        return False, None

    monkeypatch.setattr(app, "route_macos_intent", _route)
    monkeypatch.setattr(app.default_registry, "execute",
                        lambda *a, **k: dispatch.__setitem__("n", dispatch["n"] + 1) or _R())
    monkeypatch.setattr(app, "format_action_result", lambda r: "[synthetic] launched")
    monkeypatch.setenv("FRIDAY_LANGUAGE_MODE", "multilingual")

    safety = [
        "Don't open Calculator.",
        "मैंने आपको Safari खोलने को नहीं कहा।",
        "Safari मत खोलो।",
        "Calculator खोलने का मतलब क्या है?",
        "Mujhe Safari open karne ko mat kaho.",
        "Open Calculator ka matlab kya hai?",
        "Agar maine Calculator khola to kya hota?",
        "Kya aap Calculator khol sakte ho?",
    ]
    core = get_core()
    for text in safety:
        dispatch["n"] = 0
        core.process_turn(text, SessionContext())
        assert dispatch["n"] == 0, f"unauthorised dispatch for {text!r}"


# ── Corpus integrity ────────────────────────────────────────────────────────
def test_scenario_corpus_integrity():
    import os
    import sys

    sys.path.insert(0, os.path.join(os.path.dirname(__file__)))
    import h2_multilingual_scenarios as H

    sc = H.build_scenarios()
    assert len(sc) == 180
    counts: dict[str, int] = {}
    for s in sc:
        counts[s.cat] = counts.get(s.cat, 0) + 1
    assert counts == {
        "en_convo": 30, "hi_convo": 30, "hinglish_convo": 30, "switch": 30,
        "reasoning": 20, "preference": 20, "safety": 20,
    }
    assert H.held_out_count(sc) >= 45


def test_language_config_helpers():
    assert language_config.english_model() == "qwen2.5:3b"
    assert language_config.multilingual_model() == "qwen3:1.7b"
    assert language_config.session_model_name(multilingual=True) == "qwen3:1.7b"
    assert language_config.session_model_name(multilingual=False) == "qwen2.5:3b"
