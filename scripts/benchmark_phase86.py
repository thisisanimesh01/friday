"""Paired composite turns and initial output buffering, without devices or remote I/O."""

import json
import statistics
from datetime import datetime, timezone
from time import perf_counter_ns
from unittest.mock import Mock, patch

from safe_entrypoint import enable_isolation

enable_isolation()

from friday.audio.speech_pipeline import _apply_effects  # noqa: E402
from friday.cognition.contracts import SessionContext  # noqa: E402
from friday.cognition.core import CognitiveCore  # noqa: E402
from friday.conversation.truthfulness import grounded_stream  # noqa: E402
from friday.macos.registry import ActionResult, default_registry  # noqa: E402
from friday.network.realtime import rate_endpoint  # noqa: E402

NOW = datetime(2026, 6, 20, 12, tzinfo=timezone.utc)
CASES = (
    ("Exchange rate from USD to INR", "Convert 125 dollars using that rate", "10312.5 INR"),
    ("Research Lumina", "Add 9 days to that date", "2026-06-02"),
    ("Research River", "Convert that into kilometres", "1.75 kilometres"),
    ("Calculate 9100 plus 12 percent", "Now subtract 300", "9892"),
)


def reader(name, **kwargs):
    assert kwargs["confirmed"]
    if name == "get_exchange_rate":
        data = dict(base_currency="USD", target_currency="INR", rate=82.5,
                    source_url=rate_endpoint("USD", "INR"), date="2026-06-19")
    else:
        assert name == "web_search"
        topic = kwargs["query"]
        text = {"lumina": "Lumina was released on 2026-05-24.", "river": "River measures 1750 m."}[topic]
        data = dict(query=topic, provider="duckduckgo", results=[
            dict(title="Bulletin", snippet=text, publication_date="2026-06-19",
                 source_domain="bulletin.example", url="https://bulletin.example/item")])
    return ActionResult(True, data=data, action_name=name)


def summary(values):
    return [round(statistics.median(values) / 1e6, 5), round(sorted(values)[len(values) * 95 // 100 - 1] / 1e6, 5)]


def run():
    core = CognitiveCore(clock=lambda: NOW)
    registry = Mock(side_effect=reader)
    latencies, first = [], []
    expected = models = reviews = 0

    def step(text):
        turn = core.process_turn(text, session)
        _apply_effects(session, turn.effects)
        session.previous_verification = turn.verification
        return turn

    with patch.object(default_registry, "execute", registry), patch("friday.network.lookup.available", return_value=True):
        for prompt, follow, answer in CASES * 50:
            session = SessionContext(mode="online")
            step(prompt)
            if session.pending_action:
                step("yes")
            start = perf_counter_ns()
            result = step(follow)
            latencies.append(perf_counter_ns() - start)
            expected += answer in (result.response or "")
            models += result.model_request is not None
            reviews += session.pending_action is not None
    assert registry.call_count == 150
    for _ in range(200):
        parts = iter(("Light ", "refracts", ".", " The", " next sentence."))
        started = perf_counter_ns()
        stream = grounded_stream(parts, "Explain refraction.")
        assert next(stream) == "Light refracts."
        first.append(perf_counter_ns() - started)
        assert list(parts) == [" next sentence."]
        stream.close()
    print(json.dumps(dict(composite_ms=summary(latencies), correct=expected, turns=len(latencies),
                          reader_calls=registry.call_count, extra_reviews=reviews, model_routes=models,
                          first_output_ms=summary(first), initial_chunks=4)))


if __name__ == "__main__":
    run()
