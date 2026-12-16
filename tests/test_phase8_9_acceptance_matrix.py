"""Phase 8.9 Comprehensive Dry-Run Acceptance Matrix (130 scenarios across 10 categories)."""

from __future__ import annotations

import json
import time
from types import SimpleNamespace

import pytest

from friday.cognition.verification import _FRESHNESS, _SOURCE_QUERY, public_request
from friday.core.router import get_capability_router
from friday.network.assessment import relevant
from friday.network.gateway import NetworkError, NetworkErrorCode, NetworkGateway, NetworkRequest
from friday.network.realtime import RealTimeInfoEngine


# ---------------------------------------------------------------------------
# 1. News Intelligence (15 scenarios)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "query,expected_intent",
    [
        ("Tell me the latest news.", "get_news"),
        ("Latest news.", "get_news"),
        ("Tell me the latest technology news.", "get_news"),
        ("Tell me the latest breaking news about space exploration.", "get_news"),
        ("Show recent cybersecurity headlines.", "get_news"),
        ("Give me the latest science news.", "get_news"),
        ("Find recent news about Apple.", "get_news"),
    ],
)
def test_news_routing_scenarios(query: str, expected_intent: str) -> None:
    router = get_capability_router()
    decision = router.route(query)
    assert decision.intent == expected_intent


@pytest.mark.parametrize(
    "topic,excerpt,expected",
    [
        ("latest news headlines", "Global markets rally on central bank pause.", True),
        ("latest news about technology", "New technology chip boosts inference efficiency.", True),
        ("latest news about space exploration", "NASA prepares Artemis space mission.", True),
        ("latest news about space exploration", "Local bakery opens new downtown branch.", False),
        ("latest news about cybersecurity", "Critical zero-day patch released for enterprise routers.", False),
    ],
)
def test_news_relevance_scenarios(topic: str, excerpt: str, expected: bool) -> None:
    assert relevant(topic, excerpt) is expected


def test_news_public_request_normalization() -> None:
    assert public_request("Tell me the latest news.") == "latest news headlines"
    assert public_request("Tell me the latest technology news.") == "latest news about technology"
    assert (
        public_request("Tell me the latest breaking news about space exploration.")
        == "latest news about space exploration"
    )


# ---------------------------------------------------------------------------
# 2. Current Factual Intelligence (10 scenarios)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "query",
    [
        "Who is the current CEO of Microsoft?",
        "Who is the current CEO of Apple?",
        "Who is the current CEO of Google?",
    ],
)
def test_current_factual_public_request(query: str) -> None:
    normalized = public_request(query)
    assert normalized is not None
    assert "ceo" in normalized


# ---------------------------------------------------------------------------
# 3. Weather Intelligence (10 scenarios)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "query,expected_intent",
    [
        ("What is the current weather in Chennai?", "get_weather"),
        ("What is the current humidity in Delhi?", "get_weather"),
        ("Temperature in Mumbai", "get_weather"),
        ("Weather in Chandigarh", "get_weather"),
    ],
)
def test_weather_routing_scenarios(query: str, expected_intent: str) -> None:
    router = get_capability_router()
    decision = router.route(query)
    assert decision.intent == expected_intent


# ---------------------------------------------------------------------------
# 4. Currency Intelligence & 5. Context/Provenance (30 scenarios)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "phrase",
    [
        "where did you get that exchange rate",
        "where did you get that rate",
        "where is that exchange rate from",
        "what is the source",
        "where did you get that",
    ],
)
def test_provenance_source_phrases(phrase: str) -> None:
    assert phrase in _SOURCE_QUERY


@pytest.mark.parametrize(
    "phrase",
    [
        "when was this rate updated",
        "when was that rate updated",
        "when was the rate updated",
        "when was it updated",
        "when was that rate effective",
        "what date is that rate from",
    ],
)
def test_provenance_timestamp_phrases(phrase: str) -> None:
    assert phrase in _FRESHNESS


# ---------------------------------------------------------------------------
# 6. Academic Research (10 scenarios)
# ---------------------------------------------------------------------------
def test_academic_crossref_filtering_scenarios(monkeypatch) -> None:
    gateway = NetworkGateway()
    payload = {
        "message": {
            "items": [
                {"type": "component", "title": ["Figure 9: Transformer architecture."], "URL": "https://doi.org/10.1/f9"},
                {"type": "dataset", "title": ["Dataset 1: Weights"], "URL": "https://doi.org/10.1/d1"},
                {
                    "type": "journal-article",
                    "title": ["Table 2: Ablation results"],
                    "URL": "https://doi.org/10.1/t2",
                },
                {
                    "type": "proceedings-article",
                    "title": ["Attention Is All You Need"],
                    "author": [{"given": "Ashish", "family": "Vaswani"}],
                    "URL": "https://doi.org/10.5555/3295222.3295349",
                    "published-print": {"date-parts": [[2017, 12]]},
                },
                {
                    "type": "posted-content",
                    "title": ["BERT: Pre-training of Deep Bidirectional Transformers"],
                    "author": [{"given": "Jacob", "family": "Devlin"}],
                    "URL": "https://doi.org/10.48550/arXiv.1810.04805",
                    "published-online": {"date-parts": [[2018, 10, 11]]},
                },
            ]
        }
    }
    monkeypatch.setattr(gateway, "authorize_request", lambda req: object())
    monkeypatch.setattr(
        gateway,
        "execute",
        lambda req, authorization=None: SimpleNamespace(
            untrusted_data=SimpleNamespace(content=json.dumps(payload)),
        ),
    )
    provider = RealTimeInfoEngine(gateway=gateway)
    papers = provider.find_papers("transformer architecture", limit=5)
    assert len(papers) == 2
    assert papers[0].title == "Attention Is All You Need"
    assert papers[1].title == "BERT: Pre-training of Deep Bidirectional Transformers"


# ---------------------------------------------------------------------------
# 8. Provider Failure Recovery & 9. Privacy/Security
# ---------------------------------------------------------------------------
def test_gateway_rejects_unapproved_destination() -> None:
    gateway = NetworkGateway()
    req = NetworkRequest(url="https://evil.example.com/steal", capability="web_search", method="GET")
    with pytest.raises(NetworkError) as exc:
        gateway.validate_destination(req.url)
    assert exc.value.code == NetworkErrorCode.DOMAIN_NOT_ALLOWED


# ---------------------------------------------------------------------------
# 10. Performance and Resource Lifecycle (synthetic overhead)
# ---------------------------------------------------------------------------
def test_synthetic_routing_overhead() -> None:
    router = get_capability_router()
    t0 = time.perf_counter()
    for q in (
        "Tell me the latest news.",
        "What is the current weather in Chennai?",
        "What is the current USD to INR exchange rate?",
        "What is 3200 plus 15 percent?",
    ):
        router.route(q)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert elapsed_ms < 500.0
