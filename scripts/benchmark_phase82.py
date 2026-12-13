"""Matched Phase 8.2 reasoning benchmark with external services stubbed."""

import json
import math
import resource
import statistics
import sys
from time import perf_counter, process_time
from types import SimpleNamespace
from unittest.mock import patch

from safe_entrypoint import enable_isolation

enable_isolation()

from friday.audio.speech_pipeline import MultilingualSpeechPipeline  # noqa: E402
from friday.audio.stt import TranscriptionResult  # noqa: E402
from friday.cognition.contracts import SessionContext  # noqa: E402
from friday.cognition.core import CognitiveCore  # noqa: E402

FIXTURES = (
    ("Let's talk about a weekend hobby.", None),
    ("Explain how a prism separates light.", None),
    ("Calculate (18 - 3) * 4", "60"),
    ("Calculate twenty-three multiplied by seventeen", "391"),
    ("Calculate -0.1 + 0.3", "0.2"),
    ("What is 17% of 750?", "127.5"),
    ("5000 में 18% जोड़ दो।", "5900"),
    ("Median of 14, -1, 20, 12", "13"),
    ("Percentage change from 50 to 60", "20%"),
    ("Days between 2024-02-28 and 2024-03-02", "3 days"),
    ("Convert 3 GiB to MB", "3221.225472 MB"),
    ("Convert -20 Celsius to Fahrenheit", "-4 Fahrenheit"),
    ("Days between 03/04/2025 and 04/05/2025", "YYYY-MM-DD"),
    ("Convert 2024-11-03 01:30 America/New_York to UTC", "occurs twice"),
    ("Convert 3 EUR to INR", "current exchange rate"),
    ("Divide the result by five", "Which number"),
)


def summarize(values):
    ordered = sorted(values)
    return {"median": round(statistics.median(values), 4),
            "p95": round(ordered[math.ceil(len(values) * 0.95) - 1], 4)}


def run():
    core = CognitiveCore()
    original_turn = core.process_turn
    routing, warm, ordinary, ordinary_routes = [], [], [], []
    calls = accurate = clarifications = 0
    text, expected = FIXTURES[0]

    def observe(*args, **kwargs):
        nonlocal clarifications
        started = perf_counter()
        outcome = original_turn(*args, **kwargs)
        routing.append((perf_counter() - started) * 1000)
        verification = getattr(outcome, "verification", None)
        quality = getattr(verification, "quality", None)
        clarifications += getattr(quality, "value", None) == "ambiguous"
        return outcome

    def provider(*_args, **_kwargs):
        nonlocal calls
        calls += 1
        return iter(("Synthetic response.",))

    stt = SimpleNamespace(
        transcribe_pcm16=lambda *_args, **_kw: TranscriptionResult(text, "en", 1.0, confidence=0.98),
    )
    pipeline = MultilingualSpeechPipeline(core=core, stt_engine=stt, tts=SimpleNamespace(synthesize=lambda *_: None))
    with (
        patch.object(core, "process_turn", observe),
        patch("friday.brain.ask_friday_stream", provider),
        patch("friday.model_residency.get_residency_manager", return_value=SimpleNamespace(resident_model=None)),
    ):
        for text, expected in FIXTURES:
            pipeline.process(bytes(3200), session=SessionContext(mode="offline"))
        routing.clear()
        calls = accurate = clarifications = 0
        misroutes = 0
        cpu_start, wall_start = process_time(), perf_counter()
        for text, expected in FIXTURES * 10:
            started = perf_counter()
            result = pipeline.process(bytes(3200), session=SessionContext(mode="offline"))
            assert result.ok
            elapsed = (perf_counter() - started) * 1000
            warm.append(elapsed)
            misroutes += result.model_calls != int(expected is None)
            if expected is None:
                ordinary_routes.append(routing[-1])
                ordinary.append(elapsed)
            else:
                accurate += expected.casefold() in result.response_text.casefold() and result.model_calls == 0
        cpu_time, wall_time = process_time() - cpu_start, perf_counter() - wall_start
    explicit = getattr(core._reasoner, "reason_explicit", None)
    execution = []
    for text, expected in FIXTURES[2:12] * 10:
        started = perf_counter()
        if explicit:
            explicit(text)
        else:
            core._reasoner.reason(text)
        execution.append((perf_counter() - started) * 1000)
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    peak_mib = rss / (1024**2 if sys.platform == "darwin" else 1024)
    print(json.dumps({
        "kind": "synthetic PCM and stubbed STT, LLM, and TTS",
        "turns": len(warm), "route_ms": summarize(routing), "warm_turn_ms": summarize(warm),
        "peak_rss_mib": round(peak_mib, 2), "cpu_time_ms": round(cpu_time * 1000, 2),
        "cpu_percent": round(cpu_time / wall_time * 100, 2), "model_calls": calls,
        "ordinary_route_ms": summarize(ordinary_routes), "incorrect_routes": misroutes,
        "ordinary_warm_ms": summarize(ordinary), "deterministic_stage_ms": summarize(execution),
        "accurate_expected_cases": accurate, "expected_cases": (len(FIXTURES) - 2) * 10,
        "structured_clarifications": clarifications,
    }, indent=2))


if __name__ == "__main__":
    run()
