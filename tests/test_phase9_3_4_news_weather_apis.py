"""Phase 9.3.4 dedicated NewsAPI, IndianNewsAPI, and OpenWeather integration tests."""

from __future__ import annotations

from types import SimpleNamespace

from friday.network.newsapi import NewsAPIAdapter, is_indian_news_api_enabled
from friday.network.openweather import OpenWeatherAdapter


def test_newsapi_requires_explicit_production_authorization(monkeypatch) -> None:
    monkeypatch.delenv("NEWSAPI_PRODUCTION_AUTHORIZED", raising=False)
    adapter = NewsAPIAdapter(api_key="dummy_news_val")
    res = adapter.fetch_news("technology")
    assert res["ok"] is False
    assert res["error"] == "plan_restricted"


def test_newsapi_normalizes_articles_when_authorized(monkeypatch) -> None:
    monkeypatch.setenv("NEWSAPI_PRODUCTION_AUTHORIZED", "1")
    session = SimpleNamespace(
        get=lambda *a, **kw: SimpleNamespace(
            status_code=200,
            json=lambda: {
                "articles": [
                    {
                        "title": "AI Chip Breakthrough",
                        "url": "https://example.com/ai-chip",
                        "source": {"name": "TechWire"},
                        "publishedAt": "2026-12-17T08:00:00Z",
                        "description": "New inference chip.",
                    }
                ]
            },
        )
    )
    res = NewsAPIAdapter(api_key="dummy_news_val", session=session).fetch_news("technology")
    assert res["ok"] is True
    assert len(res["articles"]) == 1
    assert res["articles"][0]["source"] == "TechWire"


def test_indian_news_api_remains_disabled() -> None:
    assert is_indian_news_api_enabled() is False


def test_openweather_redacts_api_key_from_source_url() -> None:
    secret = "dummy_weather_val_999"
    session = SimpleNamespace(
        get=lambda *a, **kw: SimpleNamespace(
            status_code=200,
            json=lambda: {"main": {"temp": 29.4, "humidity": 72}},
        )
    )
    res = OpenWeatherAdapter(api_key=secret, session=session).fetch_current(13.0827, 80.2707)
    assert res["ok"] is True
    assert res["temperature_c"] == 29.4
    assert res["humidity_percent"] == 72
    assert secret not in res["source_url"]
