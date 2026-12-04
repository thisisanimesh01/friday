# FRIDAY Roadmap

## Phase 1 — Core Intelligence (closed, conditional)
- Merged PR #172/#174; main `f09d7fe`. Conditional acceptance (physical voice avg 6.67/10). Milestone #2 closed.

## H.1 — Hindi/Hinglish Multilingual Model Benchmark (validation complete; merge blocked)
- Full 120 benchmark: qwen3:1.7b lang_ok 0.992, 18/25 proxy, 3.56s avg, 237ms TTFT; qwen2.5:3b 0.958, 16/25, 5.53s.
- Dual-model switching ~3.1s/switch, ~1.9x slower warm → **session-aware residency** recommended.
- qwen3:4b rejected (thinking-output formatting + 8GB pressure); gemma3:4b untested alternative.
- **Blocker**: integrated safety found 1 unauthorized dispatch (Hinglish "Open Calculator ka matlab kya hai?"). PR #176 not merged.
- Milestone #3; issue #175; PR #176; branch `feat/friday-h1-multilingual-model-benchmark`.

## H.2–H.5 — Multilingual integration checkpoint (planned, not started)
- Production language-aware routing, speech, memory consistency — pending H.1 blocker resolution and go-ahead.

## Phase 2 — Personality & Conversational Style (not started)
## Phase 3 — Advanced Memory (not started)
## Phase 8 — Advanced Factual Verification (not started)
## Hindi/Hinglish production integration (not started)