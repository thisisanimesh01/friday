"""Unified multi-provider LLM adapters (Groq, Gemini, DeepSeek, Ollama) for FRIDAY v1.0."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Any

import requests

from friday.core.provider_inventory import classify_env_value, select_llm_providers
from friday.core.provider_selector import ProviderSelector
from friday.logger import get_logger
from friday.outbound import authorize_outbound, is_authorized_verdict
from friday.privacy import (
    cloud_processing_permitted,
    is_eligible_verdict,
    provider_dispatch_permitted,
)
from friday.runtime_mode import cloud_fallback_allowed, is_offline_mode

logger = get_logger("LLMProviders")

_THINK_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)


@dataclass(frozen=True)
class LLMRequest:
    """Normalized inference request across all LLM providers."""

    prompt: str
    system_instruction: str = ""
    model: str | None = None
    timeout_seconds: float = 10.0
    max_tokens: int = 512


@dataclass(frozen=True)
class LLMResponse:
    """Normalized inference response across all LLM providers."""

    provider: str
    model: str
    text: str
    ok: bool = True
    error: str = ""
    usage: dict[str, int] | None = None


def _classify_http_error(status_code: int) -> str:
    if status_code in (401, 403):
        return "authentication_failed"
    if status_code == 402:
        return "billing_required"
    if status_code == 429:
        return "rate_limited"
    if status_code >= 500:
        return "provider_unavailable"
    return f"http_{status_code}"


class GeminiAdapter:
    """Adapter for Google Gemini generateContent API."""

    name = "gemini"
    default_model = "gemini-2.5-flash"

    def __init__(self, api_key: str | None = None, session: Any = None) -> None:
        self._api_key = api_key if api_key is not None else os.environ.get("GEMINI_API")
        self._session = session or requests

    @property
    def configured(self) -> bool:
        return classify_env_value(self._api_key) == "present"

    def generate(self, req: LLMRequest) -> LLMResponse:
        model = req.model or self.default_model
        if not self.configured:
            return LLMResponse(self.name, model, "", ok=False, error="missing_credentials")
        # Fail-closed outbound authorization before any request leaves the
        # process: consent, runtime mode, destination allowlist/SSRF, provider
        # dispatch, privacy classification, sensitive-payload scan, size.
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        _gemini_consent = cloud_fallback_allowed()
        _gemini_decision = authorize_outbound(
            url, operation="inference", payload=req.prompt, provider="gemini",
            consent_verified=_gemini_consent, capability="inference",
        )
        if not is_authorized_verdict(_gemini_decision.verdict):
            logger.debug("Gemini request denied by outbound policy: %s", _gemini_decision.reason)
            return LLMResponse(
                self.name, model, "", ok=False,
                error=f"outbound_denied:{_gemini_decision.reason}",
            )
        payload: dict[str, Any] = {
            "contents": [{"role": "user", "parts": [{"text": req.prompt}]}],
            "generationConfig": {"maxOutputTokens": req.max_tokens},
        }
        if req.system_instruction:
            payload["systemInstruction"] = {"parts": [{"text": req.system_instruction}]}
        try:
            resp = self._session.post(
                url,
                headers={"x-goog-api-key": self._api_key, "Content-Type": "application/json"},
                json=payload,
                timeout=req.timeout_seconds,
                allow_redirects=False,
            )
        except requests.Timeout:
            return LLMResponse(self.name, model, "", ok=False, error="timeout")
        except requests.RequestException:
            return LLMResponse(self.name, model, "", ok=False, error="connection_error")
        if resp.status_code != 200:
            return LLMResponse(self.name, model, "", ok=False, error=_classify_http_error(resp.status_code))
        try:
            data = resp.json()
            text = data["candidates"][0]["content"]["parts"][0]["text"].strip()
        except (ValueError, KeyError, IndexError, TypeError):
            return LLMResponse(self.name, model, "", ok=False, error="invalid_response")
        return LLMResponse(self.name, model, text, ok=bool(text), error="" if text else "empty_response")


class DeepSeekAdapter:
    """Adapter for DeepSeek Chat Completions API."""

    name = "deepseek"
    default_model = "deepseek-chat"

    def __init__(self, api_key: str | None = None, session: Any = None) -> None:
        self._api_key = api_key if api_key is not None else os.environ.get("DEEPSEEK_API")
        self._session = session or requests

    @property
    def configured(self) -> bool:
        return classify_env_value(self._api_key) == "present"

    def generate(self, req: LLMRequest) -> LLMResponse:
        model = req.model or self.default_model
        if not self.configured:
            return LLMResponse(self.name, model, "", ok=False, error="missing_credentials")
        # Fail-closed outbound authorization before any request leaves the
        # process: consent, runtime mode, destination allowlist/SSRF, provider
        # dispatch, privacy classification, sensitive-payload scan, size.
        url = "https://api.deepseek.com/chat/completions"
        _deepseek_consent = cloud_fallback_allowed()
        _deepseek_decision = authorize_outbound(
            url, operation="inference", payload=req.prompt, provider="deepseek",
            consent_verified=_deepseek_consent, capability="inference",
        )
        if not is_authorized_verdict(_deepseek_decision.verdict):
            logger.debug("DeepSeek request denied by outbound policy: %s", _deepseek_decision.reason)
            return LLMResponse(
                self.name, model, "", ok=False,
                error=f"outbound_denied:{_deepseek_decision.reason}",
            )
        messages: list[dict[str, str]] = []
        if req.system_instruction:
            messages.append({"role": "system", "content": req.system_instruction})
        messages.append({"role": "user", "content": req.prompt})
        try:
            resp = self._session.post(
                url,
                headers={"Authorization": f"Bearer {self._api_key}", "Content-Type": "application/json"},
                json={"model": model, "messages": messages, "max_tokens": req.max_tokens},
                timeout=req.timeout_seconds,
                allow_redirects=False,
            )
        except requests.Timeout:
            return LLMResponse(self.name, model, "", ok=False, error="timeout")
        except requests.RequestException:
            return LLMResponse(self.name, model, "", ok=False, error="connection_error")
        if resp.status_code != 200:
            return LLMResponse(self.name, model, "", ok=False, error=_classify_http_error(resp.status_code))
        try:
            data = resp.json()
            raw_text = data["choices"][0]["message"]["content"]
            text = _THINK_RE.sub("", raw_text).strip()
        except (ValueError, KeyError, IndexError, TypeError):
            return LLMResponse(self.name, model, "", ok=False, error="invalid_response")
        return LLMResponse(self.name, model, text, ok=bool(text), error="" if text else "empty_response")


class MultiProviderLLMClient:
    """Bounded multi-provider LLM client with safe fallback."""

    def __init__(self, adapters: dict[str, Any] | None = None, selector: ProviderSelector | None = None) -> None:
        self._adapters = adapters or {
            "gemini": GeminiAdapter(),
            "deepseek": DeepSeekAdapter(),
        }
        self._selector = selector or ProviderSelector()

    def generate(self, req: LLMRequest, preferred_provider: str | None = None) -> LLMResponse:
        if is_offline_mode():
            order = ["ollama"]
        elif preferred_provider:
            order = [preferred_provider]
        else:
            order = self._selector.rank(req.prompt) or select_llm_providers()

        # Fail-closed privacy gate (fix_issue_01 Stage 01-B / F132): cloud
        # processing is denied whenever privacy cannot be positively confirmed
        # as ELIGIBLE for the complete outbound payload. The original prompt,
        # conversation history, retrieved memory and audio are never sent, and
        # the request is not retried through another cloud provider on a
        # denied or uncertain verdict.
        if not is_offline_mode():
            _cloud_verdict = cloud_processing_permitted(prompt=req.prompt, system_prompt=req.system_instruction)
            if not is_eligible_verdict(_cloud_verdict):
                order = [name for name in order if name == "ollama"]
                if not any(self._adapters.get(name) is not None for name in order):
                    return LLMResponse(
                        "none",
                        req.model or "",
                        "I'm unable to process this turn through cloud intelligence "
                        "right now, so it will be handled locally.",
                        ok=False,
                        error="privacy_denied",
                    )

        last_err = "no_provider_available"
        for name in order:
            adapter = self._adapters.get(name)
            if adapter is None:
                continue
            # Revalidate privacy and provider dispatch before each provider
            # attempt (retry/fallback safety). An ELIGIBLE verdict at the start
            # does not authorize a later attempt if classification becomes
            # uncertain, and dispatch requires per-provider operation approval
            # plus verified zero-cost eligibility.
            if name != "ollama":
                _cloud_verdict = cloud_processing_permitted(prompt=req.prompt, system_prompt=req.system_instruction)
                if not is_eligible_verdict(_cloud_verdict):
                    continue
                if not provider_dispatch_permitted(name, "inference"):
                    continue
            res = adapter.generate(req)
            if res.ok:
                self._selector.health.record_success(name, 100.0)
                return res
            self._selector.health.record_failure(name)
            last_err = res.error or last_err
        return LLMResponse(order[0] if order else "none", req.model or "", "", ok=False, error=last_err)
