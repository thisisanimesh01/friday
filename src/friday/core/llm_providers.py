"""Unified multi-provider LLM adapters (Groq, Gemini, DeepSeek, Ollama).

All cloud adapters fail closed through :func:`friday.outbound.authorize_outbound`
and the complete privacy payload classifier. Ollama is local-only: its endpoint
must be loopback and requests use the repository's unproxied local transport.
The unified client performs independent per-attempt revalidation so a retry or
fallback can never inherit an authorization from a previous provider.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from dataclasses import dataclass, replace
from typing import Any

import requests

from friday.core.provider_inventory import classify_env_value, select_llm_providers
from friday.core.provider_quota import get_quota_manager
from friday.core.provider_selector import (
    GROQ_DEFAULT,
    ProviderSelector,
)
from friday.logger import get_logger
from friday.network.circuit import CircuitBreaker
from friday.outbound import authorize_outbound, is_authorized_verdict
from friday.privacy import (
    cloud_processing_permitted,
    is_eligible_verdict,
    provider_dispatch_permitted,
)
from friday.runtime_mode import (
    cloud_fallback_allowed,
    is_offline_mode,
    post_to_local_ollama,
    validate_local_ollama_url,
)

logger = get_logger("LLMProviders")

_THINK_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
_JSON_FENCE_RE = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.DOTALL | re.IGNORECASE)

_OLLAMA_PROBE_TTL_SECONDS = 5.0
_OLLAMA_PROBE_LOCK = threading.Lock()
# (monotonic timestamp, base URL, available) so probes from different endpoints
# can never share a cached result.
_OLLAMA_PROBE_CACHE: tuple[float, str, bool] | None = None


@dataclass(frozen=True)
class LLMRequest:
    """Normalized inference request across all LLM providers.

    ``history``, ``memory`` and ``tool_results`` are included in the complete
    outbound payload used for privacy classification and are folded into the
    prompt that providers receive. ``cancellation`` is a cooperative threading
    event checked before every provider attempt and before each local send.
    """

    prompt: str
    system_instruction: str = ""
    model: str | None = None
    timeout_seconds: float = 10.0
    max_tokens: int = 512
    json_mode: bool = False
    history: tuple[tuple[str, str], ...] = ()
    memory: tuple[str, ...] = ()
    tool_results: tuple[str, ...] = ()
    cancellation: threading.Event | None = None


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


def _compose_prompt(req: LLMRequest) -> str:
    """Fold complete conversation/memory/tool context into the outbound text."""
    parts = [req.prompt]
    if req.history:
        lines = ["Conversation:"]
        for entry in req.history:
            try:
                user, assistant = entry  # type: ignore[misc]
            except (ValueError, TypeError):
                continue
            if user:
                lines.append(f"User: {user}")
            if assistant:
                lines.append(f"Assistant: {assistant}")
        parts.append("\n".join(lines))
    if req.memory:
        parts.append("Memory:\n" + "\n".join(str(entry) for entry in req.memory if entry))
    if req.tool_results:
        parts.append("Tool results:\n" + "\n".join(str(entry) for entry in req.tool_results if entry))
    return "\n\n".join(parts)


def _effective_request(req: LLMRequest) -> LLMRequest:
    if not (req.history or req.memory or req.tool_results):
        return req
    return replace(
        req,
        prompt=_compose_prompt(req),
        history=(),
        memory=(),
        tool_results=(),
    )


def _outbound_payload(req: LLMRequest) -> str:
    prompt = _compose_prompt(req)
    if req.system_instruction:
        return f"{prompt}\n\nSystem:\n{req.system_instruction}"
    return prompt


def _cancelled(req: LLMRequest) -> bool:
    event = req.cancellation
    return event is not None and event.is_set()


def _cancelled_response(req: LLMRequest) -> LLMResponse:
    return LLMResponse("none", req.model or "", "", ok=False, error="cancelled")


def _normalize_json_text(text: str) -> str:
    match = _JSON_FENCE_RE.match(text)
    return match.group(1) if match else text.strip()


def _valid_json(text: str) -> bool:
    try:
        json.loads(text)
        return True
    except (TypeError, ValueError):
        return False


def _prepare_json_text(text: str, json_mode: bool) -> tuple[str, str]:
    if not json_mode:
        return text, ""
    normalized = _normalize_json_text(text)
    if not _valid_json(normalized):
        return "", "invalid_json"
    return normalized, ""


def _gemini_key() -> str | None:
    return os.environ.get("GEMINI_API") or os.environ.get("GEMINI_API_KEY")


class GeminiAdapter:
    """Adapter for Google Gemini generateContent API."""

    name = "gemini"
    default_model = "gemini-2.5-flash"

    def __init__(self, api_key: str | None = None, session: Any = None) -> None:
        self._api_key = api_key if api_key is not None else _gemini_key()
        self._session = session or requests

    @property
    def configured(self) -> bool:
        return classify_env_value(self._api_key) == "present"

    def generate(self, req: LLMRequest) -> LLMResponse:
        model = req.model or self.default_model
        if not self.configured:
            return LLMResponse(self.name, model, "", ok=False, error="missing_credentials")
        if _cancelled(req):
            return _cancelled_response(req)
        # Fail-closed outbound authorization before any request leaves the
        # process: consent, runtime mode, destination allowlist/SSRF, provider
        # dispatch, complete-payload privacy, sensitive-payload scan, size.
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        payload = _outbound_payload(req)
        decision = authorize_outbound(
            url,
            operation="inference",
            payload=payload,
            provider="gemini",
            consent_verified=cloud_fallback_allowed(),
            capability="inference",
        )
        if not is_authorized_verdict(decision.verdict):
            logger.debug("Gemini request denied by outbound policy: %s", decision.reason)
            return LLMResponse(
                self.name, model, "", ok=False, error=f"outbound_denied:{decision.reason}"
            )
        generation_config: dict[str, Any] = {"maxOutputTokens": req.max_tokens}
        if req.json_mode:
            generation_config["responseMimeType"] = "application/json"
        body: dict[str, Any] = {
            "contents": [{"role": "user", "parts": [{"text": _compose_prompt(req)}]}],
            "generationConfig": generation_config,
        }
        if req.system_instruction:
            body["systemInstruction"] = {"parts": [{"text": req.system_instruction}]}
        try:
            resp = self._session.post(
                url,
                headers={"x-goog-api-key": self._api_key, "Content-Type": "application/json"},
                json=body,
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
            raw_text = data["candidates"][0]["content"]["parts"][0]["text"]
            text, error = _prepare_json_text(raw_text, req.json_mode)
        except (ValueError, KeyError, IndexError, TypeError):
            return LLMResponse(self.name, model, "", ok=False, error="invalid_response")
        if error:
            return LLMResponse(self.name, model, "", ok=False, error=error)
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
        if _cancelled(req):
            return _cancelled_response(req)
        url = "https://api.deepseek.com/chat/completions"
        payload = _outbound_payload(req)
        decision = authorize_outbound(
            url,
            operation="inference",
            payload=payload,
            provider="deepseek",
            consent_verified=cloud_fallback_allowed(),
            capability="inference",
        )
        if not is_authorized_verdict(decision.verdict):
            logger.debug("DeepSeek request denied by outbound policy: %s", decision.reason)
            return LLMResponse(
                self.name, model, "", ok=False, error=f"outbound_denied:{decision.reason}"
            )
        messages: list[dict[str, str]] = []
        if req.system_instruction:
            messages.append({"role": "system", "content": req.system_instruction})
        messages.append({"role": "user", "content": _compose_prompt(req)})
        body: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "max_tokens": req.max_tokens,
        }
        # DeepSeek's chat completions endpoint does not universally expose a
        # JSON response format; request JSON when supported and validate the
        # result so routing cannot silently accept prose as an intent.
        try:
            resp = self._session.post(
                url,
                headers={"Authorization": f"Bearer {self._api_key}", "Content-Type": "application/json"},
                json=body,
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
            text, error = _prepare_json_text(_THINK_RE.sub("", raw_text), req.json_mode)
        except (ValueError, KeyError, IndexError, TypeError):
            return LLMResponse(self.name, model, "", ok=False, error="invalid_response")
        if error:
            return LLMResponse(self.name, model, "", ok=False, error=error)
        return LLMResponse(self.name, model, text, ok=bool(text), error="" if text else "empty_response")


class GroqAdapter:
    """Adapter for Groq OpenAI-compatible Chat Completions API."""

    name = "groq"
    default_model = GROQ_DEFAULT

    def __init__(
        self,
        api_key: str | None = None,
        session: Any = None,
        base_url: str | None = None,
    ) -> None:
        self._api_key = api_key if api_key is not None else os.environ.get("GROQ_API")
        self._session = session or requests
        self._base_url = (
            base_url or os.environ.get("GROQ_BASE_URL") or "https://api.groq.com/openai/v1"
        ).rstrip("/")

    @property
    def configured(self) -> bool:
        return classify_env_value(self._api_key) == "present"

    def generate(self, req: LLMRequest) -> LLMResponse:
        model = req.model or self.default_model
        if not self.configured:
            return LLMResponse(self.name, model, "", ok=False, error="missing_credentials")
        if _cancelled(req):
            return _cancelled_response(req)
        url = f"{self._base_url}/chat/completions"
        payload = _outbound_payload(req)
        decision = authorize_outbound(
            url,
            operation="inference",
            payload=payload,
            provider="groq",
            consent_verified=cloud_fallback_allowed(),
            capability="inference",
        )
        if not is_authorized_verdict(decision.verdict):
            logger.debug("Groq request denied by outbound policy: %s", decision.reason)
            return LLMResponse(self.name, model, "", ok=False, error=f"outbound_denied:{decision.reason}")
        messages: list[dict[str, str]] = []
        if req.system_instruction:
            messages.append({"role": "system", "content": req.system_instruction})
        messages.append({"role": "user", "content": _compose_prompt(req)})
        body: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "max_tokens": req.max_tokens,
        }
        if req.json_mode:
            body["response_format"] = {"type": "json_object"}
        try:
            resp = self._session.post(
                url,
                headers={"Authorization": f"Bearer {self._api_key}", "Content-Type": "application/json"},
                json=body,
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
            text, error = _prepare_json_text(_THINK_RE.sub("", raw_text), req.json_mode)
        except (ValueError, KeyError, IndexError, TypeError):
            return LLMResponse(self.name, model, "", ok=False, error="invalid_response")
        if error:
            return LLMResponse(self.name, model, "", ok=False, error=error)
        return LLMResponse(self.name, model, text, ok=bool(text), error="" if text else "empty_response")


class OllamaAdapter:
    """Adapter for a local Ollama /api/chat endpoint.

    The endpoint must be loopback. Availability is probed with a short bounded
    GET /api/tags in online/hybrid modes; in offline/private modes the runtime
    already guarantees a local-only configuration, so the endpoint is assumed
    reachable and failures are returned as normal connection errors rather than
    escalated to cloud.
    """

    name = "ollama"
    default_model = "qwen2.5:3b"

    def __init__(
        self,
        base_url: str | None = None,
        model: str | None = None,
        timeout_seconds: float = 10.0,
    ) -> None:
        self._base_url = (
            base_url or os.environ.get("OLLAMA_BASE_URL") or "http://localhost:11434"
        ).rstrip("/")
        self._model = model or os.environ.get("OLLAMA_MODEL") or self.default_model
        self._timeout_seconds = timeout_seconds

    @property
    def configured(self) -> bool:
        return validate_local_ollama_url(self._base_url)

    def available(self, timeout: float = 1.0, assume_local: bool = False) -> bool:
        if not validate_local_ollama_url(self._base_url):
            return False
        if assume_local:
            return True
        global _OLLAMA_PROBE_CACHE
        now = time.monotonic()
        with _OLLAMA_PROBE_LOCK:
            cached = _OLLAMA_PROBE_CACHE
            if (
                cached is not None
                and cached[1] == self._base_url
                and now - cached[0] < _OLLAMA_PROBE_TTL_SECONDS
            ):
                return cached[2]
        ok = False
        try:
            resp = requests.get(
                f"{self._base_url}/api/tags",
                timeout=timeout,
                allow_redirects=False,
                proxies={"http": "", "https": "", "all": "", "no_proxy": "*"},
            )
            ok = resp.status_code == 200 and bool(resp.json().get("models"))
        except (requests.RequestException, ValueError, AttributeError):
            ok = False
        with _OLLAMA_PROBE_LOCK:
            _OLLAMA_PROBE_CACHE = (now, self._base_url, ok)
        return ok

    def generate(self, req: LLMRequest) -> LLMResponse:
        model = req.model or self._model
        if _cancelled(req):
            return _cancelled_response(req)
        if not self.available(assume_local=is_offline_mode()):
            return LLMResponse(self.name, model, "", ok=False, error="ollama_unavailable")
        url = f"{self._base_url}/api/chat"
        messages: list[dict[str, str]] = []
        if req.system_instruction:
            messages.append({"role": "system", "content": req.system_instruction})
        messages.append({"role": "user", "content": _compose_prompt(req)})
        body: dict[str, Any] = {"model": model, "messages": messages, "stream": False}
        if req.json_mode:
            body["format"] = "json"
        try:
            resp = post_to_local_ollama(url, json=body, timeout=req.timeout_seconds)
            resp.raise_for_status()
            data = resp.json()
            raw_text = data["message"]["content"]
            text, error = _prepare_json_text(_THINK_RE.sub("", raw_text), req.json_mode)
        except requests.Timeout:
            return LLMResponse(self.name, model, "", ok=False, error="timeout")
        except PermissionError:
            return LLMResponse(self.name, model, "", ok=False, error="connection_error")
        except requests.RequestException:
            return LLMResponse(self.name, model, "", ok=False, error="connection_error")
        except (KeyError, IndexError, TypeError, ValueError):
            return LLMResponse(self.name, model, "", ok=False, error="invalid_response")
        if error:
            return LLMResponse(self.name, model, "", ok=False, error=error)
        return LLMResponse(self.name, model, text, ok=bool(text), error="" if text else "empty_response")


def reset_ollama_availability_cache() -> None:
    """Clear the bounded Ollama availability probe cache (tests/synthetic use)."""
    global _OLLAMA_PROBE_CACHE
    with _OLLAMA_PROBE_LOCK:
        _OLLAMA_PROBE_CACHE = None


def _default_adapters() -> dict[str, Any]:
    return {
        "groq": GroqAdapter(),
        "gemini": GeminiAdapter(),
        "deepseek": DeepSeekAdapter(),
        "ollama": OllamaAdapter(),
    }


class MultiProviderLLMClient:
    """Bounded multi-provider LLM client with fail-closed, authorized fallback.

    Selection uses capability, health, runtime mode, provider availability, and
    (for cloud providers) independent privacy/operation/zero-cost dispatch.
    Ollama is local and is allowed without cloud dispatch authorization, but
    only against a loopback endpoint. Privacy and dispatch are revalidated
    immediately before every attempt; success returns the first response and
    never retries or duplicates a successful call.
    """

    def __init__(
        self,
        adapters: dict[str, Any] | None = None,
        selector: ProviderSelector | None = None,
        availability: Any | None = None,
    ) -> None:
        self._adapters = adapters if adapters is not None else _default_adapters()
        self._availability = availability
        self._circuits: dict[str, CircuitBreaker] = {}
        if selector is None:

            def _default_available(name: str) -> bool:
                if name != "ollama":
                    return True
                adapter = self._adapters.get("ollama")
                if adapter is None:
                    return False
                if isinstance(adapter, OllamaAdapter):
                    return adapter.available(assume_local=is_offline_mode())
                return True

            self._selector = ProviderSelector(
                require_authorization=True, availability=_default_available
            )
        else:
            self._selector = selector

    def _candidate_available(self, name: str) -> bool:
        if name != "ollama":
            return True
        adapter = self._adapters.get("ollama")
        if adapter is None:
            return False
        if isinstance(adapter, OllamaAdapter):
            return adapter.available(assume_local=is_offline_mode())
        if self._availability is not None:
            return bool(self._availability(name))
        return True

    def _fallback_order(self) -> list[str]:
        """Credential-inventory fallback filtered through the full policy.

        The selector is authoritative. Unknown adapter names (for synthetic or
        plugin providers) remain eligible only when they pass the independent
        dispatch gate; known providers cannot bypass availability, health,
        credentials, paid-authorization, or zero-cost checks via this path.
        """
        raw = select_llm_providers()
        eligible = set(self._selector.filter_eligible(raw, env=os.environ))
        known = set(self._selector.known_providers)
        ordered: list[str] = []
        for name in raw:
            if name in eligible:
                ordered.append(name)
            elif name not in known and provider_dispatch_permitted(name, "inference"):
                ordered.append(name)
        return ordered

    def _build_order(
        self,
        req: LLMRequest,
        preferred_provider: str | None,
        allowed_providers: list[str] | None,
        local_first: bool,
    ) -> list[str]:
        if is_offline_mode():
            order: list[str] = ["ollama"]
        elif preferred_provider:
            ranked = self._selector.rank(req.prompt, env=os.environ)
            order = [preferred_provider] + [name for name in ranked if name != preferred_provider]
            if not ranked:
                # An explicit preference must not suppress the credentialed
                # fallback when the selector has no ranked candidate.
                order = [preferred_provider] + self._fallback_order()
        else:
            ranked = self._selector.rank(req.prompt, env=os.environ)
            order = ranked or self._fallback_order()
        if local_first and "ollama" in order:
            order = ["ollama"] + [name for name in order if name != "ollama"]
        if allowed_providers is not None:
            allowed = set(allowed_providers)
            order = [name for name in order if name in allowed]
        seen: set[str] = set()
        ordered: list[str] = []
        for name in order:
            if name not in seen:
                seen.add(name)
                ordered.append(name)
        return ordered

    def generate(
        self,
        req: LLMRequest,
        preferred_provider: str | None = None,
        allowed_providers: list[str] | None = None,
        local_first: bool = False,
    ) -> LLMResponse:
        if _cancelled(req):
            return _cancelled_response(req)
        effective = _effective_request(req)

        if is_offline_mode():
            order = ["ollama"]
        else:
            order = self._build_order(effective, preferred_provider, allowed_providers, local_first)
        if allowed_providers is not None:
            allowed = set(allowed_providers)
            order = [name for name in order if name in allowed]

        if not is_offline_mode():
            verdict = cloud_processing_permitted(
                prompt=effective.prompt,
                system_prompt=effective.system_instruction,
            )
            if not is_eligible_verdict(verdict):
                if "ollama" in order and self._candidate_available("ollama"):
                    order = ["ollama"]
                else:
                    return LLMResponse(
                        "none",
                        req.model or "",
                        "I'm unable to process this turn through cloud intelligence "
                        "right now, so it will be handled locally.",
                        ok=False,
                        error="privacy_denied",
                    )
        elif "ollama" not in order or not self._candidate_available("ollama"):
            return LLMResponse(
                "none",
                req.model or "",
                "I'm offline and no local model is available right now.",
                ok=False,
                error="ollama_unavailable",
            )

        last_err = "no_provider_available"
        last_provider = "none"
        qm = get_quota_manager()
        for name in order:
            if _cancelled(req):
                return _cancelled_response(req)
            adapter = self._adapters.get(name)
            if adapter is None or not self._candidate_available(name):
                continue
            selector_available = getattr(self._selector, "is_available", None)
            if selector_available is not None and not selector_available(name):
                continue
            selector_health = getattr(self._selector, "health", None)
            if selector_health is not None and not selector_health.is_available(name):
                continue
            # Circuit breaker gate (per-client, fresh per instance)
            circuit = self._circuit(name)
            allowed, _cb_msg = circuit.allow_request()
            if not allowed:
                last_err = "circuit_open"
                last_provider = name
                continue
            if name != "ollama":
                # Revalidate privacy and dispatch immediately before every cloud
                # attempt. Fallback never inherits an earlier decision.
                if not is_eligible_verdict(
                    cloud_processing_permitted(
                        prompt=effective.prompt,
                        system_prompt=effective.system_instruction,
                    )
                ):
                    continue
                if not provider_dispatch_permitted(name, "inference"):
                    continue
                # Quota reservation at the dispatch boundary (fail-closed on
                # unknown/exhausted/corrupt quota). Unknown quota returns False.
                if not qm.reserve(name, requests=1):
                    last_err = "quota_exhausted"
                    last_provider = name
                    continue
                dispatch_token = f"{name}:{time.monotonic_ns()}"
            else:
                dispatch_token = None
            started = time.perf_counter()
            try:
                res = adapter.generate(effective)
            except Exception:
                self._record_health(name, failed=True)
                circuit.record_failure("adapter_error")
                # Uncertain outcome: the request may already have reached the
                # provider. Conservatively keep the reservation consumed; do NOT
                # release. Pre-dispatch cancellation never reaches here.
                last_err = "adapter_error"
                last_provider = name
                continue
            if res.ok:
                self._record_health(name, failed=False, latency_ms=(time.perf_counter() - started) * 1000.0)
                circuit.record_success()
                if name != "ollama":
                    qm.commit(name, requests=1, dispatch_token=dispatch_token)
                return res
            self._record_health(name, failed=True)
            circuit.record_failure(res.error or "provider_error")
            last_err = res.error or last_err
            last_provider = name
            # Permanent errors: do not retry via fallback for auth failures
            err = (res.error or "").lower()
            if "401" in err or "403" in err or "unauthorized" in err or "forbidden" in err:
                break
        return LLMResponse(last_provider, req.model or "", "", ok=False, error=last_err)

    def _circuit(self, name: str) -> CircuitBreaker:
        key = name.strip().lower()
        if key not in self._circuits:
            self._circuits[key] = CircuitBreaker(name)
        return self._circuits[key]

    def _record_health(self, name: str, *, failed: bool, latency_ms: float = 0.0) -> None:
        health = getattr(self._selector, "health", None)
        if health is None:
            return
        if failed:
            health.record_failure(name)
        else:
            health.record_success(name, latency_ms)
