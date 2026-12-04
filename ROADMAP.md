# FRIDAY Roadmap

## Phase 1 — Core Intelligence (closed, conditional)
- Merged PR #172/#174; main `f09d7fe`. Conditional acceptance (physical voice avg 6.67/10). Milestone #2 closed.

## H.1 — Hindi/Hinglish Multilingual Model Benchmark (current)
- Research + 120-scenario reusable benchmark; live bounded run (40/model) on qwen2.5:3b, qwen3:4b, qwen3:1.7b.
- Recommendation: add **qwen3:1.7b** as multilingual candidate; keep qwen2.5:3b English default; gemma3:4b backup; qwen3:4b not for 8GB.
- No production defaults changed; no routing implemented. Milestone #3; issue #175; branch `feat/friday-h1-multilingual-model-benchmark`.

## Phase 2 — Personality & Conversational Style (not started)
- Deferred: honorifics, unnecessary questions, feedback adaptation.

## Phase 3 — Advanced Memory (not started)
- Deferred: semantic retrieval ("which … prefer"), memory clarification, summaries.

## Phase 8 — Advanced Factual Verification (not started)
- Deferred: scientific factual accuracy.

## Hindi/Hinglish production integration (not started)
- Awaiting H.1 acceptance and explicit go-ahead.