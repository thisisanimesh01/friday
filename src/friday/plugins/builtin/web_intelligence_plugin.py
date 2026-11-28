"""Web Intelligence Built-in Plugin for Friday.

Unifies web search, website understanding, and research synthesis engines.
"""

from __future__ import annotations

from typing import Any, Optional

from friday.logger import get_logger
from friday.network.research import IntelligentResearchEngine
from friday.network.search import WebSearchEngine
from friday.network.website import WebsiteUnderstandingEngine
from friday.plugins.framework import (
    HealthState,
    PluginBase,
    PluginExecutionResult,
    PluginHealthResult,
    PluginManifest,
    PluginPermission,
    RiskLevel,
)

logger = get_logger("WebIntelligencePlugin")


def create_web_intelligence_manifest() -> PluginManifest:
    return PluginManifest(
        plugin_id="web_intelligence",
        name="Web Intelligence & Research",
        version="1.0.0",
        description="Unified search, website understanding, and multi-source research intelligence.",
        author="Friday Team",
        entrypoint="friday.plugins.builtin.web_intelligence_plugin:WebIntelligencePlugin",
        capabilities=["web_search", "website_read", "synthesize_research"],
        permissions=[
            PluginPermission(
                scope="network:web_search",
                risk_level=RiskLevel.LOW,
                description="Queries public web search engines and websites via NetworkGateway",
                requires_network=True,
                requires_approval=False,
            )
        ],
        timeout_seconds=30.0,
        enabled_by_default=True,
    )


class WebIntelligencePlugin(PluginBase):
    """Built-in Web Intelligence plugin."""

    def __init__(self, manifest: Optional[PluginManifest] = None) -> None:
        super().__init__(manifest or create_web_intelligence_manifest())
        self._search_engine: Optional[WebSearchEngine] = None
        self._website_engine: Optional[WebsiteUnderstandingEngine] = None
        self._research_engine: Optional[IntelligentResearchEngine] = None

    def initialize(self) -> None:
        super().initialize()
        self._search_engine = WebSearchEngine()
        self._website_engine = WebsiteUnderstandingEngine()
        self._research_engine = IntelligentResearchEngine(
            search_engine=self._search_engine,
            website_engine=self._website_engine,
        )

    def execute(self, action: str, **kwargs: Any) -> PluginExecutionResult:
        if not self._search_engine:
            self.initialize()

        try:
            if action == "search":
                query = kwargs.get("query", "").strip()
                if not query:
                    return PluginExecutionResult(self.manifest.plugin_id, action, False, error="Missing 'query'.")
                limit = int(kwargs.get("limit", 5))
                assert self._search_engine is not None
                res = self._search_engine.search(query, limit=limit)
                return PluginExecutionResult(
                    self.manifest.plugin_id,
                    action,
                    True,
                    data={"query": query, "count": len(res.results), "results": [r.to_dict() for r in res.results]},
                )
            elif action == "read_url":
                url = kwargs.get("url", "").strip()
                if not url:
                    return PluginExecutionResult(self.manifest.plugin_id, action, False, error="Missing 'url'.")
                assert self._website_engine is not None
                doc = self._website_engine.fetch_and_parse(url)
                return PluginExecutionResult(
                    self.manifest.plugin_id,
                    action,
                    True,
                    data={"title": doc.title, "url": doc.url, "word_count": doc.word_count, "excerpt": doc.text_content[:500]},
                )
            elif action == "research":
                topic = kwargs.get("topic", "").strip()
                if not topic:
                    return PluginExecutionResult(self.manifest.plugin_id, action, False, error="Missing 'topic'.")
                depth = kwargs.get("depth", "quick")
                assert self._research_engine is not None
                report = self._research_engine.conduct_research(topic, depth=depth)
                return PluginExecutionResult(
                    self.manifest.plugin_id,
                    action,
                    True,
                    data={
                        "topic": report.topic,
                        "summary": report.summary,
                        "sources_count": len(report.sources),
                        "findings": report.key_findings,
                    },
                )
            else:
                return PluginExecutionResult(
                    self.manifest.plugin_id,
                    action,
                    False,
                    error=f"Unknown action '{action}'. Supported: search, read_url, research.",
                )
        except Exception as e:
            return PluginExecutionResult(self.manifest.plugin_id, action, False, error=str(e))

    def health_check(self) -> PluginHealthResult:
        return PluginHealthResult(
            plugin_id=self.manifest.plugin_id,
            state=HealthState.HEALTHY,
            message="Web intelligence engines initialized and operational.",
        )
