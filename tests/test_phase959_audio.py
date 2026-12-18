"""Each parameter ID names the stimulus, room delay and playback gain."""

import queue
import threading
import time
from types import SimpleNamespace

import numpy as np
import pytest

from friday import diagnostics
from friday.audio.acoustic import float32_to_pcm16_bytes, resample_audio
from friday.audio.duplex import DuplexMicrophone
from friday.audio.speaker_verification import SpeakerVerifier, VoiceprintStore
from tests.test_phase958_acoustic_speaker_isolation import (
    _apply_room_rir,
    _FakeCoordinator,
    _FakeLifecycle,
    _synth_voice,
)


def stimulus(name, n):
    rng = np.random.default_rng(959)
    t = np.arange(n) / 16000
    if name in ("echo", "silence"):
        return np.zeros(n)
    if name == "keyboard":
        return rng.normal(0, 0.17, n) * (np.arange(n) % 1750 < 90)
    if name == "fan":
        return np.convolve(rng.normal(0, 0.05, n), np.ones(10) / 10, mode="same")
    if name == "notification":
        return 0.18 * np.sin(t * 2 * np.pi * 880) * (t < 0.12)
    if name == "music":
        return sum(0.06 * np.sin(t * 2 * np.pi * f) for f in (262, 330, 392, 523))
    if name == "impact":
        return rng.normal(0, 0.4, n) * (t < 0.018)
    if name == "tv":
        return 0.3 * stimulus("music", n) + stimulus("conversation", n)
    pitch, level = {
        "conversation": (215, 0.30), "quiet": (138, 0.14),
        "short": (155, 0.35), "low": (102, 0.4), "high": (261, 0.32),
        "overlap": (180, 0.38), "late": (122, 0.4),
    }[name]
    v = _synth_voice(pitch, (470, 1270, 2480), n / 16000, amp=level, seed=55)
    if name == "short":
        v[t > 0.24] = 0
    if name == "late":
        v[t < 0.28] = 0
    return v


@pytest.mark.parametrize("delay", [0, 40, 100, 180])
@pytest.mark.parametrize("gain", [0.12, 0.5, 0.92])
@pytest.mark.parametrize("scene", [
    "echo", "conversation", "tv", "fan", "music", "impact", "keyboard", "notification",
])
def test_unconfirmed_room(scene, gain, delay):
    assert not run_room(scene, gain, delay, False)


@pytest.mark.parametrize("gain", [0.0, 0.08, 0.16, 0.24])
@pytest.mark.parametrize("scene", ["quiet", "short", "low", "high", "overlap", "late"])
def test_confirmed_speech(scene, gain):
    assert run_room(scene, gain, 80, True)


@pytest.mark.parametrize("delay", [0, 40, 100, 180])
@pytest.mark.parametrize("gain", [0.12, 0.5, 0.92])
def test_echo_with_intent(delay, gain):
    assert not run_room("echo", gain, delay, True)


def test_silence_with_intent():
    assert not run_room("silence", 0, 0, True)


def run_room(scene, gain, delay, armed):
    reference = _synth_voice(204, (580, 1700, 2800), 0.8, sample_rate=24000, amp=0.36)
    room = _apply_room_rir(resample_audio(reference, 24000, 16000), delay * 16, gain)
    signal = room + stimulus(scene, len(room))
    mic = DuplexMicrophone(None, None, lambda _: None, confirm=lambda: armed)
    coordinator = _FakeCoordinator()
    with mic.speaking(coordinator):
        mic.playback_started(reference, 24000)
        for i, frame in enumerate(signal.reshape(-1, 320)):
            result = mic._detect_interruption(mic._playback_start + i * 0.02, float32_to_pcm16_bytes(frame))
            if result is not None:
                mic._cancel_complete.set()
                assert result is coordinator
                return True
    return False


def test_adc_duplicate_and_out_of_order():
    mic = DuplexMicrophone(None, None, lambda _: None)
    for adc in (5.0, 5.0, 4.98, 5.02):
        mic._callback(np.zeros(320, 'int16'), 320, SimpleNamespace(
            inputBufferAdcTime=adc, currentTime=adc + 0.02,
        ), None)
    assert mic.stale == 2
    assert mic._frames.qsize() == 2


def test_cancellation_barrier():
    mic = DuplexMicrophone(None, None, lambda _: None)
    barrier = mic._cancel_complete
    barrier.clear()
    assert not mic._cancel_complete.is_set()
    barrier.set()


def test_timing_excludes_idle(monkeypatch):
    clock = iter([0, 50, 50, 50.1, 50.6])
    monkeypatch.setattr(diagnostics, "time", SimpleNamespace(perf_counter=lambda: next(clock)))
    c = diagnostics.DiagnosticsCollector(enabled=True)
    c.mark_turn_start()
    c.mark_speech_end(0.75)
    c.mark_stage("STT request")
    c.mark_first_audio()
    assert c.get_latencies()[1] == pytest.approx(1350)


def test_expired_handoff_and_stream_recovery():
    lifecycle = _FakeLifecycle()
    mic = DuplexMicrophone(lifecycle, None, lambda _: None)
    mic.start()
    try:
        mic._handoff = True
        mic._last_frame = time.monotonic() - 1
        mic._pending.append(bytes(640))
        frames = queue.Queue()
        overflow = threading.Event()
        with mic.listen(frames, overflow) as interrupted:
            assert not interrupted and frames.empty() and overflow.is_set()
        mic._stream.active = False
        with pytest.raises(OSError):
            mic.check_stream()
    finally:
        mic.close()
    assert lifecycle.opened == lifecycle.closed == 1


def test_missing_owner_record_denies_audio(tmp_path):
    verifier = SpeakerVerifier(enabled=True, store=VoiceprintStore(tmp_path / "absent"))
    assert not verifier.verify(bytes(6400)).accepted


def test_repeated_turns_consume_once():
    lifecycle = _FakeLifecycle()
    mic = DuplexMicrophone(lifecycle, None, lambda _: None, confirm=lambda: True)
    mic.start()
    try:
        for turn in range(100):
            frames = queue.Queue(maxsize=2)
            overflow = threading.Event()
            marker = turn.to_bytes(2, "little") * 320
            with mic.listen(frames, overflow) as interrupted:
                assert not interrupted and frames.empty()
                mic._callback(np.frombuffer(marker, "int16"), 320, None, None)
                assert frames.get(timeout=1) == marker
                assert not overflow.is_set()
            assert mic.turn == turn + 1
    finally:
        mic.close()
    assert not mic._worker.is_alive()
    assert lifecycle.opened == lifecycle.closed == 1


def test_owner_rejection_even_with_keyboard_intent():
    verifier = SimpleNamespace(enabled=True, is_enrolled=True,
                               verify=lambda *_args, **_kwargs: SimpleNamespace(accepted=False))
    mic = DuplexMicrophone(None, None, lambda _: None, speaker_verifier=verifier, confirm=lambda: True)
    with mic.speaking(_FakeCoordinator()):
        mic.playback_started(np.zeros(16000), 16000)
        for i, frame in enumerate(stimulus("overlap", 6400).reshape(-1, 320)):
            result = mic._detect_interruption(mic._playback_start + i * 0.02, float32_to_pcm16_bytes(frame))
            if result is not None:
                mic._cancel_complete.set()
            assert result is None
    assert mic.rejected and not mic._handoff


def test_checked_sentence_before_provider_resumes():
    from friday.conversation.truthfulness import grounded_stream

    def provider():
        yield "This is a complete spoken sentence."
        raise AssertionError("Read ahead before delivering the complete sentence")

    stream = grounded_stream(provider(), "Explain")
    assert next(stream) == "This is a complete spoken sentence."
    stream.close()
    unsupported = "I opened your private folder."
    assert unsupported not in "".join(grounded_stream([unsupported], "Explain"))
    assert "2.5" in "".join(grounded_stream(["The result is 2.", "5 today."], "Explain"))


def test_voiceprint_store_rejects_symlinks(tmp_path):
    target = tmp_path / "fixture"
    target.write_text("synthetic")
    link = tmp_path / "pointer"
    link.symlink_to(target)
    store = VoiceprintStore(link)
    assert not store.delete()
    assert target.read_text() == "synthetic"


@pytest.mark.parametrize("epoch", [1.0, 100.0, 1000.0, 10000.0, 100000.0, 1000000.0, 10000000.0])
def test_quiet_speech_is_independent_of_clock_origin(monkeypatch, epoch):
    monkeypatch.setattr("friday.audio.duplex.monotonic", lambda: epoch)
    assert run_room("quiet", 0.0, 80, True)
