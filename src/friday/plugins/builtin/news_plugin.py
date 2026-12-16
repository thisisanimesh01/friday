"""News Built-in Plugin for Friday.

Provides dedicated news feeds using NewsData.io API through NetworkGateway.
"""

from __future__ import annotations

from typing import Any, Optional

from friday.logger import get_logger
from friday.network.news import get_news, get_news_by_category, get_news_for_country
from friday.plugins.framework import (
    HealthState,
    PluginBase,
    PluginExecutionResult,
    PluginHealthResult,
    PluginManifest,
    PluginPermission,
    RiskLevel,
)

logger = get_logger("NewsPlugin")


def create_news_manifest() -> PluginManifest:
    return PluginManifest(
        plugin_id="news",
        name="Dedicated News Feeds",
        version="1.0.0",
        description="General, Indian, regional, technology and sports news via NewsData.io (free tier, 12-hour delay). Requires supervised activation.",
        author="Friday Team",
        entrypoint="friday.plugins.builtin.news_plugin:NewsPlugin",
        capabilities=["news_headlines", "news_category", "news_country"],
        permissions=[
            PluginPermission(
                scope="network:news_api",
                risk_level=RiskLevel.LOW,
                description="Queries newsdata.io via NetworkGateway for delayed news feeds",
                requires_network=True,
                requires_approval=False,
            )
        ],
        timeout_seconds=15.0,
        enabled_by_default=False,  # Requires explicit supervised activation
    )


class NewsPlugin(PluginBase):
    """Built-in News plugin integrating with NewsData.io adapter."""

    def __init__(self, manifest: Optional[PluginManifest] = None) -> None:
        super().__init__(manifest or create_news_manifest())

    def execute(self, action: str, **kwargs: Any) -> PluginExecutionResult:
        try:
            if action == "headlines":
                topic = kwargs.get("topic", "general").strip()
                limit = int(kwargs.get("limit", 10))
                res = get_news(topic=topic, limit=limit)
                return PluginExecutionResult(
                    self.manifest.plugin_id,
                    action,
                    True,
                    data={
                        "topic": topic,
                        "count": len(res.articles),
                        "articles": [a.to_dict() for a in res.articles],
                        "total_results": res.total_results,
                        "provider": res.provider,
                        "warning": res.warning,
                    },
                )
            elif action == "category":
                category = kwargs.get("category", "general").strip()
                country = kwargs.get("country")
                language = kwargs.get("language", "en")
                limit = int(kwargs.get("limit", 10))
                res = get_news_by_category(category=category, country=country, language=language, limit=limit)
                return PluginExecutionResult(
                    self.manifest.plugin_id,
                    action,
                    True,
                    data={
                        "category": category,
                        "country": country,
                        "language": language,
                        "count": len(res.articles),
                        "articles": [a.to_dict() for a in res.articles],
                        "total_results": res.total_results,
                        "provider": res.provider,
                        "warning": res.warning,
                    },
                )
            elif action == "country":
                country = kwargs.get("country", "in").strip().lower()
                category = kwargs.get("category")
                language = kwargs.get("language", "en")
                limit = int(kwargs.get("limit", 10))
                res = get_news_for_country(country=country, category=category, language=language, limit=limit)
                return PluginExecutionResult(
                    self.manifest.plugin_id,
                    action,
                    True,
                    data={
                        "country": country,
                        "category": category,
                        "language": language,
                        "count": len(res.articles),
                        "articles": [a.to_dict() for a in res.articles],
                        "total_results": res.total_results,
                        "provider": res.provider,
                        "warning": res.warning,
                    },
                )
            else:
                return PluginExecutionResult(
                    self.manifest.plugin_id,
                    action,
                    False,
                    error=f"Unknown action '{action}'. Supported: headlines, category, country.",
                )
        except Exception as e:
            return PluginExecutionResult(self.manifest.plugin_id, action, False, error=str(e))

    def health_check(self) -> PluginHealthResult:
        from friday.network.newsdata import get_newsdata_provider
        provider = get_newsdata_provider()
        if provider.enabled:
            return PluginHealthResult(
                plugin_id=self.manifest.plugin_id,
                state=HealthState.HEALTHY,
                message="News plugin active (NewsData.io enabled).",
            )
        return PluginHealthResult(
            plugin_id=self.manifest.plugin_id,
            state=HealthState.DEGRADED,
            message="News plugin inactive (NewsData.io disabled - requires supervised activation).",
        )
