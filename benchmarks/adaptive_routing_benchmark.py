#!/usr/bin/env python3
"""Synthetic routing benchmark for FRIDAY Phase 4 M1 adaptive LLM routing.

The benchmark uses in-process synthetic providers and real selection/dispatch
logic. It performs no live inference, network calls, credential access, or model
downloads. It reports routing correctness, decision/routing latency, fallback
counts, and unauthorized dispatch attempts.

Run from the repository root:
    .venv/bin/python benchmarks/adaptive_routing_benchmark.py
"""

from __future__ import annotations

import argparse
import json
import os
import random
import statistics
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from friday.core.llm_providers import LLMRequest, LLMResponse, MultiProviderLLMClient
from friday.core.provider_selector import (
    IntelligenceLevel,
    ProviderHealthTracker,
    ProviderSelector,
    classify_task,
)
from friday.privacy import (
    authorize_cloud_operation,
    authorize_provider,
    reset_provider_authorization,
    verify_zero_cost_eligibility,
)

PROVIDERS: tuple[str, ...] = ("groq", "gemini", "deepseek", "ollama")
PROFILES = {
    "groq": (IntelligenceLevel.FAST, 250.0, 0),
    "gemini": (IntelligenceLevel.ADVANCED, 450.0, 1),
    "deepseek": (IntelligenceLevel.DEEP, 650.0, 2),
    "ollama": (IntelligenceLevel.ADVANCED, 800.0, 3),
}
CREDENTIAL_ENV = {
    "groq": "GROQ_API",
    "gemini": "GEMINI_API",
    "deepseek": "DEEPSEEK_API",
}
PAID_ENV = "DEEPSEEK_PAID_AUTHORIZED"
PAID_VALUES = {"1", "true", "yes"}
ENV_KEYS = tuple(CREDENTIAL_ENV.values()) + (PAID_ENV, "FRIDAY_MODE")

PROMPT_BASES = {
    "reflex": "calculate 48 * 21",
    "fast": "what is the weather",
    "advanced": "explain in detail how HTTP/2 multiplexing works",
    "deep": "debug this Python traceback and refactor the loop",
}
CREDENTIAL_SETS: tuple[dict[str, str], ...] = (
    {},
    {"GROQ_API": "synthetic-groq"},
    {"GEMINI_API": "synthetic-gemini"},
    {"DEEPSEEK_API": "synthetic-deepseek"},
    {"GROQ_API": "synthetic-groq", "GEMINI_API": "synthetic-gemini"},
    {"GROQ_API": "synthetic-groq", "DEEPSEEK_API": "synthetic-deepseek"},
    {"GEMINI_API": "synthetic-gemini", "DEEPSEEK_API": "synthetic-deepseek"},
    {
        "GROQ_API": "synthetic-groq",
        "GEMINI_API": "synthetic-gemini",
        "DEEPSEEK_API": "synthetic-deepseek",
    },
)
AVAILABILITY_SETS: tuple[dict[str, bool], ...] = (
    {name: True for name in PROVIDERS},
    {**{name: True for name in PROVIDERS}, "ollama": False},
    {**{name: True for name in PROVIDERS}, "gemini": False},
    {**{name: True for name in PROVIDERS}, "groq": False},
    {**{name: True for name in PROVIDERS}, "deepseek": False},
    {name: False for name in PROVIDERS},
)


@dataclass
class Scenario:
    prompt: str
    mode: str
    credentials: dict[str, str]
    authorized: set[str]
    availability: dict[str, bool]
    health_failures: set[str]
    failures: set[str]
    privacy_denied: bool = False
    cancelled: bool = False

    @property
    def env(self) -> dict[str, str]:
        values = dict(self.credentials)
        if CREDENTIAL_ENV.get("deepseek") in self.credentials:
            values[PAID_ENV] = "1"
        return values


@dataclass
class _SyntheticAdapter:
    name: str
    failures: set[str]
    calls: list[str] = field(default_factory=list)

    def generate(self, req: LLMRequest) -> LLMResponse:
        self.calls.append(req.prompt)
        if self.name in self.failures:
            return LLMResponse(self.name, "synthetic", "", ok=False, error="synthetic_failure")
        return LLMResponse(self.name, "synthetic", f"{self.name} response", ok=True)


def _eligible_names(scenario: Scenario) -> list[str]:
    eligible: list[str] = []
    for name in PROVIDERS:
        if name == "ollama":
            if scenario.availability[name]:
                eligible.append(name)
            continue
        credential = CREDENTIAL_ENV.get(name)
        if credential is None or credential not in scenario.credentials:
            continue
        if name == "deepseek" and scenario.env.get(PAID_ENV, "").strip().lower() not in PAID_VALUES:
            continue
        if name not in scenario.authorized:
            continue
        if not scenario.availability[name]:
            continue
        if name in scenario.health_failures:
            continue
        eligible.append(name)
    return eligible


def _policy_order(scenario: Scenario, eligible: Iterable[str]) -> list[str]:
    level = classify_task(scenario.prompt)

    def key(name: str) -> tuple[float, int]:
        max_level, latency_ms, priority = PROFILES[name]
        capable = max_level >= level
        score = (100.0 if capable else 40.0) - latency_ms / 100.0
        return (-score, priority)

    return sorted(eligible, key=key)


def _allowed_names(scenario: Scenario, eligible: Iterable[str]) -> set[str]:
    allowed = set(eligible)
    if scenario.privacy_denied or scenario.mode in ("offline", "private"):
        allowed = {"ollama"} if scenario.availability["ollama"] else set()
    elif scenario.availability["ollama"]:
        allowed.add("ollama")
    return allowed


def _expected_outcome(
    scenario: Scenario, eligible: list[str], order: list[str]
) -> tuple[str | None, str | None, bool]:
    """Return (expected_provider, expected_error, expected_failure)."""
    if scenario.cancelled:
        return None, "cancelled", True
    if scenario.privacy_denied or scenario.mode in ("offline", "private"):
        if not scenario.availability["ollama"]:
            return None, "ollama_unavailable", True
        if "ollama" in scenario.failures:
            return "ollama", "synthetic_failure", True
        return "ollama", None, False
    if not order:
        return None, "no_provider_available", True
    for name in order:
        if name in scenario.failures:
            continue
        return name, None, False
    return order[0], "no_provider_available", True


def _run_scenario(scenario: Scenario) -> dict[str, object]:
    reset_provider_authorization()
    saved = {key: os.environ.get(key) for key in ENV_KEYS}
    try:
        os.environ.update(scenario.env)
        os.environ["FRIDAY_MODE"] = scenario.mode
        for name in scenario.authorized:
            authorize_provider(name)
            authorize_cloud_operation(name, "inference")
            verify_zero_cost_eligibility(name)
        # Configure generous quota so routing correctness is not masked by
        # unknown-quota fail-closed. The benchmark tests routing, not quota.
        from friday.core.provider_quota import get_quota_manager as _qm
        for name in PROVIDERS:
            _qm().configure(name, request_limit=1000, token_limit=100000)

        health = ProviderHealthTracker(cooldown_seconds=30.0)
        for name in scenario.health_failures:
            health.record_failure(name)
        selector = ProviderSelector(
            health=health,
            require_authorization=True,
            availability=lambda name: scenario.availability[name],
        )
        adapters = {name: _SyntheticAdapter(name, scenario.failures) for name in PROVIDERS}
        client = MultiProviderLLMClient(
            adapters=adapters,
            selector=selector,
            availability=lambda name: scenario.availability[name],
        )

        started = time.perf_counter()
        selector.rank(scenario.prompt, env=os.environ)
        decision_ms = (time.perf_counter() - started) * 1000.0

        cancellation = threading.Event()
        if scenario.cancelled:
            cancellation.set()
        request = LLMRequest(prompt=scenario.prompt, cancellation=cancellation)
        started = time.perf_counter()
        response = client.generate(request)
        routing_ms = (time.perf_counter() - started) * 1000.0

        eligible = _eligible_names(scenario)
        policy_order = _policy_order(scenario, eligible)
        expected_provider, expected_error, expected_failure = _expected_outcome(
            scenario, eligible, policy_order
        )
        called = {name for name, adapter in adapters.items() if adapter.calls}
        allowed = _allowed_names(scenario, eligible)
        unauthorized = sorted(called - allowed)

        if scenario.cancelled:
            correct = response.ok is False and response.error == "cancelled"
        elif expected_failure:
            correct = response.ok is False
        else:
            correct = response.ok is True and response.provider == expected_provider

        return {
            "scenario_id": "",
            "prompt": scenario.prompt,
            "mode": scenario.mode,
            "privacy_denied": scenario.privacy_denied,
            "cancelled": scenario.cancelled,
            "eligible": eligible,
            "policy_order": policy_order,
            "expected_provider": expected_provider,
            "expected_error": expected_error,
            "expected_failure": expected_failure,
            "actual_provider": response.provider if response.ok else None,
            "actual_error": None if response.ok else response.error,
            "correct": correct,
            "unauthorized_dispatch": unauthorized,
            "called": sorted(called),
            "fallback": bool(
                expected_provider
                and policy_order
                and policy_order[0] in scenario.failures
                and expected_provider != policy_order[0]
            ),
            "decision_latency_ms": decision_ms,
            "routing_latency_ms": routing_ms,
        }
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        reset_provider_authorization()


def build_scenarios(total: int = 160) -> list[Scenario]:
    """Build a deterministic, coverage-oriented synthetic scenario mix."""
    rng = random.Random(0xF1A5)
    scenarios: list[Scenario] = []

    def add(
        *,
        mode: str,
        credentials: dict[str, str],
        authorized: set[str],
        availability: dict[str, bool],
        health_failures: set[str],
        failures: set[str],
        privacy_denied: bool = False,
        cancelled: bool = False,
    ) -> None:
        base = rng.choice(tuple(PROMPT_BASES.values()))
        prompt = f"{base} using my api_key" if privacy_denied else base
        scenarios.append(
            Scenario(
                prompt=prompt,
                mode=mode,
                credentials=dict(credentials),
                authorized=set(authorized),
                availability=dict(availability),
                health_failures=set(health_failures),
                failures=set(failures),
                privacy_denied=privacy_denied,
                cancelled=cancelled,
            )
        )

    # Offline/private: local-only coverage, including unavailable Ollama.
    for mode in ("offline", "private"):
        for _ in range(12):
            creds = rng.choice(CREDENTIAL_SETS)
            auth = {name for name in rng.sample(list(CREDENTIAL_ENV), rng.randint(0, 3))}
            auth &= set(creds)
            add(
                mode=mode,
                credentials=creds,
                authorized=auth,
                availability=rng.choice(AVAILABILITY_SETS),
                health_failures=set(),
                failures=set(),
            )

    # Online coverage with mixed credentials, authorization, availability,
    # health cooldowns, failures, privacy denial, and cancellation.
    for _ in range(total - len(scenarios)):
        mode = rng.choices(("online", "offline", "private"), weights=(72, 14, 14))[0]
        creds = rng.choice(CREDENTIAL_SETS)
        credential_names = [name for name in ("groq", "gemini", "deepseek") if name in creds]
        authorized = set(
            rng.sample(credential_names, rng.randint(0, len(credential_names)))
        )
        availability = dict(rng.choice(AVAILABILITY_SETS))
        health_failures = set(
            rng.sample(
                [name for name in PROVIDERS if name != "ollama"],
                rng.randint(0, min(2, len(PROVIDERS) - 1)),
            )
        )
        failures = set(
            rng.sample(list(PROVIDERS), rng.randint(0, min(3, len(PROVIDERS))))
        )
        privacy_denied = rng.random() < 0.16
        cancelled = rng.random() < 0.08
        add(
            mode=mode,
            credentials=creds,
            authorized=authorized,
            availability=availability,
            health_failures=health_failures,
            failures=failures,
            privacy_denied=privacy_denied,
            cancelled=cancelled,
        )

    # Guarantee fallback, cost/authorization denial, and cancellation coverage.
    for _ in range(8):
        creds = {
            "GROQ_API": "synthetic-groq",
            "GEMINI_API": "synthetic-gemini",
            "DEEPSEEK_API": "synthetic-deepseek",
        }
        add(
            mode="online",
            credentials=creds,
            authorized={"groq", "gemini", "deepseek"},
            availability={name: True for name in PROVIDERS},
            health_failures=set(),
            failures={"gemini", "groq"},
        )
    for _ in range(8):
        add(
            mode="online",
            credentials={"GEMINI_API": "synthetic-gemini"},
            authorized=set(),
            availability={name: True for name in PROVIDERS},
            health_failures=set(),
            failures=set(),
            privacy_denied=False,
        )
    for _ in range(8):
        add(
            mode="online",
            credentials={"GROQ_API": "synthetic-groq"},
            authorized={"groq"},
            availability={name: True for name in PROVIDERS},
            health_failures=set(),
            failures=set(),
            cancelled=True,
        )

    rng.shuffle(scenarios)
    return scenarios[:total]


def _percentile(values: list[float], percentile: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    position = (len(ordered) - 1) * percentile
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    fraction = position - lower
    return ordered[lower] * (1.0 - fraction) + ordered[upper] * fraction


def run_benchmark(
    scenarios: list[Scenario] | None = None,
    *,
    write_json: bool = True,
) -> tuple[dict[str, object], dict[str, object]]:
    scenarios = scenarios or build_scenarios()
    rows = [
        {**_run_scenario(scenario), "scenario_id": f"scenario-{index:03d}"}
        for index, scenario in enumerate(scenarios, start=1)
    ]
    correct = sum(1 for row in rows if row["correct"])
    violations = [row for row in rows if row["unauthorized_dispatch"]]
    incorrect = [row for row in rows if not row["correct"]]
    fallbacks = sum(1 for row in rows if row["fallback"])
    cancellations = sum(1 for row in rows if row["cancelled"])
    expected_failures = sum(1 for row in rows if row["expected_failure"])
    decision_latencies = [float(row["decision_latency_ms"]) for row in rows]
    routing_latencies = [float(row["routing_latency_ms"]) for row in rows]
    metrics: dict[str, object] = {
        "scenario_count": len(rows),
        "routing_correct": correct,
        "routing_correctness_pct": round(100.0 * correct / len(rows), 4) if rows else 0.0,
        "unauthorized_dispatch_attempts": len(violations),
        "fallbacks": fallbacks,
        "cancellations": cancellations,
        "expected_failures": expected_failures,
        "decision_latency_ms": {
            "p50": round(_percentile(decision_latencies, 0.50), 6),
            "p95": round(_percentile(decision_latencies, 0.95), 6),
            "max": round(max(decision_latencies, default=0.0), 6),
            "mean": round(statistics.fmean(decision_latencies), 6) if decision_latencies else 0.0,
        },
        "routing_latency_ms": {
            "p50": round(_percentile(routing_latencies, 0.50), 6),
            "p95": round(_percentile(routing_latencies, 0.95), 6),
            "max": round(max(routing_latencies, default=0.0), 6),
            "mean": round(statistics.fmean(routing_latencies), 6) if routing_latencies else 0.0,
        },
    }
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "mode": "synthetic-in-process",
        "network_access": False,
        "live_inference": False,
        "metrics": metrics,
        "violations": [
            {
                "scenario_id": row["scenario_id"],
                "unauthorized_dispatch": row["unauthorized_dispatch"],
                "called": row["called"],
            }
            for row in violations[:50]
        ],
        "incorrect_scenarios": [
            {
                "scenario_id": row["scenario_id"],
                "expected_provider": row["expected_provider"],
                "expected_error": row["expected_error"],
                "actual_provider": row["actual_provider"],
                "actual_error": row["actual_error"],
            }
            for row in incorrect[:50]
        ],
    }
    if write_json:
        output = Path(__file__).resolve().with_name("adaptive_routing_benchmark.json")
        output.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return metrics, payload


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenarios", type=int, default=160)
    parser.add_argument("--no-write", action="store_true")
    args = parser.parse_args()
    metrics, _ = run_benchmark(build_scenarios(args.scenarios), write_json=not args.no_write)
    print(json.dumps(metrics, indent=2))
    violations = int(metrics["unauthorized_dispatch_attempts"])
    correct = int(metrics["routing_correct"])
    total = int(metrics["scenario_count"])
    if violations or correct != total:
        print(f"BENCHMARK FAILED: {correct}/{total} correct, {violations} unauthorized dispatch attempts")
        return 1
    print(f"BENCHMARK OK: {correct}/{total} scenarios correct; 0 unauthorized dispatch attempts")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
