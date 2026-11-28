"""Safe Calculator Built-in Plugin for Friday.

Evaluates mathematical calculations and expressions safely using Python AST without eval/exec.
"""

from __future__ import annotations

from typing import Any, Optional

from friday.logger import get_logger
from friday.plugins.framework import (
    HealthState,
    PluginBase,
    PluginExecutionResult,
    PluginHealthResult,
    PluginManifest,
    PluginPermission,
    RiskLevel,
    SafeCalculator,
)

logger = get_logger("CalculatorPlugin")


def create_calculator_manifest() -> PluginManifest:
    return PluginManifest(
        plugin_id="calculator",
        name="Safe Mathematical Calculator",
        version="1.0.0",
        description="Safe mathematical expression parser and evaluator using Python AST (no eval or exec).",
        author="Friday Team",
        entrypoint="friday.plugins.builtin.calculator_plugin:CalculatorPlugin",
        capabilities=["calculate", "math_eval"],
        permissions=[
            PluginPermission(
                scope="compute:math",
                risk_level=RiskLevel.LOW,
                description="In-memory AST parsing and mathematical computation",
                requires_network=False,
                requires_approval=False,
            )
        ],
        timeout_seconds=2.0,
        enabled_by_default=True,
    )


class CalculatorPlugin(PluginBase):
    """Built-in Calculator plugin."""

    def __init__(self, manifest: Optional[PluginManifest] = None) -> None:
        super().__init__(manifest or create_calculator_manifest())

    def execute(self, action: str, **kwargs: Any) -> PluginExecutionResult:
        expression = kwargs.get("expression", "").strip()
        if not expression:
            return PluginExecutionResult(
                plugin_id=self.manifest.plugin_id,
                action=action,
                success=False,
                error="Parameter 'expression' cannot be empty.",
            )

        try:
            val = SafeCalculator.evaluate(expression)
            return PluginExecutionResult(
                plugin_id=self.manifest.plugin_id,
                action=action,
                success=True,
                data={
                    "expression": expression,
                    "result": val,
                    "summary": f"{expression} = {val}",
                },
            )
        except Exception as e:
            return PluginExecutionResult(
                plugin_id=self.manifest.plugin_id,
                action=action,
                success=False,
                error=f"Calculation error: {e}",
            )

    def health_check(self) -> PluginHealthResult:
        # Run a quick sanity calculation
        try:
            ans = SafeCalculator.evaluate("2 + 2")
            assert ans == 4
            return PluginHealthResult(
                plugin_id=self.manifest.plugin_id,
                state=HealthState.HEALTHY,
                message="Calculator engine operational (AST verification passed).",
            )
        except Exception as e:
            return PluginHealthResult(
                plugin_id=self.manifest.plugin_id,
                state=HealthState.UNHEALTHY,
                message=f"Self-check calculation failed: {e}",
            )
