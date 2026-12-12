"""Offline measurements for shared voice stages with synthetic providers."""

import json
import math
import resource
import statistics
import sys
from collections import defaultdict
from time import perf_counter, process_time
from types import SimpleNamespace
from unittest.mock import patch

from safe_entrypoint import enable_isolation

started = perf_counter()
enable_isolation()

from friday.audio.speech_pipeline import MultilingualSpeechPipeline  # noqa: E402
from friday.audio.stt import TranscriptionResult  # noqa: E402
from friday.audio.vad import SpeechEndpointDetector, VoiceActivityDetector  # noqa: E402
from friday.cognition.contracts import SessionContext  # noqa: E402
from friday.cognition.core import CognitiveCore  # noqa: E402
from friday.macos import desktop_context  # noqa: E402
from friday.macos.registry import default_registry  # noqa: E402
from friday.macos.router import classify_context_query  # noqa: E402

PROMPTS = (
    "Which application am I using?",
    "Show me current display information",
    "यह किस डिस्प्ले पर है?",
    "Explain how rainbows get their colors.",
)
SPEECH = (3500).to_bytes(2, "little", signed=True) * 320
SILENCE = bytes(640)
FRAMES = (SPEECH,) * 35 + (SILENCE,) * 120


def run():
    metrics = defaultdict(list)
    timestamps = {}
    transcript = PROMPTS[0]

    def recognize(_audio, _rate, **_options):
        timestamps["stt_start"] = perf_counter()
        result = TranscriptionResult(transcript, "en", 0.7, confidence=0.98)
        timestamps["stt_end"] = perf_counter()
        return result

    def observe(scope):
        timestamps["local_start"] = perf_counter()
        result = {"status": "success", "app": "Fixture App"}
        if scope == "displays":
            result = {"status": "success", "displays": [
                {"number": 1, "primary": True, "pixel_width": 1200, "pixel_height": 800},
            ]}
        timestamps["local_end"] = perf_counter()
        return result

    execute_action = default_registry.execute

    def execute(*args, **kwargs):
        timestamps["action_start"] = perf_counter()
        result = execute_action(*args, **kwargs)
        timestamps["action_end"] = perf_counter()
        return result

    def model(*_args, **_kwargs):
        timestamps["llm_start"] = perf_counter()
        timestamps["llm_first"] = perf_counter()
        yield "Light bends through water droplets."
        yield " Different colors bend by different amounts."

    def synthesize(_text, _language):
        timestamps["tts_start"] = perf_counter()
        chunk = (0,) * 240
        timestamps["first_pcm"] = perf_counter()
        return chunk

    core = CognitiveCore()
    detector = SpeechEndpointDetector(
        vad=VoiceActivityDetector(engine="energy"), speech_end_silence_ms=2000,
        min_speech_duration_ms=250, min_silence_floor_s=1.5,
    )
    pipeline = MultilingualSpeechPipeline(
        core=core, stt_engine=SimpleNamespace(transcribe_pcm16=recognize),
        tts=SimpleNamespace(synthesize=synthesize),
    )

    with (patch.object(desktop_context.DesktopSession, "observe", lambda self, scope, **_: observe(scope)),
          patch.object(desktop_context, "observe_desktop_context", observe),
          patch.object(default_registry, "execute", execute),
          patch("friday.brain.ask_friday_stream", model),
          patch("friday.model_residency.get_residency_manager", return_value=SimpleNamespace(resident_model=None))):
        cpu, wall = process_time(), perf_counter()
        cpu_peaks = []
        for index in range(121):
            turn_cpu = process_time()
            transcript = PROMPTS[index % len(PROMPTS)]
            timestamps.clear()
            detector.reset()
            turn_start = perf_counter()
            for frame_index, frame in enumerate(FRAMES):
                if detector.process_chunk(frame)[1]:
                    break
            assert detector.completed_timing is not None
            endpoint_ms = detector.completed_timing.trailing_silence_s * 1000
            route_start = perf_counter()
            classify_context_query(transcript)
            route_ms = (perf_counter() - route_start) * 1000
            result = pipeline.process(b"".join(FRAMES[:frame_index + 1]), session=SessionContext())
            turn_end = perf_counter()
            assert result.ok and result.audio_available
            if index == 0:
                cold = (turn_end - started) * 1000
                continue
            metrics["endpoint_audio_timeline_ms"].append(endpoint_ms)
            metrics["intent_classifier_ms"].append(route_ms)
            for label, left, right in (
                ("stt_mock_ms", "stt_start", "stt_end"),
                ("desktop_adapter_mock_ms", "local_start", "local_end"),
                ("registered_local_action_ms", "action_start", "action_end"),
                ("llm_first_token_mock_ms", "llm_start", "llm_first"),
                ("tts_first_pcm_mock_ms", "tts_start", "first_pcm"),
                ("final_transcript_to_first_pcm_ms", "stt_end", "first_pcm"),
            ):
                if right in timestamps:
                    metrics[label].append((timestamps[right] - timestamps[left]) * 1000)
            if "local_end" in timestamps:
                metrics["metadata_post_stt_to_pcm_ms"].append(
                    (timestamps["first_pcm"] - timestamps["stt_end"]) * 1000
                )
            metrics["warm_turn_compute_ms"].append((turn_end - turn_start) * 1000)
            cpu_peaks.append((process_time() - turn_cpu) / (perf_counter() - turn_start) * 100)
        cpu_percent = (process_time() - cpu) / (perf_counter() - wall) * 100

    usage = resource.getrusage(resource.RUSAGE_SELF)
    peak_bytes = usage.ru_maxrss if sys.platform == "darwin" else usage.ru_maxrss * 1024
    report = {
        "mode": "synthetic PCM and provider stubs; no playback",
        "cold_import_and_first_turn_ms": round(cold, 3),
        "peak_rss_mib": round(peak_bytes / 1024**2, 2),
        "mean_process_cpu_percent": round(cpu_percent, 2),
        "peak_warm_turn_cpu_percent": round(max(cpu_peaks), 2),
        "metrics": {
            name: {
                "n": len(values),
                "median": round(statistics.median(values), 4),
                "p95": round(sorted(values)[math.ceil(len(values) * 0.95) - 1], 4),
            }
            for name, values in sorted(metrics.items())
        },
    }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    run()
