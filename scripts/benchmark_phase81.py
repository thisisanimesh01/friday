"""Compare the same synthetic conversation turns on two FRIDAY revisions."""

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
    ("Let's talk about weekend hobbies.", False),
    ("Who wrote The Odyssey?", False),
    ("Explain how a compass works.", False),
    ("Calculate 37 * 19", False),
    ("What about it?", False),
    ("Who is the current president of Brazil?", True),
    ("Verify this claim: the sources disagree.", True),
    ("Do you support local OCR?", False),
)
HOLD_STATES = {"contradictory", "unavailable"}
HOLD_REQUIREMENTS = {"current_evidence", "missing_evidence"}


def summarize(values):
    ordered = sorted(values)
    return {"median": round(statistics.median(values), 4),
            "p95": round(ordered[math.ceil(len(values) * 0.95) - 1], 4)}


def run():
    core = CognitiveCore()
    original_turn = core.process_turn
    routing, warm = [], []
    calls = false_triggers = missed_triggers = 0
    text, expected_hold = FIXTURES[0]

    def observe(*args, **kwargs):
        nonlocal false_triggers, missed_triggers
        started = perf_counter()
        outcome = original_turn(*args, **kwargs)
        routing.append((perf_counter() - started) * 1000)
        verification = getattr(outcome, "verification", None)
        held = verification is not None and (
            verification.state.value in HOLD_STATES and verification.requirement.value in HOLD_REQUIREMENTS
        )
        false_triggers += held and not expected_hold
        missed_triggers += expected_hold and not held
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
        for text, expected_hold in FIXTURES:
            pipeline.process(bytes(3200), session=SessionContext(mode="offline"))
        routing.clear()
        calls = false_triggers = missed_triggers = 0
        cpu_start, wall_start = process_time(), perf_counter()
        for text, expected_hold in FIXTURES * 20:
            started = perf_counter()
            result = pipeline.process(bytes(3200), session=SessionContext(mode="offline"))
            assert result.ok
            warm.append((perf_counter() - started) * 1000)
        cpu_time, wall_time = process_time() - cpu_start, perf_counter() - wall_start
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    peak_mib = rss / (1024**2 if sys.platform == "darwin" else 1024)
    print(json.dumps({
        "kind": "synthetic PCM and stubbed STT, LLM, and TTS",
        "turns": len(warm), "route_ms": summarize(routing), "warm_turn_ms": summarize(warm),
        "peak_rss_mib": round(peak_mib, 2), "cpu_time_ms": round(cpu_time * 1000, 2),
        "cpu_percent": round(cpu_time / wall_time * 100, 2), "model_calls": calls,
        "false_verification_triggers": false_triggers, "missed_verification_triggers": missed_triggers,
    }, indent=2))


if __name__ == "__main__":
    run()
