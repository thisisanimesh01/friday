# Phase 3 M2 terminal conversation

## Production runtime

`friday.app.run_friday` owns terminal input, in-session history and pending actions. `AudioLifecycle` owns input stream transitions and exclusive capture. `DuplexMicrophone` owns the bounded microphone queue, near-end detection and interruption handoff. The other conversation controllers and speech coordinators remain available to their existing callers. The terminal session continues using the existing Hannah engine and provider authorization.

The foreground runtime distinguishes idle, wake standby, listening, transcription, thinking, speaking, interruption, recovery and stop. `--continuous` opens a new follow-up window when the next input turn begins. Inactivity closes mic capture and pauses automatic speech. Type `start listening` to rearm and `stop listening` to pause manually. With `--wake-word` or `--hands-free`, expiration returns to foreground wake standby. A started utterance stays with the M1 endpoint detector and hard capture limit. `exit`, Ctrl+D and Ctrl+C terminate the session with no farewell synthesis. Spoken turns remain in session context and do not enter automatic transcript history on disk. Explicit memory actions retain their existing controls.

## Local wake availability

Wake standby requires an explicitly selected, existing ONNX model trained for the operator's chosen Friday phrase and confined to the FRIDAY workspace. The installed openWakeWord package must already contain its ONNX melspectrogram and embedding assets. The speech model is used over 80 ms local PCM windows with a score threshold and cooldown. The CLI opens keyboard mode if readiness checks fail. The development environment did not have openWakeWord installed. The regression fixture validates the application contract with a simulated scorer. Phrase accuracy still requires testing an actual provisioned model. [openWakeWord implementation](https://github.com/dscripka/openWakeWord/blob/main/openwakeword/utils.py)

## Interruption and actions

During generation and before playback starts, the existing microphone worker can identify sustained operator speech and buffer a replacement utterance. During playback, M1's render-reference test governs automatic barge-in. Degraded playback requires keyboard confirmation. During generation a keyboard line can cancel and become the next input. Use `:interrupt` to discard the pending response without entering another instruction. Generation cancellation is observed at the next provider yield or return. A provider blocked waiting for data can delay it, and an expired speech handoff requires the operator to repeat the instruction.

The interrupted generator is closed on its owning thread. Partial output already displayed stays on screen. Interrupted output skips synthesis and automatic completed-turn history. A replacement utterance re-enters the regular input and authorization path. Cancellation has no effect on a completed action or an existing approval requirement. Native playback rejects a cancelled submission under the pipe writer lock. If a scheduled playback fails to acknowledge cancellation within the existing wait, the native session is closed so capture can recover.

Terminal LLM text remains incrementally displayed as supported by its provider. The production Hannah route submits one authorized synthesis request for the complete eligible response and plays 24 kHz PCM. Sentence segmentation and overlapping TTS remain available to the existing coordinator callers whose engines advertise that capability. M2 does not increase Hannah request frequency.

## Reproduce verification

```sh
bash .github/ci/offline-test.sh python -m pytest -q -s \
  tests/test_phase_3_m2_conversation.py \
  tests/test_candidate_voice_entry.py::test_continuous_voice_session_idle_and_soak \
  tests/test_candidate_voice_entry.py::test_keyboard_interrupt_closes_old_generation_before_next_turn
```

The terminal soak runs 100 synthetic voice turns through the CLI. The mock pipe test measures stop acknowledgement from cancellation request through the playback caller's return. M1's noise and endpoint benchmark still applies to the captured frames. Neither test measures physical acoustics or wake-word accuracy.

## Operator-supervised Phase 3 DR

The wake capability check opens no microphone and performs no scoring. If the required assets already exist, run it with the selected model path inside the FRIDAY workspace.

```sh
PYTHON_DOTENV_DISABLED=1 friday --test-wake-word
PYTHON_DOTENV_DISABLED=1 WAKE_WORD_MODEL_PATH="$HOME/Desktop/friday_workspace/wake/hey_friday.onnx" friday --test-wake-word
```

Run the native format probe only with explicit permission for microphone access.

```sh
PYTHON_DOTENV_DISABLED=1 FRIDAY_AUDIO_BACKEND=native friday --diagnose-native-audio
```

The following foreground commands may use the configured recognition and inference providers. Run them separately when microphone, playback and inference are authorized for DR. For wake standby, use the same already-provisioned keyword model checked above.

```sh
PYTHON_DOTENV_DISABLED=1 FRIDAY_AUDIO_BACKEND=native friday --continuous --session-timeout 15 --mode online --no-memory
PYTHON_DOTENV_DISABLED=1 FRIDAY_AUDIO_BACKEND=native WAKE_WORD_MODEL_PATH="$HOME/Desktop/friday_workspace/wake/hey_friday.onnx" friday --wake-word --session-timeout 15 --mode online --no-memory
```

Check quiet and noisy wake examples, false activations, several turns after one wake, expiry, `stop listening`, and `:interrupt`. Reserve Hannah playback for a separately authorized DR session. The operator can run the following command once cloud TTS consent and free-tier eligibility are in place.

```sh
PYTHON_DOTENV_DISABLED=1 FRIDAY_AUDIO_BACKEND=native friday --continuous --session-timeout 15 --mode online --no-memory --confirm-cloud-tts --confirm-free-tier
```

Check echo-only playback, double-talk, device removal and cancellation latency. Repeat with `FRIDAY_AUDIO_BACKEND=sounddevice` to verify the keyboard-confirmed fallback. Record aggregate timing and counts only.

## Roadmap

Phase 0 and Phase 1 M1–M5 are complete. Phase 2 M1–M3 and its operator DR are approved. Phase 3 M1 and M2 implementation are complete, with physical acoustic and wake verification reserved for the supervised DR. Phase 3 M3, Phase 3 DR, and Phases 4–10 remain pending.
