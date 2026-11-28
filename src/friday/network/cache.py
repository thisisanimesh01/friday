"""Public Information Cache & Freshness Management for Friday (Milestone 8.6).

Features:
- Bounded LRU/TTL caching of non-sensitive public web research and API queries.
- Strict rejection of sensitive, private, personal, credential, and document inputs.
- Source URL attribution, retrieval timestamping, and expiration tracking.
- Cache inspection, entry deletion, and complete invalidation.
- Ephemeral in-memory operation in private mode (all persistence blocked).
- Thread-safe operations with configurable capacity limits.
"""

from __future__ import annotations

import hashlib
import threading
import time
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Optional

from friday.logger import get_logger
from friday.runtime_mode import is_private_mode

logger = get_logger("PublicInfoCache")


class FreshnessState(str, Enum):
    """Information freshness classification."""
    CURRENT = "current"
    CACHED = "cached"
    STALE = "stale"
    LOCALLY_INFERRED = "locally_inferred"
    UNAVAILABLE = "unavailable"


@dataclass
class CacheEntry:
    """Represents a cached public query result."""
    cache_key: str
    query: str
    source_url: str
    data: Any
    retrieval_timestamp: float
    ttl_seconds: float
    capability: str
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def is_expired(self) -> bool:
        return time.time() > (self.retrieval_timestamp + self.ttl_seconds)

    @property
    def age_seconds(self) -> float:
        return max(0.0, time.time() - self.retrieval_timestamp)

    @property
    def freshness_state(self) -> FreshnessState:
        if self.is_expired:
            return FreshnessState.STALE
        return FreshnessState.CACHED

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["is_expired"] = self.is_expired
        d["age_seconds"] = round(self.age_seconds, 2)
        d["freshness"] = self.freshness_state.value
        return d


class PublicInfoCache:
    """Thread-safe, bounded, in-memory cache for public queries."""

    # Disallowed substrings indicating private/personal queries
    SENSITIVE_PATTERNS = (
        "password",
        "secret",
        "api_key",
        "token",
        "private",
        "credential",
        "auth",
        "credit",
        "card",
        "me and she",
        "chat_history",
        "personal",
    )

    def __init__(self, max_entries: int = 100, default_ttl_seconds: float = 3600.0) -> None:
        self.max_entries = max_entries
        self.default_ttl_seconds = default_ttl_seconds
        self._cache: dict[str, CacheEntry] = {}
        self._lock = threading.RLock()

    def _generate_key(self, capability: str, query: str) -> str:
        raw = f"{capability.strip().lower()}:{query.strip().lower()}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]

    def is_cachable(self, query: str, source_url: str) -> bool:
        """Return True only if content is strictly public and non-sensitive."""
        if is_private_mode():
            return False

        q_lower = query.lower()
        if any(pat in q_lower for pat in self.SENSITIVE_PATTERNS):
            return False

        u_lower = source_url.lower()
        if any(pat in u_lower for pat in self.SENSITIVE_PATTERNS):
            return False

        return True

    def get(self, capability: str, query: str) -> Optional[CacheEntry]:
        """Retrieve a cached entry if available and valid."""
        if is_private_mode():
            return None

        key = self._generate_key(capability, query)
        with self._lock:
            entry = self._cache.get(key)
            if not entry:
                return None
            if entry.is_expired:
                # Remove stale entry on access
                del self._cache[key]
                return None
            return entry

    def put(
        self,
        capability: str,
        query: str,
        source_url: str,
        data: Any,
        ttl_seconds: Optional[float] = None,
        metadata: Optional[dict[str, Any]] = None,
    ) -> bool:
        """Store a verified public result in the cache."""
        if is_private_mode():
            logger.debug("Caching suppressed in private mode.")
            return False

        if not self.is_cachable(query, source_url):
            logger.warning(f"Cache rejected sensitive or private query: {query[:30]}...")
            return False

        ttl = ttl_seconds if ttl_seconds is not None else self.default_ttl_seconds
        key = self._generate_key(capability, query)

        entry = CacheEntry(
            cache_key=key,
            query=query.strip(),
            source_url=source_url.strip(),
            data=data,
            retrieval_timestamp=time.time(),
            ttl_seconds=ttl,
            capability=capability.strip().lower(),
            metadata=metadata or {},
        )

        with self._lock:
            # Enforce max entries bound (evict oldest)
            if len(self._cache) >= self.max_entries and key not in self._cache:
                oldest_key = min(self._cache, key=lambda k: self._cache[k].retrieval_timestamp)
                del self._cache[oldest_key]

            self._cache[key] = entry
            return True

    def invalidate(self, capability: str, query: str) -> bool:
        """Remove a specific cached entry."""
        key = self._generate_key(capability, query)
        with self._lock:
            if key in self._cache:
                del self._cache[key]
                return True
            return False

    def clear(self) -> int:
        """Clear all cached entries."""
        with self._lock:
            count = len(self._cache)
            self._cache.clear()
            return count

    def inspect(self) -> list[dict[str, Any]]:
        """Return structured summary of active cache entries."""
        with self._lock:
            # Clean expired first
            now = time.time()
            expired = [k for k, v in self._cache.items() if now > (v.retrieval_timestamp + v.ttl_seconds)]
            for k in expired:
                del self._cache[k]

            return [entry.to_dict() for entry in self._cache.values()]

    def size(self) -> int:
        with self._lock:
            return len(self._cache)


# Global singleton instance
_GLOBAL_CACHE = PublicInfoCache()


def get_public_cache() -> PublicInfoCache:
    """Return the global public information cache."""
    return _GLOBAL_CACHE
