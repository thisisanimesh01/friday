"""Held-out API routing, evidence and browser cases with mocked I/O."""

import json
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from friday import commands
from friday.audio.speech_pipeline import MultilingualSpeechPipeline
from friday.audio.stt import TranscriptionResult
from friday.cognition.contracts import SessionContext
from friday.cognition.core import CognitiveCore
from friday.cognition.verification import public_request
from friday.network import research_permission
from friday.network.lookup import review

pytest_plugins = ("tests.test_phase83_lookup",)
NOW = datetime(2026, 11, 10, 4, 30, tzinfo=timezone.utc)


@pytest.mark.parametrize(("text", "topic"), [
    ("Latest AI news", "latest news about ai"),
    ("Space exploration ki latest news batao", "latest news about space exploration"),
    ("आज की टेक्नोलॉजी न्यूज़ बताओ।", "latest news about technology"),
    ("Tell me today's news", None),
])
def test_localized_news_topics(text, topic):
    assert public_request(text) == topic


@pytest.mark.parametrize(("text", "provider"), [
    ("Who is the current CEO of Beacon?", "Tavily"),
    ("Weather forecast in Chennai", "Open-Meteo"),
    ("Humidity in Chennai", "Open-Meteo"),
    ("Humidity in my location", None),
    ("Find papers on fission tracks", "Crossref"),
    ("Exchange rate from CAD to JPY", "Frankfurter"),
    ("Calculate 27 times 9", None),
    ("Open YouTube", None),
    ("Play River Theme on YouTube", None),
    ("How does a lens focus light?", None),
])
def test_provider_selection(text, provider):
    topic = public_request(text)
    plan = review(topic, False) if topic else None
    assert (plan.provider if plan else None) == provider


def run(transport, monkeypatch, prompt, payload):
    monkeypatch.setattr(research_permission, "mode", lambda: research_permission.AUTOMATIC)
    transport.return_value.iter_content.return_value = [json.dumps(payload).encode()]
    return CognitiveCore(clock=lambda: NOW).process_turn(prompt, SessionContext(user_initiated=True))


@pytest.mark.parametrize(("topic", "payload", "expected", "parameter"), [
    ("weather forecast in Chennai", {
        "daily": {"time": ["2026-11-10"], "temperature_2m_min": [19],
                  "temperature_2m_max": [28], "precipitation_probability_max": [20]},
        "daily_units": {"temperature_2m_min": "°C", "temperature_2m_max": "°C",
                        "precipitation_probability_max": "%"},
    }, "Forecast for 2026-11-10", "forecast_days=1"),
    ("humidity in Chennai", {
        "current": {"time": "2026-11-10T09:55", "relative_humidity_2m": 76},
        "current_units": {"relative_humidity_2m": "%"},
    }, "Current relative humidity 76%", "current=relative_humidity_2m"),
])
def test_structured_weather(transport, monkeypatch, topic, payload, expected, parameter):
    result = run(transport, monkeypatch, topic, dict(payload, timezone="Asia/Kolkata"))
    assert expected in result.response and expected in result.effects.public_speech
    assert result.model_request is None
    transport.assert_called_once()
    wire = transport.call_args.kwargs
    assert wire["url"].startswith("https://api.open-meteo.com/v1/forecast?")
    assert parameter in wire["url"] and wire["timeout"] == 3 and not wire["allow_redirects"]
    assert "Authorization" not in wire["headers"]


def test_bad_humidity_cannot_trigger_fallback(transport, monkeypatch):
    result = run(transport, monkeypatch, "Humidity in Chennai", {
        "timezone": "Asia/Kolkata", "current": {"time": "2026-11-10T10:00", "relative_humidity_2m": 103},
        "current_units": {"relative_humidity_2m": "%"},
    })
    assert not result.retrieval.sources and "103" not in result.response
    transport.assert_called_once()


def test_dated_article_uses_headline_context(transport, monkeypatch):
    article = {"title": "Space exploration mission update", "url": "https://journal.example/reports/flight",
               "content": "A space instrument returned its first images of the target.",
               "published_date": "Mon, 09 Nov 2026 07:00:00 GMT"}
    result = run(transport, monkeypatch, "Space exploration ki latest news batao",
                 {"results": [dict(article, url="https://journal.example/news"), article]})
    assert "first images" in result.response and "non_article=1" in result.retrieval.evidence_diagnostic
    assert result.retrieval.sources[0].url.endswith("/reports/flight")
    transport.assert_called_once()


@pytest.mark.parametrize("name", ["youtube", "leetcode", "github", "https://science.example"])
def test_browser_status_follows_adapter_receipt(name, monkeypatch):
    open_tab = Mock(side_effect=[False, True])
    monkeypatch.setattr(commands, "open_in_preferred_browser", open_tab)
    assert "could not open" in commands.open_website(name)
    assert "Opening" in commands.open_website(name)
    assert open_tab.call_count == 2



def test_mock_voice_forecast_uses_structured_provider(transport, monkeypatch):
    monkeypatch.setattr(research_permission, "mode", lambda: research_permission.AUTOMATIC)
    transport.return_value.iter_content.return_value = [json.dumps({
        "timezone": "Asia/Kolkata",
        "daily": {"time": ["2026-11-10"], "temperature_2m_min": [19],
                  "temperature_2m_max": [28], "precipitation_probability_max": [20]},
        "daily_units": {"temperature_2m_min": "°C", "temperature_2m_max": "°C",
                        "precipitation_probability_max": "%"},
    }).encode()]
    stt = Mock()
    stt.transcribe_pcm16.return_value = TranscriptionResult("Show me the forecast for Chennai", "en", 1, confidence=.98)
    speech = Mock(return_value=None)
    pipe = MultilingualSpeechPipeline(core=CognitiveCore(clock=lambda: NOW), stt_engine=stt,
                                      tts=SimpleNamespace(synthesize=speech))
    outcome = pipe.process(bytes(3200), session=SessionContext())
    assert outcome.ok and outcome.model_calls == 0 and "Forecast for 2026-11-10" in outcome.response_text
    assert "https:" not in speech.call_args.args[0]
    transport.assert_called_once()



def test_first_party_role_profile_qualifies_with_dashed_title(transport, monkeypatch):
    outcome = run(transport, monkeypatch, "Who is the current CEO of Beacon?", {"results": [{
        "title": "Ana Vale - Beacon Press",
        "url": "https://news.beacon.example/profiles/exec/ana-vale",
        "content": "Ana Vale is the Chief Executive Officer of Beacon.",
    }]})
    assert "lists Ana Vale as CEO" in outcome.response
    assert "Undated listing" in outcome.response and "independently verified" in outcome.response
    transport.assert_called_once()
