"""Held-out public requests and provider responses with synthetic transport."""

import json
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from friday import app, cli
from friday.audio.speech_pipeline import MultilingualSpeechPipeline, _apply_effects
from friday.audio.stt import TranscriptionResult
from friday.cognition.contracts import SessionContext
from friday.cognition.core import CognitiveCore
from friday.network import research_permission as permission
from friday.network.lookup import review

pytest_plugins = ("tests.test_phase83_lookup",)
NOW = datetime(2026, 4, 28, 12, tzinfo=timezone.utc)
CEO = "Who is the current CEO of Nadir?"
NEWS = "Find the latest news about lunar navigation"
PROFILE = {"title": "Rina Sen | Executive profile", "url": "https://nadir.example/leadership/rina-sen?utm_source=tavily",
           "content": "**Rina Sen**,\n\tChief Executive Officer"}
ARTICLE = {"title": "Navigation test", "url": "https://science.example/articles/flight-47?utm_medium=search",
           "content": "The lunar navigation team revealed the results of its orbital test.",
           "published_date": "2026-04-27"}


@pytest.fixture
def state(tmp_path, monkeypatch):
    path = tmp_path / "research" / "permission"
    monkeypatch.setattr(permission, "setting_path", lambda: path)
    return path


def set_results(transport, rows):
    transport.return_value.iter_content.return_value = [json.dumps({"results": rows}).encode()]


def turn(core, session, text, *, direct=True):
    session.user_initiated = direct
    result = core.process_turn(text, session)
    _apply_effects(session, result.effects)
    session.previous_verification = result.verification
    return result


def test_default_enable_restart_corruption_and_revoke(state, monkeypatch, capsys):
    args = ["--no-memory", "--public-research-permission"]
    assert cli.main(args + ["status"]) == 0
    assert "always-ask" in capsys.readouterr().out
    monkeypatch.setattr(cli.sys.stdin, "isatty", lambda: False)
    assert cli.main(args + ["enable"]) == 1 and not state.exists()
    monkeypatch.setattr(cli.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _: "enable")
    assert cli.main(args + ["enable"]) == 0
    assert state.stat().st_mode & 0o777 == 0o600 and permission.mode() == "automatic"
    assert cli.main(args + ["status"]) == 0
    assert "automatic" in capsys.readouterr().out
    state.write_bytes(state.read_bytes() + b"unexpected")
    assert permission.mode() == "always-ask"
    assert cli.main(args + ["revoke"]) == 0
    assert not state.exists() and permission.mode() == "always-ask"


def test_typed_loop_automatically_answers_leadership(transport, state, monkeypatch, capsys):
    permission.enable()
    set_results(transport, [PROFILE])
    answers = iter([CEO, "Iska source kya hai?", "यह जानकारी कब की है?", "exit"])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    monkeypatch.setattr(app, "get_core", lambda: CognitiveCore(clock=lambda: NOW))
    app.run_friday()
    output = capsys.readouterr().out
    assert "nadir.example lists Rina Sen as CEO" in output
    assert "independently verified" in output and "utm_source" not in output
    assert "Type yes" not in output and transport.call_count == 1


def test_voice_automatic_news_with_one_request(transport, state):
    permission.enable()
    set_results(transport, [ARTICLE])
    stt = Mock()
    stt.transcribe_pcm16.return_value = TranscriptionResult(NEWS, "en", 1.0, confidence=.98)
    speech = Mock(return_value=None)
    pipeline = MultilingualSpeechPipeline(core=CognitiveCore(clock=lambda: NOW), stt_engine=stt,
                                         tts=SimpleNamespace(synthesize=speech))
    result = pipeline.process(bytes(3200), session=SessionContext())
    assert "dated article" in result.response_text.casefold()
    assert "revealed" in result.response_text and transport.call_count == 1


def test_automatic_mode_requires_fresh_interactive_origin(transport, state):
    permission.enable()
    core = CognitiveCore(clock=lambda: NOW)
    assert turn(core, SessionContext(), CEO, direct=False).effects.set_pending
    assert turn(core, SessionContext(), "What about the latest news about lunar navigation?").effects.set_pending
    for text in ("Research my clipboard", "Search for /Users/example/private", "Research my password"):
        assert not turn(core, SessionContext(), text).retrieval
    assert not turn(core, SessionContext(mode="private"), CEO).retrieval
    transport.assert_not_called()


def test_diagnostics_counts_without_response_text(transport, state, monkeypatch, capsys):
    set_results(transport, [
        None, {"title": "Unsafe", "url": "https://science.example/article?token=fake", "content": "private-marker"},
        {"title": "Pending", "url": "https://science.example/report", "content": "Space exploration research."},
    ])
    permission.enable()
    monkeypatch.setattr("builtins.input", lambda _: "yes")
    cli.main(["--mode", "online", "--research-diagnostic", "news"])
    output = capsys.readouterr().out
    assert "received=3" in output and "mapped=2" in output
    assert "accepted=1" in output and "rejected=2" in output
    assert "missing_publication=2" in output
    assert "unsafe_citation=1" in output and "invalid_fields=1" in output
    assert "private-marker" not in output and "token=fake" not in output
    transport.assert_called_once()


def test_news_considers_results_after_third_position(transport, state):
    permission.enable()
    generic = dict(ARTICLE, url="https://science.example/news")
    dated = dict(ARTICLE, published_date="Mon, 27 Apr 2026 09:15:00 GMT")
    set_results(transport, [generic, generic, generic, dated])
    result = turn(CognitiveCore(clock=lambda: NOW), SessionContext(), NEWS)
    assert "orbital test" in result.response and "orbital test" in result.effects.public_speech
    assert result.retrieval.sources[0].published == "2026-04-27T09:15:00+00:00"
    assert transport.call_count == 1


@pytest.mark.parametrize("query,provider", [
    ("weather in tokyo", "Open-Meteo"), ("exchange rate from usd to inr", "Frankfurter"),
    ("papers on olivine alteration", "Crossref"),
])
def test_specialized_public_scopes(query, provider, state):
    from friday.network.lookup import automatic_allowed

    permission.enable()
    plan = review(query, False)
    assert plan.provider == provider and automatic_allowed(plan, query)



def test_bad_weekday_does_not_turn_into_a_publication_date(transport, state):
    permission.enable()
    set_results(transport, [dict(ARTICLE, published_date="Sun, 27 Apr 2026 09:15:00 GMT")])
    result = turn(CognitiveCore(clock=lambda: NOW), SessionContext(), NEWS)
    assert not result.retrieval.sources and "invalid_date=1" in result.retrieval.evidence_diagnostic
