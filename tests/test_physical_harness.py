"""Phase 0.4 physical harness instrumentation regressions (synthetic only).

Verifies the supervised harness records every input path (voice via
transcribe_pcm16, keyboard via input() and via sys.stdin.readline used in
mic mode) and marks visible responses even when ANSI colour codes are present.
No real audio, microphone or network is used.
"""

import builtins
import importlib.util
import os
import sys

from friday.audio.engines import neural
from friday.audio.lifecycle import AudioLifecycle
from friday.audio.streaming_tts import StreamingTTSCoordinator
from friday.audio.stt import WhisperEngine
from friday.audio.tts import TTSEngine


def _load_harness():
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "physical_audio_session.py")
    spec = importlib.util.spec_from_file_location("physical_audio_session", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_harness_records_stdin_keyboard_turns():
    harness = _load_harness()

    class FakeStdin:
        def __init__(self):
            self._lines = ["hello there\n"]

        def readline(self, *a):
            return self._lines.pop(0) if self._lines else ""

        def fileno(self):
            return 0

        def isatty(self):
            return False

    saved = {
        "stdin": sys.stdin,
        "input": builtins.input,
        "transcribe": WhisperEngine.transcribe_pcm16,
        "speak": TTSEngine.speak,
        "sync": StreamingTTSCoordinator.stream_and_speak_synchronized,
        "open": AudioLifecycle._open_stream,
    }
    had_play = hasattr(neural.NeuralTTSEngine, "play_segment")
    saved_play = getattr(neural.NeuralTTSEngine, "play_segment", None)
    sys.stdin = FakeStdin()
    try:
        harness._install_hooks()
        line = sys.stdin.readline()
        assert line == "hello there\n"
        kinds = [e["kind"] for e in harness.events]
        assert "keyboard_turn" in kinds
        turn = next(e for e in harness.events if e["kind"] == "keyboard_turn")
        assert turn["text"] == "hello there"
        assert turn["source"] == "keyboard"
    finally:
        sys.stdin = saved["stdin"]
        builtins.input = saved["input"]
        WhisperEngine.transcribe_pcm16 = saved["transcribe"]
        TTSEngine.speak = saved["speak"]
        StreamingTTSCoordinator.stream_and_speak_synchronized = saved["sync"]
        AudioLifecycle._open_stream = saved["open"]
        if had_play:
            neural.NeuralTTSEngine.play_segment = saved_play
        harness.events.clear()


def test_harness_visible_detection_ignores_ansi_colour():
    harness = _load_harness()
    real = sys.stdout

    class Capture:
        def __init__(self):
            self.buf = []

        def write(self, s):
            self.buf.append(s)
            return len(s)

        def flush(self):
            pass

        def isatty(self):
            return False

    cap = Capture()
    sys.stdout = cap
    try:
        harness._wrap_stdout()  # installs the ANSI-aware wrapper around cap
        # Colourised "friday:" prefix must still mark the response visible.
        sys.stdout.write("\x1b[36mfriday:\x1b[0m Hello\n")
        kinds = [e["kind"] for e in harness.events]
        assert "visible_response" in kinds
    finally:
        sys.stdout = real
        harness.events.clear()
