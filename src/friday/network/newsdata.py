"""NewsData.io news adapter for dedicated news feeds.

Free plan: 200 credits/day, 12-hour delayed news.
Endpoint: GET https://newsdata.io/api/2/news
Authentication: apikey query parameter.
"""

from __future__ import annotations

import json
import os
import stat
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from friday.network.credentials import get_credential_provider
from friday.network.newsdata_quota import QuotaExhausted, QuotaUnavailable, reserve

DOMAIN = "newsdata.io"
ENDPOINT = f"https://{DOMAIN}/api/2/news"


@dataclass(frozen=True)
class NewsDataArticle:
    title: str
    url: str
    description: str | None
    source: str
    published_at: str | None
    category: list[str] | None = None
    country: list[str] | None = None
    language: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "url": self.url,
            "description": self.description,
            "source": self.source,
            "published_at": self.published_at,
            "category": self.category,
            "country": self.country,
            "language": self.language,
        }


@dataclass
class NewsDataResponse:
    query: str
    provider: str
    articles: list[NewsDataArticle]
    total_results: int
    latency_ms: float
    dry_run: bool = False
    warning: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "query": self.query,
            "provider": self.provider,
            "articles": [a.to_dict() for a in self.articles],
            "total_results": self.total_results,
            "latency_ms": self.latency_ms,
            "dry_run": self.dry_run,
            "warning": self.warning,
        }


def build_newsdata_params(
    query: str | None = None,
    category: str | None = None,
    country: str | None = None,
    language: str = "en",
    page: int = 1,
) -> dict[str, str]:
    """Build query parameters for NewsData.io API."""
    params = {"apikey": get_credential_provider().get_credential("newsdata", DOMAIN) or ""}
    if query:
        params["q"] = query
    if category:
        params["category"] = category
    if country:
        params["country"] = country
    if language:
        params["language"] = language
    # NewsData.io API only accepts 'page' parameter for pagination using next_page token
    # For the first request, omit the page parameter entirely
    if page > 1:
        params["page"] = str(page)
    return params


def newsdata_url(params: dict[str, str]) -> str:
    """Construct the full NewsData.io API URL."""
    return f"{ENDPOINT}?{urlencode(params)}"


def parse_newsdata_response(data: dict[str, Any]) -> list[NewsDataArticle]:
    """Parse NewsData.io JSON response into article objects."""
    articles = []
    results = data.get("results", [])
    if not isinstance(results, list):
        return articles

    for item in results:
        if not isinstance(item, dict):
            continue
        title = item.get("title")
        url = item.get("link")
        description = item.get("description")
        source = item.get("source_id")
        published_at = item.get("pubDate")
        category = item.get("category")
        country = item.get("country")
        language = item.get("language")

        # Require title, url, and source to be non-empty strings
        if not (isinstance(title, str) and title and isinstance(url, str) and url and isinstance(source, str) and source):
            continue
        if not all(isinstance(v, str) for v in (title, url, source, description, published_at) if v is not None):
            continue

        articles.append(
            NewsDataArticle(
                title=title,
                url=url,
                description=description,
                source=source,
                published_at=published_at,
                category=category if isinstance(category, list) else None,
                country=country if isinstance(country, list) else None,
                language=language if isinstance(language, str) else None,
            )
        )
    return articles


_ENABLED_MARKER = b"FRIDAY newsdata enabled v1\n"


def _newsdata_state_path() -> Path:
    config_dir = os.getenv("FRIDAY_CONFIG_DIR")
    if config_dir:
        return Path(config_dir) / "plugins" / "newsdata_enabled"
    return Path.home() / "Library" / "Application Support" / "Friday" / "plugins" / "newsdata_enabled"


def _is_private_dir(path: Path) -> bool:
    try:
        info = path.lstat()
        return stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) == 0o700
    except OSError:
        return False


def _load_persisted_enabled() -> bool:
    try:
        path = _newsdata_state_path()
        if not _is_private_dir(path.parent):
            return False
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o600:
                return False
            return stream.read(len(_ENABLED_MARKER) + 1) == _ENABLED_MARKER
    except OSError:
        return False


class NewsDataProvider:
    """NewsData.io provider for dedicated news feeds."""

    name = "newsdata"

    def __init__(self) -> None:
        self._enabled = _load_persisted_enabled()

    @property
    def enabled(self) -> bool:
        return self._enabled

    def enable(self) -> None:
        """Enable the provider after supervised approval and persist to disk."""
        path = _newsdata_state_path()
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if not _is_private_dir(path.parent):
            raise OSError("NewsData settings directory must be private (0700).")
        fd, name = tempfile.mkstemp(prefix=".newsdata-", dir=path.parent)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(_ENABLED_MARKER)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(name, path)
        finally:
            Path(name).unlink(missing_ok=True)
        self._enabled = True

    def disable(self) -> None:
        """Disable the provider and remove persisted state."""
        path = _newsdata_state_path()
        if path.parent.exists() and _is_private_dir(path.parent):
            path.unlink(missing_ok=True)
        self._enabled = False

    def search(
        self,
        query: str | None = None,
        category: str | None = None,
        country: str | None = None,
        language: str = "en",
        limit: int = 10,
        dry_run: bool = False,
    ) -> NewsDataResponse:
        import time

        from friday.network.credentials import CredentialError
        from friday.network.gateway import NetworkRequest, get_network_gateway

        if not self._enabled:
            return NewsDataResponse(
                query=query or "",
                provider=self.name,
                articles=[],
                total_results=0,
                latency_ms=0.0,
                dry_run=True,
                warning="NewsData.io provider is disabled. Enable after supervised account verification and destination approval.",
            )

        if dry_run:
            return NewsDataResponse(
                query=query or "",
                provider=self.name,
                articles=[],
                total_results=0,
                latency_ms=0.0,
                dry_run=True,
            )

        key = get_credential_provider().get_credential("newsdata", DOMAIN)
        if not key:
            raise CredentialError("NewsData.io credential (INDIAN_NEWS_API) not configured.")

        try:
            reserve()
        except QuotaExhausted:
            return NewsDataResponse(
                query=query or "",
                provider=self.name,
                articles=[],
                total_results=0,
                latency_ms=0.0,
                dry_run=False,
                warning="Daily NewsData.io credit limit reached (conservative 180/day).",
            )
        except QuotaUnavailable:
            return NewsDataResponse(
                query=query or "",
                provider=self.name,
                articles=[],
                total_results=0,
                latency_ms=0.0,
                dry_run=False,
                warning="NewsData.io quota ledger unavailable.",
            )

        params = build_newsdata_params(query=query, category=category, country=country, language=language)
        url = newsdata_url(params)

        gw = get_network_gateway()
        req = NetworkRequest(
            url=url,
            capability="news",
            method="GET",
            timeout_seconds=10,
            max_retries=0,
            max_response_bytes=1048576,
        )

        auth = gw.authorize_request(req)
        t0 = time.perf_counter()
        resp = gw.execute(req, authorization=auth)
        latency_ms = (time.perf_counter() - t0) * 1000.0

        try:
            payload = json.loads(resp.untrusted_data.content)
            articles = parse_newsdata_response(payload)
            total = payload.get("totalResults", len(articles))
            if not isinstance(total, int):
                total = len(articles)

            warning = None
            if payload.get("status") != "success":
                warning = f"Provider status: {payload.get('status', 'unknown')}"

            return NewsDataResponse(
                query=query or "",
                provider=self.name,
                articles=articles[:limit],
                total_results=total,
                latency_ms=latency_ms,
                warning=warning,
            )
        except (json.JSONDecodeError, KeyError, TypeError, ValueError) as e:
            return NewsDataResponse(
                query=query or "",
                provider=self.name,
                articles=[],
                total_results=0,
                latency_ms=latency_ms,
                warning=f"Invalid response structure: {e}",
            )


_default_newsdata_provider: NewsDataProvider | None = None


def get_newsdata_provider() -> NewsDataProvider:
    """Return the singleton NewsDataProvider instance."""
    global _default_newsdata_provider
    if _default_newsdata_provider is None:
        _default_newsdata_provider = NewsDataProvider()
    return _default_newsdata_provider
