# FRIDAY Phase 4 M1 — Adaptive LLM Routing

**Status:** implemented on `intelligence/adaptive-llm-routing`, not yet merged.
**Scope:** Phase 4 M1 only. M2/M3 are intentionally out of scope.

## 1. Behavior

The consolidated `MultiProviderLLMClient` selects and dispatches across Groq,
Gemini, DeepSeek, and loopback Ollama using a deterministic capability/cost
profile plus health and availability. The provider inventory is credential-aware:
DeepSeek requires the explicit `DEEPSEEK_PAID_AUTHORIZED` marker, and cloud
providers never dispatch from a key alone. The unified client revalidates
privacy, operation authorization, zero-cost eligibility, credentials, paid
eligibility, availability, and health immediately before every attempt, so a
fallback cannot inherit a decision made for another provider.

Routing rules:

- Online auto prefers local Ollama, then the best authorized cloud provider; it
  never uses an unauthorized or unverified provider.
- `offline` and `private` modes are local-only. If Ollama is unavailable they
  fail closed rather than contacting a cloud endpoint.
- Privacy `DENIED` restricts the request to Ollama when available; otherwise it
  returns `privacy_denied` without a cloud retry.
- An explicit provider preference is attempted first, but falls back to other
  independently authorized providers when it fails or when the selector has no
  ranked candidate.
- Cancellation is cooperative and checked before every attempt and local send.
- JSON mode is validated; history, memory, and tool results are folded into the
  complete outbound payload before privacy classification.
- Cloud calls use the existing outbound gateway, destination allowlist/SSRF
  checks, unproxied local transport for Ollama, and a 30-second router cap.

## 2. Configuration

Relevant environment names:

- `LLM_PROVIDER` (`auto`, `groq`, `gemini`, `deepseek`, `ollama`).
- `OLLAMA_STRICT_OFFLINE`, `FRIDAY_MODE`, `ALLOW_CLOUD_FALLBACK`.
- `GROQ_API`, `GEMINI_API` (or `GEMINI_API_KEY` compatibility alias),
  `DEEPSEEK_API`, `DEEPSEEK_PAID_AUTHORIZED`.
- `OLLAMA_BASE_URL` (loopback only) and `OLLAMA_MODEL`.

Provider credentials are inventory inputs, not proof of dispatch authorization.
Unknown or paid-without-marker providers fail closed.

## 3. Synthetic benchmark

Harness: `benchmarks/adaptive_routing_benchmark.py` (160 deterministic scenarios,
synthetic adapters, no network, no live inference, no model downloads).
Regression guard: `tests/test_adaptive_routing_benchmark.py`.

Latest results (`benchmarks/adaptive_routing_benchmark.json`):

| Metric | Result |
| --- | ---: |
| Scenarios | 160 |
| Routing correct | 160 (100%) |
| Unauthorized dispatch attempts | 0 |
| Fallbacks observed | 3 |
| Cancellations | 13 |
| Expected failures | 95 |
| Decision p50 / p95 / max | 0.0060 / 0.0083 / 0.0218 ms |
| Routing p50 / p95 / max | 0.0120 / 0.0201 / 0.0418 ms |

These are in-process selection/dispatch timings, not end-to-end model latency.
The benchmark exercises credential sets, paid authorization, availability,
health cooldowns, adapter failures, privacy denial, offline/private local-only
behavior, and cancellation. A first harness run reported seven false
unauthorized attempts because the synthetic credential lookup used provider
names instead of `GROQ_API`/`GEMINI_API`/`DEEPSEEK_API`; the harness was fixed
and the client behavior was re-verified with 0 violations.

## 4. Tests

- `tests/test_adaptive_routing.py`: 17 tests covering credential/paid gating,
  zero-cost verification, unauthorized skip, fallback without duplicate calls,
  explicit-preference fallback, missing credentials/unavailability, per-attempt
  availability/health revalidation, health cooldowns, offline/private
  local-only behavior, privacy revalidation, cancellation, adapters, JSON
  handling, integration, and redacted inventory.
- `tests/test_fix_issue_01.py`: privacy-denied and unauthorized fallback
  regressions now exercise the consolidated client and assert no cloud calls.
- `tests/test_phase9_3_1_provider_inventory.py`: updated inventory expectations,
  paid DeepSeek fail-closed, Gemini alias, and zero-cost/local metadata.

Run locally with the isolated offline wrapper:

```bash
bash .github/ci/offline-test.sh .venv/bin/python -m pytest tests/ -q
```

## 5. Audit notes and limitations

- No live inference, paid-service calls, model downloads, or real credentials
  were used for the benchmark or the new tests.
- The benchmark is synthetic and does not measure answer quality, latency under
  real model load, or free-tier quota behavior.
- Ollama availability uses a short-lived probe cache; tests reset it explicitly.
- The implementation does not promise M2/M3 routing, learning, or additional
  providers. Those remain separate milestones.
- Publication requires green CI, privacy/security review, and merge only after
  gates; this document is not evidence of a merged PR.

## 6. Publication checklist

1. Full offline suite and lint/compile green.
2. Benchmark JSON regenerated with 0 unauthorized attempts and 100% correctness.
3. Review provider inventory, privacy gate, and fallback path for bypass risks.
4. Create/link the GitHub issue and PR; wait for hosted CI.
5. Merge only after all required checks and review; verify the merge SHA and
   issue closure. If GitHub tooling is unavailable, preserve the implementation
   and report exact remaining commands without claiming a merge.
