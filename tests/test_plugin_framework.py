"""Unit and Integration tests for Friday Plugin Framework and Built-in Plugins."""

from __future__ import annotations

import pytest

from friday.plugins.builtin import default_plugin_manager
from friday.plugins.framework import (
    HealthState,
    PluginBase,
    PluginExecutionResult,
    PluginManager,
    PluginManifest,
    SafeCalculator,
)


def test_plugin_manifest_validation():
    manifest = PluginManifest(
        plugin_id="valid_plugin",
        name="Valid Plugin",
        version="1.0.0",
        description="A valid test plugin.",
        author="Tester",
        entrypoint="test.entry:Plugin",
    )
    manifest.validate()
    d = manifest.to_dict()
    assert d["plugin_id"] == "valid_plugin"
    assert d["version"] == "1.0.0"

    # Test invalid id
    with pytest.raises(ValueError, match="contains invalid characters"):
        bad_id = PluginManifest("bad id with spaces!", "Name", "1.0.0", "Desc", "Auth", "entry")
        bad_id.validate()

    # Test invalid version
    with pytest.raises(ValueError, match="semantic versioning"):
        bad_ver = PluginManifest("valid_id", "Name", "v1", "Desc", "Auth", "entry")
        bad_ver.validate()


def test_safe_calculator_ast_evaluation():
    # Basic arithmetic
    assert SafeCalculator.evaluate("2 + 2") == 4
    assert SafeCalculator.evaluate("10 - 4 * 2") == 2
    assert SafeCalculator.evaluate("(10 - 4) * 2") == 12
    assert SafeCalculator.evaluate("100 / 4") == 25.0
    assert SafeCalculator.evaluate("2 ** 8") == 256
    assert SafeCalculator.evaluate("10 % 3") == 1
    assert SafeCalculator.evaluate("-5 + 10") == 5

    # Division by zero
    with pytest.raises(ZeroDivisionError):
        SafeCalculator.evaluate("10 / 0")

    # Security check: eval, import, exec rejection
    with pytest.raises(ValueError, match="banned token"):
        SafeCalculator.evaluate("__import__('os').system('ls')")

    with pytest.raises(ValueError, match="banned token"):
        SafeCalculator.evaluate("open('/etc/passwd')")

    with pytest.raises(ValueError, match="banned token"):
        SafeCalculator.evaluate("eval('1+1')")


def test_plugin_manager_lifecycle():
    pm = PluginManager()

    manifest = PluginManifest(
        plugin_id="dummy",
        name="Dummy Plugin",
        version="1.0.0",
        description="Dummy test plugin.",
        author="Tester",
        entrypoint="dummy:Dummy",
    )

    class DummyPlugin(PluginBase):
        def execute(self, action: str, **kwargs):
            return PluginExecutionResult(
                plugin_id=self.manifest.plugin_id,
                action=action,
                success=True,
                data=f"hello {kwargs.get('name', 'world')}",
            )

    pm.register(DummyPlugin, manifest)
    assert pm.is_enabled("dummy") is True

    # Execute action
    res = pm.execute_action("dummy", "greet", name="friday")
    assert res.success is True
    assert res.data == "hello friday"

    # Disable plugin
    assert pm.disable_plugin("dummy") is True
    assert pm.is_enabled("dummy") is False
    res_disabled = pm.execute_action("dummy", "greet")
    assert res_disabled.success is False
    assert "disabled" in res_disabled.error.lower()

    # Re-enable plugin
    assert pm.enable_plugin("dummy") is True
    assert pm.is_enabled("dummy") is True
    res_enabled = pm.execute_action("dummy", "greet", name="friday")
    assert res_enabled.success is True

    # Health check
    h = pm.health_check("dummy")
    assert h.state == HealthState.HEALTHY

    # Unregister
    assert pm.unregister("dummy") is True
    assert pm.get_manifest("dummy") is None


def test_builtin_plugins_registration():
    plugins = default_plugin_manager.list_plugins()
    pids = [p["plugin_id"] for p in plugins]

    expected = [
        "github",
        "weather",
        "academic_research",
        "currency_exchange",
        "web_intelligence",
        "system_monitor",
        "workspace_manager",
        "calculator",
    ]
    for exp in expected:
        assert exp in pids

    # Test calculator action
    calc_res = default_plugin_manager.execute_action("calculator", "calculate", expression="50 * 2 + 10")
    assert calc_res.success is True
    assert calc_res.data["result"] == 110

    # Test system monitor action
    sys_res = default_plugin_manager.execute_action("system_monitor", "metrics")
    assert sys_res.success is True
    assert "memory_percent" in sys_res.data
    assert "cpu_percent" in sys_res.data


def test_plugin_failure_isolation():
    pm = PluginManager()

    manifest = PluginManifest(
        plugin_id="buggy",
        name="Buggy Plugin",
        version="1.0.0",
        description="Fails on purpose.",
        author="Tester",
        entrypoint="buggy:Buggy",
    )

    class BuggyPlugin(PluginBase):
        def execute(self, action: str, **kwargs):
            raise RuntimeError("Fatal internal calculation crash!")

    pm.register(BuggyPlugin, manifest)
    res = pm.execute_action("buggy", "crash")
    assert res.success is False
    assert "Fatal internal calculation crash!" in res.error
