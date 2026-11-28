"""System Monitor Built-in Plugin for Friday.

Provides local macOS hardware telemetry, CPU, RAM, disk metrics, and battery state.
"""

from __future__ import annotations

import shutil
from typing import Any, Optional

import psutil

from friday.logger import get_logger
from friday.plugins.framework import (
    HealthState,
    PluginBase,
    PluginExecutionResult,
    PluginHealthResult,
    PluginManifest,
    PluginPermission,
    RiskLevel,
)

logger = get_logger("SystemMonitorPlugin")


def create_system_monitor_manifest() -> PluginManifest:
    return PluginManifest(
        plugin_id="system_monitor",
        name="System & Hardware Monitor",
        version="1.0.0",
        description="Local macOS hardware metrics, CPU/memory consumption, and disk status.",
        author="Friday Team",
        entrypoint="friday.plugins.builtin.system_monitor_plugin:SystemMonitorPlugin",
        capabilities=["system_metrics", "battery_status", "disk_usage"],
        permissions=[
            PluginPermission(
                scope="system:read_telemetry",
                risk_level=RiskLevel.LOW,
                description="Read local system resource metrics without network access",
                requires_network=False,
                requires_approval=False,
            )
        ],
        timeout_seconds=5.0,
        enabled_by_default=True,
    )


class SystemMonitorPlugin(PluginBase):
    """Built-in System Monitor plugin."""

    def __init__(self, manifest: Optional[PluginManifest] = None) -> None:
        super().__init__(manifest or create_system_monitor_manifest())

    def execute(self, action: str, **kwargs: Any) -> PluginExecutionResult:
        try:
            cpu_pct = psutil.cpu_percent(interval=0.1)
            mem = psutil.virtual_memory()
            disk = shutil.disk_usage("/")
            battery = psutil.sensors_battery()

            data = {
                "cpu_percent": cpu_pct,
                "memory_used_gb": round((mem.total - mem.available) / (1024**3), 2),
                "memory_total_gb": round(mem.total / (1024**3), 2),
                "memory_percent": mem.percent,
                "disk_free_gb": round(disk.free / (1024**3), 2),
                "disk_total_gb": round(disk.total / (1024**3), 2),
                "battery_percent": battery.percent if battery else None,
                "power_plugged": battery.power_plugged if battery else True,
            }
            return PluginExecutionResult(
                plugin_id=self.manifest.plugin_id,
                action=action,
                success=True,
                data=data,
            )
        except Exception as e:
            return PluginExecutionResult(
                plugin_id=self.manifest.plugin_id,
                action=action,
                success=False,
                error=f"Failed to gather system metrics: {e}",
            )

    def health_check(self) -> PluginHealthResult:
        return PluginHealthResult(
            plugin_id=self.manifest.plugin_id,
            state=HealthState.HEALTHY,
            message="System monitor operational. Hardware telemetry readable.",
        )
