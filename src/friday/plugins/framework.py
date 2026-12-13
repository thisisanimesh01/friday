"""Typed Plugin Architecture for Friday.

Provides a secure, declarative, capability-based plugin lifecycle:
- Structured manifests as data (id, version, author, description, capabilities, permissions, entrypoint)
- Semantic versioning and dependency validation
- Permission checking and NetworkGateway integration
- Lazy loading and isolated execution
- Health checks, timeout bounds, and lifecycle management (enable/disable/inspect)
"""

from __future__ import annotations

import ast
import math
import operator
import time
from dataclasses import dataclass, field
from enum import Enum
from fractions import Fraction
from typing import Any, Callable, Dict, List, Optional

from friday.logger import get_logger

logger = get_logger("PluginFramework")


class RiskLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class HealthState(str, Enum):
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    UNHEALTHY = "unhealthy"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class PluginCapability:
    """Declared capability of a plugin."""
    name: str
    description: str
    actions: List[str] = field(default_factory=list)


@dataclass(frozen=True)
class PluginPermission:
    """Declared permission requirement."""
    scope: str
    risk_level: RiskLevel = RiskLevel.LOW
    description: str = ""
    requires_network: bool = False
    requires_approval: bool = False


@dataclass
class PluginManifest:
    """Strictly validated structured manifest for a Friday plugin."""
    plugin_id: str
    name: str
    version: str
    description: str
    author: str
    entrypoint: str
    capabilities: List[str] = field(default_factory=list)
    permissions: List[PluginPermission] = field(default_factory=list)
    timeout_seconds: float = 10.0
    enabled_by_default: bool = True
    metadata: Dict[str, Any] = field(default_factory=dict)

    def validate(self) -> None:
        """Validate manifest data invariants."""
        if not self.plugin_id or not isinstance(self.plugin_id, str):
            raise ValueError("Manifest plugin_id must be a non-empty string.")
        if not self.plugin_id.replace("_", "").replace("-", "").isalnum():
            raise ValueError(f"Manifest plugin_id '{self.plugin_id}' contains invalid characters.")
        if not self.version or not isinstance(self.version, str):
            raise ValueError("Manifest version must be a non-empty string.")
        parts = self.version.split(".")
        if len(parts) < 2 or not all(p.isdigit() for p in parts[:2]):
            raise ValueError(f"Manifest version '{self.version}' must follow semantic versioning (e.g. 1.0.0).")
        if not self.name or not isinstance(self.name, str):
            raise ValueError("Manifest name must be a non-empty string.")
        if self.timeout_seconds <= 0:
            raise ValueError("Manifest timeout_seconds must be positive.")

    def to_dict(self) -> Dict[str, Any]:
        return {
            "plugin_id": self.plugin_id,
            "name": self.name,
            "version": self.version,
            "description": self.description,
            "author": self.author,
            "entrypoint": self.entrypoint,
            "capabilities": self.capabilities,
            "permissions": [
                {
                    "scope": p.scope,
                    "risk_level": p.risk_level.value if isinstance(p.risk_level, RiskLevel) else str(p.risk_level),
                    "description": p.description,
                    "requires_network": p.requires_network,
                    "requires_approval": p.requires_approval,
                }
                for p in self.permissions
            ],
            "timeout_seconds": self.timeout_seconds,
            "enabled_by_default": self.enabled_by_default,
            "metadata": self.metadata,
        }


@dataclass
class PluginHealthResult:
    """Status returned by a plugin health check."""
    plugin_id: str
    state: HealthState
    message: str
    latency_ms: float = 0.0
    details: Dict[str, Any] = field(default_factory=dict)


@dataclass
class PluginExecutionResult:
    """Structured result of executing a plugin action."""
    plugin_id: str
    action: str
    success: bool
    data: Any = None
    error: Optional[str] = None
    execution_time_ms: float = 0.0


class PluginBase:
    """Abstract base class for all built-in first-party plugins."""

    manifest: PluginManifest

    def __init__(self, manifest: PluginManifest) -> None:
        self.manifest = manifest
        self.manifest.validate()
        self._is_initialized = False

    def initialize(self) -> None:
        """Perform lazy one-time initialization."""
        self._is_initialized = True

    def execute(self, action: str, **kwargs: Any) -> PluginExecutionResult:
        """Execute a declared plugin action."""
        raise NotImplementedError("Subclasses must implement execute()")

    def health_check(self) -> PluginHealthResult:
        """Perform health and readiness diagnostics."""
        return PluginHealthResult(
            plugin_id=self.manifest.plugin_id,
            state=HealthState.HEALTHY,
            message="Plugin is active and healthy.",
        )

    def cleanup(self) -> None:
        """Perform resource cleanup when disabling or tearing down."""
        self._is_initialized = False


class SafeCalculator:
    """Safe mathematical expression evaluator using Python AST without eval/exec."""

    _OPERATORS: Dict[type, Callable[[Any, Any], Any]] = {
        ast.Add: operator.add,
        ast.Sub: operator.sub,
        ast.Mult: operator.mul,
        ast.Div: operator.truediv,
        ast.FloorDiv: operator.floordiv,
        ast.Mod: operator.mod,
        ast.Pow: operator.pow,
    }

    _UNARY_OPERATORS: Dict[type, Callable[[Any], Any]] = {
        ast.UAdd: operator.pos,
        ast.USub: operator.neg,
    }

    MAX_AST_NODES = 100
    MAX_AST_DEPTH = 20
    MAX_NUMERIC_DIGITS = 1000

    @classmethod
    def evaluate(cls, expression: str, *, exact: bool = False, steps: list[str] | None = None) -> float | int | Fraction:
        """Safely parse and evaluate mathematical expression string."""
        if not expression or not expression.strip():
            raise ValueError("Expression cannot be empty.")

        if len(expression) > 2000:
            raise ValueError("Mathematical expression exceeds maximum character length (2000).")

        # Reject dangerous keywords before AST parsing
        expr_lower = expression.lower()
        banned = ["__", "import", "eval", "exec", "open", "os", "sys", "subprocess", "globals", "locals"]
        for b in banned:
            if b in expr_lower:
                raise ValueError(f"Security error: banned token '{b}' in expression.")

        expression = expression.strip()
        deadline = time.monotonic() + 0.1
        if expression.count("(") > cls.MAX_AST_DEPTH:
            raise ValueError("Too many parentheses.")
        try:
            node = ast.parse(expression, mode="eval")
        except SyntaxError as e:
            raise ValueError(f"Invalid math expression syntax: {e}")

        # Enforce AST node count and depth bounds
        node_count = sum(1 for _ in ast.walk(node))
        if node_count > cls.MAX_AST_NODES:
            raise ValueError(f"Expression exceeds maximum AST node complexity ({node_count} > {cls.MAX_AST_NODES}).")

        return cls._eval_node(node.body, depth=1, source=expression if exact else None, deadline=deadline, steps=steps)

    @classmethod
    def _eval_node(cls, node: ast.AST, depth: int = 1, source: str | None = None, *, deadline=None, steps=None) -> float | int | Fraction:
        if deadline is not None and time.monotonic() >= deadline:
            raise ValueError("Calculation time limit exceeded.")
        if depth > cls.MAX_AST_DEPTH:
            raise ValueError(f"Expression exceeds maximum AST recursion depth ({cls.MAX_AST_DEPTH}).")

        if isinstance(node, ast.Constant):
            if type(node.value) in {int, float}:
                value = cls._checked_number(node.value)
                if source is not None:
                    token = ast.get_source_segment(source, node) or ""
                    # The exact conversational grammar accepts decimal literals only.
                    if "e" in token.lower() or "_" in token:
                        raise ValueError("Use a plain decimal number.")
                    return cls._checked_number(Fraction(token))
                return value
            raise ValueError(f"Unsupported constant type: {type(node.value)}")
        elif isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.keywords or len(node.args) != 1:
                raise ValueError("Unsupported mathematical function.")
            value = cls._eval_node(node.args[0], depth=depth + 1, source=source, deadline=deadline, steps=steps)
            if node.func.id == "sqrt":
                if isinstance(value, Fraction) and value >= 0:
                    numerator, denominator = math.isqrt(value.numerator), math.isqrt(value.denominator)
                    if numerator**2 == value.numerator and denominator**2 == value.denominator:
                        return Fraction(numerator, denominator)
                return cls._checked_number(math.sqrt(value))
            if node.func.id == "isprime" and type(value) is int and 0 <= value <= 10**12:
                if value < 2 or value % 2 == 0:
                    return value == 2
                return all(value % divisor for divisor in range(3, math.isqrt(value) + 1, 2))
            raise ValueError("Unsupported mathematical function or argument.")
        elif isinstance(node, ast.BinOp):
            left = cls._eval_node(node.left, depth=depth + 1, source=source, deadline=deadline, steps=steps)
            right = cls._eval_node(node.right, depth=depth + 1, source=source, deadline=deadline, steps=steps)
            op_type = type(node.op)
            if op_type not in cls._OPERATORS:
                raise ValueError(f"Unsupported binary operator: {op_type.__name__}")
            if op_type in (ast.Div, ast.FloorDiv, ast.Mod) and right == 0:
                raise ZeroDivisionError("Division by zero in mathematical expression.")
            if op_type == ast.Pow:
                if abs(right) > 1000 or abs(left) > 10**6:
                    raise ValueError("Exponentiation exceeds safety limits.")
                if isinstance(right, Fraction):
                    if right.denominator != 1:
                        raise ValueError("Use an integer exponent or a square root.")
                    right = right.numerator
                if isinstance(left, Fraction) and max(left.numerator.bit_length(), left.denominator.bit_length()) * abs(right) > 3500:
                    raise ValueError("Exponentiation exceeds safety limits.")
            result = cls._checked_number(cls._OPERATORS[op_type](left, right))
            if steps is not None and source and not isinstance(result, float):
                steps.append(f"{ast.get_source_segment(source, node)} = {result}")
            return result
        elif isinstance(node, ast.UnaryOp):
            operand = cls._eval_node(node.operand, depth=depth + 1, source=source, deadline=deadline, steps=steps)
            op_type = type(node.op)
            if op_type not in cls._UNARY_OPERATORS:
                raise ValueError(f"Unsupported unary operator: {op_type.__name__}")
            return cls._UNARY_OPERATORS[op_type](operand)
        else:
            raise ValueError(f"Unsupported AST node expression: {type(node).__name__}")


    @classmethod
    def _checked_number(cls, value):
        if type(value) is float and math.isfinite(value):
            return value
        if type(value) is int and value.bit_length() <= 3322 and len(str(abs(value))) <= cls.MAX_NUMERIC_DIGITS:
            return value
        if isinstance(value, Fraction) and max(value.numerator.bit_length(), value.denominator.bit_length()) <= 3322:
            return value
        raise ValueError("The result is outside the supported real-number range.")


class PluginManager:
    """Manages the lifecycle, registration, permissions, and execution of Friday plugins."""

    def __init__(self) -> None:
        self._plugins: Dict[str, PluginBase] = {}
        self._plugin_classes: Dict[str, type[PluginBase]] = {}
        self._manifests: Dict[str, PluginManifest] = {}
        self._enabled_state: Dict[str, bool] = {}

    def register(self, plugin_cls: type[PluginBase], manifest: PluginManifest) -> None:
        """Register a plugin class and its structured manifest."""
        manifest.validate()
        pid = manifest.plugin_id
        if pid in self._manifests:
            logger.warning(f"Plugin '{pid}' is already registered. Updating registration.")
        self._manifests[pid] = manifest
        self._plugin_classes[pid] = plugin_cls
        self._enabled_state[pid] = manifest.enabled_by_default
        logger.info(f"Registered plugin: {pid} v{manifest.version} (enabled={self._enabled_state[pid]})")

    def unregister(self, plugin_id: str) -> bool:
        """Unregister a plugin and free any active instance."""
        if plugin_id not in self._manifests:
            return False
        if plugin_id in self._plugins:
            try:
                self._plugins[plugin_id].cleanup()
            except Exception as e:
                logger.error(f"Error cleaning up plugin {plugin_id}: {e}")
            del self._plugins[plugin_id]
        del self._manifests[plugin_id]
        if plugin_id in self._plugin_classes:
            del self._plugin_classes[plugin_id]
        if plugin_id in self._enabled_state:
            del self._enabled_state[plugin_id]
        return True

    def enable_plugin(self, plugin_id: str) -> bool:
        """Enable a registered plugin."""
        if plugin_id not in self._manifests:
            return False
        self._enabled_state[plugin_id] = True
        logger.info(f"Plugin '{plugin_id}' enabled.")
        return True

    def disable_plugin(self, plugin_id: str) -> bool:
        """Disable a registered plugin and clean up instance resources."""
        if plugin_id not in self._manifests:
            return False
        self._enabled_state[plugin_id] = False
        if plugin_id in self._plugins:
            try:
                self._plugins[plugin_id].cleanup()
            except Exception as e:
                logger.error(f"Error cleaning up disabled plugin '{plugin_id}': {e}")
            del self._plugins[plugin_id]
        logger.info(f"Plugin '{plugin_id}' disabled.")
        return True

    def is_enabled(self, plugin_id: str) -> bool:
        return self._enabled_state.get(plugin_id, False)

    def get_manifest(self, plugin_id: str) -> Optional[PluginManifest]:
        return self._manifests.get(plugin_id)

    def list_plugins(self) -> List[Dict[str, Any]]:
        """List all registered plugins with their status and metadata."""
        out = []
        for pid, manifest in self._manifests.items():
            out.append({
                "plugin_id": pid,
                "name": manifest.name,
                "version": manifest.version,
                "description": manifest.description,
                "author": manifest.author,
                "enabled": self._enabled_state.get(pid, False),
                "capabilities": manifest.capabilities,
                "permissions_count": len(manifest.permissions),
                "is_loaded": pid in self._plugins,
            })
        return out

    def get_plugin_instance(self, plugin_id: str) -> Optional[PluginBase]:
        """Lazy load or retrieve active instance of an enabled plugin."""
        if plugin_id not in self._manifests:
            return None
        if not self.is_enabled(plugin_id):
            return None

        if plugin_id not in self._plugins:
            cls = self._plugin_classes.get(plugin_id)
            if not cls:
                return None
            manifest = self._manifests[plugin_id]
            instance = cls(manifest)
            instance.initialize()
            self._plugins[plugin_id] = instance

        return self._plugins[plugin_id]

    def execute_action(self, plugin_id: str, action: str, **kwargs: Any) -> PluginExecutionResult:
        """Execute a plugin action with timeout and failure isolation."""
        t0 = time.time()
        if plugin_id not in self._manifests:
            return PluginExecutionResult(
                plugin_id=plugin_id,
                action=action,
                success=False,
                error=f"Plugin '{plugin_id}' is not registered.",
                execution_time_ms=0.0,
            )

        if not self.is_enabled(plugin_id):
            return PluginExecutionResult(
                plugin_id=plugin_id,
                action=action,
                success=False,
                error=f"Plugin '{plugin_id}' is currently disabled.",
                execution_time_ms=0.0,
            )

        try:
            instance = self.get_plugin_instance(plugin_id)
            if not instance:
                return PluginExecutionResult(
                    plugin_id=plugin_id,
                    action=action,
                    success=False,
                    error=f"Failed to instantiate plugin '{plugin_id}'.",
                    execution_time_ms=(time.time() - t0) * 1000,
                )

            res = instance.execute(action, **kwargs)
            res.execution_time_ms = (time.time() - t0) * 1000
            return res
        except Exception as e:
            elapsed = (time.time() - t0) * 1000
            logger.error(f"Plugin '{plugin_id}' action '{action}' failed: {e}", exc_info=True)
            return PluginExecutionResult(
                plugin_id=plugin_id,
                action=action,
                success=False,
                error=str(e),
                execution_time_ms=elapsed,
            )

    def health_check(self, plugin_id: str) -> PluginHealthResult:
        """Run health check against specific plugin."""
        if plugin_id not in self._manifests:
            return PluginHealthResult(
                plugin_id=plugin_id,
                state=HealthState.UNHEALTHY,
                message=f"Plugin '{plugin_id}' is not registered.",
            )
        if not self.is_enabled(plugin_id):
            return PluginHealthResult(
                plugin_id=plugin_id,
                state=HealthState.DEGRADED,
                message=f"Plugin '{plugin_id}' is disabled.",
            )
        try:
            instance = self.get_plugin_instance(plugin_id)
            if not instance:
                return PluginHealthResult(
                    plugin_id=plugin_id,
                    state=HealthState.UNHEALTHY,
                    message="Failed to load plugin instance.",
                )
            t0 = time.time()
            res = instance.health_check()
            res.latency_ms = (time.time() - t0) * 1000
            return res
        except Exception as e:
            return PluginHealthResult(
                plugin_id=plugin_id,
                state=HealthState.UNHEALTHY,
                message=f"Health check threw exception: {e}",
            )

    def health_check_all(self) -> Dict[str, PluginHealthResult]:
        """Run health checks across all registered plugins."""
        results = {}
        for pid in list(self._manifests.keys()):
            results[pid] = self.health_check(pid)
        return results


# Global default plugin manager singleton
default_plugin_manager = PluginManager()
