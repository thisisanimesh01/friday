"""Run the actual main.py continuous command against synthetic audio hardware."""

import re
import runpy
import struct
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from friday import app, diagnostics, runtime_mode
from friday.audio import stt, tts
from friday.audio.engines import neural

ENTRY_POINT = Path(__file__).resolve().parents[1] / "main.py"
COMMAND = [
    "--mode", "online", "--continuous", "--speak", "--stream-speech",
    "--language", "en", "--voice", "bf_lily", "--voice-speed", "1.15", "--no-owner-voice", "--diagnostics",
]


class SyntheticAudio:
    def __init__(self, lose_network):
        self.lose_network = lose_network
        self.online = True
        self.inputs = []
        self.output = None
        self.started = []
        self.completed = []
        self.cancelled = []
        self.premature = []
        self.enter = threading.Event()
        self.native = False
        self.interruption_started = set()
        self.threads = []
        self.speech = [
            self.frame(223, 4300), self.frame(373, 9700), self.frame(641, 10600),
        ]
        self.silence = np.zeros(320, dtype=np.int16)
        self.initial = iter([self.speech[0]] * 20 + [self.silence] * 60)
        self.default = SimpleNamespace(device=(0, 0))

    @staticmethod
    def frame(frequency, amplitude):
        return (amplitude * np.sin(np.arange(320) * (2 * np.pi * frequency / 16000))).astype(np.int16)

    def query_devices(self):
        return [{"name": "Synthetic input", "max_input_channels": 1, "default_samplerate": 16000}]

    def InputStream(self, *, callback, **_kwargs):
        hardware = self

        class Input:
            active = False

            def __enter__(self):
                self.active = True
                hardware.inputs.append(self)
                return self

            def __exit__(self, *_exc):
                self.active = False

        stream = Input()
        stream.callback = callback
        return stream

    def feed(self, frame):
        if self.inputs and self.inputs[-1].active:
            self.inputs[-1].callback(frame, len(frame), None, None)

    def get_stream(self):
        return self.output

    def play(self, samples, *, samplerate):
        number = len(self.started)
        stream = SimpleNamespace(active=True, stop=threading.Event())
        self.output = stream
        self.started.append((number, bool(self.inputs and self.inputs[-1].active)))

        def simulate_device():
            # Audible synthetic echo is well above the RMS gate. It matches
            # the waveform sent to the device. A brief unrelated impulse follows.
            echo = self.frame(503, 5200)
            time.sleep(0.03)
            for frame in [echo] * 8 + [self.speech[1]] * 2 + [echo] * 4:
                self.feed(frame)
                time.sleep(0.005)
            # Delayed CoreAudio callbacks contain a previous request, delivered
            # during output. A new callback time must not make this speech fresh.
            for i in range(20):
                self.inputs[-1].callback(self.speech[0], 320, SimpleNamespace(
                    currentTime=20.0, inputBufferAdcTime=17.0 + i * 0.02,
                ), None)
                time.sleep(0.003)
            if number < 2:
                if not self.native:
                    self.enter.set()
                self.interruption_started.add(number)
                for frame in [self.speech[number + 1]] * 20 + [self.silence] * 60:
                    self.feed(frame)
                    time.sleep(0.003)
            if not stream.stop.wait(0.35):
                self.completed.append(number)
                stream.active = False

        thread = threading.Thread(target=simulate_device)
        self.threads.append(thread)
        thread.start()

    def stop(self):
        if self.output is not None and self.output.active:
            number = len(self.started) - 1
            self.cancelled.append(number)
            if number not in self.interruption_started:
                self.premature.append(number)
            if self.lose_network and number == 1:
                self.online = False
            self.output.active = False
            self.output.stop.set()

    @staticmethod
    def sleep(ms):
        time.sleep(ms / 1000)


def native_transport(audio, monkeypatch, fail):
    from friday.audio import native_voice
    from tests.test_phase959_native_voice import (
        _make_transport,
        _pack_error,
        _pack_play_finished,
        _pack_play_started,
        _pack_ready,
    )

    session_type = native_voice.NativeVoiceSession

    def command(tag, playback_id, rate, payload):
        if tag == native_voice.TAG_PLAY:
            transport.stdout.push(_pack_play_started(playback_id))
            audio.play(np.frombuffer(payload, "<f4"), samplerate=rate)
            output = audio.output

            def finish():
                if not output.stop.wait(0.9):
                    transport.stdout.push(_pack_play_finished(playback_id))

            thread = threading.Thread(target=finish)
            audio.threads.append(thread)
            thread.start()
        elif tag == native_voice.TAG_CANCEL:
            audio.stop()
            transport.stdout.push(_pack_play_finished(playback_id or len(audio.started), True))
        elif tag == native_voice.TAG_QUIT:
            if audio.inputs:
                audio.inputs[-1].active = False

    transport = _make_transport(command)
    transport.stdout.push(_pack_error("stage=engine_start code=-10875") if fail else _pack_ready())
    monkeypatch.setattr(native_voice, "is_native_voice_supported", lambda: (True, "mock"))
    monkeypatch.setattr(native_voice, "NativeVoiceSession", lambda **kw: session_type(transport=transport, **kw))
    if not fail:
        audio.native = True

        def frame(data, count, timing, status):
            age = 2.0 if timing else 0.0
            transport.stdout.push(struct.pack("<BddI", native_voice.TAG_MIC_FRAME, age, time.monotonic(),
                                              count * 2) + data.tobytes())

        audio.inputs.append(SimpleNamespace(active=True, callback=frame))
        monkeypatch.setattr(audio, "InputStream", Mock(side_effect=AssertionError("Competing input")))
        monkeypatch.setattr("friday.audio.devices.get_default_microphone",
                            Mock(side_effect=AssertionError("PortAudio probe")))


@pytest.mark.parametrize(("lose_network", "retry", "owner", "backend"), [
    (False, False, False, "disabled"), (True, False, False, "disabled"),
    (False, True, False, "disabled"), (False, False, True, "disabled"),
    (False, False, False, "native"), (False, False, False, "failed"),
])
def test_cli_speech_interrupts_real_playback_path(monkeypatch, capsys, tmp_path, lose_network, retry, owner, backend):
    monkeypatch.setenv("GROQ_STT_LANGUAGE", "auto")
    audio = SyntheticAudio(lose_network)
    if backend != "disabled":
        native_transport(audio, monkeypatch, backend == "failed")
    monkeypatch.setitem(sys.modules, "sounddevice", audio)
    monkeypatch.setattr(neural, "sd", audio)
    monkeypatch.setattr(neural, "AUDIO_PLAYBACK_AVAILABLE", True)
    monkeypatch.setattr(app, "load_plugins", lambda: None)
    monkeypatch.setattr(app, "is_memory_enabled", lambda: False)
    monkeypatch.setattr(runtime_mode, "start_connectivity_monitor", lambda: None)
    monkeypatch.setattr(app, "startup_connectivity_assessment", lambda: app.ConnectivityStatus.AVAILABLE)
    monkeypatch.setattr(runtime_mode, "stop_connectivity_monitor", lambda: None)
    monkeypatch.setattr(runtime_mode, "get_connectivity_status", lambda: "available" if audio.online else "unavailable")
    monkeypatch.setattr("friday.model_residency.get_residency_manager", lambda: SimpleNamespace(
        activate=lambda _model: None, model_for_session=lambda _: "synthetic-model",
    ))
    for key, value in {
        "FRIDAY_MODE": "offline", "FRIDAY_MEMORY_ENABLED": "false", "FRIDAY_PRIVATE_SESSION": "0",
        "STT_PROVIDER": "", "TTS_PROVIDER": "", "TTS_ENGINE": "neural", "TTS_VOICE": "",
        "TTS_SPEED": "1.15", "TTS_ENABLED": "false", "TTS_STREAM_ENABLED": "false",
    }.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(diagnostics, "_collector", diagnostics.DiagnosticsCollector())
    # Exercise the existing interruption machinery with a legacy test adapter.
    # Production Hannah selection is covered with mocked HTTP in its own suite.
    legacy = tts.LegacyTTSEngine
    monkeypatch.setattr(tts, "TTSEngine", lambda: legacy(voice="bf_lily"))
    monkeypatch.setattr("friday.audio.streaming_tts.TTSEngine", legacy)
    engine = neural.NeuralTTSEngine(model_dir=tmp_path)
    monkeypatch.setattr(tts, "_SHARED_NEURAL_ENGINE", engine)
    monkeypatch.setattr(tts, "_SHARED_LIBRA_ENGINE", None)
    monkeypatch.setattr(tts, "_SHARED_SARVAM_ENGINE", None)
    retired = Mock(side_effect=AssertionError("Retired synthesis backend"))
    monkeypatch.setattr(neural.SarvamTTSEngine, "synthesize", retired)
    voice_calls = []
    if retry:
        monkeypatch.setenv("TTS_PROVIDER", "sarvam")
        monkeypatch.setenv("TTS_ENGINE", "sarvam")
        monkeypatch.setenv("TTS_VOICE", "sarvam-simran")

    def create(text, *, voice, speed, lang):
        voice_calls.append((text, voice, speed, lang))
        waveform = 0.25 * np.sin(np.arange(48000) * (2 * np.pi * 503 / 24000))
        return waveform.astype(np.float32), 24000

    engine._kokoro = SimpleNamespace(create=create)
    monkeypatch.setattr(engine, "_ensure_loaded", lambda **_kwargs: True)
    monkeypatch.setattr(engine, "is_available", lambda **_kwargs: True)

    heard = []
    lines = ["Explain orbital mechanics", "Explain geological erosion", "Explain stellar formation"]

    attempts = []

    def transcribe(pcm, *, language_hint):
        attempts.append(language_hint)
        if retry and len(attempts) == 1:
            audio.initial = iter([audio.speech[0]] * 20 + [audio.silence] * 60)
            raise TimeoutError("Synthetic timeout")
        assert language_hint == "en"
        samples = np.frombuffer(pcm, dtype=np.int16).reshape(-1, 320)
        index = max(range(3), key=lambda i: sum(np.array_equal(row, audio.speech[i]) for row in samples))
        assert sum(np.array_equal(row, audio.speech[index]) for row in samples) >= 15
        assert not any(np.array_equal(row, audio.frame(503, 5200)) for row in samples)
        heard.append(index)
        return stt.TranscriptionResult(lines[index], "en", 0.4, 0.99)

    monkeypatch.setattr(stt, "make_stt_engine", lambda *_args, **_kwargs: SimpleNamespace(
        is_available=lambda: True, prewarm=lambda: None, transcribe_pcm16=transcribe, language="en",
    ))
    if owner:
        monkeypatch.setenv("STT_PROVIDER", "groq")
        verify = Mock(return_value=SimpleNamespace(accepted=True))
        monkeypatch.setattr("friday.audio.speaker_verification.SpeakerVerifier", lambda **_: SimpleNamespace(
            enabled=True, is_enrolled=True, verify=verify,
        ))
        cloud = Mock(side_effect=AssertionError("Owner audio requires local recognition"))
        monkeypatch.setattr(stt, "make_stt_engine", cloud)
        monkeypatch.setattr(stt, "ConfirmationWhisperEngine", lambda: SimpleNamespace(
            is_available=lambda: True, transcribe_pcm16=transcribe, language="en",
        ))
    prompts = []
    late = [threading.Event(), threading.Event()]
    closed = [threading.Event(), threading.Event()]

    def generate(prompt, **_kwargs):
        number = len(prompts)
        prompts.append(prompt)
        if number:
            late[number - 1].set()
        try:
            yield "This synthetic response is sufficiently long to begin incremental speech playback."
            if number < 2 and late[number].wait(2):
                yield "This obsolete sentence must never reach synthesis or the audio device."
        finally:
            if number < 2:
                closed[number].set()

    monkeypatch.setattr(app, "ask_friday_stream", generate)
    deadline = time.monotonic() + 8

    def select_input(read, *_args):
        if audio.enter.is_set():
            return read, [], []
        frame = next(audio.initial, None)
        if frame is not None:
            audio.feed(frame)
            time.sleep(0.002)
        if len(prompts) == 3 or time.monotonic() >= deadline:
            return read, [], []
        return [], [], []

    monkeypatch.setattr("select.select", select_input)
    def readline():
        if audio.enter.is_set():
            audio.enter.clear()
            return "\n"
        return "quit\n"

    monkeypatch.setattr(sys, "stdin", SimpleNamespace(isatty=lambda: True, readline=readline))
    args = COMMAND if not retry else ["--mode", "online", "--continuous", "--stream-speech", "--diagnostics"]
    if owner:
        args = ["--owner-voice" if x == "--no-owner-voice" else x for x in args]
    monkeypatch.setattr(sys, "argv", [str(ENTRY_POINT), *args])
    try:
        with pytest.raises(SystemExit) as exit_result:
            runpy.run_path(str(ENTRY_POINT), run_name="__main__")
        assert exit_result.value.code == 0
    finally:
        for signal in late:
            signal.set()
        for thread in audio.threads:
            thread.join(timeout=2)

    assert audio.cancelled[:2] == [0, 1], (audio.started, audio.cancelled, audio.completed, heard)
    assert 0 not in audio.completed and 1 not in audio.completed
    assert not audio.premature
    assert audio.started[:2] == [(0, True), (1, True)]
    assert heard == [0, 1, 2]
    assert all(line in prompt for line, prompt in zip(lines, prompts, strict=True))
    assert all(signal.wait(1) for signal in closed)
    assert len(audio.inputs) == 1 and not audio.inputs[0].active
    assert not any(t.name == "FridayDuplexMic" for t in threading.enumerate())
    assert all(voice == "bf_lily" and speed == 1.15 and lang == "en-gb" for _, voice, speed, lang in voice_calls)
    assert not any("obsolete" in text for text, *_ in voice_calls)
    if lose_network:
        assert len(audio.started) == 2
    output = capsys.readouterr().out
    if audio.native:
        assert "Degraded" not in output and "Backend: voice_processing_io" in output
        assert not audio.enter.is_set()
        audio.InputStream.assert_not_called()
    else:
        assert "Degraded" in output
    if backend == "failed":
        assert "stage=engine_start code=-10875" in output
    assert "Language:         auto" not in output
    assert "obsolete sentence" not in output
    if owner:
        cloud.assert_not_called()
        assert verify.call_count == 5  # three utterances and two interruptions
        assert "Owner voice: local recognition only" in output
    retired.assert_not_called()
    assert len(attempts) == 3 + int(retry)
    assert len(re.findall(r"\[Audio\] First audio [0-9.]+ ms", output)) >= 2
    for event in (
        "Microphone stream opened", "Playback started", "Concurrent microphone monitoring active",
        "Interruption detected", "Playback cancelled", "Queue cleared", "Next utterance captured",
    ):
        assert f"[Audio] {event}" in output
