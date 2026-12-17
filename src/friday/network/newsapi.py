"""NewsAPI (/v2/top-headlines and /v2/everything) adapter with plan-eligibility guard."""

from __future__ import annotations

import os
from typing import Any

import requests

from friday.core.provider_inventory import classify_env_value


class NewsAPIAdapter:
    """Adapter for NewsAPI v2 endpoints, gated on explicit production authorization."""

    name = "NewsAPI"

    def __init__(self, api_key: str | None = None, session: Any = None) -> None:
        self._api_key = api_key if api_key is not None else os.environ.get("NEWS_API_KEY")
        self._session = session or requests

    @property
    def configured(self) -> bool:
        return classify_env_value(self._api_key) == "present"

    @property
    def enabled(self) -> bool:
        # Free Developer plan is restricted to development/testing unless explicitly authorized.
        return self.configured and os.environ.get("NEWSAPI_PRODUCTION_AUTHORIZED", "").strip() in {"1", "true", "yes"}

    def fetch_news(
        self,
        topic: str = "",
        country: str = "us",
        limit: int = 5,
        timeout_seconds: float = 3.0,
    ) -> dict[str, Any]:
        if not self.configured:
            return {"ok": False, "error": "missing_credentials", "articles": []}
        if not self.enabled:
            return {"ok": False, "error": "plan_restricted", "articles": []}
        clean_topic = topic.strip()
        if clean_topic and clean_topic.lower() != "general":
            url = "https://newsapi.org/v2/everything"
            params: dict[str, Any] = {"q": clean_topic, "language": "en", "pageSize": limit}
        else:
            url = "https://newsapi.org/v2/top-headlines"
            params = {"country": country, "pageSize": limit}
        try:
            resp = self._session.get(url, headers={"X-Api-Key": self._api_key}, params=params, timeout=timeout_seconds, allow_redirects=False)
        except requests.Timeout:
            return {"ok": False, "error": "timeout", "articles": []}
        except requests.RequestException:
            return {"ok": False, "error": "connection_error", "articles": []}
        if resp.status_code in (401, 403):
            return {"ok": False, "error": "authentication_failed", "articles": []}
        if resp.status_code == 429:
            return {"ok": False, "error": "rate_limited", "articles": []}
        if resp.status_code != 200:
            return {"ok": False, "error": f"http_{resp.status_code}", "articles": []}
        try:
            data = resp.json()
            raw_articles = data.get("articles", [])
        except (ValueError, AttributeError):
            return {"ok": False, "error": "invalid_response", "articles": []}
        articles = []
        for item in raw_articles[:limit]:
            title = (item.get("title") or "").strip()
            url_str = (item.get("url") or "").strip()
            source_name = ((item.get("source") or {}).get("name") or "").strip()
            published_at = (item.get("publishedAt") or "").strip()
            if not (title and url_str and source_name):
                continue
            articles.append(
                {
                    "title": title,
                    "url": url_str,
                    "source": source_name,
                    "published_at": published_at,
                    "description": (item.get("description") or "").strip(),
                    "provider": self.name,
                }
            )
        return {"ok": True, "error": "", "articles": articles}


def is_indian_news_api_enabled() -> bool:
    """Keep INDIAN_NEWS_API disabled until its provider domain and auth are verified."""
    return False
