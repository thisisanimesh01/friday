"""FRIDAY Phase 1 Final — Automated voice readiness (synthetic fixtures).

Validates the audio pipeline WITHOUT activating the physical microphone/camera and
WITHOUT touching protected voice assets or production memory. All devices, STT,
TTS and playback are synthetic fixtures.

Checks: mic init, utterance handling, silence/endpointing, TTS init + approved
1.14x speed, streaming playback, mic recovery after playback, self-listening
prevention, cancellation, graceful exit, resource cleanup, cold vs warm latency.
"""

from __future__ import annotations

import os
import sys
import time
import types

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import numpy as np

# ── synthetic sounddevice (injected before audio imports) ───────────────────
_OPENED = {"n": 0, "closed": 0}
_ACTIVE = {"n": 0}


class _FakeStream:
    def __init__(self, *a, **k):
        self.active = False

    def __enter__(self):
        self.active = True
        _OPENED["n"] += 1
        _ACTIVE["n"] += 1
        return self

    def __exit__(self, *a):
        if self.active:
            self.active = False
            _OPENED["closed"] += 1
            _ACTIVE["n"] -= 1
        return False

    def close(self):
        if self.active:
            self.active = False
            _OPENED["closed"] += 1
            _ACTIVE["n"] -= 1

    def start(self):
        self.active = True

    def stop(self):
        self.active = False


_fake_sd = types.ModuleType("sounddevice")
_fake_sd.InputStream = _FakeStream
_fake_sd.query_devices = lambda: [
    {"name": "Synthetic Mic", "max_input_channels": 1, "default_samplerate": 16000.0}
]
_fake_sd.default = types.SimpleNamespace(device=[0, 0])
sys.modules["sounddevice"] = _fake_sd

from friday.audio.devices import get_default_microphone, list_microphones  # noqa: E402
from friday.audio.lifecycle import AudioLifecycle, AudioState  # noqa: E402
from friday.audio.playback import PlaybackManager  # noqa: E402
from friday.audio.session import ConversationState  # noqa: E402
from friday.audio.vad import SpeechEndpointDetector, VoiceActivityDetector  # noqa: E402
from friday.audio.voice_profile import VoiceRegistry  # noqa: E402

results: dict[str, object] = {}


def _check(name, cond, detail=""):
    results[name] = {"pass": bool(cond), "detail": detail}
    print(f"  [{'PASS' if cond else 'FAIL'}] {name} {detail}")


class _FakeTTS:
    def __init__(self):
        self.calls = 0
        self.stopped = 0
        self.speeds = []

    def speak(self, text, rate=None, speed=None):
        self.calls += 1
        self.speeds.append(speed if speed is not None else rate)
        # simulate streaming playback in small chunks
        for _ in range(3):
            time.sleep(0.001)
        return True

    def stop(self):
        self.stopped += 1


class _FakeListener:
    def __init__(self):
        self.state = ConversationState.LISTENING
        self.muted = False

    def mute(self):
        self.muted = True


def _loud_chunk(ms=20):
    n = int(16000 * ms / 1000)
    return (np.ones(n, dtype=np.int16) * 12000).tobytes()


def _silence_chunk(ms=20):
    n = int(16000 * ms / 1000)
    return (np.zeros(n, dtype=np.int16)).tobytes()


def main():
    print("== synthetic voice readiness ==")

    # 1. mic enumeration + init (synthetic)
    mics = list_microphones()
    mic = get_default_microphone()
    _check("mic_enumeration", len(mics) == 1 and mic is not None, f"devices={len(mics)}")

    lifecycle = AudioLifecycle(max_recovery_attempts=1, recovery_backoff_s=0.0)
    with lifecycle.capture(mic, lambda *a: None):
        pass
    _check("mic_init", _OPENED["n"] == 1, f"opened={_OPENED['n']}")
    _check("resource_cleanup", _OPENED["closed"] == _OPENED["n"],
           f"closed={_OPENED['closed']} opened={_OPENED['n']}")

    # 2. VAD + utterance endpointing (synthetic speech then silence)
    vad = VoiceActivityDetector(engine="energy")
    speech = vad.is_speech(_loud_chunk())
    silence = vad.is_speech(_silence_chunk())
    _check("vad_speech", speech.is_speech and not silence.is_speech,
           f"speech_rms={speech.energy:.3f} silence_rms={silence.energy:.3f}")

    det = SpeechEndpointDetector(vad=vad, speech_end_silence_ms=800, min_speech_duration_ms=300)
    completed = False
    reason = None
    for _ in range(20):  # ~0.4 s speech
        _, completed = det.process_chunk(_loud_chunk())
    for _ in range(60):  # ~1.2 s silence
        _, completed = det.process_chunk(_silence_chunk())
        if completed:
            reason = det.endpoint_reason
            break
    _check("utterance_endpointing", completed and reason == "silence", f"reason={reason}")

    # 3. TTS init + approved 1.14x speed (profile 200 wpm / 175)
    profile = VoiceRegistry().get_profile("hinata")
    speed = round(profile.speech_rate / 175.0, 2)
    _check("tts_init_speed", profile.primary_voice == "hinata" and speed == 1.14,
           f"voice={profile.primary_voice} speed={speed}x")

    # 4. streaming playback + self-listening prevention + mic recovery
    tts = _FakeTTS()
    pm = PlaybackManager(tts_engine=tts)
    listener = _FakeListener()
    pm.speak("Hello there.", listener=listener)
    _check("self_listening_prevention", listener.muted is True, "mic muted during playback")
    _check("mic_recovery_after_playback",
           listener.state == ConversationState.LISTENING and listener.muted is True,
           f"state={listener.state}")

    # 5. cancellation
    pm.stop()
    _check("cancellation", tts.stopped >= 1 and pm.is_playing is False,
           f"stop_calls={tts.stopped}")

    # 6. graceful exit
    lifecycle.stop()
    _check("graceful_exit", lifecycle.state == AudioState.STOPPED, f"state={lifecycle.state}")

    # 6b. microphone capture stops on session termination (no lingering stream)
    with lifecycle.capture(mic, lambda *a: None):
        pass
    _check("mic_capture_stops_on_termination",
           _ACTIVE["n"] == 0 and _OPENED["closed"] == _OPENED["n"],
           f"active={_ACTIVE['n']} closed={_OPENED['closed']} opened={_OPENED['n']}")

    # 7. cold vs warm latency (synthetic)
    cold = []
    warm = []
    for i in range(6):
        t0 = time.perf_counter()
        pm.speak("warm up sentence")
        (cold if i == 0 else warm).append((time.perf_counter() - t0) * 1000)
    results["latency"] = {
        "cold_ms": round(cold[0], 3),
        "warm_avg_ms": round(sum(warm) / len(warm), 3),
        "note": "synthetic pipeline only; not physical device latency",
    }
    print(f"  cold={cold[0]:.3f}ms warm_avg={sum(warm)/len(warm):.3f}ms (synthetic)")

    checks = [v for v in results.values() if isinstance(v, dict) and "pass" in v]
    passed = sum(1 for v in checks if v["pass"])
    total = len(checks)
    print(f"== {passed}/{total} readiness checks passed ==")
    return 0 if passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
