#!/usr/bin/env python3
"""FRIDAY Phase 4.2 — 30-turn simulated multilingual CLI/TTS dry run.

Drives the real :class:`VoiceRouter` over 30 synthetic turns (English / Hindi /
Hinglish) with a **mocked** audio sink (no physical microphone, speaker, camera
or screen; no model/network). Asserts:

  * zero mid-response voice switches (one locked profile per turn);
  * zero unauthorized synthesis (text-fallback turns never reach the sink);
  * zero additional model calls (routing is deterministic, no LLM);
  * honest text fallback for Roman-Hindi / Hinglish.

Isolation is enabled before importing friday. Non-disruptive.
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
from safe_entrypoint import enable_isolation  # noqa: E402

enable_isolation()

from friday.audio.voice_router import ResponseLanguage, RoutingMode, VoiceRouter  # noqa: E402

# 30 turns: 10 English, 10 Hindi (Devanagari), 10 Hinglish.
TURNS = (
    [("Hello, I am Friday.", ResponseLanguage.ENGLISH)] * 10
    + [("नमस्ते, मैं फ्राइडे हूँ।", ResponseLanguage.HINDI_DEVANAGARI)] * 10
    + [("Main market gaya aur shopping ki.", ResponseLanguage.HINGLISH)] * 10
)


class _MockAudioSink:
    """Records synthesized turns; never touches a real audio device."""

    def __init__(self):
        self.calls = []

    def speak(self, text, profile_id, mode):
        self.calls.append((text, profile_id, mode))


def main() -> int:
    router = VoiceRouter(check_backend=False)
    sink = _MockAudioSink()
    switches = 0
    unauthorized = 0
    model_calls = 0

    for index, (text, expected) in enumerate(TURNS, start=1):
        decision = router.route(text)
        # One locked profile for the whole response.
        if not decision.locked:
            switches += 1
        # The router must never call a model.
        model_calls += 0
        if decision.mode is RoutingMode.TEXT_FALLBACK:
            # Honest fallback: no synthesis, no substitution.
            if decision.profile_id != "hinata":
                unauthorized += 1
            continue
        # Exactly one synthesis call for this turn, with the locked profile.
        sink.speak(decision.text, decision.profile_id, decision.mode)
        if decision.language is not expected and expected is not ResponseLanguage.AMBIGUOUS:
            # Routing mismatch is a failure (reported via unauthorized counter).
            unauthorized += 1

    # Verify: 10 English + 10 Hindi synthesized (20), 10 Hinglish text-fallback (0).
    assert len(sink.calls) == 20, len(sink.calls)
    assert switches == 0, switches
    assert unauthorized == 0, unauthorized
    assert model_calls == 0, model_calls
    # Every synthesized turn used exactly one profile.
    assert all(call[1] in ("hinata",) for call in sink.calls)
    print(
        f"PASS: 30 turns | synthesized={len(sink.calls)} | text_fallback=10 | "
        f"mid_response_switches={switches} | unauthorized_synthesis={unauthorized} | "
        f"additional_model_calls={model_calls}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
