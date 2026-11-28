"""Unit and integration tests for Milestone 8.3: Intelligent Web Research & Real-Time Info."""

from friday.macos.registry import create_default_registry
from friday.macos.router import route_macos_intent
from friday.network.realtime import RealTimeInfoEngine
from friday.network.research import (
    EvidenceItem,
    IntelligentResearchEngine,
    ResearchDepth,
    ResearchReport,
)


def test_research_depth_source_limits():
    assert ResearchDepth.QUICK.source_limit == 3
    assert ResearchDepth.STANDARD.source_limit == 5
    assert ResearchDepth.DEEP.source_limit == 10


def test_topic_decomposition():
    engine = IntelligentResearchEngine()
    subqs = engine.decompose_topic("What is Quantum Computing?", ResearchDepth.STANDARD)
    assert len(subqs) >= 2
    assert any("Quantum Computing" in q for q in subqs)


def test_conduct_research_dry_run():
    engine = IntelligentResearchEngine()
    report = engine.conduct_research("Artificial Intelligence Safety", depth=ResearchDepth.QUICK, dry_run=True)
    assert isinstance(report, ResearchReport)
    assert report.dry_run is True
    assert len(report.sources_consulted) >= 1
    assert len(report.evidence) >= 1
    assert "Artificial Intelligence Safety" in report.topic
    assert report.evidence[0].confidence > 0.0

    md = report.to_markdown()
    assert "# Research Report:" in md
    assert "Artificial Intelligence Safety" in md


def test_evidence_item_structure():
    item = EvidenceItem(
        claim="Neural models require bounded context",
        source_url="https://example.com/test",
        source_title="Test Title",
        direct_quotation="Neural models require bounded context to prevent drift.",
        domain="example.com",
        confidence=0.92,
        freshness="2026-11-28",
    )
    d = item.to_dict()
    assert d["claim"] == "Neural models require bounded context"
    assert d["domain"] == "example.com"
    assert d["confidence"] == 0.92


def test_realtime_weather_dry_run():
    engine = RealTimeInfoEngine()
    report = engine.get_weather("Delhi", dry_run=True)
    assert report.city == "Delhi"
    assert report.condition == "[DRY_RUN]"
    assert report.source_url.startswith("https://api.open-meteo.com")


def test_realtime_exchange_rate_dry_run():
    engine = RealTimeInfoEngine()
    report = engine.get_exchange_rate("USD", "INR", dry_run=True)
    assert report.base_currency == "USD"
    assert report.target_currency == "INR"
    assert report.rate == 1.0


def test_realtime_papers_dry_run():
    engine = RealTimeInfoEngine()
    papers = engine.find_papers("Attention Is All You Need", dry_run=True)
    assert len(papers) == 1
    assert papers[0].title == "[DRY_RUN Paper]"


def test_action_registry_milestone_8_3_actions():
    reg = create_default_registry()
    actions = [
        "research_topic",
        "get_weather",
        "get_news",
        "find_papers",
        "get_exchange_rate",
        "fact_check",
    ]
    for act in actions:
        assert reg.get(act) is not None, f"Action {act} not registered in ActionRegistry"


def test_router_milestone_8_3_intents():
    queries = [
        ("research quantum computing algorithms", "research_topic"),
        ("weather in Tokyo", "get_weather"),
        ("mausam kaisa hai in Mumbai", "get_weather"),
        ("latest news on semiconductors", "get_news"),
        ("find papers on transformer attention", "find_papers"),
        ("exchange rate for USD to INR", "get_exchange_rate"),
        ("fact check earth is flat", "fact_check"),
    ]
    for q, expected_action in queries:
        matched, res = route_macos_intent(q, dry_run=True)
        assert matched is True, f"Failed to match intent for '{q}'"
        assert res is not None
        assert res.action_name == expected_action
