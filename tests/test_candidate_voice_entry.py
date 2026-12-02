"""Run main.py m with synthetic capture and deterministic provider/audio boundaries."""

import os
import select
import subprocess
import sys
import time
from pathlib import Path

import pytest


@pytest.mark.parametrize("activation", ["m", "--wake-word", "--hands-free", "--continuous"])
def test_candidate_voice_entry_reopens_capture_only_after_reply(tmp_path, activation):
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
        assert output.count("admin (voice): Explain a rainbow.") == 1, output
        if activation != "m":
            assert output.index("Wake word detected") < output.index("TRANSCRIBED"), output
        assert output.index("CAPTURE 1 CLOSED") < output.index("TRANSCRIBED") < output.index("PLAYED Rainbows")
        assert output.index("PLAYED Rainbows") < output.index("CAPTURE 2 OPEN")


def _run_synthetic_launcher(main_path):
    import runpy
    import threading
    from types import ModuleType, SimpleNamespace

    from friday import brain
    from friday.audio import devices, stt, tts, vad, wake_word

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
                for amplitude in [3500] * 20 + [0] * 45:
                    if self.stop.wait(0.006):
                        break
                    frame = amplitude.to_bytes(2, "little", signed=True) * 320
                    self.callback(SimpleNamespace(tobytes=lambda: frame), 320, None, None)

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

    def transcribe(_, audio):
        assert not captured
        assert len(audio) >= 640 * 20
        print("TRANSCRIBED", flush=True)
        return stt.TranscriptionResult("Explain a rainbow.", "en", 1.1)

    sounddevice.InputStream = SyntheticInput
    sys.modules["sounddevice"] = sounddevice
    devices.get_default_microphone = lambda: SimpleNamespace(index=0, name="Synthetic PCM")
    stt.WhisperEngine.is_available = lambda _: True
    stt.WhisperEngine._get_faster_whisper_model = lambda _: None
    stt.WhisperEngine.transcribe_pcm16 = transcribe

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
    sys.argv = [main_path, os.environ["FRIDAY_SYNTHETIC_ACTIVATION"], "--mode", "offline", "--no-memory"]
    runpy.run_path(main_path, run_name="__main__")


if __name__ == "__main__":
    _run_synthetic_launcher(sys.argv[1])
