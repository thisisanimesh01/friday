# Phase 2 M2 — Orpheus TTS Tara integration (report)

**Status:** Adapter + regression tests + diagnostics delivered. Production voice-path integration is **BLOCKED** by measured performance (see §8). Legacy engines preserved. No M3 work.

## 1. Selected backend and model

- Backend: **MLX (mlx-audio 0.6.13)**, Llama-3B backbone, SNAC 24 kHz codec, 4-bit quantization.
- Model: `mlx-community/orpheus-3b-0.1-ft-4bit` (Apache-2.0), 1.86 GB on disk, 4-bit (group_size 64).
- Source: https://github.com/canopyai/Orpheus-TTS (Apache-2.0). MLX conversion via mlx-audio 0.0.3.
- Speaker: **tara** (pretrained, female, English). No cloning, training, or speaker creation.

## 2. Official expression controls

Official Orpheus synthesis controls: `temperature`, `top_p`, `top_k`, `repetition_penalty`,
`repetition_context_size`, `max_tokens`, `streaming_interval`.
Official expression tags (embedded in synthesis prompt only, never spoken/displayed):
`happy normal disgust sad frustrated slow excited whisper panicky curious surprise fast
crying deep sleepy angry high shout laugh chuckle sigh cough sniffle groan yawn gasp`.

Adapter maps Friday delivery styles to official controls only (temperature/top_p/repetition_penalty).
No unsupported emotion parameters are invented.

## 3. Exact Tara configuration

- `OrpheusTTSEngine(voice="tara")`, sample rate 24000 Hz, mono float32 PCM.
- Model dir: `FRIDAY_ORPHEUS_MODEL_DIR` or `<project>/models/orpheus-tara`.
- English-only: Devanagari/non-English input fails closed (returns None/False).
- Tara only: any other voice raises ValueError (no substitution).

## 4. M1 benchmarks (actual hardware, 8 GB RAM)

Cold init (load_model, lazy=False): **4.45 s**, peak 1.94 GB.
Warm synthesis (short, 73 chars): TTFA **6.65 s**, total **32.45 s**, audio **7.85 s**, RTF **4.13**, peak **3.12 GB**.
Warm synthesis (19 chars): TTFA **8.25 s**, total **15.84 s**, audio **3.41 s**, RTF **4.64**, peak **3.05 GB**.
Streaming short (73 chars): TTFA **7.53 s**, total **28.63 s**, audio **6.49 s**, RTF **4.41**, peak **3.09 GB**.
Disk footprint: **2.8 GB** (model + tokenizer + config).

Concurrent Ollama: NOT evaluated as safe — peak 3.1 GB leaves insufficient headroom on 8 GB alongside a 3B Ollama model.

## 5. Earlier blocker

Orpheus 3B on Apple M1 8 GB via MLX is **~4.1-4.6x slower than realtime** with TTFA 6.7-8.2 s,
far above the <2 s target. The GGUF/llama.cpp (orpheus-cpp) path does not produce audio on this
setup (failed llama_context creation / zero-duration output). Tara cannot run acceptably for
production conversational TTS on this hardware under the zero-cost constraint.

Per task instructions: production voice-path integration is **not** enabled; legacy engines preserved;
no rejected voice is used as an automatic fallback. Adapter ships as an opt-in, non-production
backend with accurate diagnostics.

## 6. GGUF context recovery

The existing GGUF is a 3B Llama talker with 28 layers, 8 KV heads, head width 128, and a declared 131,072-token context. Installed orpheus-cpp 0.0.3 passes `n_ctx=0`. llama-cpp-python 0.3.38 interprets zero as the training context. With FP16 K and V, 28 × 8 × 128 × 2 tensors × 2 bytes is 114,688 bytes per token. This implies 14 GiB of KV storage alone at the old context. Exact historical allocation logs were unavailable. The new CPU run logs **112 MiB** of actual KV storage at 1,024 tokens, matching the calculation. A context of 2,048 would imply 224 MiB of FP16 KV storage and was not run.

The isolated `TaraGGUFAudition` uses local GGUF and SNAC ONNX files and validates the installed tokenizer's special tokens and codec bands. It accepts only explicit 1,024 or 2,048 context, reuses one context, checks pressure before load and during synthesis, reserves space for generation, segments at natural boundaries, and treats truncation, malformed audio tokens and cancellation as failures. It never registers with Friday's production voice routing. Legacy engines remain intact.

The benchmark used an Apple M1 with 8 GiB RAM and 17 GiB free disk at preflight. Only GGUF was loaded. Network access was denied and a separate watchdog checked pressure during native initialization.

| Run | Initialization | Actual KV | Peak process RSS | Result |
|---|---:|---:|---:|---|
| Prior GGUF path | Context creation failed | Unmeasured | Unmeasured | No audio |
| Bounded CPU, 1,024 | 12.255 s including SNAC | 112 MiB | 1.333 GiB high-water at initialization | Initial prompt framing rejected its first generated token. No audio. |
| Bounded Metal attempt, 1,024 | Aborted | No allocation reported | Unmeasured | Critical memory pressure during initialization. No inference. |
| Corrected CPU path, 1,024 | 21.075 s including SNAC | 112 MiB | 0.883 GiB high-water at initialization | Critical pressure during the first utterance before a complete trial. |

CPU started at pressure level 2 with 8,335.50 MiB of swap used and ended at level 1 with 10,284.31 MiB used. The Metal attempt started at level 2 with 8,396.88 MiB used and was terminated at level 4, with 9,033.12 MiB used. The corrected CPU run moved from level 2 and 8,421.31 MiB swap used to level 4 and 10,972.06 MiB used. Its process was stopped by the watchdog. System-wide swap figures include other processes.

The tokenizer probe identified the GGUF audio prefix and verified the special-token IDs. Explicit speech-start framing reached the decoder on CPU. A separate decoder probe found that the cached ONNX graph expects int64 inputs, while the old port supplies int32. The new adapter checks the declared tensor types and uses the decoder's integer dtype. No new TTFA, RTF, throughput, warm-repeat, long-response, continuity, audio-quality or real cancellation-latency numbers are available. The synthetic tests assert frame continuity and cooperative cancellation. Those checks provide no audible quality or realtime acceptance evidence. The selected speaker is fixed to pretrained Tara in the prompt, with no alternate speaker. No audio was played or saved.

The binding reported GPU offload support. The measured CPU path used mmap, four Llama threads, batch and microbatch 128, and CPU ONNX SNAC with two intra-op threads. Full offload was attempted only in the separate Metal run. KV quantization and flash attention were left at defaults. The new overlap decoder keeps two context frames on either side while emitting only the requested samples. Runtime quality and performance of that decoder remain unverified. Concurrent Ollama and 2,048 context were deferred after the critical-pressure stop.

## 7. Regression and production status

From an isolated checkout with the CI test dependencies installed:

```sh
bash .github/ci/offline-test.sh .venv/bin/python -B -m pytest -q -p no:cacheprovider \
  tests/test_orpheus_adapter.py tests/test_orpheus_gguf.py
python -B .github/ci/publication_scan.py
```

The portable report supersedes the account-dependent playback and test commands from the earlier branch. The replacement history is based on current main and does not contain that branch's flagged commit. The production voice path remains disabled until short and long warm runs establish safe pressure, improved latency and realtime throughput, and supervised listening verifies original Tara continuity and quality.
