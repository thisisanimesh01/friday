"""Compare streaming coordinators with Phase 5.1 prompts and simulated I/O."""

import argparse
import importlib.util
import json
import statistics
import threading
import time
from pathlib import Path

from safe_entrypoint import enable_isolation

enable_isolation()

import numpy as np
import psutil

from friday.audio.baseline import get_all_cases
from friday.audio.streaming_tts import StreamingTTSCoordinator
from friday.audio.tts import TTSEngine


def measure(coordinator_type, turns, workers):
    process = psutil.Process()
    rss = process.memory_info().rss
    peak_threads = process.num_threads()
    before = sum(process.cpu_times()[:2])
    samples = []
    cases = [case.text for case in get_all_cases() if len(case.text) >= 25][:24]
    queue_peak = 0
    active_peak = 0
    for turn in range(turns):
        timings = {}
        gaps = []
        active = 0
        lock = threading.Lock()
        start = time.monotonic()

        def mark(name):
            timings.setdefault(name, time.monotonic() - start)

        def synthesize(text):
            nonlocal active, active_peak
            with lock:
                active += 1
                active_peak = max(active_peak, active)
            try:
                mark("first_tts")
                time.sleep(0.018)
                mark("first_waveform")
                return np.ones(720, dtype=np.float32)
            finally:
                with lock:
                    active -= 1

        previous_end = None

        def play(waveform, cancelled):
            nonlocal previous_end, peak_threads, rss
            mark("first_playback")
            if previous_end is not None:
                gaps.append(time.monotonic() - previous_end)
            time.sleep(len(waveform) / 24000)
            previous_end = time.monotonic()
            rss = max(rss, process.memory_info().rss)
            peak_threads = max(peak_threads, process.num_threads())
            return not cancelled.is_set()

        def source():
            for index in range(len(cases)):
                time.sleep(0.001)
                yield cases[(turn + index) % len(cases)].rstrip(" .!?।") + ". "
            mark("text_complete")

        engine = TTSEngine.__new__(TTSEngine)
        engine.engine_type = "sarvam"
        engine.supports_stream_audio = lambda: True
        engine.synthesize_segment = synthesize
        engine.play_segment = play
        engine.stop = lambda: None
        kwargs = {"synthesis_workers": workers} if workers is not None else {}
        coordinator = coordinator_type(tts_engine=engine, **kwargs)
        for _ in coordinator.stream_and_speak(source()):
            mark("first_text")
            queue_peak = max(queue_peak, coordinator._queue.qsize())
        mark("audio_complete")
        timings["median_playback_gap"] = statistics.median(gaps)
        timings["playback_gap_p95"] = statistics.quantiles(gaps, n=20, method="inclusive")[-1]
        for name, value in getattr(coordinator, "streaming_metrics", {}).items():
            if name == "Pending speech peak":
                queue_peak = max(queue_peak, value)
        samples.append(timings)
    return {
        "turns": turns, "platform": process.name(),
        "median_ms": {key: round(1000 * statistics.median(row[key] for row in samples), 2)
                      for key in samples[0]},
        "p95_ms": {key: round(1000 * statistics.quantiles(
            [row[key] for row in samples], n=20, method="inclusive")[-1], 2) for key in samples[0]},
        "peak_rss_mib": round(rss / 1024**2, 2), "peak_os_threads": peak_threads,
        "process_cpu_seconds": round(sum(process.cpu_times()[:2]) - before, 3),
        "pending_speech_peak": queue_peak, "simultaneous_synthesis_peak": active_peak,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--turns", type=int, default=12, choices=range(2, 31))
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--workers", type=int, default=1, choices=(1, 2))
    args = parser.parse_args()
    coordinator = StreamingTTSCoordinator
    if args.baseline:
        spec = importlib.util.spec_from_file_location("friday_previous_streaming", args.baseline)
        previous = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(previous)
        coordinator = previous.StreamingTTSCoordinator
    print(json.dumps(measure(coordinator, args.turns, None if args.baseline else args.workers), indent=2))


if __name__ == "__main__":
    main()
