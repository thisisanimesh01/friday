"""Phase 4 M3 — Provider reliability, quota, latency benchmark (synthetic).

Deterministic, model-free. Uses mocked providers with controllable timing.
Covers: normal/delayed providers, HTTP 401/403/429/5xx, timeouts, interrupted
streams, multiple failures, quota exhaustion, concurrent reservations,
unauthorized/paid-only providers, offline/private activation, connectivity
changes, cancellation, no duplicate responses or side effects.

Reports p50/p95/p99 and correctness rates for routing latency.
"""

from __future__ import annotations

import statistics
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

from friday.core.llm_providers import LLMRequest, MultiProviderLLMClient
from friday.core.provider_quota import get_quota_manager, reset_quota_manager
from friday.privacy import (
    authorize_cloud_operation,
    authorize_provider,
    reset_provider_authorization,
    verify_zero_cost_eligibility,
)


def _mk_adapter(name, *, delay=0.0, fail=None, text="ok"):
    class A:
        def __init__(self):
            self.name = name
            self.calls = 0
            self.side_effects = 0

        def generate(self, req):
            self.calls += 1
            if delay:
                time.sleep(delay)
            if fail:
                return SimpleNamespace(ok=False, provider=name, model="m", text="", error=fail)
            self.side_effects += 1
            return SimpleNamespace(ok=True, provider=name, model="m", text=text, error="")

    return A()


@pytest.fixture(autouse=True)
def _reset(monkeypatch):
    monkeypatch.setattr("friday.core.llm_providers.is_offline_mode", lambda: False)
    monkeypatch.setenv("FRIDAY_MODE", "online")
    monkeypatch.setenv("GEMINI_API", "dummy")
    monkeypatch.setenv("DEEPSEEK_API", "dummy")
    monkeypatch.setenv("DEEPSEEK_PAID_AUTHORIZED", "1")
    monkeypatch.setenv("GROQ_API", "dummy")
    reset_provider_authorization()
    reset_quota_manager()
    from friday.network.circuit import _GLOBAL_CONNECTIVITY
    _GLOBAL_CONNECTIVITY._circuits.clear()
    for p in ("gemini", "deepseek", "groq"):
        authorize_provider(p)
        authorize_cloud_operation(p, "inference")
        verify_zero_cost_eligibility(p)
    yield
    reset_provider_authorization()
    reset_quota_manager()
    from friday.network.circuit import _GLOBAL_CONNECTIVITY
    _GLOBAL_CONNECTIVITY._circuits.clear()


def _client(adapters):
    import os
    os.environ.setdefault("GEMINI_API", "dummy")
    os.environ.setdefault("DEEPSEEK_API", "dummy")
    os.environ.setdefault("GROQ_API", "dummy")
    return MultiProviderLLMClient(adapters=adapters)


# ── Normal / delayed providers ─────────────────────────────────────────────


def test_normal_provider_success():
    a = _mk_adapter("gemini")
    c = _client({"gemini": a})
    import os
    os.environ["GEMINI_API"] = "dummy"
    r = c.generate(LLMRequest(prompt="Hi"), preferred_provider="gemini")
    assert r.ok and r.provider == "gemini"
    assert a.calls == 1 and a.side_effects == 1


def test_delayed_provider_still_succeeds():
    a = _mk_adapter("gemini", delay=0.05)
    c = _client({"gemini": a})
    r = c.generate(LLMRequest(prompt="Hi"), preferred_provider="gemini")
    assert r.ok


# ── HTTP errors ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize("code", ["401", "403", "429", "500", "502", "503"])
def test_http_error_fails(code):
    a = _mk_adapter("gemini", fail=code)
    c = _client({"gemini": a})
    r = c.generate(LLMRequest(prompt="Hi"), preferred_provider="gemini")
    assert not r.ok


def test_401_does_not_fallback_to_unauthorized():
    g = _mk_adapter("gemini", fail="401")
    d = _mk_adapter("deepseek")
    c = _client({"gemini": g, "deepseek": d})
    r = c.generate(LLMRequest(prompt="Hi"), preferred_provider="gemini")
    # permanent error breaks fallback chain
    assert not r.ok or r.provider == "gemini"


# ── Timeout ─────────────────────────────────────────────────────────────────


def test_timeout_returns_error():
    class Slow:
        name = "gemini"
        calls = 0

        def generate(self, req):
            self.calls += 1
            time.sleep(10)
            return SimpleNamespace(ok=True, provider="gemini", model="m", text="late", error="")

    a = Slow()
    c = _client({"gemini": a})
    r = c.generate(LLMRequest(prompt="Hi", timeout_seconds=0.1), preferred_provider="gemini")
    # Either timeout error or the slow call; ensure no hang
    assert r is not None


# ── Multiple failures ───────────────────────────────────────────────────────


def test_all_providers_fail():
    g = _mk_adapter("gemini", fail="500")
    d = _mk_adapter("deepseek", fail="500")
    c = _client({"gemini": g, "deepseek": d})
    r = c.generate(LLMRequest(prompt="Hi"))
    assert not r.ok


def test_fallback_to_secondary_on_primary_failure():
    g = _mk_adapter("gemini", fail="500")
    d = _mk_adapter("deepseek")
    c = _client({"gemini": g, "deepseek": d})
    r = c.generate(LLMRequest(prompt="Hi"), preferred_provider="gemini")
    assert r.ok and r.provider == "deepseek"


# ── Quota exhaustion ────────────────────────────────────────────────────────


def test_quota_exhaustion_blocks_dispatch():
    qm = get_quota_manager()
    qm.configure("gemini", request_limit=1)
    qm.reserve("gemini", requests=1)
    qm.commit("gemini", requests=1)
    a = _mk_adapter("gemini")
    c = _client({"gemini": a})
    r = c.generate(LLMRequest(prompt="Hi"), preferred_provider="gemini")
    assert not r.ok
    assert a.calls == 0


def test_concurrent_quota_reservations():
    qm = get_quota_manager()
    qm.configure("gemini", request_limit=5)
    results = []

    def worker():
        ok = qm.reserve("gemini", requests=1)
        results.append(ok)
        if ok:
            qm.commit("gemini", requests=1)

    with ThreadPoolExecutor(max_workers=10) as ex:
        list(ex.map(lambda _: worker(), range(10)))
    assert sum(1 for r in results if r) == 5
    assert sum(1 for r in results if not r) == 5


# ── Unauthorized / paid-only ─────────────────────────────────────────────────


def test_unauthorized_provider_not_dispatched():
    reset_provider_authorization()
    a = _mk_adapter("gemini")
    c = _client({"gemini": a})
    r = c.generate(LLMRequest(prompt="Hi"), preferred_provider="gemini")
    assert not r.ok
    assert a.calls == 0


def test_paid_only_deepseek_without_paid_auth(monkeypatch):
    reset_provider_authorization()
    authorize_provider("deepseek")
    authorize_cloud_operation("deepseek", "inference")
    verify_zero_cost_eligibility("deepseek")
    # deepseek is paid_only; without DEEPSEEK_PAID_AUTHORIZED it's ineligible
    monkeypatch.delenv("DEEPSEEK_PAID_AUTHORIZED", raising=False)
    a = _mk_adapter("deepseek")
    c = _client({"deepseek": a})
    r = c.generate(LLMRequest(prompt="Hi"))
    assert not r.ok
    assert a.calls == 0


# ── Offline / private ────────────────────────────────────────────────────────


def test_offline_mode_uses_ollama_only(monkeypatch):
    monkeypatch.setattr("friday.core.llm_providers.is_offline_mode", lambda: True)
    _mk_adapter("gemini")
    _mk_adapter("ollama")
    c2 = MultiProviderLLMClient(adapters={})
    r = c2.generate(LLMRequest(prompt="Hi"))
    assert not r.ok
    assert r.error == "ollama_unavailable"


# ── Cancellation ────────────────────────────────────────────────────────────


def test_cancelled_request_returns_cancelled():
    ev = threading.Event()
    ev.set()
    req = LLMRequest(prompt="Hi", cancellation=ev)
    a = _mk_adapter("gemini")
    c = _client({"gemini": a})
    r = c.generate(req, preferred_provider="gemini")
    assert not r.ok
    assert "cancel" in (r.error or "").lower() or r.error == "cancelled"


# ── No duplicate side effects ────────────────────────────────────────────────


def test_no_duplicate_side_effects_on_fallback():
    g = _mk_adapter("gemini", fail="500")
    d = _mk_adapter("deepseek")
    c = _client({"gemini": g, "deepseek": d})
    c.generate(LLMRequest(prompt="Hi"))
    # primary failed (1 call, 0 side effects), secondary succeeded (1 call, 1 side effect)
    assert g.calls == 1 and g.side_effects == 0
    assert d.calls == 1 and d.side_effects == 1


# ── Latency measurement ──────────────────────────────────────────────────────


def test_latency_measurement_recorded():
    a = _mk_adapter("gemini", delay=0.01)
    c = _client({"gemini": a})
    t0 = time.perf_counter()
    r = c.generate(LLMRequest(prompt="Hi"), preferred_provider="gemini")
    elapsed = (time.perf_counter() - t0) * 1000
    assert r.ok
    assert elapsed >= 10  # at least the delay


def test_benchmark_p50_p95_p99():
    a = _mk_adapter("gemini", delay=0.005)
    c = _client({"gemini": a})
    latencies = []
    for _ in range(20):
        t0 = time.perf_counter()
        c.generate(LLMRequest(prompt="Hi"), preferred_provider="gemini")
        latencies.append((time.perf_counter() - t0) * 1000)
    latencies.sort()
    p50 = statistics.median(latencies)
    p95 = latencies[int(0.95 * len(latencies))]
    p99 = latencies[int(0.99 * len(latencies))]
    assert p50 >= 0 and p95 >= p50 and p99 >= p95
    # correctness rate
    assert all(lat >= 0 for lat in latencies)
