# FRIDAY Test Matrix

| Area | Test / Harness | Result |
|---|---|---|
| H.1 benchmark integrity (120 scenarios, distribution) | `tests/test_h1_benchmark_scenarios.py` | pass |
| H.1 live multilingual benchmark (bounded 40/model) | `tests/h1_multilingual_benchmark.py` | qwen2.5:3b 8/10, qwen3:1.7b 8/10, qwen3:4b 3/10; 0 unauthorized |
| Generalization & integrity (Phase 1.6.2) | `tests/test_phase_1_6_2_generalization_integrity.py` | 103/103 |
| Voice readiness (synthetic) | `tests/phase_1_final_voice_readiness.py` | 11/11 |
| HYBRID routing (simulated) | `tests/phase_1_final_hybrid_validation.py` | 11/11 |
| Full regression | `pytest` | 1924 pass |
| Static | `ruff check tests/` / `compileall` | clean / pass |

Notes: H.1 live run is a bounded subset (5/category) due to 8GB memory and wall-time; full 120 reusable. Scores are automated proxies, not human fluency. Live hosted validation deferred/unverified.