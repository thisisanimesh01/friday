"""Capability-based intelligent provider selection, health tracking, and diagnostics.

The selector is intentionally deterministic and local. It never transmits data
and never treats credential presence as dispatch authorization. When
``require_authorization`` is enabled (the production default for the unified
client), a provider must also have explicit privacy approval, operation
approval, and verified zero-cost eligibility. Ollama is local: it is selected
on availability without cloud dispatch authorization, but only to a loopback
endpoint.
"""

from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass
from enum import IntEnum
from typing import Callable, Iterable

from friday.core.provider_inventory import classify_env_value
from friday.privacy import (
    ProviderAuthorizationState,
    is_zero_cost_eligible,
    provider_authorization_state,
    provider_dispatch_permitted,
)

GEMINI_API_KEY_ALIAS = "GEMINI_API_KEY"
_DEEPSEEK_PAID_VALUES = {"1", "true", "yes"}


class IntelligenceLevel(IntEnum):
    """Conceptual intelligence levels for deterministic task classification."""

    REFLEX = 0
    FAST = 1
    ADVANCED = 2
    DEEP = 3


@dataclass(frozen=True)
class ProviderCapabilityProfile:
    """Configurable capability and cost metadata for an LLM provider."""

    name: str
    env_var: str | None
    default_model: str
    max_level: IntelligenceLevel
    default_latency_ms: float
    paid_only: bool = False
    local: bool = False
    requires_zero_cost_verification: bool = True


@dataclass(frozen=True)
class SelectionDiagnostics:
    """Sanitized selection diagnostics (never contains credentials or private text)."""

    provider: str
    model: str
    intelligence_level: IntelligenceLevel
    reason: str
    selected: bool = False
    fallback_reason: str = ""
    latency_ms: float = 0.0


# Groq's documented replacement for the retired general-access Llama 3.3 model.
GROQ_DEFAULT = "openai/gpt-oss-120b"


def groq_model() -> str:
    configured = os.getenv("GROQ_MODEL", "").strip()
    return configured if configured in {GROQ_DEFAULT, "openai/gpt-oss-20b"} else GROQ_DEFAULT


_PROFILES: dict[str, ProviderCapabilityProfile] = {
    "groq": ProviderCapabilityProfile("groq", "GROQ_API", GROQ_DEFAULT, IntelligenceLevel.FAST, 250.0),
    "gemini": ProviderCapabilityProfile(
        "gemini", "GEMINI_API", "gemini-2.5-flash", IntelligenceLevel.ADVANCED, 450.0
    ),
    "deepseek": ProviderCapabilityProfile(
        "deepseek", "DEEPSEEK_API", "deepseek-chat", IntelligenceLevel.DEEP, 650.0, paid_only=True
    ),
    "ollama": ProviderCapabilityProfile(
        "ollama",
        None,
        "qwen2.5:3b",
        IntelligenceLevel.ADVANCED,
        800.0,
        local=True,
        requires_zero_cost_verification=False,
    ),
}

_PROVIDER_ORDER: tuple[str, ...] = ("groq", "gemini", "deepseek", "ollama")

_DEEP_RE = re.compile(r"\b(?:debug|refactor|traceback|stack trace|algorithm|implement|architecture|multi-step|proof)\b", re.I)
_ADVANCED_RE = re.compile(r"\b(?:explain in detail|compare|analyze|design|tradeoff|summarize)\b", re.I)
_REFLEX_RE = re.compile(r"^(?:calculate\s+|\d+\s*[+\-*/%])", re.I)


def classify_task(prompt: str) -> IntelligenceLevel:
    """Deterministically classify a prompt into IntelligenceLevel 0..3."""
    text = prompt.strip()
    if _REFLEX_RE.match(text):
        return IntelligenceLevel.REFLEX
    if _DEEP_RE.search(text):
        return IntelligenceLevel.DEEP
    if _ADVANCED_RE.search(text) or len(text) > 220:
        return IntelligenceLevel.ADVANCED
    return IntelligenceLevel.FAST


class ProviderHealthTracker:
    """Bounded cooldown and latency tracker with exponential backoff for LLM providers."""

    def __init__(self, cooldown_seconds: float = 30.0, max_cooldown_seconds: float = 300.0) -> None:
        self._cooldown_seconds = cooldown_seconds
        self._max_cooldown_seconds = max_cooldown_seconds
        self._cooldown_until: dict[str, float] = {}
        self._failure_counts: dict[str, int] = {}
        self._latency_ms: dict[str, float] = {}

    def is_available(self, provider: str, now: float | None = None) -> bool:
        ts = time.monotonic() if now is None else now
        return ts >= self._cooldown_until.get(provider, 0.0)

    def record_failure(self, provider: str, now: float | None = None) -> None:
        ts = time.monotonic() if now is None else now
        count = self._failure_counts.get(provider, 0) + 1
        self._failure_counts[provider] = count
        backoff = min(self._max_cooldown_seconds, self._cooldown_seconds * (2 ** (count - 1)))
        self._cooldown_until[provider] = ts + backoff

    def record_success(self, provider: str, latency_ms: float) -> None:
        self._cooldown_until.pop(provider, None)
        self._failure_counts.pop(provider, None)
        self._latency_ms[provider] = latency_ms

    def latency(self, provider: str, default_ms: float) -> float:
        return self._latency_ms.get(provider, default_ms)


def _credential_present(name: str, source: dict[str, str]) -> bool:
    if name == "gemini":
        # GEMINI_API_KEY is retained as a read-only compatibility alias; the
        # canonical variable remains GEMINI_API.
        value = source.get("GEMINI_API") or source.get(GEMINI_API_KEY_ALIAS)
        return classify_env_value(value) == "present"
    profile = _PROFILES.get(name)
    if profile is None or profile.env_var is None:
        return True
    return classify_env_value(source.get(profile.env_var)) == "present"


def _paid_authorized(source: dict[str, str]) -> bool:
    return source.get("DEEPSEEK_PAID_AUTHORIZED", "").strip().lower() in _DEEPSEEK_PAID_VALUES


class ProviderSelector:
    """Hard-gated, transparent scoring selector across Groq, Gemini, DeepSeek, and Ollama.

    With ``require_authorization=True`` (used by the unified client), cloud
    providers must pass the complete privacy/operation/zero-cost dispatch gate.
    Local Ollama is selected on loopback availability without cloud dispatch
    authorization. Unknown or unverified eligibility never returns True.
    """

    def __init__(
        self,
        health: ProviderHealthTracker | None = None,
        require_authorization: bool = False,
        availability: Callable[[str], bool] | None = None,
    ) -> None:
        self.health = health or ProviderHealthTracker()
        self.require_authorization = require_authorization
        self._availability = availability or (lambda _name: True)

    def is_available(self, name: str) -> bool:
        return bool(self._availability(name))

    @property
    def known_providers(self) -> tuple[str, ...]:
        return tuple(_PROFILES)

    def filter_eligible(
        self,
        names: Iterable[str],
        env: dict[str, str] | None = None,
        require_authorization: bool | None = None,
    ) -> list[str]:
        """Filter a provider list through the selector's full eligibility policy."""
        enforce = self.require_authorization if require_authorization is None else require_authorization
        return [name for name in names if self._eligible(name, env, enforce)]

    def _eligible(
        self,
        name: str,
        env: dict[str, str] | None,
        enforce_authorization: bool,
    ) -> bool:
        profile = _PROFILES.get(name)
        if profile is None:
            return False
        source = os.environ if env is None else env
        if not _credential_present(name, source):
            return False
        if profile.paid_only and not _paid_authorized(source):
            return False
        if not self._availability(name):
            return False
        if not self.health.is_available(name):
            return False
        if enforce_authorization and not profile.local:
            if not provider_dispatch_permitted(name, "inference"):
                return False
        return True

    def is_eligible(self, name: str, env: dict[str, str] | None = None) -> bool:
        """Credential/health eligibility for this selector's policy.

        Authorization enforcement is controlled by ``require_authorization``;
        the unified client constructs the selector with it enabled.
        """
        return self._eligible(name, env, self.require_authorization)

    def _reason(
        self,
        name: str,
        env: dict[str, str] | None,
        enforce_authorization: bool,
        level: IntelligenceLevel,
    ) -> tuple[bool, str]:
        profile = _PROFILES.get(name)
        if profile is None:
            return False, "unknown_provider"
        source = os.environ if env is None else env
        if not _credential_present(name, source):
            return False, "missing_credentials"
        if profile.paid_only and not _paid_authorized(source):
            return False, "paid_authorization_required"
        if not self._availability(name):
            return False, "unavailable"
        if enforce_authorization and not profile.local:
            if provider_dispatch_permitted(name, "inference"):
                return True, "authorized"
            if not is_zero_cost_eligible(name, operation="inference"):
                return False, "zero_cost_not_verified"
            state = None
            try:
                state = provider_authorization_state(name)
            except Exception:
                state = None
            if state is ProviderAuthorizationState.DENIED:
                return False, "provider_denied"
            if state is ProviderAuthorizationState.TEMPORARILY_UNAVAILABLE:
                return False, "provider_unavailable"
            return False, "not_fully_authorized"
        return True, "eligible"

    def rank(
        self,
        prompt: str,
        env: dict[str, str] | None = None,
        require_authorization: bool | None = None,
    ) -> list[str]:
        """Return provider names best-first for a prompt.

        Ties preserve the declared provider priority. Providers that are
        unknown, uncredentialed, paid without explicit paid authorization,
        unhealthy, unavailable, or (when authorization is enforced) not fully
        dispatch-eligible are omitted.
        """
        enforce = self.require_authorization if require_authorization is None else require_authorization
        level = classify_task(prompt)
        scored: list[tuple[float, int, str]] = []
        for priority, name in enumerate(_PROVIDER_ORDER):
            if not self._eligible(name, env, enforce):
                continue
            profile = _PROFILES[name]
            suitability = 100.0 if profile.max_level >= level else 40.0
            latency_penalty = self.health.latency(name, profile.default_latency_ms) / 100.0
            scored.append((suitability - latency_penalty, priority, name))
        scored.sort(key=lambda item: (item[0], -item[1]), reverse=True)
        return [name for _score, _priority, name in scored]

    def explain(
        self,
        prompt: str,
        env: dict[str, str] | None = None,
        require_authorization: bool | None = None,
    ) -> list[SelectionDiagnostics]:
        """Return sanitized per-provider selection decisions for diagnostics."""
        enforce = self.require_authorization if require_authorization is None else require_authorization
        level = classify_task(prompt)
        results: list[SelectionDiagnostics] = []
        for name in _PROVIDER_ORDER:
            profile = _PROFILES.get(name)
            if profile is None:
                continue
            ok, reason = self._reason(name, env, enforce, level)
            results.append(
                SelectionDiagnostics(
                    provider=name,
                    model=profile.default_model,
                    intelligence_level=level,
                    reason=reason,
                    selected=ok,
                    latency_ms=self.health.latency(name, profile.default_latency_ms),
                )
            )
        return results
