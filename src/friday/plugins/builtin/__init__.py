"""Built-in Plugins Package for Friday.

Exports registries and auto-registers the 9 standard first-party plugins:
1. GitHub Plugin (`github`)
2. Weather Plugin (`weather`)
3. Academic Research Plugin (`academic_research`)
4. Currency Exchange Plugin (`currency_exchange`)
5. Web Intelligence Plugin (`web_intelligence`)
6. System Monitor Plugin (`system_monitor`)
7. Workspace Manager Plugin (`workspace_manager`)
8. Safe Calculator Plugin (`calculator`)
9. News Plugin (`news`) - Requires supervised activation
"""

from __future__ import annotations

from typing import List

from friday.plugins.builtin.academic_research_plugin import (
    AcademicResearchPlugin,
    create_academic_research_manifest,
)
from friday.plugins.builtin.calculator_plugin import CalculatorPlugin, create_calculator_manifest
from friday.plugins.builtin.currency_exchange_plugin import (
    CurrencyExchangePlugin,
    create_currency_exchange_manifest,
)
from friday.plugins.builtin.github_plugin import GitHubPlugin, create_github_manifest
from friday.plugins.builtin.news_plugin import NewsPlugin, create_news_manifest
from friday.plugins.builtin.system_monitor_plugin import (
    SystemMonitorPlugin,
    create_system_monitor_manifest,
)
from friday.plugins.builtin.weather_plugin import WeatherPlugin, create_weather_manifest
from friday.plugins.builtin.web_intelligence_plugin import (
    WebIntelligencePlugin,
    create_web_intelligence_manifest,
)
from friday.plugins.builtin.workspace_manager_plugin import (
    WorkspaceManagerPlugin,
    create_workspace_manager_manifest,
)
from friday.plugins.framework import PluginManager, default_plugin_manager


def register_builtin_plugins(manager: PluginManager = default_plugin_manager) -> List[str]:
    """Register all 9 official built-in plugins into the given PluginManager."""
    manager.register(GitHubPlugin, create_github_manifest())
    manager.register(WeatherPlugin, create_weather_manifest())
    manager.register(AcademicResearchPlugin, create_academic_research_manifest())
    manager.register(CurrencyExchangePlugin, create_currency_exchange_manifest())
    manager.register(WebIntelligencePlugin, create_web_intelligence_manifest())
    manager.register(SystemMonitorPlugin, create_system_monitor_manifest())
    manager.register(WorkspaceManagerPlugin, create_workspace_manager_manifest())
    manager.register(CalculatorPlugin, create_calculator_manifest())
    manager.register(NewsPlugin, create_news_manifest())

    return [
        "github",
        "weather",
        "academic_research",
        "currency_exchange",
        "web_intelligence",
        "system_monitor",
        "workspace_manager",
        "calculator",
        "news",
    ]


# Auto-register upon import
register_builtin_plugins(default_plugin_manager)
