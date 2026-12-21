# Wake-Word & Voice Lifecycle Setup (Phase 11.6.2)

## 1. Approved Voice Configuration

- **Speaker**: Kokoro `bf_lily` (English-only `en-gb`, local ONNX).
- **Base Speed**: `1.15x` across `runtime_profile`, `TTSEngine`, `NeuralTTSEngine`, `PersonalityEngine`, and diagnostics.
- **Expressive Delivery**: Bounded adaptive pacing around `1.15x` (`0.96x`–`1.24x`) with Markdown, URL, and emoji stripping before synthesis.

## 2. Reproducible `openWakeWord` Setup

`openWakeWord` runs 100% locally on 16 kHz mono PCM16 audio frames (`WakeWordDetector` in `src/friday/audio/wake_word.py`).

1. Install into the project virtual environment:
   ```bash
   .venv/bin/pip install openwakeword
   ```
2. Download or supply a verified wake-word ONNX model (for example `hey_friday.onnx`), verify its SHA-256 checksum before loading, and set:
   ```bash
   export WAKE_WORD_MODEL_PATH="/path/to/verified/hey_friday.onnx"
   ```
3. Verify readiness without modifying macOS settings:
   ```bash
   FRIDAY_TEST_MODE=1 .venv/bin/python -m friday.cli --voice-info
   ```

## 3. Voice Lifecycle & Acoustic Audit

- **Duplex Microphone**: Native `AVAudioEngine` duplex capture (`NativeAudioDuplex`) handles capture, hardware acoustic echo cancellation (`setVoiceProcessingEnabled`), barge-in cancellation, and next-utterance capture.
- **False Interruption Risks**:
  - High speaker volume near the built-in microphone can leak TTS audio into the capture stream if hardware AEC is disabled or degraded.
  - Non-owner speech in a shared room can trigger barge-in unless `SpeakerVerifier` (`--owner-voice`) is enrolled and active.
- **Owner Verification**:
  - Use `--owner-voice` with an enrolled owner voiceprint; unverified speakers are rejected before command dispatch.
- **Supervised Acceptance Boundary**:
  - Automated tests run under `FRIDAY_TEST_MODE=1` with simulated audio and hardware adapters. Physical acoustic reliability, AEC effectiveness, and owner isolation require supervised owner testing on real hardware.

## 4. Kokoro `bf_lily` Capabilities & Voice Model Comparison

`bf_lily` (Kokoro-82M ONNX) remains the approved reference voice at `1.15x` base speed.

- **Actual Kokoro Capabilities**: Supports `speed` scaling (`0.96x`–`1.24x`), language-specific phonemization (`en-gb` / `en-us`), and punctuation-driven pauses. It does **not** support acoustic emotion conditioning, SSML prosody tags, or pitch-contour control.
- **Alternative Comparison (Proposal Only — No Replacement Without Owner Acceptance)**:
  - **Kokoro-82M (`bf_lily`, current)**: Apache-2.0, 100% local ONNX (~300 MB RAM), fast on M1 8 GB (~150–400 ms per short segment after warm-up), zero cloud egress, deterministic privacy.
  - **Piper / VITS ONNX**: MIT, 100% local, very low latency (<150 ms) and tiny footprint (~100 MB), but flatter prosody and less natural British/assistant timbre than `bf_lily`.
  - **F5-TTS / CosyVoice / XTTS-v2**: Higher expressive range, but 1.5–3+ GB RAM/VRAM, noticeably slower first-audio on M1 8 GB CPU/MPS, and restrictive/non-commercial licenses (e.g., CPML for XTTS).
  - **Cloud Neural TTS (ElevenLabs / OpenAI / Cartesia)**: Highest expressiveness, but requires paid API keys, adds network latency, and transmits response text externally.
  - **Recommendation**: Retain `bf_lily` @ `1.15x` as the local default for M1 8 GB privacy and latency; evaluate any alternative only under explicit owner authorization.

