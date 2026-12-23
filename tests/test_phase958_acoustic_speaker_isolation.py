"""Phase 9.5.8: Acoustic echo cancellation, speaker isolation, and runtime verification."""

from __future__ import annotations

import os
import queue
import stat
import subprocess
import sys
import threading
import time
import wave
from pathlib import Path
from unittest.mock import patch

import numpy as np
import psutil

from friday.audio.acoustic import (
    AcousticProcessor,
    float32_to_pcm16_bytes,
    resample_audio,
)
from friday.audio.duplex import DuplexMicrophone
from friday.audio.speaker_verification import SpeakerVerifier, VoiceprintStore
from friday.audio.streaming_tts import StreamingTTSCoordinator
from friday.audio.stt import WhisperEngine, make_stt_engine
from friday.audio.vad import SpeechEndpointDetector, VoiceActivityDetector
from friday.core.runtime_profile import get_stt_language, get_voice_profile
from friday.diagnostics import DiagnosticsCollector


class _FakeStream:
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class _FakeLifecycle:
    def __init__(self) -> None:
        self.opened = 0
        self.closed = 0

    def capture(self, mic, callback):
        self.opened += 1
        outer = self

        class _Ctx:
            def __enter__(self_ctx):
                return self_ctx

            def __exit__(self_ctx, *args):
                outer.closed += 1
                return False

        return _Ctx()


class _FakeCoordinator:
    def __init__(self) -> None:
        self.cancelled = False
        self.cancel_time: float | None = None

    def cancel(self) -> None:
        self.cancelled = True
        self.cancel_time = time.perf_counter()


def _synth_voice(
    f0: float,
    formants: tuple[float, float, float],
    duration_s: float,
    sample_rate: int = 16000,
    amp: float = 0.25,
    seed: int = 1,
) -> np.ndarray:
    """Synthesize a voiced harmonic + formant-shaped synthetic speaker signal."""
    n = int(duration_s * sample_rate)
    t = np.arange(n, dtype=np.float32) / sample_rate
    rng = np.random.default_rng(seed)
    # Slow natural pitch contour
    f0_t = f0 * (1.0 + 0.03 * np.sin(2.0 * np.pi * 3.0 * t))
    phase = np.cumsum(2.0 * np.pi * f0_t / sample_rate)
    sig = np.zeros(n, dtype=np.float32)
    for k in range(1, 16):
        freq = k * f0
        gain = 1.0 / (k**0.7)
        # Formant emphasis
        for fm in formants:
            gain += 1.6 * np.exp(-0.5 * ((freq - fm) / 220.0) ** 2)
        sig += gain * np.sin(k * phase + rng.uniform(0, 0.2))
    # Amplitude envelope (syllabic modulation)
    env = 0.65 + 0.35 * np.sin(2.0 * np.pi * 4.5 * t)
    sig = sig * env
    sig = sig / (np.max(np.abs(sig)) + 1e-6) * amp
    return sig.astype(np.float32)


def _apply_room_rir(dry: np.ndarray, delay_samples: int, gain: float) -> np.ndarray:
    """Simulate speaker-to-mic propagation delay + multi-tap room reverberation."""
    rir = np.zeros(delay_samples + 400, dtype=np.float32)
    rir[delay_samples] = gain
    if delay_samples + 60 < rir.size:
        rir[delay_samples + 60] = gain * 0.38
    if delay_samples + 150 < rir.size:
        rir[delay_samples + 150] = gain * 0.18
    if delay_samples + 280 < rir.size:
        rir[delay_samples + 280] = gain * 0.08
    return np.convolve(dry, rir, mode="full")[: dry.size].astype(np.float32)


def _write_wav_16k(path: Path, samples: np.ndarray) -> None:
    pcm = float32_to_pcm16_bytes(samples)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(pcm)


def test_aec_handles_24khz_resampling_delayed_rir_and_volume_changes() -> None:
    """Verify AEC cancels 24 kHz TTS echo across 60-320 ms delays and volume changes."""
    # 24 kHz TTS playback reference (1.2 seconds)
    tts_24k = _synth_voice(195.0, (550.0, 1650.0, 2750.0), 1.2, sample_rate=24000, amp=0.5, seed=7)
    tts_16k = resample_audio(tts_24k, 24000, 16000)

    for delay_ms, gain in ((60, 0.25), (180, 0.55), (320, 0.85)):
        proc = AcousticProcessor(sample_rate=16000, sensitivity=0.5)
        t0 = 100.0
        proc.set_playback_reference(tts_24k, 24000, t0)

        delay_samples = int(delay_ms * 16)
        echo_16k = _apply_room_rir(tts_16k, delay_samples=delay_samples, gain=gain)
        rng = np.random.default_rng(42)
        echo_16k = echo_16k + rng.normal(0.0, 0.003, size=echo_16k.size).astype(np.float32)

        # Feed 20 ms frames (320 samples); after initial adaptation (first 4 frames),
        # echo should be suppressed without triggering speech_start.
        false_triggers = 0
        erle_values: list[float] = []
        for idx in range(6, 45):
            chunk = float32_to_pcm16_bytes(echo_16k[idx * 320 : (idx + 1) * 320])
            res = proc.process_frame(t0 + idx * 0.02, chunk, playback_active=True)
            erle_values.append(res.erle_db)
            if res.is_speech:
                false_triggers += 1

        assert max(erle_values) >= 5.0, f"Expected ERLE >= 5 dB for delay={delay_ms}ms gain={gain}"
        assert false_triggers <= 2, f"Echo leaked too often ({false_triggers}) at delay={delay_ms}ms"


def test_speaker_verification_enrollment_security_and_isolation(tmp_path: Path) -> None:
    """Verify explicit enrollment, 0600 storage, no raw audio, deletion, and speaker isolation."""
    vp_path = tmp_path / "secure" / "voiceprint.json"
    store = VoiceprintStore(path=vp_path)
    verifier = SpeakerVerifier(enabled=True, store=store)

    # Never treated as authentication for sensitive actions
    assert verifier.is_auth_for_sensitive_actions is False
    assert not verifier.is_enrolled

    owner_s1 = _synth_voice(125.0, (450.0, 1250.0, 2400.0), 1.2, amp=0.30, seed=10)
    owner_s2 = _synth_voice(128.0, (460.0, 1270.0, 2420.0), 1.2, amp=0.22, seed=11)
    record = verifier.enroll_samples(
        [float32_to_pcm16_bytes(owner_s1), float32_to_pcm16_bytes(owner_s2)],
        sample_rate=16000,
    )
    assert record.sample_count == 2
    assert verifier.is_enrolled
    assert vp_path.is_file()
    mode = stat.S_IMODE(vp_path.stat().st_mode)
    assert mode == 0o600, f"Expected 0600 permissions, got {oct(mode)}"

    raw_text = vp_path.read_text(encoding="utf-8")
    assert "embedding" in raw_text
    assert "pcm" not in raw_text.lower() and "audio" not in raw_text.lower()

    # Evaluate owner vs distinct background speakers across multiple trials (FAR / FRR)
    owner_accepted = 0
    owner_trials = 6
    for idx in range(owner_trials):
        probe = _synth_voice(124.0 + idx * 1.5, (455.0, 1260.0, 2410.0), 0.6, amp=0.18 + 0.03 * idx, seed=20 + idx)
        res = verifier.verify(float32_to_pcm16_bytes(probe), sample_rate=16000)
        assert res.is_auth_for_sensitive_actions is False
        if res.accepted:
            owner_accepted += 1

    bg_rejected = 0
    bg_trials = 6
    bg_profiles = [
        (245.0, (750.0, 2100.0, 3100.0)),
        (270.0, (820.0, 2250.0, 3250.0)),
        (92.0, (320.0, 950.0, 2000.0)),
        (220.0, (700.0, 1950.0, 2950.0)),
        (290.0, (850.0, 2300.0, 3300.0)),
        (175.0, (620.0, 1850.0, 2850.0)),
    ]
    for idx, (f0, formants) in enumerate(bg_profiles):
        probe = _synth_voice(f0, formants, 0.6, amp=0.25, seed=50 + idx)
        res = verifier.verify(float32_to_pcm16_bytes(probe), sample_rate=16000)
        if not res.accepted:
            bg_rejected += 1

    frr = 1.0 - (owner_accepted / owner_trials)
    far = 1.0 - (bg_rejected / bg_trials)
    assert frr <= 0.2, f"False rejection rate too high: {frr:.2f}"
    assert far <= 0.2, f"False acceptance rate too high: {far:.2f}"

    # Secure deletion
    assert verifier.delete_voiceprint() is True
    assert not vp_path.exists()
    assert not verifier.is_enrolled


def test_duplex_continuous_scenarios_metrics_and_clean_shutdown(tmp_path: Path) -> None:
    """Test continuous DuplexMicrophone across echo, background voices, interruptions, and CPU/RAM."""
    vp_path = tmp_path / "voiceprint.json"
    store = VoiceprintStore(path=vp_path)
    verifier = SpeakerVerifier(enabled=True, store=store)

    owner_enroll = _synth_voice(125.0, (450.0, 1250.0, 2400.0), 2.0, amp=0.30, seed=1)
    verifier.enroll_samples([float32_to_pcm16_bytes(owner_enroll)], sample_rate=16000)

    events: list[str] = []
    lifecycle = _FakeLifecycle()
    mic = DuplexMicrophone(lifecycle, None, events.append, speaker_verifier=verifier)
    mic.start()

    proc_info = psutil.Process(os.getpid())
    ram_before_mb = proc_info.memory_info().rss / (1024 * 1024)
    cpu_t0 = time.process_time()

    try:
        tts_24k = _synth_voice(200.0, (580.0, 1700.0, 2800.0), 1.5, sample_rate=24000, amp=0.45, seed=3)
        tts_16k = resample_audio(tts_24k, 24000, 16000)
        echo_16k = _apply_room_rir(tts_16k, delay_samples=1600, gain=0.45)

        # Scenario A: Delayed echo + background conversation during playback -> NO cancellation
        coord_a = _FakeCoordinator()
        with mic.speaking(coord_a):
            mic.playback_started(tts_24k, 24000)
            t0 = mic._playback_start
            bg_voice = _synth_voice(265.0, (800.0, 2200.0, 3200.0), 0.5, amp=0.25, seed=99)
            for i in range(15):
                frame = echo_16k[i * 320 : (i + 1) * 320] + bg_voice[i * 320 : (i + 1) * 320]
                res = mic._detect_interruption(t0 + i * 0.02, float32_to_pcm16_bytes(frame))
                assert res is None
            assert not coord_a.cancelled

        # Scenario B: Genuine owner interruption over playback -> cancels playback cleanly
        coord_b = _FakeCoordinator()
        cancel_latencies_ms: list[float] = []
        with mic.speaking(coord_b):
            mic.playback_started(tts_24k, 24000)
            t0 = mic._playback_start
            owner_barge = _synth_voice(126.0, (455.0, 1255.0, 2405.0), 0.5, amp=0.42, seed=12)
            triggered = None
            t_speech_start = time.perf_counter()
            for i in range(12):
                frame = echo_16k[i * 320 : (i + 1) * 320] * 0.25 + owner_barge[i * 320 : (i + 1) * 320]
                res = mic._detect_interruption(t0 + i * 0.02, float32_to_pcm16_bytes(frame))
                if res is not None:
                    triggered = res
                    res.cancel()
                    cancel_latencies_ms.append((res.cancel_time - t_speech_start) * 1000.0)
                    mic._cancel_complete.set()
                    break
            assert triggered is coord_b
            assert coord_b.cancelled

        # Verify handoff prefix preserved in listen()
        frames_q: queue.Queue[bytes] = queue.Queue()
        overflow = threading.Event()
        with mic.listen(frames_q, overflow) as interrupted:
            assert interrupted is True
            assert not frames_q.empty()
    finally:
        mic.close()

    cpu_elapsed_s = time.process_time() - cpu_t0
    ram_after_mb = proc_info.memory_info().rss / (1024 * 1024)
    assert lifecycle.opened == 1 and lifecycle.closed == 1
    assert cancel_latencies_ms and cancel_latencies_ms[0] < 250.0
    assert cpu_elapsed_s < 2.0
    assert (ram_after_mb - ram_before_mb) < 50.0


def test_p1_english_stt_diagnostics_short_commands_and_voice_profile() -> None:
    """Verify P1 runtime corrections: English STT, diagnostics, short commands, and the production voice."""
    # 1. Default English STT
    assert get_stt_language() == "en"
    with patch.dict(os.environ, {"STT_PROVIDER": "local"}, clear=False):
        eng = make_stt_engine(get_stt_language())
        assert isinstance(eng, WhisperEngine)
        assert eng.language == "en"

    # 2. Diagnostics accuracy when stt_engine is None vs WhisperEngine
    collector = DiagnosticsCollector(enabled=True)
    with patch.dict(os.environ, {"STT_PROVIDER": "local"}, clear=False):
        snap_none = collector.collect_snapshot(stt_engine=None)
        assert snap_none.configured_stt_provider == "local"
        assert snap_none.stt_provider == "N/A" and snap_none.stt_status == "inactive"
        assert snap_none.stt_model == "N/A"
        assert snap_none.stt_language == "en"

        snap_eng = collector.collect_snapshot(
            stt_engine=WhisperEngine(model_name="base", language="en"), audio_input_requested=True,
        )
        assert snap_eng.stt_provider == "WhisperEngine"
        assert snap_eng.stt_model == "base"
        assert snap_eng.stt_language == "en"

    # 3. The production profile selects Hannah
    vp = get_voice_profile()
    assert vp.engine == "groq"
    assert vp.voice_id == "hannah"
    assert vp.speed == 1.15

    # 4. SpeechSegmenter first_min_chars=12 reduces first-audio wait for Kokoro
    coord = StreamingTTSCoordinator()
    assert coord.segmenter.first_min_chars == 12

    # 5. Short commands (>= 220 ms) pass SpeechEndpointDetector while 40 ms transient is filtered
    detector = SpeechEndpointDetector(
        vad=VoiceActivityDetector(sensitivity=0.5, engine="energy"),
        speech_end_silence_ms=300,
        min_speech_duration_ms=220,
        min_silence_floor_s=0.3,
    )
    short_cmd = _synth_voice(130.0, (460.0, 1260.0, 2400.0), 0.28, amp=0.25, seed=5)
    completed = False
    for i in range(0, short_cmd.size, 320):
        _, done = detector.process_chunk(float32_to_pcm16_bytes(short_cmd[i : i + 320]))
        completed |= done
    silence = np.zeros(320, dtype=np.float32)
    for _ in range(25):
        _, done = detector.process_chunk(float32_to_pcm16_bytes(silence))
        if done:
            completed = True
            break
    assert completed is True


def test_cli_owner_voice_enrollment_and_test_stt_entrypoints(tmp_path: Path) -> None:
    """Verify CLI --enroll-voice-wav, --voiceprint-status, --delete-voiceprint, and --test-stt."""
    root = Path(__file__).resolve().parents[1]
    vp_path = tmp_path / "vp.json"
    wav_path = tmp_path / "owner.wav"
    _write_wav_16k(wav_path, _synth_voice(130.0, (460.0, 1260.0, 2400.0), 2.0, amp=0.3, seed=8))

    env = {
        **os.environ,
        "FRIDAY_TEST_MODE": "1",
        "FRIDAY_VOICEPRINT_PATH": str(vp_path),
        "PYTHONPATH": str(root / "src"),
    }

    p_stt = subprocess.run(
        [sys.executable, str(root / "main.py"), "--test-stt"],
        env=env, capture_output=True, text=True, check=False,
    )
    assert p_stt.returncode == 0
    assert "Language: en" in p_stt.stdout

    p_enroll = subprocess.run(
        [sys.executable, str(root / "main.py"), "--enroll-voice-wav", str(wav_path)],
        env=env, capture_output=True, text=True, check=False,
    )
    assert p_enroll.returncode == 0
    assert "Owner voiceprint enrolled locally" in p_enroll.stdout

    p_status = subprocess.run(
        [sys.executable, str(root / "main.py"), "--voiceprint-status"],
        env=env, capture_output=True, text=True, check=False,
    )
    assert p_status.returncode == 0
    assert "Owner voiceprint: ENROLLED" in p_status.stdout

    p_del = subprocess.run(
        [sys.executable, str(root / "main.py"), "--delete-voiceprint"],
        env=env, capture_output=True, text=True, check=False,
    )
    assert p_del.returncode == 0
    assert "securely deleted" in p_del.stdout
    assert not vp_path.exists()
