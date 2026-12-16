"""Phase 8.9 live runtime stabilization regression tests."""

from __future__ import annotations

import json
from types import SimpleNamespace

from friday.cognition.verification import _FRESHNESS, _SOURCE_QUERY
from friday.network.assessment import relevant
from friday.network.gateway import NetworkGateway
from friday.network.realtime import RealTimeInfoEngine


def test_news_relevance_matches_without_instruction_phrases():
    assert relevant("latest news headlines", "Global markets rally on central bank pause.")
    assert relevant("latest news about technology", "New technology chip architecture boosts inference efficiency.")
    assert relevant(
        "latest news about space exploration",
        "NASA prepares Artemis space mission for next year.",
    )


def test_currency_conversion_preserves_source_and_timestamp_follow_ups():
    assert "where did you get that exchange rate" in _SOURCE_QUERY
    assert "when was this rate updated" in _FRESHNESS


def test_crossref_excludes_figures_and_components(monkeypatch):
    gateway = NetworkGateway()
    payload = {
        "message": {
            "items": [
                {
                    "type": "component",
                    "title": ["Figure 9: Transformer architecture."],
                    "URL": "https://doi.org/10.1000/fig9",
                },
                {
                    "type": "journal-article",
                    "title": ["Figure 8: The Transformer architecture."],
                    "URL": "https://doi.org/10.1000/fig8",
                },
                {
                    "type": "proceedings-article",
                    "title": ["Attention Is All You Need"],
                    "author": [{"given": "Ashish", "family": "Vaswani"}],
                    "URL": "https://doi.org/10.5555/3295222.3295349",
                    "published-print": {"date-parts": [[2017, 12]]},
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
    assert len(papers) == 1
    assert papers[0].title == "Attention Is All You Need"
    assert papers[0].authors == ["Ashish Vaswani"]
    assert papers[0].published_date == "2017-12"
