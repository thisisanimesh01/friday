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

## 5. Blocker

Orpheus 3B on Apple M1 8 GB via MLX is **~4.1-4.6x slower than realtime** with TTFA 6.7-8.2 s,
far above the <2 s target. The GGUF/llama.cpp (orpheus-cpp) path does not produce audio on this
setup (failed llama_context creation / zero-duration output). Tara cannot run acceptably for
production conversational TTS on this hardware under the zero-cost constraint.

Per task instructions: production voice-path integration is **not** enabled; legacy engines preserved;
no rejected voice is used as an automatic fallback. Adapter ships as an opt-in, non-production
backend with accurate diagnostics.

## 6. Manual playback / test commands

```sh
# One-time model placement (already downloaded to authorised workspace)
export FRIDAY_ORPHEUS_MODEL_DIR=/Users/animeshyadav/Desktop/friday_workspace/orpheus-m2/model

# Quick smoke (isolated venv)
/Users/animeshyadav/Desktop/friday_workspace/orpheus-m2/venv/bin/python - <<'PY'
import time, mlx.core as mx
from mlx_audio.tts.utils import load_model
m = load_model('/Users/animeshyadav/Desktop/friday_workspace/orpheus-m2/model', lazy=False)
t = time.perf_counter()
parts = [r.audio for r in m.generate(text="Hello, I am Friday.", voice="tara", stream=False) if r.audio.shape[0] > 0]
a = mx.concatenate(parts)
print("TTFA/total", round(time.perf_counter()-t, 3), "dur", round(a.shape[0]/24000, 3))
import soundfile as sf
sf.write('/tmp/tara_smoke.wav', __import__('numpy').array(a.tolist(), dtype='float32'), 24000)
PY
afplay /tmp/tara_smoke.wav

# Run adapter tests
PYTHONPATH=src /Users/animeshyadav/Desktop/project/friday/.venv/bin/python -m pytest tests/test_orpheus_adapter.py -q
# Ruff / compileall
/Users/animeshyadav/Desktop/project/friday/.venv/bin/ruff check src/friday/audio/engines/orpheus.py
/Users/animeshyadav/Desktop/project/friday/.venv/bin/python -m compileall -q .
```

## 7. Test results

- `tests/test_orpheus_adapter.py`: 16 passed.
- ruff: clean (new/changed files).
- compileall: clean.
- Full suite: not re-run in full (no new failures introduced in touched modules).

## 8. Remaining blockers / limitations

- Performance: Orpheus 3B RTF ~4.1-4.6x on M1 8 GB; TTFA 6.7-8.2 s. Not production-ready.
- GGUF/llama.cpp path non-functional on this setup.
- Model weights (~2.8 GB) and venv live in authorised workspace, not committed.
- Production voice path remains on existing engines; Tara available only via explicit opt-in.
EOF
echo done