"""Matched synthetic public lookup decisions. No live services or device operations."""

import json
from unittest.mock import Mock, patch

from safe_entrypoint import enable_isolation

enable_isolation()

from friday.cognition.contracts import SessionContext  # noqa: E402
from friday.cognition.core import CognitiveCore  # noqa: E402
from friday.macos.registry import ActionResult, default_registry  # noqa: E402

PUBLIC = (
    "Research Orion missions", "Latest news about Orion", "Who is the CEO of Orion?",
    "Who is the prime minister of Japan?", "What is the latest version of Orion?",
    "Recent events in Osaka", "Current price of silver", "Search for Orion spacecraft",
    "Weather in Mumbai", "Exchange rate from EUR to INR", "भारत के प्रधानमंत्री कौन हैं?",
    "खोजो मंगलयान", "abhi Canada ka prime minister kaun hai?", "Delhi ka mausam kaisa hai?",
)
LOCAL = (
    "Hello", "Tell me a story", "What is the capital of Italy?", "What is 23 times 19?",
    "Explain how weather forecasts work", "Convert 2 km to metres", "What is the current month?",
    "Research my clipboard", "Search for that", "Who was the first president of Mexico?",
)


def run():
    core = CognitiveCore()
    hits = extra = before_consent = 0
    reader = Mock(return_value=ActionResult(success=False, error="unavailable"))

    def registry(name, *, confirmed=False, dry_run=False, **kwargs):
        if not confirmed:
            return ActionResult(success=False, action_name=name, requires_confirmation=True,
                                confirmation_prompt="Review", confirmation_args=kwargs)
        return reader(name, **kwargs)

    with (
        patch("friday.runtime_mode.get_mode", return_value="hybrid"),
        patch("friday.runtime_mode.external_network_available", return_value=True),
        patch.object(default_registry, "execute", side_effect=registry),
    ):
        for prompt in PUBLIC + LOCAL:
            session = SessionContext(mode="hybrid")
            initial = reader.call_count
            outcome = core.process_turn(prompt, session)
            before_consent += reader.call_count - initial
            pending = outcome.effects.set_pending or {}
            if pending.get("type") in {"public_lookup", "macos_action"}:
                session.pending_action = pending
                core.process_turn("yes", session)
            if prompt in PUBLIC:
                hits += reader.call_count - initial == 1
            else:
                extra += reader.call_count - initial
        print(json.dumps(dict(hits=hits, missed=len(PUBLIC) - hits, controls=len(LOCAL),
                              unnecessary=extra, before_consent=before_consent, reader_calls=reader.call_count)))


if __name__ == "__main__":
    run()
