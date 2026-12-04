# FRIDAY H.1 — Multilingual Model Research (Apple M1, 8GB)

## Baseline (unchanged)
- Default: **qwen2.5:3b** (Ollama, 1.9GB, Q4_K_M). Approved English personality, Kokoro ONNX + Hinata voice, 1.14x, English behavior, automatic HYBRID, stable launcher — all preserved. No production defaults changed.

## Hardware
- Apple M1, **8 GB** unified memory, macOS. Disk free before pulls: ~52 GiB (after: ~48 GiB). Swap already under pressure (~7.5 GB used before testing), so **one model at a time**, bounded context/output.

## Candidates evaluated
| Model | Params / quant | Size | License | Multilingual evidence | 8GB fit |
|---|---|---|---|---|---|
| qwen2.5:3b (baseline) | 3B Q4_K_M | 1.9GB | Apache-2.0 | Good EN; limited HI | Yes (default) |
| **qwen3:1.7b** | 1.7B Q4_K_M | 1.4GB | Apache-2.0 | Qwen3 100+ languages, strong multilingual instruction following | **Yes (best headroom)** |
| qwen3:4b | 4.02B Q4_K_M | 2.5GB | Apache-2.0 | 100+ languages; strong reasoning/multilingual | Yes (weights) but slow under 8GB |
| gemma3:4b | 3.88B Q4_K_M | 3.4GB | Gemma Terms | 140+ languages; IndicGenBench 57.2 (PT 4B), MGSM 34.7, XQuAD 68.0 | Yes (not downloaded) |
| Indic-focused (Sarvam-30B, Krutrim-2 12B, Nemotron-4 Mini Hindi 4B, BharatGPT 3B, Aya Expanse 8B) | 3B–30B | 1.9–19GB | mixed | Indic-tuned; Hinglish not benchmarked in cards | Only 3–4B fit; quality varies |

## Selection (≤2 additional)
- **qwen3:1.7b** — best headroom for STT/TTS alongside the LLM; Apache-2.0; full language consistency in testing.
- **qwen3:4b** — strongest raw multilingual/reasoning of the small set, but **not recommended on 8GB** (see results: ~11.5s avg, memory pressure, thinking-style output).
- **Backup (not downloaded):** gemma3:4b (strong Indic evidence, Gemma license) for higher-memory machines.

## Sources
- Ollama model pages: `ollama.com/library/qwen3:4b`, `ollama.com/library/gemma3:4b`, `ollama.com/library/qwen3`.
- Hugging Face cards: `Qwen/Qwen3-4B`, `Qwen/Qwen3-4B-GGUF`, `google/gemma-3-4b-it`.
- Indic leaderboards: `indicllms.com`, `indicllms.com/speed-and-memory`, `suhasbhairav.com/india/indic-llm/leaderboard`.
- Qwen3 README (Apache-2.0, 100+ languages, Ollama guidance).

## Caveats
- "Multilingual support" ≠ natural Hindi/Hinglish. Automated scores are proxies; human evaluation is required.
- qwen3:4b on this Ollama build ignored `think:false` and emitted reasoning preamble, inflating latency and lowering proxy correctness.
- Live hosted validation was **not** performed (no authorized free config); results are local-loopback only.
## Closure update
- **qwen3:4b**: preliminarily rejected for the 8GB pipeline — it ignored `think:false` (thinking-output formatting, not a reasoning failure) and was too slow under memory pressure. Not re-run.
- **gemma3:4b**: retained as an **untested research alternative** only (not a validated backup); not downloaded.
- **Final**: multilingual = qwen3:1.7b; English default = qwen2.5:3b; residency = session-aware.
