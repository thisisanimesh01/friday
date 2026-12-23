"""Production entry points with disposable storage and simulated transports."""

import json
import runpy
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from friday import app, brain, runtime_mode
from friday.audio import tts
from friday.audio.engines import neural
from friday.cognition import SessionContext, get_core
from friday.cognition.verification import public_request
from friday.memory import local, memory_manager
from friday.network import lookup, newsdata
from friday.network.realtime import rate_endpoint
from friday.privacy import (
    authorize_cloud_operation,
    authorize_provider,
    reset_provider_authorization,
    verify_zero_cost_eligibility,
)


# Authorize providers for test use (providers are disabled by default per F132).
# Full dispatch eligibility additionally requires per-operation authorization and
# verified zero-cost eligibility; both are established synthetically here, with no
# live request and no assumption that an API key implies billing approval.
# Re-established before every test (conftest resets the global registry between
# tests to prevent cross-test leakage).
@pytest.fixture(autouse=True)
def _authorize_test_providers():
    reset_provider_authorization()
    authorize_provider("gemini")
    authorize_provider("deepseek")
    authorize_cloud_operation("gemini", "inference")
    authorize_cloud_operation("deepseek", "inference")
    verify_zero_cost_eligibility("gemini")
    verify_zero_cost_eligibility("deepseek")


@pytest.fixture
def cli(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(local, "DB", str(tmp_path / "synthetic.db"))
    local.init_db()
    monkeypatch.setattr(memory_manager, "_memory_enabled", True)
    monkeypatch.setattr(memory_manager, "_private_session", False)
    monkeypatch.setattr(app, "store_memory", lambda *_: None)
    monkeypatch.setattr(app, "load_plugins", lambda: None)
    monkeypatch.setattr(app, "startup_connectivity_assessment", lambda: app.ConnectivityStatus.AVAILABLE)
    monkeypatch.setattr(runtime_mode, "start_connectivity_monitor", lambda: None)
    monkeypatch.setattr(runtime_mode, "stop_connectivity_monitor", lambda: None)
    monkeypatch.setattr(runtime_mode, "get_connectivity_status", lambda: "connected")
    monkeypatch.setattr("friday.model_residency.get_residency_manager", lambda: SimpleNamespace(
        model_for_session=lambda _: "synthetic", activate=lambda _: None,
    ))
    for key, value in {
        "FRIDAY_MEMORY_ENABLED": "true", "FRIDAY_MODE": "online", "FRIDAY_PRIVATE_SESSION": "0",
        "LLM_PROVIDER": "auto", "FRIDAY_LANGUAGE_MODE": "en", "FRIDAY_MULTILINGUAL_MODE": "0",
        "ALLOW_CLOUD_FALLBACK": "true", "FRIDAY_DRY_RUN": "0",
    }.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(brain, "client", None)
    monkeypatch.setattr(brain, "post_to_local_ollama", Mock(side_effect=AssertionError("unexpected local request")))
    monkeypatch.setattr(brain.requests, "post", Mock(side_effect=AssertionError("unexpected external request")))
    monkeypatch.setattr(brain.requests, "get", Mock(side_effect=AssertionError("unexpected external request")))
    monkeypatch.setattr("friday.network.research_permission.mode", lambda: "ask")

    def run(lines, *options):
        prompts = iter([*lines, "exit"])
        monkeypatch.setattr("builtins.input", lambda _: next(prompts))
        main = Path(__file__).resolve().parents[1] / "main.py"
        monkeypatch.setattr(sys, "argv", [str(main), *options])
        with pytest.raises(SystemExit) as result:
            runpy.run_path(str(main), run_name="__main__")
        assert result.value.code == 0
        return capsys.readouterr().out

    return run


@pytest.mark.parametrize("provider", ["gemini", "deepseek"])
def test_real_text_stream(cli, monkeypatch, provider):
    monkeypatch.setattr(brain, "LLM_PROVIDER", provider)
    monkeypatch.setattr(brain, "GEMINI_API_KEY", "synthetic")
    monkeypatch.setattr(brain, "DEEPSEEK_API_KEY", "synthetic")
    monkeypatch.setenv("DEEPSEEK_PAID_AUTHORIZED", "yes")
    response = Mock(status_code=200)
    parts = ["Orbital motion ", "depends on gravity."]
    events = [
        {"candidates": [{"content": {"parts": [{"text": part}]}}]}
        if provider == "gemini" else {"choices": [{"delta": {"content": part}}]}
        for part in parts
    ]
    response.iter_lines.return_value = [b"data: " + json.dumps(event).encode() for event in events]
    post = Mock(return_value=response)
    monkeypatch.setattr(brain.requests, "post", post)
    output = cli(["Explain orbital mechanics"], "--mode", "online", "--provider", provider)
    assert "".join(parts) in output
    assert post.call_count == 1 and post.call_args.kwargs["stream"]
    assert post.call_args.kwargs["allow_redirects"] is False
    if provider == "gemini":
        assert "streamGenerateContent?alt=sse" in post.call_args.args[0]
    response.close.assert_called_once()


def test_paid_permission_and_ranking(cli, monkeypatch):
    monkeypatch.setattr(brain, "DEEPSEEK_API_KEY", "synthetic")
    monkeypatch.setattr(brain, "LLM_PROVIDER", "deepseek")
    monkeypatch.setenv("LLM_PROVIDER", "deepseek")
    monkeypatch.delenv("DEEPSEEK_PAID_AUTHORIZED", raising=False)
    assert not list(brain._ask_cloud_stream("debug algorithm", "test"))
    brain.requests.post.assert_not_called()


def test_advanced_request_prefers_eligible_gemini(cli, monkeypatch):
    monkeypatch.setattr(brain, "LLM_PROVIDER", "auto")
    monkeypatch.setattr(brain, "GEMINI_API_KEY", "synthetic")
    groq = Mock()
    monkeypatch.setattr(brain, "client", groq)
    response = Mock(status_code=200)
    response.iter_lines.return_value = [b'data: {"candidates":[{"content":{"parts":[{"text":"First"}]}}]}']
    monkeypatch.setattr(brain.requests, "post", Mock(return_value=response))
    assert list(brain._ask_cloud_stream("Compare two approaches", "test")) == ["First"]
    groq.chat.completions.create.assert_not_called()


def test_local_context_survives_sessions_and_stays_local(cli, monkeypatch):
    monkeypatch.setattr("friday.memory.embedder.embed", lambda _: [1.0, 0.0])
    local.save_local("Orion telescope mirror design", "Quartz-Delta", [1.0, 0.0])
    cli(["Remember my project is called Orion"], "--mode", "offline")
    assert "Orion" in cli(["What is my project called?"], "--mode", "offline")
    local.set_preference("editor", "SyntheticEditor")
    response = SimpleNamespace(raise_for_status=lambda: None, close=lambda: None,
                               iter_lines=lambda: iter([b'{"message":{"content":"Synthetic reply."},"done":true}']))
    local_post = Mock(return_value=response)
    monkeypatch.setattr(brain, "post_to_local_ollama", local_post)
    cli(["Explain Orion telescope mirror design"], "--mode", "offline")
    messages = local_post.call_args.kwargs["json"]["messages"]
    assert "Quartz-Delta" in messages[-1]["content"]
    assert "Never invent a memory" in messages[1]["content"]
    cli(["Explain editor shortcuts for my project"], "--mode", "offline")
    local_context = local_post.call_args.kwargs["json"]["messages"][-1]["content"]
    assert "SyntheticEditor" in local_context and "Orion" in local_context
    cli(["Explain Orion telescope mirror design"], "--mode", "offline", "--no-memory")
    assert "Quartz-Delta" not in str(local_post.call_args)
    monkeypatch.setenv("FRIDAY_MEMORY_ENABLED", "true")
    monkeypatch.setattr(brain, "GEMINI_API_KEY", "synthetic")
    cli(["Explain Orion telescope mirror design"], "--mode", "online", "--provider", "gemini")
    assert brain.requests.post.called
    assert "Quartz-Delta" not in str(brain.requests.post.call_args)


def test_conversion_and_reference(cli, monkeypatch):
    today = datetime.now(timezone.utc).date().isoformat()
    reader = Mock(return_value=SimpleNamespace(success=True, data={
        "base_currency": "EUR", "target_currency": "INR", "rate": 90, "date": today,
        "source_url": rate_endpoint("EUR", "INR"),
    }))
    monkeypatch.setattr(app.default_registry, "execute", reader)
    output = cli(["Convert 12 EUR to INR", "yes", "What about 3 euros?", "Where did you get that information?"])
    assert "1080 INR" in output and "270 INR" in output
    assert output.count(rate_endpoint("EUR", "INR")) >= 2
    reader.assert_called_once_with("get_exchange_rate", base="EUR", target="INR", confirmed=True)


def test_ambiguous_voice_currency(cli):
    session = SessionContext(mode="online", input_source="voice")
    result = get_core().process_turn("Convert 10 dollars into rupees", session)
    assert "three-letter codes" in (result.response or "")
    assert result.effects.set_pending is None


def test_current_leadership_route():
    assert public_request("Who is Canada's prime minister?") == "who is the current prime minister of canada"


def test_news_destinations(cli, monkeypatch):
    enabled = SimpleNamespace(enabled=False)
    monkeypatch.setattr(newsdata, "get_newsdata_provider", lambda: enabled)
    monkeypatch.setenv("NEWS_API_KEY", "synthetic")
    monkeypatch.delenv("NEWSAPI_PRODUCTION_AUTHORIZED", raising=False)
    assert lookup.review("latest news about space", False).provider == "Tavily"
    monkeypatch.setenv("NEWSAPI_PRODUCTION_AUTHORIZED", "1")
    assert lookup.review("latest news about space", False).provider == "NewsAPI"
    enabled.enabled = True
    assert lookup.review("latest news about space", False).provider == "NewsData.io"
    assert lookup.review("breaking news about space", False).provider == "Tavily"


def test_weather_fallback_needs_new_approval(cli, monkeypatch):
    monkeypatch.setenv("WEATHER_API_KEY", "synthetic")
    reader = Mock(side_effect=[
        SimpleNamespace(success=False, error="TIMEOUT"),
        SimpleNamespace(success=True, data=dict(
            city="london", temperature_celsius=12, observation=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            source_url="https://api.openweathermap.org/data/2.5/weather?lat=51.5074&lon=-0.1278",
        )),
    ])
    monkeypatch.setattr(app.default_registry, "execute", reader)
    output = cli(["Weather in London", "yes", "yes"])
    assert "OpenWeather" in output and "12 °C" in output
    assert reader.call_args_list[-1].kwargs["detail"] == "openweather"


def test_stock_style_is_loaded_once(monkeypatch, tmp_path):
    style = np.ones((510, 1, 256), dtype=np.float32)
    model = Mock()
    model.get_voice_style.return_value = style
    model.create.return_value = (np.ones(480), 24000)
    engine = neural.NeuralTTSEngine(model_dir=tmp_path)
    engine._kokoro = model
    monkeypatch.setattr(tts, "_SHARED_NEURAL_ENGINE", engine)
    monkeypatch.setenv("TTS_SPEED", "1.05")
    voice = tts.LegacyTTSEngine(voice="bf_lily")
    for _ in range(3):
        voice.synthesize_segment("Synthetic sentence.")
    model.get_voice_style.assert_called_once_with("bf_lily")
    assert model.create.call_count == 3
    assert model.create.call_args.kwargs["voice"] is style
    assert model.create.call_args.kwargs["speed"] == 1.05


@pytest.mark.parametrize("backend", ["NewsAPI", "NewsData.io"])
def test_news_registry_preserves_reviewed_destination(cli, monkeypatch, backend):
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    url = "https://press.example.org/stories/space-launch"
    headline = "Space agency launched a satellite today."
    get = Mock(return_value=SimpleNamespace(status_code=200, json=lambda: {"articles": [{
        "title": headline, "description": headline, "url": url,
        "publishedAt": stamp, "source": {"name": "Science Press"},
    }]}))
    monkeypatch.setattr(brain.requests, "get", get)
    monkeypatch.setenv("NEWS_API_KEY", "synthetic")
    monkeypatch.setenv("NEWSAPI_PRODUCTION_AUTHORIZED", "1")
    article = newsdata.NewsDataArticle(title=headline, url=url, description=headline,
                                       source="Science Press", published_at=stamp)
    search = Mock(return_value=SimpleNamespace(articles=[article]))
    monkeypatch.setattr(newsdata, "get_newsdata_provider", lambda: SimpleNamespace(
        enabled=backend == "NewsData.io", search=search,
    ))
    output = cli(["Latest news about space", "yes", "Show your sources"])
    assert backend in output and url in output
    if backend == "NewsAPI":
        assert get.call_count == 1 and get.call_args.kwargs["allow_redirects"] is False
        search.assert_not_called()
    else:
        search.assert_called_once()
        get.assert_not_called()


def test_openweather_registry_sanitizes_url(cli, monkeypatch):
    monkeypatch.setenv("WEATHER_API_KEY", "synthetic")
    get = Mock(return_value=SimpleNamespace(status_code=200, json=lambda: {
        "dt": int(datetime.now(timezone.utc).timestamp()), "main": {"temp": 22, "humidity": 60},
    }))
    monkeypatch.setattr(brain.requests, "get", get)
    report = lookup.retrieve(lookup.Review("OpenWeather", "london"), app.default_registry)
    assert report.status == "ok"
    assert "22 °C" in report.sources[0].claim
    assert "synthetic" not in report.sources[0].url
    assert get.call_args.kwargs["allow_redirects"] is False
