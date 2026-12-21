"""Capability-based intelligent provider selection, health tracking, and diagnostics."""

from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass
from enum import IntEnum

from friday.core.provider_inventory import classify_env_value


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


@dataclass(frozen=True)
class SelectionDiagnostics:
    """Sanitized selection diagnostics (never contains credentials or private text)."""

    provider: str
    model: str
    intelligence_level: IntelligenceLevel
    reason: str
    fallback_reason: str = ""
    latency_ms: float = 0.0


# Groq's documented replacement for the retired general-access Llama 3.3 model.
GROQ_DEFAULT = "openai/gpt-oss-120b"


def groq_model() -> str:
    configured = os.getenv("GROQ_MODEL", "").strip()
    return configured if configured in {GROQ_DEFAULT, "openai/gpt-oss-20b"} else GROQ_DEFAULT


_PROFILES: dict[str, ProviderCapabilityProfile] = {
    "groq": ProviderCapabilityProfile("groq", "GROQ_API", GROQ_DEFAULT, IntelligenceLevel.FAST, 250.0),
    "gemini": ProviderCapabilityProfile("gemini", "GEMINI_API", "gemini-2.5-flash", IntelligenceLevel.ADVANCED, 450.0),
    "deepseek": ProviderCapabilityProfile(
        "deepseek", "DEEPSEEK_API", "deepseek-chat", IntelligenceLevel.DEEP, 650.0, paid_only=True
    ),
    "ollama": ProviderCapabilityProfile("ollama", None, "qwen2.5:3b", IntelligenceLevel.ADVANCED, 800.0),
}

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


class ProviderSelector:
    """Hard-gated, transparent scoring selector across Groq, Gemini, DeepSeek, and Ollama."""

    def __init__(self, health: ProviderHealthTracker | None = None) -> None:
        self.health = health or ProviderHealthTracker()

    def is_eligible(self, name: str, env: dict[str, str] | None = None) -> bool:
        profile = _PROFILES.get(name)
        if profile is None:
            return False
        source = os.environ if env is None else env
        if profile.env_var is not None and classify_env_value(source.get(profile.env_var)) != "present":
            return False
        if profile.paid_only and source.get("DEEPSEEK_PAID_AUTHORIZED", "").strip() not in {"1", "true", "yes"}:
            return False
        return self.health.is_available(name)

    def rank(self, prompt: str, env: dict[str, str] | None = None) -> list[str]:
        level = classify_task(prompt)
        scored: list[tuple[float, str]] = []
        for name, profile in _PROFILES.items():
            if not self.is_eligible(name, env=env):
                continue
            suitability = 100.0 if profile.max_level >= level else 40.0
            latency_penalty = self.health.latency(name, profile.default_latency_ms) / 100.0
            scored.append((suitability - latency_penalty, name))
        scored.sort(key=lambda item: item[0], reverse=True)
        return [name for _, name in scored]
