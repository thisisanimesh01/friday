"""Run main.py m with synthetic capture and deterministic provider/audio boundaries."""

import os
import select
import subprocess
import sys
import time
from pathlib import Path

import pytest


@pytest.mark.parametrize("activation", ["m", "--voice-input", "--wake-word", "--hands-free", "--continuous", "overflow", "workflow"])
def test_candidate_voice_entry_reopens_capture_only_after_reply(tmp_path, activation, local_voice_providers):
    root = Path(__file__).resolve().parents[1]
    env = {
        **os.environ,
        "HOME": str(tmp_path),
        "PYTHONPATH": str(root / "src"),
        "FRIDAY_MODE": "offline",
        "FRIDAY_MEMORY_ENABLED": "false",
        "FRIDAY_SYNTHETIC_ACTIVATION": activation,
    }
    with subprocess.Popen(
        [sys.executable, __file__, str(root / "main.py")],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        env=env,
    ) as child:
        assert child.stdout and child.stdin
        observed = bytearray()
        deadline = time.monotonic() + 8
        while b"CAPTURE 2 OPEN" not in observed and time.monotonic() < deadline:
            if select.select([child.stdout], [], [], 0.1)[0]:
                chunk = os.read(child.stdout.fileno(), 4096)
                if not chunk:
                    break
                observed.extend(chunk)
        try:
            child.stdin.write(b"exit\n")
            child.stdin.flush()
        except BrokenPipeError:
            pass
        try:
            remainder, _ = child.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            child.kill()
            child.communicate()
            raise
        output = (observed + remainder).decode()
        assert child.returncode == 0, output
        if activation == "workflow":
            assert output.count("admin (voice): Friday, open Safari and set volume to thirty percent.") == 1, output
            assert "Simulation only." in output and "Shall I proceed?" in output
            assert output.index("CAPTURE 1 CLOSED") < output.index("TRANSCRIBED") < output.index("Shall I proceed?")
            assert output.index("Shall I proceed?") < output.index("CAPTURE 2 OPEN")
            assert "PLAYED Simulation" not in output  # No workflow preview was played in this dry run.
            return
        assert output.count("admin (voice): Explain a rainbow.") == 1, output
        if activation == "overflow":
            assert "Audio input was interrupted" in output
        if activation in {"--wake-word", "--hands-free", "--continuous"}:
            assert output.index("Wake word detected") < output.index("TRANSCRIBED"), output
        assert output.index("CAPTURE 1 CLOSED") < output.index("TRANSCRIBED") < output.index("PLAYED Rainbows")
        assert output.index("PLAYED Rainbows") < output.index("CAPTURE 2 OPEN")


def test_speak_flag_uses_audio_output_without_opening_microphone(tmp_path, local_voice_providers):
    root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [sys.executable, __file__, str(root / "main.py")],
        input="How are you?\nDisable voice mode\nHow are you?\nexit\n",
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=12,
        env={**os.environ, "HOME": str(tmp_path), "PYTHONPATH": str(root / "src"),
             "FRIDAY_SYNTHETIC_ACTIVATION": "--speak"},
    )
    assert result.returncode == 0, result.stdout
    # Conversational turns are model-generated (mocked here); --speak must speak the
    # generated reply once and never open the microphone.
    assert result.stdout.count("PLAYED Rainbows") == 1
    assert result.stdout.count("friday: Rainbows") == 2
    assert "CAPTURE" not in result.stdout


def _run_synthetic_launcher(main_path):
    import runpy
    import threading
    from types import ModuleType, SimpleNamespace

    from friday import brain
    from friday.audio import devices, stt, tts, vad, wake_word
    from friday.macos import system_settings

    system_settings.get_audio_volume = lambda: {"volume": 50, "muted": False}

    sounddevice = ModuleType("sounddevice")
    captures = 0
    captured = False

    class SyntheticInput:
        def __init__(self, *, callback, blocksize, **_):
            assert blocksize == 320
            self.callback = callback
            self.stop = threading.Event()

        def __enter__(self):
            nonlocal captures, captured
            captures += 1
            captured = True
            print(f"\nCAPTURE {captures} OPEN", flush=True)

            def produce():
                samples = [200] * 10 + [3500] * 20 + [0] * 45
                overflow_at = -1
                if os.environ["FRIDAY_SYNTHETIC_ACTIVATION"] == "overflow":
                    overflow_at = 10
                    samples = [3500] * 30 + [0] * 35 + samples
                for index, amplitude in enumerate(samples):
                    if self.stop.wait(0.006):
                        break
                    frame = amplitude.to_bytes(2, "little", signed=True) * 320
                    status = SimpleNamespace(input_overflow=index == overflow_at)
                    self.callback(SimpleNamespace(tobytes=lambda: frame), 320, None, status)

            self.worker = threading.Thread(target=produce if captures == 1 else lambda: None)
            self.worker.start()
            return self

        def __exit__(self, *_):
            nonlocal captured
            self.stop.set()
            self.worker.join(timeout=1)
            captured = False
            print(f"\nCAPTURE {captures} CLOSED", flush=True)

    class SyntheticSpeech:
        def speak(self, text):
            assert not captured
            print(f"\nPLAYED {text}", flush=True)
            return True

        def supports_stream_audio(self):
            return False

    def transcribe(_, audio, **kwargs):
        assert not captured
        assert len(audio) >= 640 * 20
        assert (200).to_bytes(2, "little", signed=True) * 320 in audio[:12800]
        assert audio[-640:] == bytes(640)
        print("TRANSCRIBED", flush=True)
        text = (
            "Friday, open Safari and set volume to thirty percent."
            if os.environ["FRIDAY_SYNTHETIC_ACTIVATION"] == "workflow" else "Explain a rainbow."
        )
        return stt.TranscriptionResult(text, "en", 1.1)

    sounddevice.InputStream = SyntheticInput
    sys.modules["sounddevice"] = sounddevice
    devices.get_default_microphone = lambda: SimpleNamespace(index=0, name="Synthetic PCM")
    stt.WhisperEngine.is_available = lambda _: True
    stt.WhisperEngine._get_faster_whisper_model = lambda _: None
    stt.WhisperEngine.transcribe_pcm16 = transcribe
    # Phase 4.6.7: `--language auto` now reaches the multilingual Whisper
    # backend, so the synthetic STT fake must also cover MultilingualSTTEngine.
    stt.MultilingualSTTEngine.transcribe_pcm16 = transcribe

    # Keep the endpoint detector; use its pure-Python energy backend for the PCM fixture.
    actual_vad = vad.VoiceActivityDetector
    vad.VoiceActivityDetector = lambda: actual_vad(engine="energy")
    tts.TTSEngine = SyntheticSpeech
    brain.ask_friday_stream = lambda *_args, **_kwargs: iter(
        ("Rainbows form when sunlight bends through raindrops. ", "The droplets separate the colors.")
    )
    class SyntheticWakeDetector:
        def __init__(self, **_):
            pass

        def supports_live_detection(self):
            return True

        def process_frame(self, pcm):
            assert len(pcm) == 2560
            return object()

    wake_word.WakeWordEngine = SyntheticWakeDetector
    activation = os.environ["FRIDAY_SYNTHETIC_ACTIVATION"]
    sys.argv = [main_path, "m" if activation in {"overflow", "workflow"} else activation, "--mode", "offline", "--no-memory"]
    if activation == "workflow":
        sys.argv.append("--dry-run")
    runpy.run_path(main_path, run_name="__main__")


if __name__ == "__main__":
    _run_synthetic_launcher(sys.argv[1])
