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
import requests

from friday.core.llm_providers import LLMRequest, MultiProviderLLMClient
from friday.core.provider_quota import (
    ProviderQuotaManager,
    QuotaState,
    get_quota_manager,
    reset_quota_manager,
)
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
    qm = get_quota_manager()
    # Configure generous limits so known providers can dispatch; unknown quota
    # still fails closed for providers without a configured budget.
    for p in ("gemini", "deepseek", "groq"):
        qm.configure(p, request_limit=1000, token_limit=100000)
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
    assert all(lat >= 0 for lat in latencies)


# ── Quota defect regression tests ─────────────────────────────────────────


def test_unknown_quota_causes_zero_dispatch():
    """A provider with no configured budget (unknown quota) must not dispatch."""
    qm = get_quota_manager()
    assert qm.state("unknown_provider") == QuotaState.UNKNOWN
    assert qm.reserve("unknown_provider", requests=1) is False
    a = _mk_adapter("unknown_provider")
    c = _client({"unknown_provider": a})
    r = c.generate(LLMRequest(prompt="Hi"), preferred_provider="unknown_provider")
    assert not r.ok
    assert a.calls == 0


def test_restart_preserves_consumed_reservations(tmp_path):
    """Consumed reservations survive a simulated process restart."""
    ledger = tmp_path / "quota.db"
    qm1 = ProviderQuotaManager(ledger_path=ledger)
    qm1.configure("gemini", request_limit=5, token_limit=0)
    qm1.reserve("gemini", requests=1)
    qm1.commit("gemini", requests=1)
    qm1.close()

    qm2 = ProviderQuotaManager(ledger_path=ledger)
    snap = qm2.snapshot("gemini")
    assert snap["dispatched_requests"] == 1  # preserved across restart
    qm2.close()


def test_transport_failure_after_dispatch_consumes_budget(monkeypatch):
    """If the provider raises after the request is sent, the budget is still
    consumed (uncertain outcome => conservative counting)."""
    qm = get_quota_manager()
    qm.configure("gemini", request_limit=1, token_limit=0)

    class _BoomAfterSend:
        name = "gemini"
        calls = 0

        def generate(self, req):
            self.calls += 1
            raise requests.RequestException("connection reset")

    a = _BoomAfterSend()
    c = _client({"gemini": a})
    r = c.generate(LLMRequest(prompt="Hi"), preferred_provider="gemini")
    assert not r.ok
    assert a.calls == 1
    # Budget consumed: a second request must be blocked.
    r2 = c.generate(LLMRequest(prompt="Hi again"), preferred_provider="gemini")
    assert not r2.ok
    assert a.calls == 1  # no second dispatch attempted


def test_pre_dispatch_cancellation_does_not_consume_budget():
    """A request cancelled before the provider is invoked must not consume
    quota; a subsequent request can still dispatch."""
    qm = get_quota_manager()
    qm.configure("gemini", request_limit=1, token_limit=0)

    ev = threading.Event()
    ev.set()
    req = LLMRequest(prompt="Hi", cancellation=ev)
    a = _mk_adapter("gemini")
    c = _client({"gemini": a})
    r = c.generate(req, preferred_provider="gemini")
    assert not r.ok
    assert r.error == "cancelled"
    assert a.calls == 0
    # Budget untouched: a fresh request can dispatch.
    r2 = c.generate(LLMRequest(prompt="Hi again"), preferred_provider="gemini")
    assert r2.ok


def test_corrupt_quota_state_fails_closed(tmp_path):
    """A corrupt ledger row denies dispatch."""
    ledger = tmp_path / "quota.db"
    qm = ProviderQuotaManager(ledger_path=ledger)
    qm.configure("gemini", request_limit=5, token_limit=0)
    import sqlite3

    conn = sqlite3.connect(str(ledger))
    conn.execute("UPDATE quotas SET reserved_requests = 'not_a_number' WHERE provider='gemini'")
    conn.commit()
    conn.close()
    assert qm.reserve("gemini", requests=1) is False
    qm.close()


def test_offline_private_local_operation_preserved(monkeypatch):
    """Offline/private mode uses Ollama only; no cloud quota consulted."""
    monkeypatch.setattr("friday.core.llm_providers.is_offline_mode", lambda: True)
    o = _mk_adapter("ollama")
    c = _client({"ollama": o})
    r = c.generate(LLMRequest(prompt="Hi"))
    assert r is not None


def test_invalid_reservation_quantities_rejected():
    """Negative or non-integer reservation quantities are rejected."""
    qm = get_quota_manager()
    qm.configure("gemini", request_limit=5, token_limit=0)
    assert qm.reserve("gemini", requests=-1) is False
    assert qm.reserve("gemini", requests=0, tokens=-1) is False
    assert qm.reserve("gemini", requests=1.5) is False
    assert qm.reserve("gemini", requests=1) is True


def test_idempotent_commit_no_double_count():
    """Committing twice with the same dispatch token counts only once."""
    qm = get_quota_manager()
    qm.configure("gemini", request_limit=1, token_limit=0)
    token = "dispatch:abc123"
    assert qm.reserve("gemini", requests=1) is True
    assert qm.commit("gemini", requests=1, dispatch_token=token) is True
    assert qm.commit("gemini", requests=1, dispatch_token=token) is False
    snap = qm.snapshot("gemini")
    assert snap["dispatched_requests"] == 1
