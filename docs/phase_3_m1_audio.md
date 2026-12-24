# Phase 3 M1 audio processing

## Production paths

The terminal voice-input loop in `friday.app` owns capture, pre-roll, endpoint detection and the STT handoff. `AudioLifecycle` owns PortAudio stream open, retry and teardown. Its requested input format is signed PCM16, mono, 16 kHz in 320-sample blocks. Device rates are negotiated by the backend. The CLI uses 400 ms of pre-roll and the existing adaptive trailing-silence policy and 15-second utterance limit. The CLI VAD can lower its onset threshold after 250 ms of quiet while keeping the existing adaptive noise-floor guard. Its capture queue is bounded to 900 blocks for the interruption handoff and 50 blocks for single-turn input. `DuplexMicrophone` has a separate 12-block ingress queue and a bounded 800-block interruption buffer. Overflow invalidates a partial utterance and resumes after a quiet interval. `AudioRecorder` and `HandsFreeController` remain separate from this CLI capture loop.

For a voice-input session using PortAudio, the capture consumer applies a 20 ms overlap-add filter before VAD and STT. Its spectral gain is bounded, the estimate updates on stable low-level inputs, and clipped windows bypass spectral attenuation. The filter resets after a discontinuity or at a new capture. Wake-word input retains the device frames. The existing playback monitor uses its own reference-aware acoustic processor. Its software echo filter assists the interruption decision, which requires keyboard confirmation in degraded mode.

With the explicit `FRIDAY_AUDIO_BACKEND=native` selection, the consented CLI voice-input session tries the existing direct CoreAudio Voice Processing I/O helper. The AVAudioEngine paths in the helper are diagnostic probes. Direct capture and playback share one Voice Processing I/O unit. Negotiated CoreAudio input is converted to 16 kHz mono PCM16 on the Swift worker. Approved Hannah output stays 24 kHz PCM at the player boundary and the helper resamples to the actual output stream rate. Native input bypasses the fallback capture filter. Native microphone and render timestamps share the helper host clock. The Python bridge uses the microphone timestamp and age to place the playback start on its monotonic clock for the residual echo check. Missing or implausible timing requires keyboard confirmation before cancellation. The Swift callbacks use a nonblocking lock attempt and bounded storage. The worker drains and resamples capture and writes framed messages. Default input and output device changes terminate the native session so the CLI can recover.

A native READY message verifies startup and the processing flag. Acoustic attenuation, intelligibility and double-talk behavior need physical measurements. If native initialization is unavailable, the CLI announces the degraded capability. Native permission denial takes the keyboard path. Offline and private modes follow the existing text-only and outbound authorization rules. Signal processing has no external service dependency, and the new diagnostics expose counts rather than recorded audio or transcripts.

## Reproduce the synthetic measurements

```sh
bash .github/ci/offline-test.sh python scripts/benchmark_microphone.py --minutes 30
```

The benchmark produces numeric output on stdout. It compares identical synthetic 16 kHz fixtures with and without the fallback filter, processes 90,000 frames as fast as the host permits, and separately saturates the existing native ingress queue without any devices. The software echo fixture exercises the existing monitor filter with a 60 ms delayed echo. It cannot exercise Apple's hardware processing. This run measures processor cost and bounded queue behavior. It does not establish a 30-minute wall-clock device endurance result.

## Supervised macOS checks

Run only with the operator present and explicit permission for microphone access. Start with the MacBook's built-in devices and the approved Python environment. The following probe starts microphone streams, reports the negotiated formats and exits without opening STT or TTS.

```sh
PYTHON_DOTENV_DISABLED=1 FRIDAY_AUDIO_BACKEND=native friday --diagnose-native-audio
```

Repeat after denying microphone permission, then after restoring permission. Repeat on the intended external input and output devices. Record only the stage, status and format values. The probe checks startup and format negotiation. For a physical AEC measurement, a supervised local harness needs to send operator-authorized playback through the same Voice Processing I/O unit and compare a level-matched reference-off capture with the reference-on capture. Keep measurements in memory and retain aggregate levels only. Run echo-only, standalone quiet speech, double-talk, cancellation and device change cases, keeping hardware output level and microphone position fixed. A live FRIDAY voice session can call configured inference providers and is outside this zero-inference check.

## Roadmap and open verification

Phase 0 and Phase 1 M1–M5 are complete. Phase 2 M1–M3 and its operator DR are approved. Phase 3 M1 contains the capture improvements and still requires supervised acoustic verification. Phase 3 M2, M3, the Phase 3 DR and Phases 4–10 are pending.

The Hannah cross-process reservation test explicitly uses the fork start method. Its use is separate from the capture implementation. Retain it and the process-level reservation lock while investigating Python runtime warnings independently.
