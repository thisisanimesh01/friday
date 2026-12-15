"""Web Search Engine for Friday (Milestone 8.2).

Features:
- Modular SearchProvider interface integrated with NetworkGateway.
- Default DuckDuckGo HTML search provider (free, reliable, compliant, no API key required).
- Optional Brave Search API provider (when BRAVE_SEARCH_API_KEY is configured).
- Configurable result count, duplicate removal, publication dates, and snippet cleaning.
- Relevance ranking and bounded timeouts.
- All requests pass through NetworkGateway with cryptographic single-use authorization.
"""

from __future__ import annotations

import html
import re
import urllib.parse
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass
from typing import Any

from bs4 import BeautifulSoup

from friday.logger import get_logger
from friday.network.credentials import get_credential_provider
from friday.network.gateway import NetworkGateway, NetworkRequest, get_network_gateway

logger = get_logger("WebSearchEngine")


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

    def to_dict(self) -> dict[str, Any]:
        return {
            "query": self.query,
            "provider": self.provider,
            "results": [r.to_dict() for r in self.results],
            "total_results": self.total_results,
            "latency_ms": self.latency_ms,
            "dry_run": self.dry_run,
            "warning": self.warning,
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
    """DuckDuckGo HTML-based search provider (No API key, free, privacy-friendly)."""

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
        gw = gateway or get_network_gateway()
        q_clean = query.strip()
        if not q_clean:
            return SearchResponse(query="", provider=self.name, results=[], total_results=0, latency_ms=0.0)

        url = self.ENDPOINT
        req = NetworkRequest(
            url=url,
            capability="web_search",
            method="POST",
            body=f"q={urllib.parse.quote_plus(q_clean)}",
            headers={
                "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
                "Content-Type": "application/x-www-form-urlencoded",
            },
            dry_run=dry_run,
        )

        if dry_run:
            gw.execute(req)
            return SearchResponse(
                query=q_clean,
                provider=self.name,
                results=[],
                total_results=0,
                latency_ms=0.0,
                dry_run=True,
            )

        auth = gw.authorize_request(req)
        resp = gw.execute(req, authorization=auth)

        page = resp.untrusted_data.content
        results = []
        warning = None
        if "\ufffd" in page:
            results = []
            warning = "parse_failure"
        elif re.search(r'anomaly-modal|challenge-form|id=["\']captcha|<title>access denied', page, re.I):
            warning = "provider_blocked"
        else:
            results = self.parse_html_results(page, limit=limit)
            if not results and page.strip() and not re.search(r"no-results|no results found", page, re.I):
                warning = "parse_failure"
        return SearchResponse(
            query=q_clean,
            provider=self.name,
            results=results,
            total_results=len(results),
            latency_ms=resp.latency_ms,
            warning=warning,
        )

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
        gw = gateway or get_network_gateway()
        creds = get_credential_provider()
        api_key = creds.get_credential("brave", self.DOMAIN) if creds.has_credential("brave") else None

        if not api_key:
            return SearchResponse(
                query=query,
                provider=self.name,
                results=[],
                total_results=0,
                latency_ms=0.0,
                warning="Brave Search API key not configured.",
            )

        url = f"{self.ENDPOINT}?q={urllib.parse.quote_plus(query)}&count={limit}"
        req = NetworkRequest(
            url=url,
            capability="web_search",
            method="GET",
            headers={"Accept": "application/json", "X-Subscription-Token": api_key},
            dry_run=dry_run,
        )

        if dry_run:
            gw.execute(req)
            return SearchResponse(query=query, provider=self.name, results=[], total_results=0, latency_ms=0.0, dry_run=True)

        auth = gw.authorize_request(req)
        resp = gw.execute(req, authorization=auth)

        import json

        data = json.loads(resp.untrusted_data.content)
        web_res = data.get("web", {}).get("results", [])
        results: list[SearchResult] = []
        for idx, item in enumerate(web_res[:limit], 1):
            results.append(
                SearchResult(
                    title=item.get("title", ""),
                    url=item.get("url", ""),
                    snippet=item.get("description", ""),
                    source_domain=urllib.parse.urlparse(item.get("url", "")).hostname or "",
                    publication_date=item.get("page_age"),
                    rank=idx,
                )
            )
        return SearchResponse(
            query=query,
            provider=self.name,
            results=results,
            total_results=len(results),
            latency_ms=resp.latency_ms,
        )


class WebSearchEngine:
    """Unified Web Search Engine coordinating providers and fallback."""

    def __init__(self, primary_provider: SearchProvider | None = None) -> None:
        self.primary = primary_provider or DuckDuckGoSearchProvider()
        self.fallback = BraveSearchProvider()

    def search(
        self,
        query: str,
        limit: int = 5,
        provider: str = "auto",
        dry_run: bool = False,
    ) -> SearchResponse:
        active = self.primary
        if provider == "brave":
            active = self.fallback

        try:
            res = active.search(query=query, limit=limit, dry_run=dry_run)
            if not res.results and not res.dry_run and provider == "auto":
                fb_res = self.fallback.search(query=query, limit=limit, dry_run=dry_run)
                if fb_res.results:
                    return fb_res
            return res
        except Exception as exc:
            logger.warning(f"Search provider '{active.name}' failed: {exc}")
            if provider == "auto" and active.name != "brave":
                return self.fallback.search(query=query, limit=limit, dry_run=dry_run)
            raise


_default_search_engine = WebSearchEngine()


def get_web_search_engine() -> WebSearchEngine:
    return _default_search_engine
