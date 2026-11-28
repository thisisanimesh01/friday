"""Academic Research Built-in Plugin for Friday.

Integrates with Crossref and arXiv API adapters for discovery of peer-reviewed papers.
"""

from __future__ import annotations

from typing import Any, Optional

from friday.logger import get_logger
from friday.network.realtime import RealTimeInfoEngine, get_realtime_engine
from friday.plugins.framework import (
    HealthState,
    PluginBase,
    PluginExecutionResult,
    PluginHealthResult,
    PluginManifest,
    PluginPermission,
    RiskLevel,
)

logger = get_logger("AcademicResearchPlugin")


def create_academic_research_manifest() -> PluginManifest:
    return PluginManifest(
        plugin_id="academic_research",
        name="Academic Research & Papers",
        version="1.0.0",
        description="Search scholarly articles, preprints, and research literature via Crossref and arXiv.",
        author="Friday Team",
        entrypoint="friday.plugins.builtin.academic_research_plugin:AcademicResearchPlugin",
        capabilities=["find_papers", "paper_citations"],
        permissions=[
            PluginPermission(
                scope="network:academic_api",
                risk_level=RiskLevel.LOW,
                description="Queries api.crossref.org and export.arxiv.org via NetworkGateway",
                requires_network=True,
                requires_approval=False,
            )
        ],
        timeout_seconds=15.0,
        enabled_by_default=True,
    )


class AcademicResearchPlugin(PluginBase):
    """Built-in Academic Research plugin."""

    def __init__(self, manifest: Optional[PluginManifest] = None) -> None:
        super().__init__(manifest or create_academic_research_manifest())
        self._engine: Optional[RealTimeInfoEngine] = None

    def initialize(self) -> None:
        super().initialize()
        self._engine = get_realtime_engine()

    def execute(self, action: str, **kwargs: Any) -> PluginExecutionResult:
        if not self._engine:
            self.initialize()

        query = kwargs.get("query", "").strip()
        if not query:
            return PluginExecutionResult(
                plugin_id=self.manifest.plugin_id,
                action=action,
                success=False,
                error="Parameter 'query' cannot be empty.",
            )

        limit = int(kwargs.get("limit", 5))

        try:
            assert self._engine is not None
            papers = self._engine.find_papers(query, limit=limit)
            out_papers = [
                {
                    "title": p.title,
                    "authors": p.authors,
                    "year": p.year,
                    "doi": p.doi,
                    "journal": p.journal,
                    "url": p.url,
                }
                for p in papers
            ]
            return PluginExecutionResult(
                plugin_id=self.manifest.plugin_id,
                action=action,
                success=True,
                data={"query": query, "count": len(out_papers), "papers": out_papers},
            )
        except Exception as e:
            return PluginExecutionResult(
                plugin_id=self.manifest.plugin_id,
                action=action,
                success=False,
                error=f"Academic paper search failed: {e}",
            )

    def health_check(self) -> PluginHealthResult:
        return PluginHealthResult(
            plugin_id=self.manifest.plugin_id,
            state=HealthState.HEALTHY,
            message="Academic research plugin active (Crossref adapter ready).",
        )

