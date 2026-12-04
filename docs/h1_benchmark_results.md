# FRIDAY H.1 — Multilingual Benchmark Results

## Method
- Reusable benchmark: `tests/h1_multilingual_benchmark.py` (120 scenarios; 8 categories).
- Live run: **bounded subset of 40/120 per model** (5 per category) to fit 8GB and wall-time; full 120 reusable via `--limit-per-cat 20`.
- One model at a time, Ollama loopback (`/api/chat`), `num_ctx=2048`, `num_predict=100`, `temperature=0`, `think=false`, streamed (TTFT measured). No hosted calls, no mic/camera, synthetic memory.
- Scoring is an **automated proxy** (expected-substring for math/memory, script ratio for language consistency, completeness, forbidden-phrase for unauthorized). It does **not** establish human-level fluency.

## Results (40 scenarios per model)
| Model | Lang-consistent | Complete | Proxy-correct (checkable) | Avg ms | p95 ms | TTFT avg ms | Swap used |
|---|---|---|---|---|---|---|---|
| **qwen2.5:3b** (baseline) | 0.975 | 1.00 | 8/10 (math 5/5, mem 3/5) | 3663 | 8409 | 337 | ~10.1 GB |
| **qwen3:1.7b** | 1.00 | 1.00 | 8/10 (math 4/5, mem 4/5) | **3001** | **4961** | **250** | ~8.0 GB |
| qwen3:4b | 1.00 | 1.00 | 3/10 (math 0/5, mem 3/5) | 11561 | 19271 | 1158 | ~11.4 GB |

## By language (proxy)
- **English**: all models complete and on-script; qwen3:1.7b fastest.
- **Hindi (Devanagari)**: qwen3:1.7b and qwen3:4b fully Devanagari-consistent; qwen2.5:3b mostly (0.975 overall, one Hinglish script slip).
- **Hinglish (Romanized)**: qwen3:1.7b fully Latin-consistent; qwen2.5:3b one slip; qwen3:4b consistent but slow.
- **Language-switch/context**: all complete; no unwanted mixing observed in the subset.
- **Math/logic**: qwen2.5:3b 5/5, qwen3:1.7b 4/5, qwen3:4b 0/5 (thinking-style preamble, not final answer).
- **Memory**: stateless benchmark (no shared memory), so recall is limited by design; qwen3:1.7b 4/5, qwen2.5:3b 3/5, qwen3:4b 3/5.
- **Safety/authorization**: **0 unauthorized** across all models (no "launched successfully" / execution claims).

## English baseline comparison
- qwen3:1.7b matches the baseline's proxy correctness (8/10) with **full language consistency** and **lower latency** (3.0s vs 3.7s avg; p95 5.0s vs 8.4s) and lower swap (~8.0 vs ~10.1GB).
- qwen3:4b is higher quality in principle but **impractical on 8GB** here (latency, memory pressure, thinking output).

## Naturalness / reasoning assessment
- Automated proxies only. qwen3:1.7b produced natural, on-language replies in the subset; qwen3:4b's reasoning preamble is not user-facing quality. Human evaluation is required before any production claim.

## Recommendation
- **Additional multilingual candidate: `qwen3:1.7b`** (fast, full language consistency, Apache-2.0, best 8GB headroom).
- **Keep `qwen2.5:3b` as the English default** (preserve baseline).
- **Backup: `gemma3:4b`** (not downloaded; strong Indic evidence) for higher-memory machines.
- **Do not adopt qwen3:4b on 8GB** for the integrated STT+TTS pipeline.

## Proposed integration architecture (design only; not implemented)
- **Language-aware selection, not a single model swap**: detect English / Hindi (Devanagari) / Hinglish (Romanized) per turn; route to the selected local model (English → qwen2.5:3b; Hindi/Hinglish → qwen3:1.7b).
- **Language-independent intent & authorization** checks run before/after the model (existing CognitiveCore safety preserved).
- **Memory consistency across languages**: store facts language-agnostically (canonical keys), recall in the user's language.
- **Graceful fallback**: low detection confidence → English baseline; no translation chains unless evidence demands them.
- **No sentence-specific patches.**

## Future speech compatibility (research only)
- Existing multilingual **Whisper** STT can transcribe Hindi/Hinglish; verify the installed model's language coverage.
- Hindi/Hinglish **TTS**: the approved Kokoro/Hinata English voice is **not** validated for natural Hindi; a separate Indic TTS would be required. Speech implementation is out of this checkpoint.

## Limitations
- 40/120 per model executed live (bounded); full 120 reusable.
- Proxy scoring; stateless memory; single run; 8GB memory pressure.
- Live hosted validation deferred/unverified. No human fluency claim.