#!/usr/bin/env python3
"""Compare deterministic 16 kHz capture frames without accessing audio devices."""

import argparse
import json
import resource
import sys
import time

import numpy as np
from safe_entrypoint import enable_isolation

enable_isolation()

from friday.audio.acoustic import AcousticEchoCanceller  # noqa: E402
from friday.audio.duplex import DuplexMicrophone  # noqa: E402
from friday.audio.noise import FRAME_BYTES, MicrophoneNoiseSuppressor  # noqa: E402
from friday.audio.vad import SpeechEndpointDetector, VoiceActivityDetector  # noqa: E402


def fixtures():
    rng = np.random.default_rng(402)
    t = np.arange(64000) / 16000
    hum = 650 * np.sin(2 * np.pi * 50 * t)
    fan = hum * 0.85 + rng.normal(0, 60, size=t.size)
    typing = rng.normal(0, 2500, size=t.size) * np.exp(-150 * (t % 0.37))
    traffic = rng.normal(0, 150, size=t.size) + hum * (0.5 + 0.4 * np.sin(2 * np.pi * t))
    media = (400 + 300 * np.sin(2 * np.pi * 3.7 * t)) * np.sin(2 * np.pi * 420 * t)
    speech = (900 + 410 * np.sin(2 * np.pi * 5 * t)) * np.sin(
        2 * np.pi * (520 * t + 12 * t**2)
    )
    speech += 180 * rng.normal(size=t.size)
    speech[(t < 1.2) | (t >= 2.6)] = 0
    return speech, {
        "hum": hum, "fan": fan, "typing": typing, "traffic": traffic,
        "environment": traffic + typing, "varying_background": media,
        "silence": np.zeros_like(t), "quiet_speech": np.zeros_like(t),
    }


def db(signal):
    return 20 * np.log10(max(1 / 32768, np.sqrt(np.mean(signal**2)) / 32768))


def measure(speech, noise, process, *, delay=0):
    frames = np.asarray(speech + noise, dtype="<i2").reshape(-1, 320)
    detector = VoiceActivityDetector(quiet_room_adaptation=bool(delay))
    endpoint = SpeechEndpointDetector(
        vad=VoiceActivityDetector(quiet_room_adaptation=bool(delay)), min_speech_duration_ms=220,
    )
    endpoint.capture_delay_ms = 20 if delay else 0
    output = []
    decisions = []
    completed = []
    for index, frame in enumerate(frames):
        pcm = process(frame.tobytes())
        decisions.append(detector.is_speech(pcm).is_speech)
        if endpoint.process_chunk(pcm)[1]:
            completed.append(index * 20)
        output.append(np.frombuffer(pcm, dtype="<i2"))
    active = speech.reshape(-1, 320).any(axis=1)
    expected = np.flatnonzero(active)
    hits = np.flatnonzero(active & decisions)
    clean = speech[:-delay] if delay else speech
    aligned = np.concatenate(output)[delay:].astype(float)
    onset = expected[0] * 20 if expected.size else None
    end = (expected[-1] + 1) * 20 if expected.size else None
    error = aligned - clean
    speech_mask = clean != 0
    quiet = ~speech_mask
    settled = db(aligned[12000:16000]) if np.any(noise[12000:16000]) else None
    return {
        "settled_noise_dbfs": round(float(settled), 2) if settled is not None else None,
        "noise_dbfs": round(float(db(aligned[quiet])), 2),
        "error_dbfs": round(float(db(error)), 2),
        "active_snr_db": round(float(db(clean[speech_mask]) - db(error[speech_mask])), 2) if expected.size else None,
        "speech_projection": round(float(np.dot(aligned, clean) / np.dot(clean, clean)), 3) if expected.size else None,
        "vad_false_positive_frames": int(np.count_nonzero(~active & decisions)),
        "vad_false_negative_frames": int(np.count_nonzero(active & ~np.array(decisions))),
        "onset_delay_ms": int(hits[0] * 20 - onset) if hits.size else None,
        "endpoint_delay_ms": int(completed[0] - end) if completed and end is not None else None,
    }


def software_echo_erle():
    """Measure the existing playback-monitor filter on a delayed direct echo."""
    rng = np.random.default_rng(402)
    reference = rng.normal(0, 0.25, 32000).astype(np.float32)
    echo = np.pad(reference * 0.45, (960, 0))
    canceller = AcousticEchoCanceller()
    canceller.set_reference(reference, 16000, 0.0)
    residual = np.concatenate([
        canceller.process(echo[index:index + 320], index / 16000)[0]
        for index in range(960, 32000, 320)
    ])
    measurement = slice(8000, 24000)  # Allow convergence before measuring.
    signal = echo[960:32000][measurement]
    error = residual[measurement]
    return round(float(10 * np.log10(np.sum(signal**2) / max(1e-12, np.sum(error**2)))), 2)


def queue_stress():
    duplex = DuplexMicrophone(None, None, lambda _: None)
    frame = bytes(FRAME_BYTES)
    for index in range(100):
        duplex._on_native_frame(frame, 1.0 + 0.02 * index, 0.01)
    return {"accepted": duplex._frames.qsize(), "dropped": duplex.dropped_frames}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--minutes", type=int, default=30, choices=range(1, 61), metavar="1-60")
    args = parser.parse_args()
    speech, scenarios = fixtures()
    results = {}
    for name, noise in scenarios.items():
        reference = speech * (0.55 if name == "quiet_speech" else 1.0)
        if name == "silence":
            reference = np.zeros_like(speech)
        results[name] = {
            "baseline": measure(reference, noise, lambda pcm: pcm),
            "processed": measure(reference, noise, MicrophoneNoiseSuppressor().process, delay=320),
        }
    suppressor = MicrophoneNoiseSuppressor()
    frames = [frame.tobytes() for frame in np.asarray(speech + scenarios["fan"], dtype="<i2").reshape(-1, 320)]
    latencies = np.empty(args.minutes * 60 * 50)
    started = time.perf_counter()
    cpu_start = time.process_time()
    for index in range(len(latencies)):
        tick = time.perf_counter()
        assert len(suppressor.process(frames[index % len(frames)])) == FRAME_BYTES
        latencies[index] = (time.perf_counter() - tick) * 1000
    elapsed = time.perf_counter() - started
    cpu = time.process_time() - cpu_start
    suppressor.reset()
    assert suppressor.process(bytes(FRAME_BYTES)) == bytes(FRAME_BYTES)
    print(json.dumps({
        "scenarios": results,
        "frames": len(latencies),
        "synthetic_audio_minutes": args.minutes,
        "wall_seconds": round(elapsed, 3),
        "cpu_seconds": round(cpu, 3),
        "cpu_percent_at_50_fps": round(100 * cpu / (args.minutes * 60), 3),
        "peak_rss_mib": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss /
                              (2**20 if sys.platform == "darwin" else 2**10), 2),
        "p50_p95_p99_ms": np.percentile(latencies, [50, 95, 99]).round(4).tolist(),
        "frames_over_20ms": int(np.count_nonzero(latencies > 20)),
        "overload_100_unconsumed_frames": queue_stress(),
        "legacy_software_monitor_echo_erle_db": software_echo_erle(),
        "native_echo_erle_db": None,
    }, indent=2))


if __name__ == "__main__":
    main()
