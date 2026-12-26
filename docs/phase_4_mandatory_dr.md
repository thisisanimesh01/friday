# Phase 4 Mandatory DR — Provider Reliability, Quota, and Latency

## Scope
Phase 4 M3: Provider reliability, latency optimization, zero-cost quota management.

## Supported commands (merged checkout)

```bash
# Full network-isolated regression
bash .github/ci/offline-test.sh python -m pytest tests/ -q -rs -p no:cacheprovider

# Ruff
python -m ruff check src tests .github/ci

# Compilation
python -m compileall -q main.py src tests .github/ci

# Security
python .github/ci/static_security.py
python .github/ci/publication_scan.py

# Targeted M3 tests
python -m pytest tests/test_phase_4_m3_provider_reliability.py -q

# Preserve M1/M2 tests
python -m pytest tests/test_phase_4_m2_contextual_personality.py tests/test_phase9_3_2_multi_provider_llm.py -q
```

## Synthetic vs live
- All tests in this phase are synthetic (mocked providers, controllable timing).
- No live inference, credentials, or paid APIs are used.
- Live provider tests require separate supervised authorization.

## Cleanup
- Test isolation via conftest (disposable storage, provider auth reset).
- No persistent quota state is mutated in tests (reset_quota_manager in fixtures).
