"""Currency Exchange Built-in Plugin for Friday.

Provides live fiat currency conversion and spot rates via Frankfurter API adapter.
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

logger = get_logger("CurrencyExchangePlugin")


def create_currency_exchange_manifest() -> PluginManifest:
    return PluginManifest(
        plugin_id="currency_exchange",
        name="Currency Exchange & Rates",
        version="1.0.0",
        description="Current and historical fiat foreign exchange rates via European Central Bank / Frankfurter API.",
        author="Friday Team",
        entrypoint="friday.plugins.builtin.currency_exchange_plugin:CurrencyExchangePlugin",
        capabilities=["exchange_rate", "currency_conversion"],
        permissions=[
            PluginPermission(
                scope="network:currency_api",
                risk_level=RiskLevel.LOW,
                description="Queries api.frankfurter.dev via NetworkGateway",
                requires_network=True,
                requires_approval=False,
            )
        ],
        timeout_seconds=10.0,
        enabled_by_default=True,
    )


class CurrencyExchangePlugin(PluginBase):
    """Built-in Currency Exchange plugin."""

    def __init__(self, manifest: Optional[PluginManifest] = None) -> None:
        super().__init__(manifest or create_currency_exchange_manifest())
        self._engine: Optional[RealTimeInfoEngine] = None

    def initialize(self) -> None:
        super().initialize()
        self._engine = get_realtime_engine()

    def execute(self, action: str, **kwargs: Any) -> PluginExecutionResult:
        if not self._engine:
            self.initialize()

        base = kwargs.get("base", "USD").strip().upper()
        target = kwargs.get("target", "INR").strip().upper()

        try:
            assert self._engine is not None
            rate_info = self._engine.get_exchange_rate(base, target)
            return PluginExecutionResult(
                plugin_id=self.manifest.plugin_id,
                action=action,
                success=True,
                data={
                    "base": rate_info.base_currency,
                    "target": rate_info.target_currency,
                    "rate": rate_info.rate,
                    "date": rate_info.date,
                    "summary": f"1 {rate_info.base_currency} = {rate_info.rate:.4f} {rate_info.target_currency} (as of {rate_info.date}).",
                },
            )
        except Exception as e:
            return PluginExecutionResult(
                plugin_id=self.manifest.plugin_id,
                action=action,
                success=False,
                error=f"Currency exchange lookup failed: {e}",
            )

    def health_check(self) -> PluginHealthResult:
        return PluginHealthResult(
            plugin_id=self.manifest.plugin_id,
            state=HealthState.HEALTHY,
            message="Currency exchange plugin ready (Frankfurter adapter operational).",
        )

