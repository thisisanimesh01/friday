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
