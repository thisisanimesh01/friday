"""News network handler for dedicated news feeds."""

from __future__ import annotations

from friday.logger import get_logger
from friday.network.newsdata import NewsDataResponse, get_newsdata_provider
from friday.network.search import get_web_search_engine

logger = get_logger("NetworkNews")


def get_news(topic: str, limit: int = 10, dry_run: bool = False) -> NewsDataResponse:
    """Fetch news using NewsData.io provider."""
    provider = get_newsdata_provider()
    return provider.search(query=topic, limit=limit, dry_run=dry_run)


def get_news_by_category(category: str, country: str | None = None, language: str = "en", limit: int = 10, dry_run: bool = False) -> NewsDataResponse:
    """Fetch news by category using NewsData.io provider."""
    provider = get_newsdata_provider()
    return provider.search(category=category, country=country, language=language, limit=limit, dry_run=dry_run)


def get_news_for_country(country: str, category: str | None = None, language: str = "en", limit: int = 10, dry_run: bool = False) -> NewsDataResponse:
    """Fetch news for a specific country using NewsData.io provider."""
    provider = get_newsdata_provider()
    return provider.search(country=country, category=category, language=language, limit=limit, dry_run=dry_run)


def get_news_via_tavily(query: str, limit: int = 5, dry_run: bool = False) -> NewsDataResponse:
    """Fetch news using Tavily search (for breaking news or when NewsData.io is disabled)."""
    if dry_run:
        return NewsDataResponse(
            query=query,
            provider="tavily",
            articles=[],
            total_results=0,
            latency_ms=0.0,
            dry_run=True,
        )

    engine = get_web_search_engine()
    res = engine.search(query=f"news {query}", limit=limit, dry_run=dry_run)

    # Convert SearchResults to NewsDataArticle format
    from friday.network.newsdata import NewsDataArticle

    articles = []
    for r in res.results:
        articles.append(
            NewsDataArticle(
                title=r.title,
                url=r.url,
                description=r.snippet,
                source=r.source_domain,
                published_at=r.publication_date,
                category=None,
                country=None,
                language=None,
            )
        )

    return NewsDataResponse(
        query=query,
        provider="tavily",
        articles=articles,
        total_results=res.total_results,
        latency_ms=res.latency_ms,
        dry_run=dry_run,
    )
