# FRIDAY Project Status

- **Phase 1**: closed (conditional). Main `f09d7fe`.
- **H.1 (current)**: multilingual research + benchmark complete on branch `feat/friday-h1-multilingual-model-benchmark` (issue #175, milestone #3). Awaiting PR + CI; no merge.
- **Baseline preserved**: qwen2.5:3b default, approved English personality, Kokoro/Hinata voice, 1.14x, HYBRID, stable launcher. No production defaults changed.
- **Models tested**: qwen2.5:3b, qwen3:4b, qwen3:1.7b (local loopback only).
- **Recommendation**: add qwen3:1.7b (multilingual); keep qwen2.5:3b (English); gemma3:4b backup; qwen3:4b not for 8GB.
- **Not started**: production multilingual routing, speech implementation, Phase 2, Phase 3, Phase 8, Hindi/Hinglish integration.
- **Privacy**: synthetic data; no protected dirs/production memory; local scans clean.