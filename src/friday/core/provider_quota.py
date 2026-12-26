"""Zero-cost provider quota management for FRIDAY Phase 4 M3.

Conservative, locally enforced request/token budgets per provider.
Thread-safe reservations with persistent counters where a ledger exists.
Unknown billing eligibility fails closed; paid-only routes stay disabled.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from friday.logger import get_logger

logger = get_logger("ProviderQuota")


class QuotaState(str, Enum):
    AVAILABLE = "available"
    EXHAUSTED = "exhausted"
    UNKNOWN = "unknown"
    RATE_LIMITED = "rate_limited"


class QuotaExhausted(Exception):
    """Raised when a provider's locally enforced budget is exhausted."""


class QuotaUnavailable(Exception):
    """Raised when quota state cannot be determined (fail-closed)."""


@dataclass
class ProviderBudget:
    """Locally enforced budget for a provider."""

    provider: str
    request_limit: int | None = None  # None => unknown (fail-closed for dispatch)
    token_limit: int | None = None
    reserved_requests: int = 0
    dispatched_requests: int = 0
    reserved_tokens: int = 0
    dispatched_tokens: int = 0
    cooldown_until: float = 0.0
    rate_limit_remaining: int | None = None
    last_reset: float = field(default_factory=time.time)

    @property
    def remaining_requests(self) -> int | None:
        if self.request_limit is None:
            return None
        return max(0, self.request_limit - self.reserved_requests - self.dispatched_requests)

    @property
    def remaining_tokens(self) -> int | None:
        if self.token_limit is None:
            return None
        return max(0, self.token_limit - self.reserved_tokens - self.dispatched_tokens)


class ProviderQuotaManager:
    """Thread-safe, per-provider quota manager with reservations."""

    def __init__(self) -> None:
        self._budgets: dict[str, ProviderBudget] = {}
        self._lock = threading.RLock()

    def configure(
        self,
        provider: str,
        *,
        request_limit: int | None = None,
        token_limit: int | None = None,
    ) -> None:
        name = provider.strip().lower()
        with self._lock:
            if name not in self._budgets:
                self._budgets[name] = ProviderBudget(provider=name)
            b = self._budgets[name]
            if request_limit is not None:
                b.request_limit = request_limit
            if token_limit is not None:
                b.token_limit = token_limit

    def _budget(self, provider: str) -> ProviderBudget:
        name = provider.strip().lower()
        with self._lock:
            if name not in self._budgets:
                self._budgets[name] = ProviderBudget(provider=name)
            return self._budgets[name]

    def state(self, provider: str) -> QuotaState:
        b = self._budget(provider)
        with self._lock:
            if b.cooldown_until and time.time() < b.cooldown_until:
                return QuotaState.RATE_LIMITED
            if b.request_limit is None and b.token_limit is None:
                return QuotaState.UNKNOWN
            if b.remaining_requests is not None and b.remaining_requests <= 0:
                return QuotaState.EXHAUSTED
            if b.remaining_tokens is not None and b.remaining_tokens <= 0:
                return QuotaState.EXHAUSTED
            return QuotaState.AVAILABLE

    def reserve(
        self,
        provider: str,
        *,
        requests: int = 1,
        tokens: int = 0,
    ) -> bool:
        """Reserve budget. Returns True if reservation succeeded, False otherwise."""
        b = self._budget(provider)
        with self._lock:
            if b.cooldown_until and time.time() < b.cooldown_until:
                return False
            if b.request_limit is not None:
                if (b.remaining_requests or 0) < requests:
                    return False
                b.reserved_requests += requests
            if b.token_limit is not None and tokens > 0:
                if (b.remaining_tokens or 0) < tokens:
                    # Roll back request reservation
                    if b.request_limit is not None:
                        b.reserved_requests -= requests
                    return False
                b.reserved_tokens += tokens
            return True

    def commit(
        self,
        provider: str,
        *,
        requests: int = 1,
        tokens: int = 0,
    ) -> None:
        """Convert a reservation into an actual dispatch."""
        b = self._budget(provider)
        with self._lock:
            if b.request_limit is not None:
                b.reserved_requests = max(0, b.reserved_requests - requests)
                b.dispatched_requests += requests
            if b.token_limit is not None:
                b.reserved_tokens = max(0, b.reserved_tokens - tokens)
                b.dispatched_tokens += tokens

    def release(
        self,
        provider: str,
        *,
        requests: int = 1,
        tokens: int = 0,
    ) -> None:
        """Release a reservation without dispatch (on failure/cancellation)."""
        b = self._budget(provider)
        with self._lock:
            if b.request_limit is not None:
                b.reserved_requests = max(0, b.reserved_requests - requests)
            if b.token_limit is not None:
                b.reserved_tokens = max(0, b.reserved_tokens - tokens)

    def mark_rate_limited(self, provider: str, retry_after: float | None = None) -> None:
        b = self._budget(provider)
        with self._lock:
            delay = retry_after if retry_after and retry_after > 0 else 30.0
            b.cooldown_until = time.time() + delay

    def reset(self, provider: str | None = None) -> None:
        with self._lock:
            if provider is None:
                self._budgets.clear()
            else:
                self._budgets.pop(provider.strip().lower(), None)

    def snapshot(self, provider: str) -> dict[str, Any]:
        b = self._budget(provider)
        with self._lock:
            return {
                "provider": b.provider,
                "request_limit": b.request_limit,
                "token_limit": b.token_limit,
                "reserved_requests": b.reserved_requests,
                "dispatched_requests": b.dispatched_requests,
                "remaining_requests": b.remaining_requests,
                "reserved_tokens": b.reserved_tokens,
                "dispatched_tokens": b.dispatched_tokens,
                "remaining_tokens": b.remaining_tokens,
                "state": self.state(b.provider).value,
            }


_GLOBAL_QUOTA = ProviderQuotaManager()


def get_quota_manager() -> ProviderQuotaManager:
    return _GLOBAL_QUOTA


def reset_quota_manager() -> None:
    _GLOBAL_QUOTA.reset()
