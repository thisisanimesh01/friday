"""Redacted API provider inventory and capability classification for FRIDAY v1.0."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Callable


@dataclass(frozen=True)
class ProviderSpec:
    """Metadata for a configured or supported external/local provider."""

    name: str
    env_var: str | None
    capabilities: tuple[str, ...]
    status: str  # active | inactive | retired | unused
    fallback_role: str
    requires_zero_cost_verification: bool = True
    local: bool = False


# LLM dispatch priority. Ollama is local and is the only provider permitted in
# offline/private mode. Cloud providers require explicit per-provider privacy,
# operation and zero-cost eligibility at dispatch time.
LLM_PROVIDER_ORDER: tuple[str, ...] = ("groq", "gemini", "deepseek", "ollama")

_GEMINI_ENV_ALIASES = ("GEMINI_API", "GEMINI_API_KEY")
_DEEPSEEK_PAID_VALUES = {"1", "true", "yes"}


def _gemini_credential(source: dict[str, str]) -> str | None:
    for key in _GEMINI_ENV_ALIASES:
        value = source.get(key)
        if value:
            return value
    return None


PROVIDER_CATALOG: tuple[ProviderSpec, ...] = (
    ProviderSpec("Groq", "GROQ_API", ("llm", "stt"), "active", "primary_low_latency_llm_and_stt"),
    ProviderSpec("Gemini", "GEMINI_API", ("llm", "reasoning", "vision"), "active", "alternative_llm_and_reasoning"),
    ProviderSpec("DeepSeek", "DEEPSEEK_API", ("llm", "reasoning"), "active", "alternative_reasoning_llm"),
    ProviderSpec(
        "Ollama",
        None,
        ("llm",),
        "active",
        "offline_local_llm",
        local=True,
        requires_zero_cost_verification=False,
    ),
    ProviderSpec("Kokoro", None, ("tts",), "active", "temporary_english_female_tts"),
    ProviderSpec("Sarvam", "SARVAM_API_KEY", ("tts",), "retired", "disabled_in_phase_9_2"),
    ProviderSpec("Tavily", "TAVILY_API_KEY", ("web_search", "news"), "active", "primary_web_search_and_news_fallback"),
    ProviderSpec("NewsData.io", "NEWSDATA_API_KEY", ("news",), "inactive", "optional_news_provider"),
    ProviderSpec("NewsAPI", "NEWS_API_KEY", ("news",), "unused", "configured_unused"),
    ProviderSpec("IndianNewsAPI", "INDIAN_NEWS_API", ("news",), "unused", "configured_unused"),
    ProviderSpec("Open-Meteo", None, ("weather",), "active", "primary_weather_and_humidity"),
    ProviderSpec("Frankfurter", None, ("currency",), "active", "primary_currency_reference_rate"),
    ProviderSpec("Crossref", None, ("academic",), "active", "primary_academic_papers"),
    ProviderSpec("OpenWeather", "WEATHER_API_KEY", ("weather",), "unused", "configured_unused"),
    ProviderSpec("Supabase", "SUPABASE_KEY", ("storage",), "unused", "configured_unused"),
    ProviderSpec("GitHub", "GITHUB_TOKEN", ("vcs",), "unused", "configured_unused"),
)


def classify_env_value(value: str | None) -> str:
    """Return redacted credential presence status without ever exposing the value."""
    if value is None:
        return "absent"
    stripped = value.strip().strip("'\"")
    if not stripped:
        return "empty"
    if any(tok in stripped.lower() for tok in ("your_", "placeholder", "changeme", "xxx", "example")):
        return "placeholder"
    return "present"


def scan_env_file_redacted(path: Path) -> dict[str, str]:
    """Read an env file and return {VAR_NAME: redacted_status} only."""
    if not path.exists():
        return {}
    result: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        key, val = s.split("=", 1)
        result[key.strip()] = classify_env_value(val)
    return result


def get_redacted_inventory(env: dict[str, str] | None = None) -> list[dict[str, object]]:
    """Return redacted provider inventory using os.environ or a provided mapping."""
    source = os.environ if env is None else env
    rows: list[dict[str, object]] = []
    for spec in PROVIDER_CATALOG:
        cred_status = "not_required" if spec.env_var is None else classify_env_value(source.get(spec.env_var))
        rows.append(
            {
                "provider": spec.name,
                "env_var": spec.env_var or "N/A",
                "credential_present": cred_status,
                "capabilities": spec.capabilities,
                "status": spec.status,
                "fallback_role": spec.fallback_role,
                "requires_zero_cost_verification": spec.requires_zero_cost_verification,
                "local": spec.local,
            }
        )
    return rows


def select_llm_providers(env: dict[str, str] | None = None) -> list[str]:
    """Return credential-eligible LLM providers in dispatch priority order.

    This is a credential inventory helper. It does not imply privacy approval,
    operation approval, or verified zero-cost eligibility; use
    :class:`friday.core.provider_selector.ProviderSelector` (with authorization
    enforcement) for actual dispatch decisions. DeepSeek remains ineligible
    unless its explicit paid-authorization marker is present.
    """
    source = os.environ if env is None else env
    eligible: list[str] = []
    for name in LLM_PROVIDER_ORDER:
        if name == "ollama":
            eligible.append(name)
            continue
        if name == "gemini":
            credential = _gemini_credential(source)
        else:
            var = {"groq": "GROQ_API", "deepseek": "DEEPSEEK_API"}[name]
            credential = source.get(var)
        if classify_env_value(credential) != "present":
            continue
        if name == "deepseek" and source.get("DEEPSEEK_PAID_AUTHORIZED", "").strip().lower() not in _DEEPSEEK_PAID_VALUES:
            continue
        eligible.append(name)
    return eligible


def select_llm_providers_for_dispatch(
    env: dict[str, str] | None = None,
    authorized: Callable[[str], bool] | None = None,
) -> list[str]:
    """Return providers eligible for dispatch using credentials and, when
    supplied, an independent authorization predicate.

    The predicate is applied per provider and must return True only when the
    provider has privacy approval, operation approval, and verified zero-cost
    eligibility. Unknown or paid eligibility never defaults to allowed.
    """
    source = os.environ if env is None else env
    eligible = select_llm_providers(source)
    if authorized is None:
        return eligible
    return [name for name in eligible if authorized(name)]
