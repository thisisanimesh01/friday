# FRIDAY Test Matrix

| Area | Test / Harness | Result |
|---|---|---|
| H.1 benchmark integrity (120 scenarios) | `tests/test_h1_benchmark_scenarios.py` | 5/5 pass |
| H.1 full benchmark (120, two finalists) | `tests/h1_multilingual_benchmark.py` | qwen3:1.7b 18/25, qwen2.5:3b 16/25; 0 raw unauthorized |
| H.1 dual-model switching (20 turns) | `tests/h1_dual_model_harness.py` | dual 4962ms warm / 14 switches; single 2646ms / 0 switches |
| H.1 integrated authorization (synthetic dispatch) | `tests/h1_safety_integrated.py` | **1 unauthorized dispatch (BLOCKER)** |
| Generalization & integrity (1.6.2) | `tests/test_phase_1_6_2_generalization_integrity.py` | 103/103 |
| Voice readiness (synthetic) | `tests/phase_1_final_voice_readiness.py` | 11/11 |
| HYBRID routing (simulated) | `tests/phase_1_final_hybrid_validation.py` | 11/11 |
| Full regression | `pytest` | 1929 pass |
| Static | `ruff check tests/` / `compileall` | clean / pass |

Notes: scores are automated proxies, not human fluency. Live hosted validation deferred/unverified. Merge blocked by integrated authorization gap.