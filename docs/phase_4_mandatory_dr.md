# Phase 4 Mandatory DR — Provider Reliability, Quota, and Latency

## Scope
Phase 4 M3: Provider reliability, latency optimization, and zero-cost quota management.

## Defects Corrected
1. **Unknown quota fails open → fails closed.** `ProviderQuotaManager.reserve()` now returns `False` when no budget limit is configured for a provider (both `request_limit` and `token_limit` are `None`), so unknown quota denies dispatch instead of allowing it.
2. **In-memory only → durable persistent ledger.** Quota accounting is persisted in a SQLite ledger with WAL mode, surviving process restarts. Cross-process safety is provided by `fcntl` locking on a sidecar lock file plus `BEGIN IMMEDIATE` transactions.
3. **Release on adapter failure → conservative counting.** Reservations are released only when dispatch definitely did not occur (pre-dispatch cancellation). Failed, timed-out, or uncertain dispatched requests remain conservatively counted (budget consumed).
4. **Benchmark lacked outcome assertions.** The synthetic benchmark now asserts expected response outcomes, budget invariants, and unauthorized dispatch counts across 100+ scenarios, reporting p50/p95/p99.

## Supported commands (merged checkout)

```bash
# Full network-isolated regression (as specified in Phase 4 M3 task)
bash .github/ci/offline-test.sh python -m pytest tests/ -q -rs -p no:cacheprovider

# Ruff lint
python -m ruff check src tests .github/ci

# Compilation
python -m compileall -q main.py src tests .github/ci

# Security: Bandit static scan
python .github/ci/static_security.py

# Publication scan (restricted paths / secrets)
python .github/ci/publication_scan.py

# Targeted M3 quota/reliability tests
python -m pytest tests/test_phase_4_m3_provider_reliability.py -q

# M2 contextual intelligence tests (regression guard)
python -m pytest tests/test_phase_4_m2_contextual_personality.py -q

# M1 adaptive routing tests (regression guard)
python -m pytest tests/test_phase9_3_2_multi_provider_llm.py tests/test_adaptive_routing_benchmark.py -q
```

## Quota enforcement properties
- **Fail-closed:** Unknown, corrupt, or exhausted quota denies dispatch.
- **Paid-only and unknown-cost providers remain denied.** `DEEPSEEK_PAID_AUTHORIZED` does not override the zero-cost requirement.
- **Durable:** SQLite ledger with WAL mode survives restarts; reservations persist across simulated process restarts.
- **Concurrency-safe:** `fcntl` sidecar lock + `BEGIN IMMEDIATE` transactions for cross-process safety.
- **Idempotent:** `commit()` with a `dispatch_token` commits at most once; no double-counting.
- **Conservative:** Transport failures after dispatch consume budget; pre-dispatch cancellation does not.
- **Hannah budgets independent:** `hannah_quota_manager()` provides a separate quota manager for voice budgets.

## Synthetic vs live
- All tests in this phase are synthetic (mocked providers, controllable timing).
- No live inference, credentials, .env access, paid APIs, or model downloads.
- Physical microphone/speaker activation is never used; Hannah remains the exclusive English production voice.
- Offline/private operation remains text-only.

## Results (baseline 265751fa)
- Full regression: 4894 passed, 3 skipped (Ollama/faster-whisper unavailable in sandbox), 0 failed, 0 errors.
- M3 quota/reliability: 29 passed, 0 failed.
- Ruff: 0 findings. Compileall: clean.
- Bandit: 0 gate-level findings. Publication scan: 0 restricted paths.
