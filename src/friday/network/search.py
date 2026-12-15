"""Tavily web search and historical provider adapters."""

from __future__ import annotations

import html
import re
import urllib.parse
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass
from email.utils import format_datetime, parsedate_to_datetime
from typing import Any

from bs4 import BeautifulSoup

from friday.network.credentials import get_credential_provider
from friday.network.gateway import NetworkGateway, NetworkRequest, get_network_gateway


@dataclass(frozen=True)
class SearchResult:
    title: str
    url: str
    snippet: str
    source_domain: str
    publication_date: str | None = None
    rank: int = 1
    publisher: str | None = None
    origin: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class SearchResponse:
    query: str
    provider: str
    results: list[SearchResult]
    total_results: int
    latency_ms: float
    dry_run: bool = False
    warning: str | None = None
    received: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "query": self.query,
            "provider": self.provider,
            "results": [r.to_dict() for r in self.results],
            "total_results": self.total_results,
            "latency_ms": self.latency_ms,
            "dry_run": self.dry_run,
            "warning": self.warning,
            "received": self.received,
        }


class SearchProvider(ABC):
    @property
    @abstractmethod
    def name(self) -> str:
        ...

    @abstractmethod
    def search(
        self,
        query: str,
        limit: int = 5,
        gateway: NetworkGateway | None = None,
        dry_run: bool = False,
    ) -> SearchResponse:
        ...


class DuckDuckGoSearchProvider(SearchProvider):
    """Keyless HTML search page. No API availability guarantee."""

    ENDPOINT = "https://html.duckduckgo.com/html/"
    DOMAIN = "html.duckduckgo.com"

    @property
    def name(self) -> str:
        return "duckduckgo"

    def search(
        self,
        query: str,
        limit: int = 5,
        gateway: NetworkGateway | None = None,
        dry_run: bool = False,
    ) -> SearchResponse:
        return _retired_search(self.name, query, dry_run)

    @classmethod
    def parse_html_results(cls, html_content: str, limit: int = 5) -> list[SearchResult]:
        soup = BeautifulSoup(html_content, "html.parser")
        results: list[SearchResult] = []
        seen_urls: set[tuple[str, str, str | None]] = set()

        for res in soup.find_all("div", class_=re.compile(r"result\b")):
            target_tag = res.find("a", class_="result__a", href=True) or res.find("a", class_="result__url", href=True)
            snippet_tag = res.find(class_="result__snippet")
            if not target_tag:
                continue

            raw_url = target_tag.get("href", "")
            if not raw_url:
                continue

            # Unquote DuckDuckGo redirect link
            if "uddg=" in raw_url:
                try:
                    redirect = urllib.parse.urlparse(raw_url)
                except ValueError:
                    continue
                if redirect.path != "/l/" or not (
                    redirect.hostname in {"duckduckgo.com", "html.duckduckgo.com"}
                    or (not redirect.netloc and not redirect.scheme and raw_url.startswith("/l/?"))
                ):
                    continue
                parsed = urllib.parse.parse_qs(redirect.query)
                if len(parsed.get("uddg", [])) != 1:
                    continue
                real_url = parsed["uddg"][0]
            else:
                real_url = raw_url

            if not real_url.startswith("http"):
                continue

            title_text = " ".join(target_tag.get_text().split()) or real_url
            snippet_text = " ".join(snippet_tag.get_text().split()) if snippet_tag else ""

            published = res.find(itemprop="datePublished")
            stamp = (published.get("datetime") or published.get("content") or published.get_text(strip=True)) if published else None
            publisher = res.find(itemprop="publisher")
            identity = (real_url, snippet_text, stamp)
            if not isinstance(stamp, (str, type(None))) or identity in seen_urls:
                continue
            seen_urls.add(identity)
            try:
                domain = urllib.parse.urlparse(real_url).hostname or ""
            except ValueError:
                continue

            results.append(
                SearchResult(
                    title=html.unescape(title_text),
                    url=real_url,
                    snippet=html.unescape(snippet_text),
                    source_domain=domain,
                    rank=len(results) + 1,
                    publication_date=stamp,
                    publisher=publisher.get_text(" ", strip=True) if publisher else None,
                )
            )
            if len(results) >= limit:
                break

        return results


class BraveSearchProvider(SearchProvider):
    """Brave Search API Provider (requires BRAVE_SEARCH_API_KEY)."""

    ENDPOINT = "https://api.search.brave.com/res/v1/web/search"
    DOMAIN = "api.search.brave.com"

    @property
    def name(self) -> str:
        return "brave"

    def search(
        self,
        query: str,
        limit: int = 5,
        gateway: NetworkGateway | None = None,
        dry_run: bool = False,
    ) -> SearchResponse:
        return _retired_search(self.name, query, dry_run)


def _retired_search(provider, query, dry_run):
    from friday.network.gateway import NetworkError, NetworkErrorCode

    if not dry_run:
        raise NetworkError(NetworkErrorCode.CAPABILITY_NOT_ALLOWED, "Search provider retired.")
    return SearchResponse(query, provider, [], 0, 0, dry_run=True)


def _tavily_date(value):
    """Normalize Tavily's documented GMT timestamps, retaining invalid dates for rejection."""
    if not isinstance(value, str):
        return None
    if re.fullmatch(r"[A-Z][a-z]{2}, [0-9]{2} [A-Z][a-z]{2} [0-9]{4} [0-9]{2}:[0-9]{2}:[0-9]{2} GMT", value):
        try:
            stamp = parsedate_to_datetime(value)
            if format_datetime(stamp, usegmt=True) == value:
                return stamp.isoformat()
        except (ValueError, TypeError, OverflowError):
            pass
    return value


class TavilySearchProvider(SearchProvider):
    name = "tavily"

    def search(self, query, limit=5, gateway=None, dry_run=False):
        import json

        from friday.network.gateway import NetworkError, NetworkErrorCode
        from friday.network.tavily import DOMAIN, ENDPOINT, search_body

        if dry_run:
            return SearchResponse(query, self.name, [], 0, 0, dry_run=True)
        key = get_credential_provider().get_credential(self.name, DOMAIN)
        if not key:
            raise NetworkError(NetworkErrorCode.CREDENTIAL_MISSING, "Tavily setup required.")
        gw = gateway or get_network_gateway()
        req = NetworkRequest(url=ENDPOINT, capability="web_search", method="POST",
                             body=search_body(query), timeout_seconds=3, max_retries=0,
                             max_response_bytes=524288,
                             headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
        response = gw.execute(req, authorization=gw.authorize_request(req))
        try:
            payload = json.loads(response.untrusted_data.content)
            items = payload["results"]
            if not isinstance(items, list) or len(items) > 5:
                raise ValueError
            results = []
            for rank, item in enumerate(items, 1):
                if not isinstance(item, dict):
                    continue
                title, url, excerpt = (item.get(key) for key in ("title", "url", "content"))
                published = item.get("published_date")
                if any(isinstance(value, str) and key in value for value in (title, url, excerpt, published)):
                    raise ValueError
                if not all(isinstance(value, str) for value in (title, url, excerpt)):
                    continue
                try:
                    host = urllib.parse.urlsplit(url).hostname or ""
                except ValueError:
                    continue
                results.append(SearchResult(title, url, excerpt, host,
                                            _tavily_date(published), rank))
        except (AttributeError, KeyError, TypeError, ValueError):
            raise NetworkError(NetworkErrorCode.INVALID_RESPONSE, "Invalid Tavily result structure.") from None
        return SearchResponse(query, self.name, results, len(results), response.latency_ms, received=len(items))


class WebSearchEngine:
    """Run a single selected search through the approved gateway."""

    def __init__(self, primary_provider: SearchProvider | None = None) -> None:
        self.primary = primary_provider or TavilySearchProvider()

    def search(self, query, limit=5, provider="auto", dry_run=False):
        from friday.network.gateway import NetworkError, NetworkErrorCode

        if provider not in {"auto", "tavily"}:
            raise NetworkError(NetworkErrorCode.CAPABILITY_NOT_ALLOWED, "Search provider retired.")
        return self.primary.search(query=query, limit=limit, dry_run=dry_run)


_default_search_engine = WebSearchEngine()


def get_web_search_engine() -> WebSearchEngine:
    return _default_search_engine
