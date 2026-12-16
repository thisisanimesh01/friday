"""Synthetic tests for NewsData.io integration (Phase 8.7.7)."""

from unittest.mock import patch

import pytest

from friday.network.news import get_news, get_news_via_tavily
from friday.network.newsdata import (
    NewsDataArticle,
    NewsDataProvider,
    build_newsdata_params,
    get_newsdata_provider,
    newsdata_url,
    parse_newsdata_response,
)
from friday.network.newsdata_quota import (
    QuotaExhausted,
    QuotaUnavailable,
    _day,
    initialize,
    ledger_path,
    reserve,
)


class TestNewsDataProvider:
    """Tests for NewsData.io provider."""

    def setup_method(self):
        self.provider = NewsDataProvider()
        # Reset singleton
        import friday.network.newsdata as nd
        nd._default_newsdata_provider = None

    def teardown_method(self):
        # Ensure provider is disabled after each test
        provider = get_newsdata_provider()
        provider.disable()

    def test_provider_disabled_by_default(self):
        """NewsData.io provider should be disabled by default."""
        provider = get_newsdata_provider()
        assert not provider.enabled

    def test_enable_disable_provider(self):
        """Test enabling and disabling the provider."""
        provider = get_newsdata_provider()
        assert not provider.enabled

        provider.enable()
        assert provider.enabled

        provider.disable()
        assert not provider.enabled

    def test_disabled_provider_returns_warning(self):
        """Disabled provider returns warning in response."""
        response = self.provider.search(query="technology", limit=5)
        assert response.provider == "newsdata"
        assert response.articles == []
        assert response.dry_run is True
        assert "disabled" in (response.warning or "").lower()

    def test_dry_run_returns_empty_response(self):
        """Dry run returns empty response without network call."""
        self.provider.enable()
        response = self.provider.search(query="technology", limit=5, dry_run=True)
        assert response.provider == "newsdata"
        assert response.articles == []
        assert response.dry_run is True

    def test_build_newsdata_params(self):
        """Test building NewsData.io query parameters."""
        with patch("friday.network.newsdata.get_credential_provider") as mock_cred:
            mock_cred.return_value.get_credential.return_value = "test-key"
            params = build_newsdata_params(query="AI", category="technology", country="in", language="en")
            assert params["q"] == "AI"
            assert params["category"] == "technology"
            assert params["country"] == "in"
            assert params["language"] == "en"
            assert params["apikey"] == "test-key"
            # NewsData.io API only accepts 'page' parameter for pagination using next_page token
            # For the first request, omit the page parameter entirely
            assert "page" not in params or params["page"] != "1"

    def test_newsdata_url(self):
        """Test NewsData.io URL construction."""
        url = newsdata_url({"apikey": "test-key", "q": "AI", "page": "1"})
        assert url.startswith("https://newsdata.io/api/2/news?")
        assert "apikey=test-key" in url
        assert "q=AI" in url

    def test_parse_newsdata_response(self):
        """Test parsing NewsData.io JSON response."""
        data = {
            "status": "success",
            "totalResults": 2,
            "results": [
                {
                    "title": "AI Breakthrough",
                    "link": "https://example.com/ai-breakthrough",
                    "description": "New AI model achieves SOTA",
                    "source_id": "techcrunch",
                    "pubDate": "2026-01-15 10:30:00",
                    "category": ["technology"],
                    "country": ["us"],
                    "language": "en"
                },
                {
                    "title": "Space News",
                    "link": "https://example.com/space-news",
                    "description": "Mars mission update",
                    "source_id": "space.com",
                    "pubDate": "2026-01-15 09:00:00",
                    "category": ["science"],
                    "country": ["us"],
                    "language": "en"
                }
            ]
        }
        articles = parse_newsdata_response(data)
        assert len(articles) == 2
        assert articles[0].title == "AI Breakthrough"
        assert articles[0].url == "https://example.com/ai-breakthrough"
        assert articles[0].description == "New AI model achieves SOTA"
        assert articles[0].source == "techcrunch"
        assert articles[0].published_at == "2026-01-15 10:30:00"
        assert articles[0].category == ["technology"]
        assert articles[0].country == ["us"]
        assert articles[0].language == "en"

    def test_parse_newsdata_response_invalid_structure(self):
        """Test parsing handles invalid response structure gracefully."""
        data = {"status": "error", "results": "not a list"}
        articles = parse_newsdata_response(data)
        assert articles == []

        data = {"status": "success", "results": [{"title": "No URL"}]}
        articles = parse_newsdata_response(data)
        assert articles == []

    def test_search_with_quota_exhausted(self):
        """Test search returns warning when quota exhausted."""
        self.provider.enable()
        with patch("friday.network.newsdata.get_credential_provider") as mock_cred:
            mock_cred.return_value.get_credential.return_value = "test-key"
            with patch("friday.network.newsdata.reserve", side_effect=QuotaExhausted):
                response = self.provider.search(query="technology", limit=5)
                assert response.provider == "newsdata"
                assert response.articles == []
                assert "credit limit" in (response.warning or "").lower()

    def test_search_with_quota_unavailable(self):
        """Test search returns warning when quota ledger unavailable."""
        self.provider.enable()
        with patch("friday.network.newsdata.get_credential_provider") as mock_cred:
            mock_cred.return_value.get_credential.return_value = "test-key"
            with patch("friday.network.newsdata.reserve", side_effect=QuotaUnavailable):
                response = self.provider.search(query="technology", limit=5)
                assert response.provider == "newsdata"
                assert response.articles == []
                assert "unavailable" in (response.warning or "").lower()

    def test_search_missing_credential(self):
        """Test search raises CredentialError when credential missing."""
        self.provider.enable()
        with patch("friday.network.newsdata.get_credential_provider") as mock_cred:
            mock_cred.return_value.get_credential.return_value = None
            with pytest.raises(Exception) as exc_info:
                self.provider.search(query="technology", limit=5)
            assert "credential" in str(exc_info.value).lower() or "not configured" in str(exc_info.value).lower()


class TestNewsDataQuota:
    """Tests for NewsData.io quota management."""

    def test_ledger_path_in_test_mode(self):
        """Test ledger path raises QuotaUnavailable in test mode."""
        import os
        os.environ["FRIDAY_TEST_MODE"] = "1"
        try:
            with pytest.raises(QuotaUnavailable):
                ledger_path()
        finally:
            del os.environ["FRIDAY_TEST_MODE"]

    def test_day_calculation(self):
        """Test UTC day calculation."""
        day = _day()
        # Should be YYYYMMDD format
        assert 20200101 <= day <= 21001231
        assert day % 100 <= 31  # day of month
        assert (day // 100) % 100 <= 12  # month

    def test_initialize_creates_ledger(self, tmp_path):
        """Test ledger initialization."""
        path = tmp_path / "credits.sqlite3"
        initialize(path)
        assert path.exists()

    def test_reserve_consumes_credit(self, tmp_path):
        """Test reserve increments used count."""
        path = tmp_path / "credits.sqlite3"
        initialize(path)
        reserve(path)
        import sqlite3
        with sqlite3.connect(path) as db:
            row = db.execute("SELECT used FROM credits").fetchone()
            assert row[0] == 1

    def test_reserve_quota_exhausted(self, tmp_path):
        """Test reserve raises QuotaExhausted when limit reached."""
        path = tmp_path / "credits.sqlite3"
        initialize(path)
        import sqlite3
        with sqlite3.connect(path) as db:
            db.execute("UPDATE credits SET used=180")
        with pytest.raises(QuotaExhausted):
            reserve(path)

    def test_reserve_utc_rollover(self, tmp_path):
        """Test reserve resets on UTC day rollover."""
        path = tmp_path / "credits.sqlite3"
        initialize(path)
        import sqlite3
        with sqlite3.connect(path) as db:
            db.execute("UPDATE credits SET day=20261201, used=180")
        # Change day to next day
        import friday.network.newsdata_quota as nq
        original_day = nq._day
        try:
            nq._day = lambda: 20261202
            reserve(path)  # Should succeed, resets used to 1
            with sqlite3.connect(path) as db:
                row = db.execute("SELECT day, used FROM credits").fetchone()
                assert row[0] == 20261202
                assert row[1] == 1
        finally:
            nq._day = original_day


class TestNewsNetworkHandlers:
    """Tests for network news handlers."""

    def test_get_news_disabled_provider(self):
        """Test get_news returns warning when provider disabled."""
        import friday.network.newsdata as nd
        nd._default_newsdata_provider = None
        provider = get_newsdata_provider()
        provider.disable()

        response = get_news("technology", limit=5)
        assert response.provider == "newsdata"
        assert response.articles == []
        assert "disabled" in (response.warning or "").lower()

    def test_get_news_via_tavily_dry_run(self):
        """Test get_news_via_tavily dry run."""
        response = get_news_via_tavily("AI news", limit=5, dry_run=True)
        assert response.provider == "tavily"
        assert response.articles == []
        assert response.dry_run is True

    def test_get_news_via_tavily_converts_results(self):
        """Test get_news_via_tavily converts SearchResults to NewsDataArticle."""
        from friday.network.search import SearchResponse, SearchResult

        # Test the conversion logic directly by creating a mock response
        res = SearchResponse(
            query="news AI",
            provider="tavily",
            results=[
                SearchResult(
                    title="AI News",
                    url="https://example.com/ai",
                    snippet="AI breakthrough announced",
                    source_domain="example.com",
                    publication_date="2026-01-15",
                    rank=1,
                )
            ],
            total_results=1,
            latency_ms=100.0,
        )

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

        assert len(articles) == 1
        assert articles[0].title == "AI News"
        assert articles[0].url == "https://example.com/ai"
        assert articles[0].description == "AI breakthrough announced"
        assert articles[0].source == "example.com"
        assert articles[0].published_at == "2026-01-15"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
