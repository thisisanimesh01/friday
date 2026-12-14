"""Offline Phase 8 profiling. No device, cloud, clock sleeps or real audio."""

import json
import math
import resource
import statistics
import sys
import threading
import time
from types import SimpleNamespace
from unittest.mock import patch

import psutil
from safe_entrypoint import enable_isolation

enable_isolation()

from friday.audio.lifecycle import AudioLifecycle, AudioState  # noqa: E402
from friday.audio.speech_pipeline import MultilingualSpeechPipeline  # noqa: E402
from friday.audio.streaming_tts import StreamingTTSCoordinator  # noqa: E402
from friday.audio.stt import TranscriptionResult  # noqa: E402
from friday.audio.tts import TTSEngine  # noqa: E402
from friday.audio.vad import SpeechEndpointDetector  # noqa: E402
from friday.cognition.contracts import SessionContext, TurnKind  # noqa: E402
from friday.cognition.core import CognitiveCore  # noqa: E402
from friday.conversation.truthfulness import grounded_stream  # noqa: E402

PROMPT = "Explain how a prism separates light."
SEGMENTS = ("Light changes direction in glass.", "Different colours bend by different amounts.",
            "The result is a spectrum of colours.")
FIXTURES = (
    ("Calculate 125 plus 20 percent", "150"), ("Ab isme 21 add karo", "171"),
    ("अब इसमें ९ जोड़ो", "180"), ("Pakka hai?", "180"), (PROMPT, "Light"),
    ("Convert 2400 m to km", "2.4"), ("Calculate 14 * 19", "266"),
    ("पिछले जवाब को दो से भाग करो", "133"), ("Hello", "Hello"), (PROMPT, "Light"),
)


def stats(values):
    return [round(statistics.median(values), 5), round(sorted(values)[math.ceil(len(values)*.95)-1], 5)]


def stream_turn(core, lifecycle):
    # Run the same coordinator and endpoint detector as the interactive loop.
    # Feed synthetic VAD decisions faster than real time. The media duration
    # and wall-clock processing cost must never be added together.
    played, marks = [], {}
    engine = TTSEngine.__new__(TTSEngine)
    engine.engine_type = "sarvam"
    engine.supports_stream_audio = lambda: True
    engine.stop = lambda: None
    start = time.perf_counter()

    def stamp(name):
        marks.setdefault(name, (time.perf_counter()-start)*1000)

    def synth(text):
        stamp("tts_request")
        return [SEGMENTS.index(text)]

    def play(samples, cancelled):
        played.append(samples[0])
        marks["playback_end"] = (time.perf_counter()-start)*1000
        return not cancelled.is_set()

    def tokens():
        stamp("first_token")
        yield "Light changes"
        yield " direction in glass. "
        yield SEGMENTS[1] + " "
        yield SEGMENTS[2]

    engine.synthesize_segment = synth
    engine.play_segment = play
    lifecycle.transition(AudioState.LISTENING)
    vad = SimpleNamespace(is_speech=lambda chunk, **_: SimpleNamespace(is_speech=bool(chunk[0])))
    detector = SpeechEndpointDetector(vad=vad, speech_end_silence_ms=2000, min_speech_duration_ms=250,
                                      min_silence_floor_s=1.5)
    for i in range(140):
        if detector.process_chunk(bytes([int(i < 30)]) * 640)[1]:
            break
    assert detector.completed_timing
    stamp("finalized")
    lifecycle.transition(AudioState.TRANSCRIBING)
    tr = TranscriptionResult(PROMPT, "en", 1., confidence=.98)
    stamp("recognition")
    lifecycle.transition(AudioState.THINKING)
    outcome = core.process_turn(tr.text, SessionContext(mode="offline", input_source="voice"))
    assert outcome.kind == TurnKind.MODEL
    stamp("routed")
    lifecycle.transition(AudioState.SPEAKING)
    coordinator = StreamingTTSCoordinator(tts_engine=engine, on_stage=stamp)
    text = "".join(coordinator.stream_and_speak(grounded_stream(tokens(), tr.text)))
    assert text == " ".join(SEGMENTS) and played == [0, 1, 2] and not coordinator.output_failed
    assert lifecycle.transition(AudioState.LISTENING) == AudioState.LISTENING
    stamp("ready")
    marks["tail"] = marks["ready"]-marks["playback_end"]
    marks["ttft"] = marks["first_token"]-marks["routed"]
    marks["trailing_media_ms"] = detector.completed_timing.trailing_silence_s*1000
    assert coordinator._queue.empty() and coordinator._audio_queue.empty()
    return marks, coordinator.streaming_metrics


def run():
    core, session = CognitiveCore(), SessionContext(mode="offline")
    process = psutil.Process()
    rss = lambda: round(process.memory_info().rss/2**20, 2)  # noqa: E731
    stt = SimpleNamespace(transcribe_pcm16=lambda *a, **k: TranscriptionResult(prompt, "en", 1., confidence=.97))
    pipe = MultilingualSpeechPipeline(core=core, stt_engine=stt, tts=SimpleNamespace(synthesize=lambda *_: None))
    lifecycle = AudioLifecycle()
    samples, streams, local, warm, metrics = [], [], [], [], []
    calls = history = 0
    initial = threading.active_count()
    cpu, wall = time.process_time(), time.perf_counter()
    with patch("friday.brain.ask_friday_stream", lambda *a, **k: iter(SEGMENTS)), patch(
        "friday.model_residency.get_residency_manager", lambda: SimpleNamespace(resident_model=None)
    ):
        for block in range(12):
            for prompt, expected in FIXTURES * 10:
                start = time.perf_counter()
                result = pipe.process(bytes(320), session=session)
                duration = (time.perf_counter()-start)*1000
                assert result.ok and expected in result.response_text, prompt
                assert result.model_calls == int(prompt == PROMPT)
                if not warm:
                    cold = duration
                elif not result.model_calls:
                    local.append(duration)
                warm.append(duration)
                calls += result.model_calls
                history = max(history, len(session.conversation_history))
                assert history <= 6 and not session.pending_action
            for _ in range(3):
                marks, peak = stream_turn(core, lifecycle)
                streams.append(marks)
                metrics.append(peak)
            samples.append(rss())
    cpu, wall = time.process_time()-cpu, time.perf_counter()-wall
    peak_rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (2**20 if sys.platform == "darwin" else 1024)
    print(json.dumps(dict(turns=len(warm), streams=len(streams), calls=calls, cold_ms=round(cold, 4),
                          warm_ms=stats(warm[1:]), local_ms=stats(local), history=history,
                          cpu_ms=round(cpu*1000, 2), wall_ms=round(wall*1000, 2), cpu_pct=round(cpu/wall*100, 2),
                          rss_mib=samples, peak_mib=round(peak_rss, 2), threads=[initial, threading.active_count()],
                          peaks={k: max(row[k] for row in metrics) for k in metrics[0]},
                          stages_ms={k: stats([row[k] for row in streams]) for k in streams[0]})))


if __name__ == "__main__":
    run()
