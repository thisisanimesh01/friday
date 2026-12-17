# Phase 9.4.1: Production Voice Verification & Real-Time Architecture

## 1. Production Lily Synthesis Call Path
`get_voice_profile()` (`bf_lily`, `engine="kokoro"`, `accent="en-GB"`, `speed=1.05`) → `VoiceRouter` (English-only, Sarvam retired) → Kokoro-82M ONNX synthesis (`af_heart`/`hinata` preserved only as explicit `FRIDAY_TTS_VOICE` overrides).

## 2. Pipecat Feasibility vs. Native Audio Pipeline
- **Pipecat**: Heavy dependency stack (`pipecat-ai`, WebRTC/transport extras), adds memory/startup overhead on M1 8 GB RAM alongside Ollama, and duplicates FRIDAY's existing `VoiceRouter`, `NetworkGateway`, and `FRIDAY_TEST_MODE=1` isolation.
- **Recommendation**: **Extend FRIDAY's native audio pipeline** rather than adopting Pipecat.

## 3. Recommended Real-Time Pipeline
`Authorized audio capture → speech detection → turn detection → English STT (Groq) → FRIDAY cognition → ProviderSelector → validated response chunks → Kokoro bf_lily synthesis (1.05x) → interruptible playback`.
