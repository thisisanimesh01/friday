"""Targeted regression tests for consolidated adaptive LLM routing (Phase 4 M1).

All provider transports are synthetic/mocked. No live inference, credentials,
or network access is used. Provider authorization is established explicitly and
independently, never inferred from an API key.
"""

from __future__ import annotations

import threading
from types import SimpleNamespace

import pytest

import friday.core.llm_providers as llm_providers
from friday import llm_router
from friday.core.llm_providers import (
    GroqAdapter,
    LLMRequest,
    MultiProviderLLMClient,
    OllamaAdapter,
    reset_ollama_availability_cache,
)
from friday.core.provider_inventory import get_redacted_inventory
from friday.core.provider_selector import (
    ProviderHealthTracker,
    ProviderSelector,
)
from friday.privacy import (
    PrivacyVerdict,
    authorize_cloud_operation,
    authorize_provider,
    reset_provider_authorization,
    verify_zero_cost_eligibility,
)


@pytest.fixture(autouse=True)
def _isolated_routing_state(monkeypatch):
    for key in (
        "GROQ_API",
        "GEMINI_API",
        "GEMINI_API_KEY",
        "DEEPSEEK_API",
        "DEEPSEEK_PAID_AUTHORIZED",
        "OLLAMA_BASE_URL",
        "OLLAMA_MODEL",
        "FRIDAY_MODE",
        "ALLOW_CLOUD_FALLBACK",
        "FRIDAY_STRICT_OFFLINE",
    ):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("FRIDAY_MODE", "online")
    monkeypatch.setenv("ALLOW_CLOUD_FALLBACK", "1")
    reset_provider_authorization()
    reset_ollama_availability_cache()

    # Synthetic gateway: LLM destinations are allowlisted and DNS is not
    # resolved, so adapter tests stay offline while exercising real gates.
    import friday.outbound as outbound
    from friday.network.gateway import NetworkGateway

    test_gateway = NetworkGateway(
        allowed_domains=(
            "api.groq.com",
            "generativelanguage.googleapis.com",
            "api.deepseek.com",
        ),
        allow_private_ips_for_tests=True,
    )
    monkeypatch.setattr(outbound, "get_network_gateway", lambda: test_gateway)
    monkeypatch.setattr(outbound, "is_offline_mode", lambda: False)
    monkeypatch.setattr(outbound, "is_private_mode", lambda: False)
    monkeypatch.setattr(outbound, "external_network_available", lambda: True)

    yield
    reset_provider_authorization()
    reset_ollama_availability_cache()


def _authorize(provider: str, operation: str = "inference") -> None:
    authorize_provider(provider)
    authorize_cloud_operation(provider, operation)
    verify_zero_cost_eligibility(provider)


class _FakeAdapter:
    def __init__(self, name: str, *, response: str = "ok", error: str | None = None):
        self.name = name
        self.calls: list[LLMRequest] = []
        self.response = response
        self.error = error

    def generate(self, req: LLMRequest) -> llm_providers.LLMResponse:
        self.calls.append(req)
        if self.error is not None:
            return llm_providers.LLMResponse(self.name, "fake", "", ok=False, error=self.error)
        return llm_providers.LLMResponse(self.name, "fake", self.response, ok=True)


class _FakeSession:
    def __init__(self, payload: dict, status_code: int = 200):
        self.payload = payload
        self.status_code = status_code
        self.calls: list[tuple[str, dict]] = []

    def post(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return SimpleNamespace(
            status_code=self.status_code,
            json=lambda: self.payload,
        )


def _selector(**kwargs) -> ProviderSelector:
    kwargs.setdefault("availability", lambda _name: True)
    return ProviderSelector(**kwargs)


def test_selector_enforces_credentials_paid_and_dispatch_authorization() -> None:
    env = {"GROQ_API": "g", "GEMINI_API": "e", "DEEPSEEK_API": "d"}
    credential_selector = _selector(require_authorization=False)
    assert "deepseek" not in credential_selector.rank("debug this traceback", env=env)

    paid_env = {**env, "DEEPSEEK_PAID_AUTHORIZED": "1"}
    assert "deepseek" in credential_selector.rank("debug this traceback", env=paid_env)

    auth_selector = _selector(require_authorization=True)
    assert "gemini" not in auth_selector.rank("explain in detail HTTP/2", env=paid_env)
    assert "deepseek" not in auth_selector.rank("debug this traceback", env=paid_env)

    _authorize("gemini")
    assert "gemini" in auth_selector.rank("explain in detail HTTP/2", env=paid_env)
    assert "deepseek" not in auth_selector.rank("debug this traceback", env=paid_env)


def test_cost_denial_fails_closed_until_zero_cost_is_verified(monkeypatch) -> None:
    monkeypatch.setenv("GEMINI_API", "key")
    authorize_provider("gemini")
    authorize_cloud_operation("gemini", "inference")
    # No verify_zero_cost_eligibility: billing eligibility is unknown.
    selector = _selector(require_authorization=True)
    env = {"GEMINI_API": "key"}
    assert "gemini" not in selector.rank("Hello", env=env)

    gemini = _FakeAdapter("gemini", response="hello")
    client = MultiProviderLLMClient(
        adapters={"gemini": gemini}, selector=selector
    )
    denied = client.generate(LLMRequest(prompt="Hello"))
    assert denied.ok is False
    assert denied.error == "no_provider_available"
    assert gemini.calls == []

    verify_zero_cost_eligibility("gemini")
    allowed = client.generate(LLMRequest(prompt="Hello"))
    assert allowed.ok is True
    assert allowed.provider == "gemini"
    assert len(gemini.calls) == 1


def test_client_skips_unauthorized_provider_even_if_selection_includes_it(monkeypatch) -> None:
    monkeypatch.setenv("GROQ_API", "groq-key")
    monkeypatch.setenv("GEMINI_API", "gemini-key")
    groq = _FakeAdapter("groq", response="groq answer")
    gemini = _FakeAdapter("gemini", response="gemini answer")
    permissive = _selector(require_authorization=False)
    client = MultiProviderLLMClient(
        adapters={"groq": groq, "gemini": gemini}, selector=permissive
    )
    _authorize("gemini")

    res = client.generate(LLMRequest(prompt="Hello", json_mode=False))
    assert res.ok is True
    assert res.provider == "gemini"
    assert groq.calls == []
    assert len(gemini.calls) == 1


def test_fallback_uses_second_authorized_provider_without_duplicate_calls(monkeypatch) -> None:
    monkeypatch.setenv("GEMINI_API", "gemini-key")
    monkeypatch.setenv("DEEPSEEK_API", "deepseek-key")
    monkeypatch.setenv("DEEPSEEK_PAID_AUTHORIZED", "1")
    gemini = _FakeAdapter("gemini", error="rate_limited")
    deepseek = _FakeAdapter("deepseek", response="fallback answer")
    client = MultiProviderLLMClient(
        adapters={"gemini": gemini, "deepseek": deepseek},
        selector=_selector(require_authorization=True),
    )
    _authorize("gemini")
    _authorize("deepseek")

    res = client.generate(LLMRequest(prompt="Hello", json_mode=False))
    assert res.ok is True
    assert res.provider == "deepseek"
    assert res.text == "fallback answer"
    assert len(gemini.calls) == 1
    assert len(deepseek.calls) == 1


class _EmptyRankSelector(ProviderSelector):
    """Selector that returns no ranked candidates but still has eligible ones."""

    def rank(self, prompt: str, env: dict[str, str] | None = None, require_authorization: bool | None = None) -> list[str]:
        return []


def test_explicit_preference_falls_back_when_selector_has_no_ranked_candidate(
    monkeypatch,
) -> None:
    monkeypatch.setenv("GEMINI_API", "gemini-key")
    monkeypatch.setenv("DEEPSEEK_API", "deepseek-key")
    monkeypatch.setenv("DEEPSEEK_PAID_AUTHORIZED", "1")
    gemini = _FakeAdapter("gemini", error="rate_limited")
    deepseek = _FakeAdapter("deepseek", response="fallback answer")
    client = MultiProviderLLMClient(
        adapters={"gemini": gemini, "deepseek": deepseek},
        selector=_EmptyRankSelector(require_authorization=True),
    )
    _authorize("gemini")
    _authorize("deepseek")

    res = client.generate(LLMRequest(prompt="Hello", json_mode=False), preferred_provider="gemini")
    assert res.ok is True
    assert res.provider == "deepseek"
    assert len(gemini.calls) == 1
    assert len(deepseek.calls) == 1


class _UnavailableAfterRankSelector(ProviderSelector):
    """Reports availability during ranking but not on the per-attempt check."""

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self.availability_checks = 0

    def is_available(self, name: str) -> bool:
        if name == "gemini":
            self.availability_checks += 1
            return self.availability_checks > 1
        return True


def test_per_attempt_availability_check_skips_ranked_but_now_unavailable_provider(
    monkeypatch,
) -> None:
    monkeypatch.setenv("GEMINI_API", "gemini-key")
    gemini = _FakeAdapter("gemini", response="should not be used")
    local = _FakeAdapter("ollama", response="local answer")
    selector = _UnavailableAfterRankSelector(
        require_authorization=True,
        availability=lambda _name: True,
    )
    client = MultiProviderLLMClient(
        adapters={"gemini": gemini, "ollama": local},
        selector=selector,
    )
    _authorize("gemini")

    res = client.generate(LLMRequest(prompt="Hello", json_mode=False))
    assert res.ok is True
    assert res.provider == "ollama"
    assert gemini.calls == []
    assert len(local.calls) == 1


def test_missing_credentials_and_unavailable_providers_fail_closed() -> None:
    groq = _FakeAdapter("groq", response="groq")
    gemini = _FakeAdapter("gemini", response="gemini")
    client = MultiProviderLLMClient(
        adapters={"groq": groq, "gemini": gemini},
        selector=_selector(require_authorization=True),
    )
    res = client.generate(LLMRequest(prompt="Hello"))
    assert res.ok is False
    assert res.error == "no_provider_available"
    assert groq.calls == [] and gemini.calls == []


def test_unavailable_provider_is_skipped_and_health_cooldown_applies() -> None:
    state = {"ollama": False}
    local = _FakeAdapter("ollama", response="local")
    client = MultiProviderLLMClient(
        adapters={"ollama": local},
        selector=_selector(require_authorization=True),
        availability=lambda name: state.get(name, True),
    )
    denied = client.generate(LLMRequest(prompt="Hello"))
    assert denied.ok is False
    assert denied.error == "no_provider_available"
    assert local.calls == []

    state["ollama"] = True
    allowed = client.generate(LLMRequest(prompt="Hello"))
    assert allowed.ok is True
    assert allowed.provider == "ollama"
    assert len(local.calls) == 1

    health_selector = ProviderSelector(
        health=ProviderHealthTracker(cooldown_seconds=30.0),
        require_authorization=True,
        availability=lambda _name: True,
    )
    _authorize("gemini")
    health_selector.health.record_failure("gemini")
    assert "gemini" not in health_selector.rank("Hello", env={"GEMINI_API": "key"})


def test_offline_and_private_modes_use_local_only(monkeypatch) -> None:
    cloud = _FakeAdapter("gemini", response="cloud")
    local = _FakeAdapter("ollama", response="local")
    client = MultiProviderLLMClient(
        adapters={"gemini": cloud, "ollama": local},
        selector=_selector(require_authorization=True),
    )

    monkeypatch.setenv("FRIDAY_MODE", "offline")
    offline_res = client.generate(LLMRequest(prompt="Hello"))
    assert offline_res.ok is True and offline_res.provider == "ollama"
    assert cloud.calls == []

    monkeypatch.setenv("FRIDAY_MODE", "private")
    private_res = client.generate(LLMRequest(prompt="Hello"))
    assert private_res.ok is True and private_res.provider == "ollama"
    assert cloud.calls == []


def test_privacy_denied_uses_local_only_and_fails_closed_without_local(
    monkeypatch,
) -> None:
    monkeypatch.setenv("FRIDAY_MODE", "online")
    monkeypatch.setenv("ALLOW_CLOUD_FALLBACK", "1")
    cloud = _FakeAdapter("gemini", response="cloud")
    local = _FakeAdapter("ollama", response="local")
    client = MultiProviderLLMClient(
        adapters={"gemini": cloud, "ollama": local},
        selector=_selector(require_authorization=True),
    )
    monkeypatch.setattr(
        llm_providers, "cloud_processing_permitted", lambda **_kwargs: PrivacyVerdict.DENIED
    )

    res = client.generate(LLMRequest(prompt="Hello"))
    assert res.ok is True and res.provider == "ollama"
    assert cloud.calls == []

    cloud_only = MultiProviderLLMClient(
        adapters={"gemini": cloud},
        selector=_selector(require_authorization=True),
    )
    denied = cloud_only.generate(LLMRequest(prompt="Hello"))
    assert denied.ok is False
    assert denied.error == "privacy_denied"
    assert cloud.calls == []


def test_cancellation_prevents_dispatch_and_between_provider_fallback(monkeypatch) -> None:
    monkeypatch.setenv("GROQ_API", "groq-key")
    monkeypatch.setenv("GEMINI_API", "gemini-key")
    pre_cancelled = threading.Event()
    pre_cancelled.set()
    groq = _FakeAdapter("groq", response="groq")
    gemini = _FakeAdapter("gemini", response="gemini")
    client = MultiProviderLLMClient(
        adapters={"groq": groq, "gemini": gemini},
        selector=_selector(require_authorization=True),
    )
    _authorize("groq")
    _authorize("gemini")

    cancelled = client.generate(
        LLMRequest(prompt="Hello", cancellation=pre_cancelled)
    )
    assert cancelled.ok is False
    assert cancelled.error == "cancelled"
    assert groq.calls == [] and gemini.calls == []

    class _CancelAfterCall(_FakeAdapter):
        def __init__(self, name, event, **kwargs):
            super().__init__(name, **kwargs)
            self.event = event

        def generate(self, req):
            response = super().generate(req)
            self.event.set()
            return response

    event = threading.Event()
    first = _CancelAfterCall("groq", event, error="rate_limited")
    second = _FakeAdapter("gemini", response="gemini")
    cancelling_client = MultiProviderLLMClient(
        adapters={"groq": first, "gemini": second},
        selector=_selector(require_authorization=True),
    )
    _authorize("groq")
    _authorize("gemini")
    result = cancelling_client.generate(LLMRequest(prompt="Hello", cancellation=event))
    assert result.ok is False
    assert result.error == "cancelled"
    assert len(first.calls) == 1
    assert second.calls == []


def test_groq_adapter_requires_authorization_and_enforces_json_mode(monkeypatch) -> None:
    monkeypatch.setenv("FRIDAY_MODE", "online")
    monkeypatch.setenv("ALLOW_CLOUD_FALLBACK", "1")
    session = _FakeSession(
        {"choices": [{"message": {"content": '{"intent":"chat","args":{}}'}}]}
    )
    adapter = GroqAdapter(api_key="dummy_groq", session=session)
    req = LLMRequest(prompt="hello", json_mode=True)

    denied = adapter.generate(req)
    assert denied.ok is False
    assert denied.error.startswith("outbound_denied")
    assert session.calls == []

    _authorize("groq")
    allowed = adapter.generate(req)
    assert allowed.ok is True
    assert allowed.provider == "groq"
    assert allowed.text == '{"intent":"chat","args":{}}'
    assert session.calls[-1][1]["json"]["response_format"] == {"type": "json_object"}


def test_ollama_adapter_is_loopback_only_and_uses_local_transport(
    monkeypatch,
) -> None:
    external = OllamaAdapter(base_url="https://example.com")
    assert external.available() is False
    assert external.generate(LLMRequest(prompt="hello")).ok is False

    monkeypatch.setenv("FRIDAY_MODE", "offline")
    captured: dict[str, object] = {}

    class _OllamaResponse:
        status_code = 200

        def raise_for_status(self) -> None:
            return None

        def json(self):
            return {"message": {"content": '{"intent":"chat","args":{}}'}}

    def fake_post(url, **kwargs):
        captured["url"] = url
        captured["body"] = kwargs["json"]
        return _OllamaResponse()

    monkeypatch.setattr(llm_providers, "post_to_local_ollama", fake_post)
    adapter = OllamaAdapter()
    res = adapter.generate(LLMRequest(prompt="hello", json_mode=True))
    assert res.ok is True
    assert res.text == '{"intent":"chat","args":{}}'
    assert str(captured["url"]).startswith("http://localhost:11434/api/chat")
    assert captured["body"]["format"] == "json"


def test_adapters_return_cancelled_without_sending(monkeypatch) -> None:
    event = threading.Event()
    event.set()
    session = _FakeSession({"choices": [{"message": {"content": "should not send"}}]})
    groq = GroqAdapter(api_key="dummy", session=session)
    assert groq.generate(LLMRequest(prompt="hello", cancellation=event)).error == "cancelled"
    assert session.calls == []

    monkeypatch.setattr(llm_providers, "is_offline_mode", lambda: True)
    ollama = OllamaAdapter()
    assert ollama.generate(LLMRequest(prompt="hello", cancellation=event)).error == "cancelled"


def test_route_command_uses_adaptive_client_and_deterministic_fallback(
    monkeypatch,
) -> None:
    local = _FakeAdapter("ollama", response='{"intent":"set_reminder","args":{"time":"18:30","message":"meeting"}}')
    monkeypatch.setattr(llm_providers, "_default_adapters", lambda: {"ollama": local})
    monkeypatch.setenv("FRIDAY_MODE", "offline")
    monkeypatch.setattr(llm_router, "LLM_PROVIDER", "auto")
    monkeypatch.setattr(llm_router, "OLLAMA_STRICT_OFFLINE", False)

    assert llm_router.route_command("remind me later") == {
        "intent": "set_reminder",
        "args": {"time": "18:30", "message": "meeting"},
    }
    assert len(local.calls) == 1

    failing = _FakeAdapter("ollama", error="connection_error")
    monkeypatch.setattr(llm_providers, "_default_adapters", lambda: {"ollama": failing})
    assert llm_router.route_command("create file notes.txt") == {
        "intent": "create_file",
        "args": {"filename": "notes.txt"},
    }
    assert len(failing.calls) == 1


def test_generate_with_provider_uses_consolidated_client(monkeypatch) -> None:
    local = _FakeAdapter("ollama", response="local reply")
    monkeypatch.setattr(llm_providers, "_default_adapters", lambda: {"ollama": local})
    monkeypatch.setenv("FRIDAY_MODE", "offline")

    ok, text, provider = llm_router.generate_with_provider(
        "hello", system_instruction="be brief"
    )
    assert (ok, text, provider) == (True, "local reply", "ollama")
    assert len(local.calls) == 1
    assert local.calls[0].system_instruction == "be brief"


def test_inventory_is_redacted_and_marks_local_ollama() -> None:
    rows = get_redacted_inventory(
        {"GROQ_API": "dummy_secret_value", "DEEPSEEK_API": "another_secret"}
    )
    by_name = {row["provider"]: row for row in rows}
    assert {"Groq", "Gemini", "DeepSeek", "Ollama"} <= set(by_name)
    assert by_name["Ollama"]["local"] is True
    assert by_name["Groq"]["requires_zero_cost_verification"] is True
    assert "dummy_secret_value" not in str(rows)
    assert "another_secret" not in str(rows)
