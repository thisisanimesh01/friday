"""Phase 9.3.3 intelligent provider selection, health cooldown, and diagnostics tests."""

from __future__ import annotations

import time
from types import SimpleNamespace

import pytest

from friday.core.llm_providers import LLMRequest, MultiProviderLLMClient
from friday.core.provider_selector import (
    IntelligenceLevel,
    ProviderHealthTracker,
    ProviderSelector,
    classify_task,
)
from friday.privacy import (
    authorize_cloud_operation,
    authorize_provider,
    reset_provider_authorization,
    verify_zero_cost_eligibility,
)


# Authorize providers for test use (providers are disabled by default per F132).
# Full dispatch eligibility additionally requires per-operation authorization and
# verified zero-cost eligibility; both are established synthetically here, with no
# live request and no assumption that an API key implies billing approval.
# Re-established before every test (conftest resets the global registry between
# tests to prevent cross-test leakage).
@pytest.fixture(autouse=True)
def _authorize_test_providers():
    reset_provider_authorization()
    authorize_provider("gemini")
    authorize_cloud_operation("gemini", "inference")
    verify_zero_cost_eligibility("gemini")


def test_task_classification_levels() -> None:
    assert classify_task("3200 + 15%") == IntelligenceLevel.REFLEX
    assert classify_task("Hello Boss") == IntelligenceLevel.FAST
    assert classify_task("Explain in detail how HTTP/2 multiplexing works") == IntelligenceLevel.ADVANCED
    assert classify_task("Debug this Python traceback and refactor the loop") == IntelligenceLevel.DEEP


def test_paid_deepseek_requires_explicit_authorization() -> None:
    selector = ProviderSelector()
    env_no_auth = {"GROQ_API": "val1", "GEMINI_API": "val2", "DEEPSEEK_API": "val3"}
    assert selector.is_eligible("deepseek", env=env_no_auth) is False
    assert selector.is_eligible("gemini", env=env_no_auth) is True

    env_auth = {**env_no_auth, "DEEPSEEK_PAID_AUTHORIZED": "1"}
    assert selector.is_eligible("deepseek", env=env_auth) is True


def test_health_tracker_cooldown_and_recovery() -> None:
    tracker = ProviderHealthTracker(cooldown_seconds=10.0)
    assert tracker.is_available("gemini", now=100.0) is True
    tracker.record_failure("gemini", now=100.0)
    assert tracker.is_available("gemini", now=105.0) is False
    assert tracker.is_available("gemini", now=111.0) is True
    tracker.record_success("gemini", latency_ms=120.0)
    assert tracker.latency("gemini", 500.0) == 120.0


def test_multi_provider_client_records_cooldown_on_failure(monkeypatch) -> None:
    monkeypatch.setattr("friday.core.llm_providers.is_offline_mode", lambda: False)
    monkeypatch.setenv("GEMINI_API", "val2")
    selector = ProviderSelector(health=ProviderHealthTracker(cooldown_seconds=30.0))
    failing_gemini = SimpleNamespace(
        generate=lambda req: SimpleNamespace(ok=False, error="rate_limited", provider="gemini", model="", text="")
    )
    client = MultiProviderLLMClient(adapters={"gemini": failing_gemini}, selector=selector)
    res = client.generate(LLMRequest(prompt="Explain in detail"))
    assert res.ok is False
    assert selector.health.is_available("gemini") is False


def test_classifier_and_selector_synthetic_overhead() -> None:
    selector = ProviderSelector()
    env = {"GROQ_API": "val1", "GEMINI_API": "val2"}
    t0 = time.perf_counter()
    for _ in range(50):
        selector.rank("Debug this Python traceback", env=env)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert elapsed_ms < 200.0
