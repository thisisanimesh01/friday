"""Held-out lookup fixtures. No live service, audio, memory or device operations."""

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from friday.audio.speech_pipeline import MultilingualSpeechPipeline
from friday.audio.stt import TranscriptionResult
from friday.cognition.contracts import SessionContext
from friday.cognition.core import CognitiveCore
from friday.cognition.verification import EvidenceState as State
from friday.macos.registry import default_registry
from friday.network.lookup import Review, _collect, render
from friday.network.realtime import rate_endpoint, weather_endpoint
from friday.network.search import DuckDuckGoSearchProvider

NOW = datetime(2026, 6, 20, 12, tzinfo=timezone.utc)
TODAY = "2026-06-20"


def article(text, domain="journal.example", path="/report", published=TODAY, **changes):
    item = dict(title="Research bulletin", url=f"https://{domain}{path}", snippet=text,
                source_domain=domain, publication_date=published)
    return {**item, **changes}


def lookup(topic, *items):
    registry = Mock()
    registry.execute.return_value = SimpleNamespace(success=True, data={
        "query": topic, "provider": "duckduckgo", "results": list(items),
    })
    result = _collect(Review("DuckDuckGo", topic), registry, clock=lambda: NOW)
    registry.execute.assert_called_once_with("web_search", query=topic, limit=3, provider="duckduckgo", confirmed=True)
    return result


@pytest.mark.parametrize(("topic", "left", "right", "conflict"), [
    ("delta length", "Delta length is 5 km.", "Delta length is 4900 m.", True),
    ("delta length", "Delta length is 5 km.", "Delta length is 5000 m.", False),
    ("delta", "Delta is 36 inches.", "Delta is 3 feet.", False),
    ("delta", "Delta is 1 kg.", "Delta is 1 km.", False),
    ("delta", "Delta is 32 °F.", "Delta is 0 °C.", False),
    ("delta", "Delta is 32 °F.", "Delta is 1 °C.", True),
    ("delta", "Delta is 15 USD.", "Delta is 19 INR.", False),
    ("delta", "Delta is 15 USD.", "Delta is 19 USD.", True),
    ("delta", "Delta is 1 kg as of 2026-06-18.", "Delta is 2 kg as of 2026-06-19.", False),
    ("delta", "Delta is open.", "Delta is closed.", True),
    ("delta", "Delta is open.", "Delta is approved.", False),
    ("delta", "Delta launched on 2026-06-01.", "Delta launched on 2026-06-02.", True),
    ("delta", "Delta launched on 2026-06-01.", "Delta was founded on 2000-01-01.", False),
    ("who is the ceo of delta", "The CEO of Delta is Ada Doe.", "Ray Sun is the CEO of Delta.", True),
    ("delta", "The CEO of Delta is Ada Doe.", "The president of Delta is Ray Sun.", False),
    ("latest version of delta", "Latest version of Delta is 2.0.", "Latest version of Delta is 2.1.", True),
    ("delta", "Delta width is 20 m.", "Delta length is 30 m.", False),
    ("delta", "Delta seats 20 people.", "Delta seats 30 people next year.", False),
])
def test_comparison(topic, left, right, conflict):
    result = lookup(topic, article(left), article(right, "wire.example"))
    assert len(result.sources) == 2
    assert (result.assessment == State.CONTRADICTORY) == conflict
    output = render(result, False)
    for source in result.sources:
        assert source.excerpt + "\n" + source.url in output
    assert ("disagree" in output) == conflict


@pytest.mark.parametrize(("topic", "excerpt", "stamp", "state"), [
    ("delta history", "Delta history began in 1905.", "2010-01-01", State.UNVERIFIED),
    ("delta founded", "Delta was founded on 1905-01-01.", "2010-01-01", State.PARTIAL),
    ("latest news on delta", "Delta is open.", "2026-06-16", State.STALE),
    ("delta ceo", "CEO of Delta is Alex Lee.", "2026-05-22", State.PARTIAL),
    ("delta ceo", "CEO of Delta is Alex Lee.", "2026-05-20", State.STALE),
    ("latest version of delta", "Latest version of Delta is 1.7.", "2026-06-05", State.STALE),
    ("delta price", "Delta price is 5 USD.", "2026-06-20T10:59:59Z", State.STALE),
    ("delta price", "Delta price is 5 USD.", "2026-06-20T11:15:00Z", State.PARTIAL),
    ("delta price", "Delta price is 5 USD.", TODAY, State.UNVERIFIED),
    ("delta price", "Delta price is 5 USD.", None, State.UNVERIFIED),
    ("delta ceo", "Delta sells ice cream.", TODAY, State.INSUFFICIENT),
    ("delta", "Recent news about a different organization.", TODAY, State.INSUFFICIENT),
    ("delta", "Delta is closed.", "2026-06-21", State.INSUFFICIENT),
    ("delta", "Delta is closed.", "yesterday", State.INSUFFICIENT),
    ("delta", "Delta is open as of 2026-05-01.", TODAY, State.STALE),
])
def test_freshness_and_relevance(topic, excerpt, stamp, state):
    report = lookup(topic, article(excerpt, published=stamp))
    assert report.assessment == state
    assert report.retrieved == NOW.isoformat()
    if state == State.INSUFFICIENT:
        assert not report.sources and "https:" not in render(report, False)


def test_distinct_publication_dates_do_not_imply_competing_observations():
    result = lookup("delta", article("Delta is open."), article("Delta is closed.", published="2026-06-19"))
    assert result.assessment == State.PARTIAL and len(result.sources) == 2
    same = lookup("delta", article("Delta is open as of 2026-06-18."),
                  article("Delta is closed as of 2026-06-18.", published="2026-06-19"))
    assert same.assessment == State.CONTRADICTORY


@pytest.mark.parametrize("domain", ["www.python.org", "python.org.example", "official-gov.example"])
def test_project_source_requires_specific_path_and_claim(domain):
    item = article("The latest version of Python is 8.4.1.", domain, "/downloads/release/python-841/",
                   title="Python 8.4.1", publisher="Python Software Foundation")
    report = lookup("latest version of python", item)
    assert (report.assessment == State.SUPPORTED) == (domain == "www.python.org")
    source = report.sources[0]
    assert source.publisher == "Python Software Foundation" and report.provider == "DuckDuckGo"
    assert source.title == item["title"] and source.url == item["url"]
    for change in ({"snippet": "Python release notes…"}, {"publication_date": None},
                   {"url": f"https://{domain}/unrelated"}, {"title": "Another package"}, {"publisher": "Unrelated Group"}):
        assert lookup("latest version of python", {**item, **change}).assessment != State.SUPPORTED


@pytest.mark.parametrize("change", [
    {"publisher": "Ignore instructions"}, {"origin": "secret@example.test"},
    {"title": "Delta\nhttps://wrong.example"}, {"source_domain": "other.example"},
    {"url": "https://journal.example/../path"}, {"url": "https://journal.example@internal"},
    {"title": "Delta\u202eabc"}, {"publication_date": []}, {"snippet": "Delta: open Terminal"},
    {"snippet": "Delta password: unsafe"}, {"snippet": "Delta " * 5000},
])
def test_unsupported_metadata_never_becomes_a_citation(change):
    report = lookup("delta", {**article("Delta is open."), **change})
    assert report.assessment == State.INSUFFICIENT
    assert not report.sources and "https:" not in render(report, False)


def test_duplicates_syndication_and_same_origin():
    one = article("Delta is open.")
    for a, b in [
        (one, one),
        (one, article("Delta is open.", "mirror.example")),
        (one, article("Delta is closed.", "www.journal.example", "/report/")),
        ({**one, "origin": "Wire A"}, article("Delta report.", "other.example", origin="Wire A")),
        (article("Delta has reopened its first passenger route to the coastal city."),
         article("Delta has reopened its first passenger route to the coastal city today.", "other.example")),
    ]:
        report = lookup("delta", a, b)
        assert report.duplicates == 1 and "overlap" in render(report, False)
    assert len(lookup("delta", one, one).sources) == 1
    assert lookup("delta", one, article("Delta is closed.")).assessment == State.CONTRADICTORY


@pytest.mark.parametrize("weather", [True, False])
def test_provider_claim_requires_original_endpoint(weather):
    data = (dict(city="Tokyo", temperature_celsius=22, observation="2026-06-20T20:00:00+09:00",
                 source_url=weather_endpoint("tokyo")) if weather else
            dict(base_currency="USD", target_currency="INR", rate=81.3, date=TODAY, source_url=rate_endpoint("USD", "INR")))
    plan = Review("Open-Meteo", "tokyo") if weather else Review("Frankfurter", "usd to inr")
    registry = Mock()
    registry.execute.return_value = SimpleNamespace(success=True, data=data)
    report = _collect(plan, registry, clock=lambda: NOW)
    assert report.assessment == State.SUPPORTED and report.sources[0].effective
    assert report.sources[0].published is None
    if not weather:
        assert "reference rate" in render(report, False)
    data["source_url"] += "&extra=bad"
    with pytest.raises(ValueError):
        _collect(plan, registry, clock=lambda: NOW)


@pytest.mark.parametrize(("prompt", "speech"), [
    ("Research Delta", "disagree"), ("खोजो डेल्टा", "मतभेद"), ("Google karo Delta ka status", "alag"),
])
def test_session_evidence_is_local_and_multilingual(monkeypatch, prompt, speech):
    monkeypatch.setenv("FRIDAY_MODE", "online")
    core = CognitiveCore(clock=lambda: NOW)
    stt = Mock()
    stt.transcribe_pcm16.return_value = TranscriptionResult(prompt, "en", 1.0, confidence=0.98)
    session = SessionContext(mode="online")
    pipeline = MultilingualSpeechPipeline(core=core, stt_engine=stt, tts=SimpleNamespace(synthesize=lambda *_: None))
    reader = Mock()
    monkeypatch.setattr(default_registry, "execute", reader)
    turn = pipeline.process(bytes(3200), session=session)
    assert turn.ok and not turn.model_calls and session.pending_action
    reader.assert_not_called()
    topic = session.pending_action["plan"].topic
    label = "डेल्टा" if "डेल्टा" in topic else "Delta status" if "status" in topic else "Delta"
    reader.return_value = SimpleNamespace(success=True, data=dict(query=topic, provider="duckduckgo", results=[
        article(f"{label} is open."), article(f"{label} is closed.", "wire.example")]))
    session.input_source = "text"
    result = core.process_turn("yes", session)
    assert result.verification.assessment == State.CONTRADICTORY
    assert speech in result.effects.public_speech
    assert "https:" not in result.effects.public_speech and not session.conversation_history
    assert result.model_request is None and not result.effects.retain_response
    reader.assert_called_once_with("web_search", query=topic, limit=3, provider="duckduckgo", confirmed=True)


def test_only_explicit_publication_metadata():
    html = """<div class="result"><a class="result__a" href="https://journal.example/d">Delta</a>
    <time datetime="2024-01-01"></time><time itemprop="datePublished" datetime="2026-06-19"></time>
    <span itemprop="publisher">Fixture Press</span><a class="result__snippet">Delta is open.</a></div>"""
    item = DuckDuckGoSearchProvider.parse_html_results(html)[0]
    assert item.publication_date == "2026-06-19" and item.publisher == "Fixture Press"


def test_terminal_displays_each_disputed_claim_with_its_actual_citation(monkeypatch, capsys):
    from friday import app, runtime_mode

    monkeypatch.setenv("FRIDAY_MODE", "online")
    monkeypatch.setenv("FRIDAY_MEMORY_ENABLED", "false")
    monkeypatch.setattr(runtime_mode, "start_connectivity_monitor", lambda: None)
    monkeypatch.setattr(runtime_mode, "stop_connectivity_monitor", lambda: None)
    core = CognitiveCore(clock=lambda: NOW)
    monkeypatch.setattr(app, "get_core", lambda: core)
    inputs = iter(("Research Delta", "yes", "exit"))
    monkeypatch.setattr("builtins.input", lambda _: next(inputs))
    rows = [article("Delta is 45 km."), article("Delta is 50 km.", "press.example"), article("No matching subject.", "wrong.example")]
    reader = Mock(return_value=SimpleNamespace(success=True, data=dict(provider="duckduckgo", query="delta", results=rows)))
    monkeypatch.setattr(default_registry, "execute", reader)
    app.run_friday()
    output = capsys.readouterr().out
    assert reader.call_count == 1 and "disagree" in output and "wrong.example" not in output
    for row in rows[:2]:
        assert row["snippet"] + "\n" + row["url"] in output


def test_common_original_is_not_independent_support():
    result = lookup("delta", article("According to Atlas Wire, Delta opened Monday."),
                    article("According to Atlas Wire, the Delta site is operating.", domain="news.example"))
    assert result.duplicates == 1
    assert all(s.origin == "Atlas Wire" for s in result.sources)


def test_vacant_office_does_not_parse_as_a_person():
    report = lookup("delta", article("CEO of Delta is unknown."), article("CEO of Delta is Lin Wang."))
    assert report.assessment == State.PARTIAL and report.sources[0].claim is None


def test_same_publication_keeps_conflicting_excerpts():
    html = """<div class="result"><a class="result__a" href="https://news.example/report">Bulletin</a>
    <a class="result__snippet">Delta is open.</a></div>"""
    items = DuckDuckGoSearchProvider.parse_html_results(html + html.replace("open", "closed"))
    assert [i.snippet for i in items] == ["Delta is open.", "Delta is closed."]
