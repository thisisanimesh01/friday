"""Weather Built-in Plugin for Friday.

Provides current conditions and forecasts using Open-Meteo REST API through NetworkGateway.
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

logger = get_logger("WeatherPlugin")


def create_weather_manifest() -> PluginManifest:
    return PluginManifest(
        plugin_id="weather",
        name="Live Weather & Forecasts",
        version="1.0.0",
        description="Public, keyless weather conditions and forecasts via Open-Meteo API.",
        author="Friday Team",
        entrypoint="friday.plugins.builtin.weather_plugin:WeatherPlugin",
        capabilities=["weather_current", "weather_forecast"],
        permissions=[
            PluginPermission(
                scope="network:weather_api",
                risk_level=RiskLevel.LOW,
                description="Queries api.open-meteo.com via NetworkGateway",
                requires_network=True,
                requires_approval=False,
            )
        ],
        timeout_seconds=10.0,
        enabled_by_default=True,
    )


class WeatherPlugin(PluginBase):
    """Built-in Weather plugin integrating with Open-Meteo adapter."""

    def __init__(self, manifest: Optional[PluginManifest] = None) -> None:
        super().__init__(manifest or create_weather_manifest())
        self._engine: Optional[RealTimeInfoEngine] = None

    def initialize(self) -> None:
        super().initialize()
        self._engine = get_realtime_engine()

    def execute(self, action: str, **kwargs: Any) -> PluginExecutionResult:
        if not self._engine:
            self.initialize()

        city = kwargs.get("city", "London").strip()
        if not city:
            city = "London"

        try:
            assert self._engine is not None
            report = self._engine.get_weather(city)
            return PluginExecutionResult(
                plugin_id=self.manifest.plugin_id,
                action=action,
                success=True,
                data={
                    "city": report.city,
                    "temperature_c": report.temperature_c,
                    "weather_description": report.weather_description,
                    "wind_speed_kmh": report.wind_speed_kmh,
                    "humidity_percent": report.humidity_percent,
                    "is_day": report.is_day,
                    "summary": f"{report.city}: {report.temperature_c}°C, {report.weather_description}, wind {report.wind_speed_kmh} km/h.",
                },
            )
        except Exception as e:
            return PluginExecutionResult(
                plugin_id=self.manifest.plugin_id,
                action=action,
                success=False,
                error=f"Weather lookup failed: {e}",
            )

    def health_check(self) -> PluginHealthResult:
        return PluginHealthResult(
            plugin_id=self.manifest.plugin_id,
            state=HealthState.HEALTHY,
            message="Weather plugin active and operational (Open-Meteo).",
        )

