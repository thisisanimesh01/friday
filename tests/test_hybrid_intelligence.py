"""Unit tests for Milestone 8.6: Hybrid Online/Offline Intelligence."""

from __future__ import annotations

import pytest

from friday.core import (
    CapabilityType,
    PrivacySensitivity,
    get_capability_router,
)
from friday.network.cache import FreshnessState, get_public_cache
from friday.network.circuit import CircuitState, get_connectivity_manager
from friday.plugins.framework import SafeCalculator
from friday.runtime_mode import (
    external_network_allowed,
    get_mode,
    is_hybrid_mode,
    is_offline_mode,
    is_online_mode,
    is_private_mode,
    set_mode,
)


def test_runtime_mode_transitions():
    set_mode("offline")
    assert get_mode() == "offline"
    assert is_offline_mode() is True
    assert external_network_allowed() is False

    set_mode("online")
    assert get_mode() == "online"
    assert is_online_mode() is True
    assert external_network_allowed() is True

    set_mode("hybrid")
    assert get_mode() == "hybrid"
    assert is_hybrid_mode() is True
    assert external_network_allowed() is True

    set_mode("private")
    assert get_mode() == "private"
    assert is_private_mode() is True
    assert external_network_allowed() is False

    with pytest.raises(ValueError):
        set_mode("unknown_mode")

    set_mode("offline")


def test_capability_router_classification():
    router = get_capability_router()

    # Math
    d_math = router.route("what is 12 * 12")
    assert d_math.intent == "calculate"
    assert d_math.primary_capability == CapabilityType.LOCAL_DETERMINISTIC
    assert d_math.requires_network is False
    assert d_math.latency_ms < 10.0

    # Privacy sensitivity
    d_priv = router.route("open ~/Desktop/me and she/passwords.txt")
    assert d_priv.privacy_sensitivity == PrivacySensitivity.RESTRICTED
    assert d_priv.authorized is False
    assert len(d_priv.plan) == 0

    # Weather (offline mode check)
    set_mode("offline")
    d_w = router.route("weather in London")
    assert d_w.intent == "get_weather"
    assert d_w.primary_capability == CapabilityType.EXTERNAL_API
    assert d_w.authorized is False
    assert d_w.fallback_available is True


def test_public_info_cache():
    cache = get_public_cache()
    cache.clear()

    # Public put & get
    ok = cache.put("weather", "London", "https://api.open-meteo.com", {"temp": 12.0})
    assert ok is True
    assert cache.size() == 1

    entry = cache.get("weather", "London")
    assert entry is not None
    assert entry.freshness_state == FreshnessState.CACHED

    # Sensitive query blocked
    assert cache.put("auth", "user password secret", "https://auth.com", {}) is False

    # Private mode blocks caching
    set_mode("private")
    assert cache.get("weather", "London") is None
    assert cache.put("test", "test", "https://example.com", {}) is False
    set_mode("offline")

    cache.clear()
    assert cache.size() == 0


def test_circuit_breaker_lifecycle():
    conn = get_connectivity_manager()
    cb = conn.get_circuit("test_unit_service")
    cb.reset()

    assert cb.state == CircuitState.CLOSED
    assert cb.allow_request()[0] is True

    # Failures trip circuit
    cb.record_failure("timeout")
    cb.record_failure("timeout")
    cb.record_failure("timeout")
    assert cb.state == CircuitState.OPEN
    assert cb.allow_request()[0] is False

    cb.reset()
    assert cb.state == CircuitState.CLOSED


def test_safe_calculator_ast_bounds():
    # Regular arithmetic
    assert SafeCalculator.evaluate("50 + 25 * 2") == 100
    assert SafeCalculator.evaluate("2 ** 8") == 256

    # Zero division
    with pytest.raises(ZeroDivisionError):
        SafeCalculator.evaluate("10 / 0")

    # Security injections
    with pytest.raises(ValueError):
        SafeCalculator.evaluate("__import__('os').system('ls')")
    with pytest.raises(ValueError):
        SafeCalculator.evaluate("eval('1+1')")

    # AST bounds
    with pytest.raises(ValueError):
        SafeCalculator.evaluate("1 + " * 30 + "1")
