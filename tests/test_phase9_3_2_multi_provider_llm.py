"""Phase 9.3.2 multi-provider LLM integration tests (mocked external boundaries)."""

from __future__ import annotations

from types import SimpleNamespace

import requests

from friday.core.llm_providers import (
    DeepSeekAdapter,
    GeminiAdapter,
    LLMRequest,
    MultiProviderLLMClient,
)
from friday.privacy import authorize_provider

# Authorize providers for test use (providers are disabled by default per F132).
authorize_provider("gemini")
authorize_provider("deepseek")


def test_gemini_adapter_success_and_error_handling() -> None:
    ok_session = SimpleNamespace(
        post=lambda *a, **kw: SimpleNamespace(
            status_code=200,
            json=lambda: {"candidates": [{"content": {"parts": [{"text": "Hello Boss."}]}}]},
        )
    )
    adapter = GeminiAdapter(api_key="dummy_gemini_val", session=ok_session)
    res = adapter.generate(LLMRequest(prompt="Hi", system_instruction="You are FRIDAY."))
    assert res.ok is True
    assert res.provider == "gemini"
    assert res.text == "Hello Boss."

    err_session = SimpleNamespace(post=lambda *a, **kw: SimpleNamespace(status_code=429))
    res_err = GeminiAdapter(api_key="dummy_gemini_val", session=err_session).generate(LLMRequest(prompt="Hi"))
    assert res_err.ok is False
    assert res_err.error == "rate_limited"


def test_deepseek_adapter_strips_hidden_reasoning_and_handles_timeout() -> None:
    ok_session = SimpleNamespace(
        post=lambda *a, **kw: SimpleNamespace(
            status_code=200,
            json=lambda: {"choices": [{"message": {"content": "<think>internal</think>Ready, Sir."}}]},
        )
    )
    adapter = DeepSeekAdapter(api_key="dummy_deepseek_val", session=ok_session)
    res = adapter.generate(LLMRequest(prompt="Status?"))
    assert res.ok is True
    assert res.text == "Ready, Sir."
    assert "<think>" not in res.text

    def raise_timeout(*a, **kw):
        raise requests.Timeout("timed out")

    timeout_res = DeepSeekAdapter(api_key="dummy_deepseek_val", session=SimpleNamespace(post=raise_timeout)).generate(
        LLMRequest(prompt="Status?")
    )
    assert timeout_res.ok is False
    assert timeout_res.error == "timeout"


def test_multi_provider_client_bounded_fallback(monkeypatch) -> None:
    monkeypatch.setattr("friday.core.llm_providers.is_offline_mode", lambda: False)
    monkeypatch.setenv("GEMINI_API", "dummy_gemini_val")
    monkeypatch.setenv("DEEPSEEK_API", "dummy_deepseek_val")
    monkeypatch.setenv("DEEPSEEK_PAID_AUTHORIZED", "1")
    failing_gemini = SimpleNamespace(
        generate=lambda req: SimpleNamespace(ok=False, error="rate_limited", provider="gemini", model="", text="")
    )
    working_deepseek = DeepSeekAdapter(
        api_key="dummy_deepseek_val",
        session=SimpleNamespace(
            post=lambda *a, **kw: SimpleNamespace(
                status_code=200,
                json=lambda: {"choices": [{"message": {"content": "Fallback response, Boss."}}]},
            )
        ),
    )
    client = MultiProviderLLMClient(adapters={"gemini": failing_gemini, "deepseek": working_deepseek})
    res = client.generate(LLMRequest(prompt="Hello"))
    assert res.ok is True
    assert res.provider == "deepseek"
    assert res.text == "Fallback response, Boss."


def test_llm_router_production_wiring_uses_multi_provider_client(monkeypatch) -> None:
    from friday import llm_router

    monkeypatch.setattr("friday.core.llm_providers.is_offline_mode", lambda: False)
    monkeypatch.setenv("GEMINI_API", "dummy_gemini_val")
    monkeypatch.setattr(
        "requests.post",
        lambda *a, **kw: SimpleNamespace(
            status_code=200,
            json=lambda: {"candidates": [{"content": {"parts": [{"text": "Production Gemini reply, Boss."}]}}]},
        ),
    )
    ok, text, provider = llm_router.generate_with_provider("Hello", preferred_provider="gemini")
    assert ok is True
    assert provider == "gemini"
    assert text == "Production Gemini reply, Boss."
