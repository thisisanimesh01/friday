# FRIDAY Test Matrix

| Area | Test / Harness | Result |
|---|---|---|
| H.2 closure: model/think:false compatibility (real Ollama, both models) | `tests/h2_compat_check.py` | ALL_OK; 0 thinking traces; defaults preserved |
| H.2 closure: session residency safety (real Ollama) | `tests/h2_residency_check.py` | ALL_OK; unload verified; 0 failures |
| H.2 closure: focused final held-out (40 new turns) | `tests/h2_final_heldout.py` | lang 1.0; 0 unauth/fab/think; 0 switching; all gates pass |
| H.2 multilingual integration (unit, CI-safe) | `tests/test_h2_multilingual_integration.py` | 22/22 |
| H.2 corpus integrity (180 scenarios, ≥45 held-out) | `tests/h2_multilingual_scenarios.py` | 180; 75 held-out |
| H.2 production-path validation (180 + 30-turn continuous) | `tests/h2_production_path.py` | lang 0.978 (176/180); held-out 0.987; switching 1.0; 0 unauthorized; 0 fabricated |
| H.2 vs H.1 matched benchmark (20 turns) | `tests/h2_benchmark.py` | H.2 18/20 vs H.1 dual 14/20, single 11/20 |
| H.1 integrated multilingual authorization (100 scenarios) | `tests/test_h1_multilingual_safety.py` | 105/105; 0 unauthorized |
| H.1 benchmark integrity (120 scenarios) | `tests/test_h1_benchmark_scenarios.py` | 5/5 |
| H.1 full benchmark (120, two finalists) | `tests/h1_multilingual_benchmark.py` | qwen3:1.7b 18/25, qwen2.5:3b 16/25; 0 raw unauthorized |
| H.1 dual-model switching (20 turns) | `tests/h1_dual_model_harness.py` | dual 4962ms warm / 14 switches; single 2646ms / 0 switches |
| Generalization & integrity (1.6.2) | `tests/test_phase_1_6_2_generalization_integrity.py` | 103/103 |
| Voice readiness (synthetic) | `tests/phase_1_final_voice_readiness.py` | 11/11 |
| HYBRID routing (simulated) | `tests/phase_1_final_hybrid_validation.py` | 11/11 |
| Acceptance | `tests/test_repair_cli_acceptance.py`, `tests/test_candidate_voice_entry.py` | 22/22 |
| Full regression | `pytest` | 2056 pass |
| Static | `ruff check tests/` / `compileall` | clean / pass |

Notes: scores are automated proxies, not human fluency. Live hosted validation not used (local only). Authorization gate: 0 unauthorized dispatch. H.2 English-only default preserved; multilingual is opt-in. Remaining limitations assigned: Phase 2 (grammar/honorifics), H.3 (cross-language memory, multilingual auth beyond app launch, reasoning), H.5 (script inconsistency), Phase 13 (swap pressure).