"""FRIDAY Unified Cognitive Core (Phase 1.1).

One authoritative cognitive entry point shared by the text and voice loops. The
core owns the *decision* for a turn (the single authoritative route) and returns
a typed :class:`TurnOutcome`; the entry point (app) owns *execution* (display,
streaming, speaking, persistence). This separates reasoning from side effects,
eliminates duplicate routing, and guarantees exactly-once execution.

The core coordinates existing specialized components (deterministic helpers,
memory, tools, model) rather than duplicating them. Privacy and authorization
remain independent and fail-closed; the LLM never overrides them.
"""

from __future__ import annotations

import time

from friday.cognition.contracts import (
    ModelRequest,
    SessionContext,
    TurnEffects,
    TurnKind,
    TurnOutcome,
)


class CognitiveCore:
    """Authoritative cognitive pipeline for a single turn."""

    def __init__(self) -> None:
        # The model invocation interface is resolved lazily so the core stays
        # import-light and testable without provider initialization.
        self._model = None

    # -- model orchestration interface (single invocation path) -------------
    def _model_request(self, user_input: str, history: list[tuple[str, str]]) -> ModelRequest:
        from friday import app as _app

        context = _app._conversation_context(user_input, history)
        return ModelRequest(prompt=user_input, local_context=context)

    # -- authoritative decision --------------------------------------------
    def process_turn(
        self,
        user_input: str,
        session: SessionContext,
        *,
        mic_active: bool = False,
        voice_active: bool = False,
    ) -> TurnOutcome:
        """Decide exactly one authoritative action for ``user_input``."""
        started = time.perf_counter()
        from friday import app as _app

        effects = TurnEffects()
        pending = session.pending_action
        history = session.conversation_history
        lower_input = user_input.lower().strip()

        def respond(text: str, *, speak: bool = False, record: bool = False,
                    terminate: bool = False) -> TurnOutcome:
            return TurnOutcome(
                kind=TurnKind.RESPOND, response=text, effects=effects,
                record=record, terminate=terminate,
                timing_ms=round((time.perf_counter() - started) * 1000, 2),
            )

        # Deterministic voice-mode commands.
        if lower_input in ("voice mode", "enable voice", "turn on voice", "voice on"):
            effects.voice_active = True
            return respond("Voice mode activated. Responses will now be spoken.")
        if lower_input in ("disable voice", "disable voice mode", "voice off", "turn off voice", "turn off voice mode"):
            effects.voice_active = False
            return respond("Voice mode deactivated.")

        if pending is None:
            feedback = _app.record_feedback(user_input)
            if feedback is not None:
                return respond(feedback)

        if lower_input == "say hello":
            return respond("Hello! I am Friday.", speak=True)

        import re

        m_say = re.match(r"^(?:say|speak)\s+(?!in\s+(?:english|hindi|hinglish)\b)(.+)$", user_input, re.IGNORECASE)
        if m_say:
            return respond(m_say.group(1).strip(), speak=True)

        if lower_input in ("start listening", "enable listening", "listen"):
            effects.mic_active = True
            return respond("Listening active. You can speak now.")
        if lower_input in ("stop listening", "disable listening"):
            effects.mic_active = False
            return respond("Listening paused.")

        if _app.is_last_message_query(user_input):
            return respond(f"You said {session.last_input}" if session.last_input else "You haven't said anything yet.")
        if not _app.is_sensitive(user_input):
            effects.last_input = user_input

        # Confirmation / pending-action resolution.
        if pending:
            # A pending action is consumed on this turn regardless of outcome.
            effects.clear_pending = True
            if pending["type"] == "legacy_network":
                if _app.confirm_action(user_input) and time.monotonic() <= pending["expires"]:
                    response = _app.execute_command(pending["command"], deterministic_only=True, confirmed=True)
                    return respond(response or "I couldn't complete that request.")
                return respond("Action cancelled or confirmation expired.")
            if pending["type"] == "memory_clear":
                if _app.confirm_action(user_input) and time.monotonic() <= pending["expires"]:
                    from friday.memory.memory_manager import forget_memory

                    _, message = forget_memory("forget_all", confirmed=True)
                    effects.clear_history = True
                    effects.clear_last_input = True
                    return respond(message)
                return respond("Action cancelled or confirmation expired.")
            if pending["type"] == "macos_action":
                if _app.confirm_action(user_input) and time.monotonic() <= pending["expires"]:
                    result = _app.default_registry.execute(
                        name=pending["name"], confirmed=True, **pending["args"],
                    )
                    return respond(_app.format_action_result(result))
                return respond("Action cancelled or confirmation expired.")
            # Generic file/trash confirmation.
            if _app.confirm_action(user_input):
                if pending["type"] == "delete_file":
                    result = _app.delete_file(pending["file"], confirm=True)
                elif pending["type"] == "delete_folder":
                    result = _app.delete_folder(pending["file"], confirm=True)
                elif pending["type"] == "empty_trash":
                    result = _app.empty_trash()
                else:
                    result = "Unknown pending action"
            else:
                result = "Action cancelled."
            effects.clear_pending = True
            return respond(result)

        private_mode_request = lower_input.rstrip(".?!") in {
            "go private", "start a private session", "enter private mode", "private mode", "incognito mode",
        }
        if _app.is_sensitive(user_input) and not private_mode_request:
            return respond("I can’t process sensitive or private information.")

        # Farewell ends a voice session cleanly.
        if _app.is_farewell(user_input) and mic_active:
            return respond("Goodbye — take care. I'll be right here whenever you need me.", terminate=True)

        if _app.is_do_anything(user_input):
            return respond(_app.spontaneous_contribution())

        if _app.is_summary_request(user_input):
            return respond(_app.summarize_conversation(history))

        compound = _app.handle_compound(user_input)
        if compound:
            return respond(compound)

        calendar_answer = _app.answer_calendar_question(user_input)
        if calendar_answer:
            return respond(calendar_answer)

        if _app.is_memory_enabled() and _app.parse_memory_command(user_input)[0] == "forget_all":
            effects.set_pending = {"type": "memory_clear", "expires": time.monotonic() + 30}
            return respond("Confirm forgetting all memories and preferences by typing yes.")

        explicit_memory_response = _app.handle_explicit_memory(user_input)
        if explicit_memory_response:
            return respond(explicit_memory_response)

        # Capability router: deterministic math + mode transitions.
        router = _app.get_capability_router()
        decision = router.route(user_input)

        if decision.intent == "calculate":
            expr = decision.plan[0].args.get("expression", "") if decision.plan else ""
            if expr:
                try:
                    ans = _app.SafeCalculator.evaluate(expr)
                    if expr.startswith("isprime("):
                        calc_resp = f"{expr[8:-1]} is {'prime' if ans else 'not prime'}."
                    else:
                        rendered = format(ans, ".12g") if isinstance(ans, float) else str(ans)
                        calc_resp = f"{expr} = {rendered}"
                    return respond(calc_resp)
                except Exception as e:  # noqa: BLE001
                    return respond(f"Calculation error: {e}")

        if decision.intent == "set_mode":
            mode_arg = decision.plan[0].args.get("mode", "hybrid") if decision.plan else "hybrid"
            effects.set_mode = mode_arg
            effects.clear_history = True
            effects.clear_last_input = True
            return respond(f"Friday operating mode switched to {mode_arg.upper()}.")

        matched_mac, mac_result = _app.route_macos_intent(user_input)
        if matched_mac and mac_result is not None:
            if mac_result.requires_confirmation:
                effects.set_pending = {
                    "type": "macos_action",
                    "name": mac_result.action_name,
                    "args": mac_result.confirmation_args,
                    "expires": time.monotonic() + 30,
                }
            return respond(_app.format_action_result(mac_result))

        plugin_response = _app.handle_plugin(user_input)
        if plugin_response:
            return respond(plugin_response)

        _lower_in = user_input.lower().strip()
        _sys_terms = ("battery", "cpu", "ram", "disk", "location", "weather", "time", "date", "day", "ip")
        if (
            any(_lower_in.startswith(p) for p in ("what is my ", "what's my ", "do you remember ", "what did i say about "))
            and not any(t in _lower_in for t in _sys_terms)
        ):
            from friday.brain import handle_input as _brain_handle

            return respond(_brain_handle(user_input))

        result = _app.execute_command(user_input, deterministic_only=True)
        if result:
            if isinstance(result, dict) and result.get("status") == "confirmation_required":
                if result.get("action_type") == "legacy_network":
                    effects.set_pending = {
                        "type": "legacy_network", "command": user_input, "expires": time.monotonic() + 30,
                    }
                elif "action_type" in result:
                    effects.set_pending = {
                        "type": result["action_type"],
                        "file": result.get("target"),
                    }
                else:
                    command_lower = user_input.lower()
                    if "empty trash" in command_lower:
                        effects.set_pending = {"type": "empty_trash"}
                    elif "delete" in command_lower or "remove" in command_lower:
                        import os

                        filename = _app.extract_filename(user_input)
                        path = os.path.join(os.path.expanduser("~/Desktop/friday_workspace"), filename)
                        if os.path.isdir(path):
                            effects.set_pending = {"type": "delete_folder", "file": filename}
                        else:
                            effects.set_pending = {"type": "delete_file", "file": filename}
                    else:
                        effects.clear_pending = True
                return respond(result["message"])
            return respond(result)

        runtime_answer = _app.answer_runtime_state_question(user_input)
        if runtime_answer:
            return respond(runtime_answer)

        # Ordinary conversation: exactly one model invocation (executed by app).
        model_request = self._model_request(user_input, history)
        return TurnOutcome(
            kind=TurnKind.MODEL,
            model_request=model_request,
            effects=effects,
            record=True,
            timing_ms=round((time.perf_counter() - started) * 1000, 2),
        )


def get_core() -> CognitiveCore:
    """Return the process-wide singleton cognitive core."""
    global _CORE
    try:
        return _CORE
    except NameError:
        _CORE = CognitiveCore()
        return _CORE


_CORE: CognitiveCore
