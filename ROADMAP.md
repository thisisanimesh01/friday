# FRIDAY Roadmap

## Phase 1 — Core Intelligence (closed, conditional)
- Merged PR #172/#174; main `f09d7fe` (will advance on H.1 merge). Conditional acceptance (physical voice avg 6.67/10). Milestone #2 closed.

## H.1 — Hindi/Hinglish Multilingual Model Benchmark (completed)
- Full 120 benchmark: qwen3:1.7b lang_ok 0.992, 18/25 proxy, 3.56s avg, 237ms TTFT; qwen2.5:3b 0.958, 16/25, 5.53s.
- Dual-model switching ~3.1s/switch, ~1.9x slower warm → **session-aware residency**.
- qwen3:4b rejected (thinking-output formatting + 8GB pressure); gemma3:4b untested alternative.
- **Authorization repair**: language-aware guard (EN/HI/Hinglish) at core + dispatch boundary; 100-scenario integrated safety 0 unauthorized; 105/105 tests.
- Final: English qwen2.5:3b; multilingual qwen3:1.7b; session-aware residency; non-thinking.
- Milestone #3; issue #175; PR #176; branch `feat/friday-h1-multilingual-model-benchmark`.

## H.2–H.5 — Multilingual integration checkpoint (planned, not started)
- Production language-aware routing, speech, memory consistency. Alternating-language consistency gap (dual 14/20, single 11/20) assigned to H.2.

## Phase 2 — Personality & Conversational Style (not started)
## Phase 3 — Advanced Memory (not started)
## Phase 8 — Advanced Factual Verification (not started)
## Hindi/Hinglish production integration (not started)