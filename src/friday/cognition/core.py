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

import re
import time
from dataclasses import replace

from friday.cognition.contextual_interpretation import (
    has_action_clause,
    is_conversational_followup,
    is_correction,
    needs_action_target,
    starts_new_topic,
)
from friday.cognition.contracts import (
    ModelRequest,
    SessionContext,
    TurnEffects,
    TurnKind,
    TurnOutcome,
)
from friday.cognition.model_selector import ModelSelector, SelectionDecision, SelectionStrategy
from friday.cognition.nlu import get_interpreter
from friday.cognition.nlu_contracts import (
    EntityType,
    IntentCategory,
)
from friday.cognition.reasoning import get_reasoner
from friday.cognition.reasoning_contracts import (
    CalculationContext,
    ProblemCategory,
    ReasoningResult,
    ResultQuality,
    Strategy,
)
from friday.cognition.verification import (
    EvidenceState,
    Requirement,
    Verification,
    assess_model_turn,
    describe_capability,
    public_request,
)
from friday.sandbox.workspace_nlu import parse_workspace_command
from friday.security.privacy_guard import references_protected_location


class CognitiveCore:
    """Authoritative cognitive pipeline for a single turn."""

    def __init__(self, *, clock=None) -> None:
        self._clock = clock
        # The model invocation interface is resolved lazily so the core stays
        # import-light and testable without provider initialization.
        self._model = None
        # Stateless, reused NLU interpreter (deterministic, no per-turn state).
        self._nlu = get_interpreter()
        # Stateless, reused reasoner (deterministic-first, bounded).
        self._reasoner = get_reasoner()
        # Unified model selector integrated into the cognitive pipeline (Phase 1.4).
        self._model_selector = ModelSelector()

    # -- model orchestration interface (single invocation path) -------------
    def _model_request(self, user_input: str, history: list[tuple[str, str]]) -> ModelRequest:
        from friday import app as _app
        from friday.cognition.contracts import ModelStrategy

        context = _app._conversation_context(user_input, history)
        # H.2: bounded, context-aware language interpretation. Deterministic and
        # side-effect free; it never authorizes or executes, only guides the
        # single conversational model call that the entry point performs.
        from friday.core.runtime_profile import is_english_only_runtime
        from friday.language_detection import detect_language

        if is_english_only_runtime():
            detection = detect_language("hello", [])
        else:
            detection = detect_language(user_input, history)
        # Map SelectionStrategy to ModelStrategy
        strategy_map = {
            SelectionStrategy.DETERMINISTIC: ModelStrategy.DETERMINISTIC,
            SelectionStrategy.LOCAL_OLLAMA: ModelStrategy.LOCAL_OLLAMA,
            SelectionStrategy.CLOUD: ModelStrategy.CLOUD,
            SelectionStrategy.LIMITATION: ModelStrategy.LIMITATION,
        }
        strategy = strategy_map.get(getattr(self, "_last_model_strategy", None), ModelStrategy.LOCAL_OLLAMA)
        return ModelRequest(prompt=user_input, local_context=context, language=detection, strategy=strategy)

    # -- NLU execution helpers (deterministic, verified, side-effect bounded) --
    @staticmethod
    def _apply_session_control(operation: str | None, effects: TurnEffects) -> str:
        if operation == "voice_on":
            effects.voice_active = True
            return "Voice mode activated. Responses will now be spoken."
        if operation == "voice_off":
            effects.voice_active = False
            return "Voice mode deactivated."
        if operation == "listen_on":
            effects.mic_active = True
            return "Listening active. You can speak now."
        if operation == "listen_off":
            effects.mic_active = False
            return "Listening paused."
        if operation == "private_on":
            return "Private mode is handled by the privacy layer."
        if operation in ("mode_hybrid", "mode_offline"):
            effects.set_mode = operation.split("_", 1)[1]
            effects.clear_history = True
            effects.clear_last_input = True
            return f"Friday operating mode switched to {effects.set_mode.upper()}."
        return "Done."

    @staticmethod
    def _launch_app(app: str, *, dry_run: bool = False, session=None) -> str:
        from friday import app as _app
        from friday.runtime_mode import is_offline_mode

        # Normalize common app name variants
        app_normalized = app.strip()
        if app_normalized.lower() in {"यूटूब", "युटूब", "youtub"}:
            app_normalized = "YouTube"
        elif app_normalized.lower() in {"यूट्यूब"}:
            app_normalized = "YouTube"

        # Local installed applications launch without connectivity; only clearly
        # internet-dependent services are separated (H.5 §9). This keeps local
        # app launching working offline and avoids misleading offline launches.
        if is_offline_mode() and _app.is_internet_dependent_target(app_normalized):
            return _app.localized_ack(
                app_normalized,
                f"I'm offline right now, so I can't reach {app_normalized}. "
                "Connect to the internet and try again.",
                f"मैं अभी ऑफ़लाइन हूँ, इसलिए {app_normalized} तक नहीं पहुँच सकती। "
                "इंटरनेट से जुड़कर फिर कोशिश करें।",
            )
        matched, result = _app.route_macos_intent(
            f"open {app_normalized}",
            dry_run=dry_run,
            session_key=getattr(session, "session_key", None) if session is not None else None,
            last_action=getattr(session, "last_action", None) if session is not None else None,
        )
        if matched and result is not None:
            succeeded = bool(getattr(result, "success", False)) and not getattr(result, "simulated", False)
            result_data = getattr(result, "data", None)
            verified = isinstance(result_data, dict) and result_data.get("verified") is True
            if succeeded and verified and session is not None:
                session.last_action = {"name": "launch_app", "args": {"app_name": app_normalized}}
            return _app.format_action_result(result)
        # Unknown / uncertain target: honest clarification, never a fabricated
        # launch or a false success claim.
        return _app.localized_ack(
            app_normalized,
            f"I couldn't find an app named '{app_normalized}'. Which app did you mean?",
            f"'{app_normalized}' नाम का कोई ऐप नहीं मिला। आप किस ऐप की बात कर रहे हैं?",
        )

    @staticmethod
    def _system_resource(resource: str, *, dry_run: bool = False) -> str:
        from friday import app as _app

        result = _app.default_registry.execute(
            name="get_battery" if resource == "battery" else "get_hardware_metrics",
            dry_run=dry_run,
        )
        if getattr(result, "simulated", False):
            return _app.format_action_result(result)
        data = getattr(result, "data", None)
        if not isinstance(data, dict):
            return "System information is unavailable."
        return _app.format_resource_result(data, resource)

    # -- authoritative decision --------------------------------------------
    def process_turn(
        self,
        user_input: str,
        session: SessionContext,
        *,
        mic_active: bool = False,
        voice_active: bool = False,
        dry_run: bool = False,
        conversation_test: bool = False,
    ) -> TurnOutcome:
        """Decide exactly one authoritative action for ``user_input``."""
        started = time.perf_counter()
        from friday import app as _app
        from friday.cognition.verification import (
            FactualReference,
            OperationState,
            operation_receipt,
            resolve_reference,
            uncertainty_reply,
        )

        effects = TurnEffects()
        if session.calculation and session.calculation.mode not in (None, session.mode):
            session.calculation = None
        pending = session.pending_action
        if session.ocr_state is not None:
            from friday.runtime_mode import is_private_mode

            mode = "private" if session.mode == "private" or is_private_mode() else session.mode
            session.ocr_state.bind(session.session_key, mode)
        history = session.conversation_history
        lower_input = user_input.lower().strip()
        intent_category = None

        def respond(text: str, *, speak: bool = False, record: bool = False,
                    terminate: bool = False, verification: Verification | None = None) -> TurnOutcome:
            if verification and verification.expires_at is None and (
                verification.operation or verification.reference or verification.assessment
                or verification.requirement in (Requirement.OBSERVATION, Requirement.PERSONAL_MEMORY)
            ):
                verification = replace(verification, expires_at=time.monotonic() + 60)
            if effects.clear_history:
                session.document_reference = None
                if session.ocr_state is not None:
                    session.ocr_state.bind("", "")
                    session.ocr_state = None
                if session.session_key:
                    from friday.macos.media_capture import clear_calculator_capture

                    clear_calculator_capture(session.session_key)
            return TurnOutcome(
                kind=TurnKind.RESPOND, response=text, effects=effects,
                record=record, terminate=terminate, verification=verification,
                timing_ms=round((time.perf_counter() - started) * 1000, 2),
            )

        from friday.planning.conversation import route_planning_command

        plan_response = route_planning_command(user_input, session, preview_only=dry_run or conversation_test)
        if plan_response is not None:
            effects.local_only = True
            effects.retain_response = False
            return respond(plan_response)

        from friday.cognition.entity_facts import resolve_entity_followup, resolve_entity_query

        _entity_followup_answer = resolve_entity_query(lower_input) or resolve_entity_followup(lower_input, history)
        if _entity_followup_answer is not None:
            return respond(_entity_followup_answer)

        def perform_lookup(plan, *, automatic=False):
            from friday.network.lookup import render, retrieve, spoken

            report = retrieve(plan, _app.default_registry, clock=self._clock)
            if plan.provider == "Open-Meteo" and plan.detail == "current" and report.status in {"unavailable", "timeout", "stale"}:
                from friday.network.openweather import OpenWeatherAdapter

                if OpenWeatherAdapter().configured:
                    effects.clear_pending = False
                    effects.set_pending = {"type": "public_lookup", "plan": replace(plan, provider="OpenWeather"),
                                           "expires": time.monotonic() + 30}
                    return respond(f"Open-Meteo is unavailable. Send coordinates for {plan.topic} to OpenWeather once? Type yes to approve.")
            message = render(report, plan.hindi, plan.topic)
            effects.public_speech = spoken(report, plan.hindi, plan.topic, direct=automatic)
            state = EvidenceState.RETRIEVED if report.sources and report.status != "stale" else EvidenceState.UNAVAILABLE
            outcome = respond(message, verification=Verification(Requirement.CURRENT_EVIDENCE, state, assessment=report.assessment,
                reference=FactualReference.from_report(session.mode, report)))
            if plan.amount and outcome.verification.reference and outcome.verification.reference.rate:
                base = outcome.verification.reference.rate[0]
                answer, verification = resolve_reference(
                    f"convert {plan.amount} {base.lower()} using that rate", outcome.verification,
                    None, session.mode, time.monotonic(), self._clock,
                )
                outcome = respond(answer + "\n" + message, verification=verification)
                effects.public_speech = answer
            outcome.retrieval = report
            return outcome

        def offer_lookup(topic, assessment, fallback=None, *, explicit=False):
            from friday import runtime_mode
            from friday.network.lookup import available, review, search_destination

            effects.local_only = effects.clear_last_input = True
            effects.retain_response = False
            hindi = _app.localized_ack(user_input, "en", "hi") == "hi"
            if dry_run or conversation_test or not available(session.mode):
                message = "ऑनलाइन खोज उपलब्ध नहीं है।" if hindi else "Online lookup is unavailable in this mode or connection."
                # Preserve explicit search validation in offline mode. Registry simulation
                # checks the arguments without invoking the handler or saving its preview.
                if (not conversation_test and session.mode != "private" and runtime_mode.get_mode() == "offline"
                        and lower_input.startswith(("search for ", "web search ", "search web for "))):
                    preview = review(topic, hindi)
                    if preview and preview.provider == "Tavily":
                        checked = _app.default_registry.execute(
                            "web_search", query=preview.topic, provider="tavily", limit=3, dry_run=True,
                        )
                        if checked.success:
                            message = "खोज के लिए ऑनलाइन मोड चाहिए।" if hindi else "Search is supported, but you’re offline. Nothing was sent."
                return respond(fallback or message, verification=assessment)
            plan = review(topic, hindi)
            if plan is None:
                if not topic and re.search(r"\b(?:news|headlines)\b|न्यूज़|खबरें", lower_input):
                    # Require a specific topic for news queries - "latest news" alone is ambiguous
                    message = ("किस विषय की न्यूज़ चाहिए?" if hindi else "Which topic would you like news about?")
                    return respond(message, verification=assessment)
                else:
                    message = "कृपया केवल सार्वजनिक विषय और स्पष्ट तारीख दें।" if hindi else "Please specify a public topic without personal details or ambiguous dates."
                    return respond(message, verification=assessment)
            from friday.network.lookup import automatic_allowed

            if (explicit and session.user_initiated and session.input_source in {"text", "voice"}
                    and automatic_allowed(plan, strip_friday_address(user_input))):
                return perform_lookup(plan, automatic=True)
            effects.set_pending = {"type": "public_lookup", "plan": plan, "expires": time.monotonic() + 30}
            notice = "खोज के लिए टर्मिनल में yes लिखें।" if hindi else "Type yes in Terminal to approve this lookup."
            effects.public_speech = notice
            subject = plan.topic if plan.detail == "current" else f"{plan.detail} for {plan.topic}"
            prompt = (f"{search_destination(plan.provider)} को “{subject}” भेजूँ?" if hindi else
                      f"Send “{subject}” to {search_destination(plan.provider)} once?")
            return respond(f"{prompt} {notice}", verification=assessment)

        def reasoned(result: ReasoningResult) -> TurnOutcome:
            if result.quality is not None:
                effects.retain_response = False
                effects.clear_last_input = True
                if session.mode == "private":
                    effects.local_only = True
                if result.value is not None and result.verified:
                    effects.calculation = CalculationContext(
                        result.value, result.original, result.context_deadline or time.monotonic() + 60,
                        result.unit, session.mode, result.expression,
                    )
                requirement = (Requirement.CURRENT_EVIDENCE if result.quality == ResultQuality.EXTERNAL_EVIDENCE
                               else Requirement.AMBIGUOUS if result.quality == ResultQuality.AMBIGUOUS
                               else Requirement.CALCULATION)
                evidence = (EvidenceState.DETERMINISTIC if result.verified
                            else EvidenceState.UNVERIFIED if result.quality == ResultQuality.ESTIMATE
                            else EvidenceState.UNAVAILABLE)
                assessment = Verification(requirement, evidence, quality=result.quality)
                if requirement == Requirement.CURRENT_EVIDENCE:
                    return offer_lookup(user_input, assessment, result.answer)
                return respond(result.answer, verification=assessment)
            requirement = assess_model_turn(user_input, intent_category).requirement
            evidence = (
                EvidenceState.UNVERIFIED
                if result.category in {ProblemCategory.DECISION, ProblemCategory.ANALYTICAL}
                else EvidenceState.DETERMINISTIC
            )
            return respond(result.answer, verification=Verification(requirement, evidence))

        def request_model(context_history: list[tuple[str, str]], *, prepared: ModelRequest | None = None) -> TurnOutcome:
            assessment = assess_model_turn(user_input, intent_category)
            if assessment.state in {EvidenceState.UNAVAILABLE, EvidenceState.CONTRADICTORY}:
                if assessment.state == EvidenceState.CONTRADICTORY:
                    english = "The accounts you described disagree. I need comparable sources before I can confirm either claim."
                    hindi = "आपके बताए स्रोतों में मतभेद है। पुष्टि के लिए मुझे तुलना करने योग्य स्रोत चाहिए।"
                elif assessment.requirement == Requirement.CURRENT_EVIDENCE:
                    return offer_lookup(user_input, assessment)
                else:
                    english = "I don't have enough verified information to confirm that."
                    hindi = "इसकी पुष्टि करने के लिए मेरे पास पर्याप्त सत्यापित जानकारी नहीं है।"
                return respond(_app.localized_ack(user_input, english, hindi), verification=assessment)

            # ── Memory-aware context (Phase 8 M1) ────────────────────────
            # Recall relevant memories before model invocation and inject them
            # as bounded, untrusted reference context. Never treats preferences
            # as authorization; sanitized for prompt injection.
            from friday.memory.intelligence_orchestrator import get_memory_intelligence
            mem = get_memory_intelligence(session.session_key)
            recent_ctx = "\n".join(
                f"User: {u}\nFriday: {b}" for u, b in context_history[-6:]
            )
            mem_ctx = mem.context_block(user_input, recent_context=recent_ctx)
            if mem_ctx:
                context_history = [("__memory_recall__", mem_ctx)] + list(context_history)

            return TurnOutcome(
                kind=TurnKind.MODEL, model_request=prepared or self._model_request(user_input, context_history),
                effects=effects, record=True,
                verification=assessment,
                timing_ms=round((time.perf_counter() - started) * 1000, 2),
            )

        if references_protected_location(user_input):
            if session.desktop_session is not None:
                session.desktop_session.close()
            effects.clear_pending = pending is not None
            return respond("FRIDAY can't access protected information.")

        from friday.macos.router import (
            DESKTOP_READ_SPEECH,
            classify_context_query,
            classify_ocr_intent,
            classify_screenshot_intent,
            classify_sensitive_region_preview,
            desktop_read_action,
            dispatch_context_query,
            dispatch_ocr_intent,
            format_resource_result,
            is_screenshot_confirmation_attempt,
            normalize_screenshot_code,
            review_screenshot_intent,
            screenshot_approval_suffix,
            strip_friday_address,
        )

        context_query = classify_context_query(user_input)
        ocr_selection = classify_ocr_intent(user_input, allow_legacy=False)
        screenshot_intent = classify_screenshot_intent(user_input)
        read_action = desktop_read_action(user_input)
        if not (context_query or read_action) and session.desktop_session is not None:
            session.desktop_session.close()
        if conversation_test:
            interpretation = self._nlu.interpret(user_input)
            intent_category = interpretation.category
            if read_action or screenshot_intent or context_query or ocr_selection is not None or interpretation.category in {
                IntentCategory.EXPLICIT_ACTION, IntentCategory.INDIRECT_ACTION,
                IntentCategory.SYSTEM_INFORMATION, IntentCategory.MEMORY_OPERATION,
            }:
                return respond("Desktop actions and persistent memory are disabled in this conversation test.")
            explicit = self._reasoner.reason_explicit(strip_friday_address(user_input), context=session.calculation, now=time.monotonic(), clock=self._clock)
            if explicit is not None:
                return reasoned(explicit)
            decision = self._model_selector.select(interpretation, user_input)
            self._last_model_strategy = decision.strategy
            if decision.strategy == SelectionStrategy.LIMITATION:
                return respond("I don't have a reliable answer for that yet.")
            if decision.strategy == SelectionStrategy.DETERMINISTIC:
                reasoning = self._reasoner.reason(user_input)
                if reasoning.is_answerable:
                    return reasoned(reasoning)
            return request_model(history)

        if pending and pending["type"] == "screen_capture":
            from friday.macos.media_capture import revoke_capture_authorization

            effects.local_only = True
            effects.clear_last_input = True
            effects.clear_pending = True
            normalized = lower_input.rstrip(".!?।").strip()
            if pending.get("capture_session") != session.session_key or not session.session_key:
                return respond("This screenshot request belongs to a different session.")
            if normalized in {"cancel", "no", "stop the capture", "cancel screenshot", "cancel the capture",
                              "रद्द करो", "नहीं", "cancel karo"}:
                revoke_capture_authorization(session.session_key)
                return respond("I cancelled the screenshot request. No file was created.", verification=Verification(
                    Requirement.OPERATION, EvidenceState.UNVERIFIED, operation=OperationState.REFUSED, action="capture_screen"))
            if time.monotonic() >= pending["expires"]:
                revoke_capture_authorization(session.session_key)
                return respond("The screenshot request expired. Please request a new screenshot.", verification=Verification(
                    Requirement.OPERATION, EvidenceState.UNVERIFIED, operation=OperationState.REFUSED, action="capture_screen"))

            suffix = screenshot_approval_suffix(user_input)
            code = normalize_screenshot_code(suffix or "")
            if code != pending["code"]:
                effects.clear_pending = False
                if code:
                    return respond("That code doesn't match. Say or type yes followed by the current code, or cancel.")
                return respond("I need a clear yes followed by the entire code shown on screen, or you can say cancel.")

            result = _app.default_registry.execute(
                "capture_screen", confirmed=True, dry_run=dry_run, capture_session=session.session_key, **pending["args"],
            )
            receipt = operation_receipt(result)
            if receipt.operation == OperationState.VERIFIED and not dry_run:
                effects.public_speech = "I saved one screenshot in your workspace."
            return respond(_app.format_action_result(result), verification=receipt)

        if pending is None and is_screenshot_confirmation_attempt(user_input):
            effects.local_only = True
            effects.clear_last_input = True
            return respond("There's no screenshot request waiting for confirmation. Please request a new screenshot.")

        if (not pending and lower_input in {"yes", "yes brave", "हाँ", "haan"} and session.previous_verification
                and session.previous_verification.requirement == Requirement.CURRENT_EVIDENCE):
            effects.local_only = effects.clear_last_input = True
            effects.retain_response = False
            return respond("No lookup is pending. Nothing was sent.", verification=session.previous_verification)
        if (
            not pending
            and lower_input.rstrip(".!?। ") in {"yes", "yeah", "yep", "ok", "okay", "sure", "haan", "हाँ", "हां"}
            and session.previous_verification
            and session.previous_verification.requirement == Requirement.AMBIGUOUS
        ):
            effects.local_only = True
            suggested = session.previous_verification.action
            if suggested and suggested != "ram_ambiguous":
                return respond(
                    f"I kept your previous context, and I haven't run anything from 'yes' alone. "
                    f"If you meant '{suggested}', please say '{suggested}' to review the plan, "
                    "or tell me specifically what you need.",
                    verification=session.previous_verification,
                )
            return respond(
                "I kept your previous context, and I haven't run anything from 'yes' alone. "
                "Please specify which option or detail you meant.",
                verification=session.previous_verification,
            )

        if pending and pending["type"] == "public_lookup":
            from friday.network.lookup import available

            effects.clear_pending = effects.local_only = effects.clear_last_input = True
            effects.retain_response = False
            plan = pending["plan"]
            missing = Verification(Requirement.CURRENT_EVIDENCE, EvidenceState.UNAVAILABLE)
            confirmation = plan.confirmation
            if session.input_source == "voice" and lower_input in {confirmation, "yes", "हाँ", "haan"}:
                effects.clear_pending = False
                return respond(f"Type {confirmation} in Terminal to confirm.", verification=missing)
            if (dry_run or session.input_source != "text" or lower_input != confirmation
                    or time.monotonic() >= pending["expires"] or not available(session.mode)):
                return respond("खोज रद्द हुई।" if plan.hindi else "Lookup cancelled or expired.", verification=missing)
            return perform_lookup(plan)

        # Deterministic voice-mode commands.
        if lower_input in ("voice mode", "enable voice", "turn on voice", "voice on"):
            effects.voice_active = True
            return respond("Voice mode activated. Responses will now be spoken.")
        if lower_input in ("disable voice", "disable voice mode", "voice off", "turn off voice", "turn off voice mode"):
            effects.voice_active = False
            return respond("Voice mode deactivated.")

        if pending and str(pending.get("name", "")).startswith("workspace_"):
            effects.local_only = True

        if pending is None:
            feedback = _app.record_feedback(user_input)
            if feedback is not None:
                return respond(feedback)

        if lower_input == "say hello":
            return respond("Hello! I am Friday.", speak=True)

        m_say = re.match(r"^(?:say|speak)\s+(?!in\s+(?:english|hindi|hinglish)\b)(.+)$", user_input, re.IGNORECASE)
        if m_say:
            return respond(m_say.group(1).strip(), speak=True)

        if lower_input in ("start listening", "enable listening", "listen"):
            effects.mic_active = True
            return respond("Listening active. You can speak now.")
        if lower_input in ("stop listening", "disable listening"):
            effects.mic_active = False
            return respond("Listening paused.")

        if _app.is_last_message_query(user_input) and not lower_input.startswith(("what did i say about ", "what did i say my ")):
            return respond(f"You said {session.last_input}" if session.last_input else "You haven't said anything yet.")
        if not _app.is_sensitive(user_input):
            effects.last_input = user_input

        def review_workflow(result, *, language=None):
            from friday.macos.router import format_workflow_result, workflow_language

            effects.local_only = True
            effects.clear_last_input = True
            language = language or workflow_language(user_input)
            text = format_workflow_result(result, language=language)
            effects.public_speech = format_workflow_result(result, language=language, public=True)
            if isinstance(result.data, dict) and result.data.get("status") == "PENDING":
                token = result.data["workflow_id"]
                code = f"{int(token[-8:], 16) % 100000000:08d}"
                effects.clear_pending = False
                effects.set_pending = {
                    "type": "workflow_review", "token": token, "language": language, "code": code,
                    "expires": time.monotonic() + result.data["expires_in_seconds"],
                    "session_key": getattr(session, "session_key", ""),
                }
                if mic_active or session.mic_active:
                    hint = {
                        "en": (
                            f"To confirm aloud, say 'yes' or 'continue' followed by {code}. "
                            "You can also type yes, or say or type cancel to discard this plan."
                        ),
                        "hi": f"बोलकर पुष्टि के लिए 'हाँ, कर दो' के बाद {code} कहें, या रद्द करने के लिए cancel कहें।",
                        "hg": f"Voice se confirm karne ke liye 'haan, kar do' ke baad {code} boliye, ya cancel boliye.",
                    }[language]
                    text += " " + hint
            return respond(text)

        # Confirmation / pending-action resolution.
        if pending:
            effects.clear_pending = True
            if pending["type"] == "visual_redaction":
                from friday.runtime_mode import is_private_mode

                effects.local_only = effects.clear_last_input = True
                state = session.ocr_state
                now = self._clock() if self._clock is not None else time.monotonic()
                approved = None
                if state is not None:
                    with state.lock:
                        review = state.redaction_review
                        if (
                            review is not None and review[0] == pending.get("token")
                            and state.owner == session.session_key and state.mode == session.mode
                        ):
                            state.redaction_review = None
                            if now < review[1]:
                                approved = review[2]
                if (
                    approved is None or dry_run or session.mode == "private" or is_private_mode()
                    or session.input_source != "text" or lower_input != "yes"
                ):
                    return respond("Redaction cancelled or its review expired.")
                result = _app.default_registry.execute("redact_image", confirmed=True, **approved)
                if not result.success:
                    return respond(result.error or "The redacted image could not be verified.")
                return respond("Published and verified the approved redacted PNG in workspace screenshots.")
            if pending["type"] == "workflow_review":
                from friday.macos.router import route_workflow_intent

                token = pending["token"]
                language = pending.get("language", "en")
                normalized = re.sub(r"\s*,\s*", " ", lower_input.rstrip(".!?।").strip())
                approval = r"(?:yes|yes proceed|go ahead|continue|continue the approved workflow|proceed|haan kar do|हाँ कर दो|हां कर दो|आगे बढ़ो)"
                code = pending.get("code")
                voice = session.input_source == "voice"
                approved = (
                    bool(code and re.fullmatch(approval + " " + re.escape(code), normalized))
                    if voice else bool(re.fullmatch(approval, normalized))
                )
                if approved:
                    result = _app.default_registry.execute(
                        name="workflow_execute",
                        token=token,
                        confirmed=True,
                        dry_run=dry_run,
                        session_key=getattr(session, "session_key", ""),
                    )
                    if isinstance(result.data, dict) and (
                        "already consumed" in str(result.data.get("error", "")).lower()
                        or "already used" in str(result.data.get("error", "")).lower()
                        or "unknown or was already consumed" in str(result.data.get("error", "")).lower()
                    ):
                        effects.clear_pending = True
                        effects.local_only = True
                        return respond("That workflow approval has already been used and was already consumed. No workflow actions were repeated.")
                    if isinstance(result.data, dict) and "expired" in str(result.data.get("error", "")).lower():
                        effects.clear_pending = True
                        effects.local_only = True
                        return respond("That workflow approval has expired. Please review a fresh plan.")
                    return review_workflow(result, language=language)
                if voice and re.match(approval, normalized):
                    if time.monotonic() >= pending.get("expires", 0):
                        effects.local_only = True
                        effects.clear_last_input = True
                        return respond("That review has expired. Please review a fresh plan.")
                    effects.clear_pending = False
                    effects.local_only = True
                    effects.clear_last_input = True
                    if code:
                        return respond(
                            f"Say 'yes' or 'continue' with the code shown for this plan ({code}), "
                            "type yes, or say or type cancel to discard it."
                        )
                    return respond("Say the confirmation with the code shown for this plan, type yes, or say cancel to discard it.")
                if re.fullmatch(
                    r"(?:cancel|stop|abort|discard|no|no cancel it|"
                    r"stop (?:(?:the|this|that) )?(?:(?:current|active) )?workflow|"
                    r"cancel (?:(?:the|this|that) )?(?:(?:current|active|pending) )?(?:task|workflow|plan)|"
                    r"cancel it|never mind|rehne do|छोड़ो|रहने दो|रद्द करो)",
                    normalized,
                ):
                    _app.default_registry.execute(
                        "workflow_followup", token=token, instruction="cancel", dry_run=dry_run,
                    )
                    effects.local_only = True
                    effects.clear_last_input = True
                    return respond("I cancelled the pending workflow plan. No actions were executed.")
                matched, replacement = route_workflow_intent(user_input, dry_run=dry_run, replace_token=token)
                if matched and replacement is not None:
                    if replacement.action_name == "stop_workflow":
                        _app.default_registry.execute(
                            "workflow_followup", token=token, instruction="cancel", dry_run=dry_run,
                        )
                        effects.local_only = True
                        effects.clear_last_input = True
                        return respond("I cancelled the pending workflow plan. No actions were executed.")
                    if replacement.success:
                        return review_workflow(replacement)
                    _app.default_registry.execute(
                        "workflow_followup", token=token, instruction="cancel", dry_run=dry_run,
                    )
                    return review_workflow(replacement)
                matched_mac, mac_result = _app.route_macos_intent(
                    user_input,
                    dry_run=dry_run,
                    session_key=getattr(session, "session_key", None),
                    last_action=getattr(session, "last_action", None),
                )
                if matched_mac and mac_result is not None and mac_result.action_name not in {
                    "workflow_preview", "workflow_followup", "workflow_execute", "run_workflow",
                }:
                    from friday.macos.router import format_action_result

                    _app.default_registry.execute(
                        "workflow_followup", token=token, instruction="cancel", dry_run=dry_run,
                    )
                    effects.local_only = True
                    effects.clear_last_input = True
                    if mac_result.requires_confirmation:
                        return respond(format_action_result(mac_result))
                    return respond(format_action_result(mac_result))
                result = _app.default_registry.execute(
                    "workflow_followup", token=token, instruction=user_input, dry_run=dry_run,
                )
                return review_workflow(result, language=language)
            if session.input_source == "voice" and _app.confirm_action(user_input):
                effects.clear_pending = False
                effects.local_only = True
                effects.clear_last_input = True
                return respond("Type yes to confirm that action.")
            if pending["type"] == "legacy_network":
                if _app.confirm_action(user_input) and time.monotonic() <= pending["expires"]:
                    response = _app.execute_command(pending["command"], deterministic_only=True, confirmed=True, dry_run=dry_run)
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
                import hashlib
                import json

                now = self._clock() if self._clock is not None else time.monotonic()
                session_ok = not pending.get("session_key") or pending.get("session_key") == getattr(session, "session_key", "")
                expected_digest = hashlib.sha256(
                    f"{pending.get('name', '')}:{json.dumps(pending.get('args', {}), sort_keys=True)}".encode("utf-8")
                ).hexdigest()
                digest_ok = not pending.get("arg_digest") or pending.get("arg_digest") == expected_digest
                if _app.confirm_action(user_input) and now <= pending["expires"] and session_ok and digest_ok:
                    if "token" in pending and not pending.get("token"):
                        return respond("Action cancelled or confirmation expired.")
                    result = _app.default_registry.execute(
                        name=pending["name"], confirmed=True, dry_run=dry_run, **pending["args"],
                    )
                    result_data = getattr(result, "data", None)
                    verified = isinstance(result_data, dict) and result_data.get("verified") is True
                    if result.success and verified:
                        session.last_action = {"name": pending["name"], "args": dict(pending["args"])}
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
            return respond("I can't process sensitive or private information.")

        from friday.personality import handle_preference_command

        pref_response = handle_preference_command(user_input)
        if pref_response:
            effects.local_only = True
            effects.clear_last_input = True
            effects.retain_response = False
            effects.public_speech = pref_response
            return respond(pref_response)

        # Conversational corrections and deictic follow-ups ("Actually, increase it by another 10 percent.")
        corrected = re.sub(r"(?i)^(?:actually|sorry|wait|no)[, ]+\s*", "", user_input.strip()).strip()
        if session.last_action:
            last_name = session.last_action.get("name", "")
            last_args = session.last_action.get("args", {})
            m_rel = re.fullmatch(
                r"(?i)(increase|decrease|raise|lower)\s+it\s+by\s+(?:another\s+)?(\d{1,3})\s*(?:percent|%)?[?!.]*",
                corrected,
            )
            if m_rel and last_name in {"set_volume", "adjust_volume", "set_brightness", "adjust_brightness"}:
                setting = "volume" if "volume" in last_name else "brightness"
                delta = int(m_rel.group(2)) * (-1 if m_rel.group(1).lower() in {"decrease", "lower"} else 1)
                mac_result = _app.default_registry.execute(f"adjust_{setting}", dry_run=dry_run, delta=delta)
                if mac_result.success:
                    session.last_action = {"name": f"adjust_{setting}", "args": {"delta": delta}}
                return respond(_app.format_action_result(mac_result))
            m_that_app = re.fullmatch(
                r"(?i)(?:close|quit|hide|minimize)\s+(?:that|the)\s+(?:app|application)[?!.]*",
                corrected,
            )
            if m_that_app and last_args.get("app_name"):
                verb = corrected.split()[0].lower()
                target_act = "quit_app" if verb in {"close", "quit"} else ("hide_app" if verb == "hide" else "minimize_window")
                mac_result = _app.default_registry.execute(target_act, dry_run=dry_run, app_name=last_args["app_name"])
                if mac_result.requires_confirmation:
                    import hashlib
                    import json
                    from secrets import token_hex

                    now = self._clock() if self._clock is not None else time.monotonic()
                    args_copy = dict(mac_result.confirmation_args)
                    effects.set_pending = {
                        "type": "macos_action",
                        "name": mac_result.action_name,
                        "args": args_copy,
                        "target": str(args_copy.get("app_name") or mac_result.action_name),
                        "arg_digest": hashlib.sha256(
                            f"{mac_result.action_name}:{json.dumps(args_copy, sort_keys=True)}".encode("utf-8")
                        ).hexdigest(),
                        "token": token_hex(12),
                        "session_key": getattr(session, "session_key", ""),
                        "expires": now + 30,
                    }
                return respond(_app.format_action_result(mac_result))

        phrase = strip_friday_address(lower_input)
        now = time.monotonic()
        if not (context_query or screenshot_intent or ocr_selection is not None or read_action):
            resolved = resolve_reference(phrase, session.previous_verification, session.calculation,
                                         session.mode, now, self._clock)
            if resolved:
                answer, check = resolved
                effects.local_only = effects.clear_last_input = True
                effects.retain_response = False
                if check and check.requirement == Requirement.CALCULATION:
                    effects.calculation = session.calculation
                last = session.previous_verification
                personal = last and last.requirement == Requirement.PERSONAL_MEMORY
                if session.mode != "private" and not personal and check and check.requirement != Requirement.PERSONAL_MEMORY:
                    effects.public_speech = "The source is shown in Terminal." if "https://" in answer else answer
                return respond(answer, verification=check)
        recovery = uncertainty_reply(phrase, session, self._reasoner, now)
        if recovery:
            answer, check = recovery
            if check.requirement == Requirement.PERSONAL_MEMORY:
                effects.local_only = effects.clear_last_input = True
                effects.retain_response = False
            if check.requirement == Requirement.CALCULATION:
                effects.clear_last_input = True
                effects.retain_response = False
                effects.local_only = session.mode == "private"
                if check is session.previous_verification:
                    effects.calculation = session.calculation
            return respond(answer, verification=check)

        if question := re.fullmatch(r"what did i say my ([a-z ]{1,32}) was in this chat\??", phrase):
            effects.local_only = effects.clear_last_input = True
            effects.retain_response = False
            prefix = "my " + question[1] + " is "
            values = {turn[len(prefix):].strip(" .") for turn, _ in history[-6:]
                      if turn.casefold().startswith(prefix) and len(turn) <= 120 and not _app.is_sensitive(turn)}
            values.discard("")
            if len(values) == 1:
                answer, state = f'In this chat you said “{values.pop()}”.', EvidenceState.CONTEXT
            elif values:
                answer, state = "You gave different answers. Which is current?", EvidenceState.CONTRADICTORY
            else:
                answer, state = "I don’t see that detail in the recent chat.", EvidenceState.UNAVAILABLE
            return respond(answer, verification=Verification(Requirement.PERSONAL_MEMORY, state))

        capability = describe_capability(phrase, session.mode)
        if capability is not None:
            availability, message = capability
            return respond(message, verification=Verification(
                Requirement.CAPABILITY, EvidenceState.DETERMINISTIC, availability,
            ))

        if session.input_source == "voice" and re.fullmatch(
            r"convert [0-9.]+ (?:dollars?|pounds?|rupees?) (?:to|into|in) [a-z ]+", phrase.rstrip(".?!")
        ):
            return respond("Which currencies do you mean? Please give both three-letter codes, such as USD and INR.")
        topic = public_request(strip_friday_address(user_input))
        if topic is not None:
            return offer_lookup(topic, Verification(Requirement.CURRENT_EVIDENCE, EvidenceState.UNAVAILABLE), explicit=True)

        if context_query:
            result = dispatch_context_query(
                context_query, dry_run=dry_run, desktop_session=session.desktop_session,
            )
            effects.local_only = True
            effects.clear_last_input = True
            if result.success and not result.simulated:
                # These fixed phrases describe the query only. Observation values
                # (including yes/no state) stay on the terminal side of the boundary.
                detail = context_query[1].removeprefix("follow_")
                effects.public_speech = {
                    "app": "I’ve shown which app is active.",
                    "window": "The focused window details are in the terminal.",
                    "fullscreen": "I’ve put the fullscreen status in the terminal.",
                    "minimized": "I checked the window’s minimized state for you.",
                    "size": "The window dimensions are in the terminal.",
                    "associated": "I’ve shown which display the window is on.",
                    "displays": "Your display layout is in the terminal.",
                }.get(detail, "I’ve put the desktop details in the terminal.")
            answer = _app.format_action_result(result)
            if context_query[1] == "ambiguous_reference":
                effects.public_speech = answer
                return respond(answer, verification=Verification(Requirement.AMBIGUOUS, EvidenceState.UNAVAILABLE))
            observed = (result.success and not result.simulated and not dry_run
                        and isinstance(result.data, dict) and result.data.get("status") == "success")
            return respond(answer, verification=Verification(
                Requirement.OBSERVATION, EvidenceState.DETERMINISTIC if observed else EvidenceState.UNAVAILABLE))

        if (
            re.match(r"\s*(?:summarize|redact|inspect|explain)\b", lower_input)
            and re.search(r"\.(?:png|jpe?g|gif)", lower_input)
            and not re.match(r"\s*redact\s+sensitive\b", lower_input)
        ):
            return respond(
                "Semantic interpretation of image inputs is not supported. "
                "Use text extraction or OCR region review.",
            )
        if re.match(r"\s*redact\s+sensitive\s+information\s+from\s+", lower_input):
            import json
            import os
            from pathlib import Path
            from secrets import token_hex

            from friday.macos.redaction import sensitive_ocr_regions
            from friday.runtime_mode import is_private_mode
            from friday.sandbox.workspace_io import _directory
            from friday.security import privacy_guard

            effects.local_only = effects.clear_last_input = True
            if dry_run or session.mode == "private" or is_private_mode():
                return respond("No redaction review was issued in this mode.")
            state = session.ocr_state
            now = self._clock() if self._clock is not None else time.monotonic()
            if state is None or not session.session_key:
                return respond("Read an exact authorized workspace PNG in this conversation first.")
            with state.lock:
                image = state.result
                if (
                    state.owner != session.session_key or state.mode != session.mode
                    or now >= state.source_expires or image is None or image.source_fingerprint is None
                ):
                    return respond("Read an exact authorized workspace PNG in this conversation first.")
                source = image.source_fingerprint
                try:
                    regions, uncertain = sensitive_ocr_regions(image.elements, image.image_width, image.image_height)
                    with _directory(privacy_guard.WORKSPACE_ROOT, ("screenshots",)) as directory:
                        destination = os.fstat(directory)
                except (OSError, ValueError):
                    return respond("The redaction review could not be prepared safely.")
                if not regions:
                    return respond("OCR found no candidate regions. Sensitive information may still be present.")
                token = token_hex(16)
                filename = f"{Path(source[-1]).stem}_redacted.png"
                state.redaction_review = (token, min(now + 30, state.source_expires), {
                    "image_path": source[-1], "bounding_boxes_json": json.dumps(regions),
                    "output_filename": filename, "expected_source": source,
                    "expected_destination": (destination.st_dev, destination.st_ino),
                })
                effects.set_pending = {"type": "visual_redaction", "token": token}
            positions = "\n".join(
                f"{index}. x={box['x']:.3f}, y={box['y']:.3f}, w={box['width']:.3f}, h={box['height']:.3f}"
                for index, box in enumerate(regions, 1)
            )
            warning = " OCR confidence or geometry is incomplete." if uncertain else ""
            return respond(
                f"Proposed regions for {filename}, normalized from the bottom left.{warning}\n"
                f"{positions}\nType yes within 30 seconds to publish this PNG, or type cancel."
            )

        if ocr_selection is not None:
            from threading import Event

            from friday.macos.ocr import OCRResult, OCRSession, export_ocr_result
            from friday.runtime_mode import is_private_mode

            effects.local_only = True
            effects.clear_last_input = True
            private = session.mode == "private" or is_private_mode()
            if session.ocr_state is None:
                session.ocr_state = OCRSession()
            state = session.ocr_state
            state.bind(session.session_key, "private" if private else session.mode)
            if ocr_selection in {"@recall", "@txt", "@json", "@cancel"}:
                if dry_run:
                    return respond("OCR preview only. No text was read or exported.")
                if not session.session_key:
                    return respond("This OCR request needs the current conversation session.")
                with state.lock:
                    if ocr_selection == "@cancel":
                        session.document_reference = None
                        state.redaction_review = None
                        state.source_expires = 0
                        if state.active is None:
                            return respond("No text extraction is in progress.")
                        state.active.set()
                        return respond("Cancellation requested for the active text extraction.")
                    if ocr_selection != "@recall" and private:
                        return respond("OCR export is unavailable in private mode.")
                    if state.result is None:
                        return respond("There is no extracted text in this conversation.")
                    if ocr_selection == "@recall":
                        return respond("Extracted image text (untrusted):\n" + state.result.text)
                    try:
                        exported = export_ocr_result(state.result, format_type=ocr_selection[1:])
                    except (OSError, ValueError):
                        return respond("The OCR export could not be safely verified.")
                    return respond(f"I saved the extracted text to workspace exports: {exported.name}.")
            if ocr_selection in {"@status", "@languages", ""} or dry_run or not session.session_key:
                result = dispatch_ocr_intent(ocr_selection, dry_run=dry_run)
            else:
                cancellation = Event()
                with state.lock:
                    if state.active is not None:
                        return respond("Text extraction is already in progress in this conversation.")
                    state.active = cancellation
                    state.result = None
                    state.source_expires = 0
                    state.redaction_review = None
                try:
                    result = dispatch_ocr_intent(
                        ocr_selection, dry_run=False, session_key=session.session_key,
                        is_private=private, cancellation=cancellation,
                    )
                    with state.lock:
                        if state.active is not cancellation or cancellation.is_set():
                            return respond("Text extraction was cancelled.")
                        if (
                            result.success and isinstance(result.data, dict)
                            and result.data.get("status") in {"success", "low_confidence"}
                        ):
                            fingerprint = result.data.pop("_source_fingerprint", None)
                            state.result = OCRResult(**result.data, source_fingerprint=fingerprint)
                            now = self._clock() if self._clock is not None else time.monotonic()
                            state.source_expires = now + 120
                finally:
                    with state.lock:
                        if state.active is cancellation:
                            state.active = None
            receipt = operation_receipt(result)
            if receipt.operation == OperationState.VERIFIED and not dry_run and not private and session.mode != "offline":
                effects.public_speech = "I’ve displayed the OCR result."
            return respond(_app.format_action_result(result), verification=receipt)

        def handle_screen_review(result):
            effects.local_only = True
            effects.clear_last_input = True
            answer = _app.format_action_result(result)
            if result.requires_confirmation:
                args = result.confirmation_args
                code = f"{int(args['auth_token'][-8:], 16) % 100000000:08d}"
                effects.set_pending = {
                    "type": "screen_capture", "args": args, "code": code, "expires": time.monotonic() + 30,
                    "capture_session": session.session_key,
                }
                if mic_active or session.mic_active:
                    effects.public_speech = "Confirm on screen to save one screenshot."
                    answer += f" Say yes followed by {code}, or type yes followed by the code."
                else:
                    answer += f" Type yes followed by {code}, or type cancel."
            return respond(answer, verification=operation_receipt(result))

        if screenshot_intent:
            return handle_screen_review(review_screenshot_intent(
                screenshot_intent, dry_run=dry_run, session_key=session.session_key,
            ))

        if read_action:
            result = _app.default_registry.execute(read_action, dry_run=dry_run)
            answer = _app.format_action_result(result)
            hardware_memory_read = read_action == "get_hardware_metrics" and re.search(
                r"\b(?:ram|memory|रैम)\b", user_input, flags=re.IGNORECASE,
            )
            if hardware_memory_read and result.success and not result.simulated:
                answer = format_resource_result(result.data, "memory_usage")
            effects.local_only = True
            effects.clear_last_input = True
            if not result.simulated:
                label = DESKTOP_READ_SPEECH[read_action]
                if read_action == "get_hardware_metrics" and not hardware_memory_read:
                    label = "system information"
                unavailable = not result.success or "unavailable" in answer.casefold()
                effects.public_speech = (
                    f"I couldn’t read the {label}." if unavailable else f"I’ve displayed the current {label}."
                )
            return respond(answer)

        explicit = self._reasoner.reason_explicit(strip_friday_address(user_input), context=session.calculation, now=now, clock=self._clock)
        if explicit is not None:
            return reasoned(explicit)

        if strip_friday_address(user_input).casefold().rstrip("!?.।") in {"hello", "hi", "hey", "नमस्ते"}:
            return respond("Hello. How can I help?")

        # ── Contextual correction with verified memory readback ──────────────
        # A correction ("actually, change it to blue") must update the existing
        # fact and confirm the change by reading it back, never fall through to
        # unrelated heuristics or the model.
        from friday.memory.memory_manager import handle_correction

        correction = handle_correction(user_input, history)
        if correction is not None:
            return respond(correction)

        # ── Language-independent memory (H.3) ───────────────────────────────
        # Equivalent facts expressed in English / Hinglish / Hindi resolve to the
        # same canonical key. The multilingual handler returns None for anything
        # it does not recognise, so the English path below is unchanged.
        from friday.memory.multilingual import handle_multilingual_memory

        multilingual_memory = handle_multilingual_memory(user_input)
        if multilingual_memory is not None:
            if multilingual_memory.startswith("Your "):
                effects.local_only = True
                effects.clear_last_input = True
                return respond(multilingual_memory, verification=Verification(Requirement.PERSONAL_MEMORY, EvidenceState.MEMORY))
            return respond(multilingual_memory)

        # ── NLU semantic pre-pass (Phase 1.2) ──────────────────────────────
        # Deterministic, bounded interpretation that resolves semantic categories
        # the fixed-order guards below cannot (negation/hypothetical/quoted shapes,
        # indirect actions, and precise system-resource requests such as RAM). It
        # never executes or authorizes; it only refines the single decision path.
        interpretation = self._nlu.interpret(user_input)
        intent_category = interpretation.category
        _is_workflow_stop_cmd = bool(
            re.fullmatch(
                r"(?i)(?:friday[, ]+\s*)?(?:stop|abort)\s+(?:(?:the|this|that)\s+)?(?:(?:current|active)\s+)?workflow[.?!।]*",
                user_input.strip(),
            )
        )
        if interpretation.is_negated and not _is_workflow_stop_cmd:
            return respond(_app.localized_ack(
                user_input,
                "Understood — I won't do that.",
                "ठीक है, मैं ऐसा नहीं करूँगी।",
            ))
        # Hindi/Hinglish negation is not always caught by the NLU pre-pass, so a
        # deterministic guard check handles it before any routing (H.5 §8). A
        # negated command is acknowledged in the user's language and never
        # dispatched; authorization is unchanged and still fails closed.
        from friday.authorization_guard import is_negated_request, mentions_action

        if is_negated_request(user_input) and mentions_action(user_input):
            return respond(_app.localized_ack(
                user_input,
                "Understood — I won't do that.",
                "ठीक है, मैं ऐसा नहीं करूँगी।",
            ))
        if interpretation.is_hypothetical:
            # Hypothetical *reasoning* is answered; only hypothetical *execution*
            # is withheld. Never run anything for a hypothetical.
            reasoning = self._reasoner.reason(user_input)
            if reasoning.strategy == Strategy.DETERMINISTIC and (
                reasoning.is_answerable or reasoning.quality == ResultQuality.ESTIMATE
            ):
                return reasoned(reasoning)
            if _app.is_hypothetical_action(user_input):
                return respond(_app.explain_hypothetical(user_input))
            # Harmless hypothetical reasoning the reasoner can't solve: route to
            # the local model instead of an action-refusal template.
        if interpretation.is_quoted:
            # A request to explain a quoted command is answered; the command is
            # never executed.
            explanation = _app.explain_quoted(user_input)
            if explanation is not None:
                return respond(explanation)
            return respond("That looks like a quoted instruction or example, "
                           "so I won't execute it.")

        if needs_action_target(user_input):
            return respond("Which target do you want FRIDAY to use?")

        from friday.macos.router import route_workflow_intent

        matched_workflow, proposal = route_workflow_intent(user_input, dry_run=dry_run)
        if matched_workflow and proposal is not None:
            if proposal.action_name in {"stop_workflow", "workflow_status"}:
                effects.local_only = True
                return respond(_app.format_action_result(proposal))
            return review_workflow(proposal)

        if interpretation.is_compound and has_action_clause(
            [segment.text for segment in interpretation.segments]
        ):
            return respond("Please give FRIDAY each action separately so it can be checked.")

        def _handle_mac_result(mac_result):
            if mac_result.action_name == "capture_screen":
                return handle_screen_review(mac_result)
            from friday.macos.registry import (
                LOCAL_AUTOMATION_ACTIONS,
                LOCAL_VISUAL_RESULTS,
            )

            if mac_result.action_name in {"workflow_preview", "workflow_followup", "workflow_execute", "run_workflow"}:
                return review_workflow(mac_result)
            effects.local_only = (
                mac_result.action_name.startswith("workspace_")
                or mac_result.action_name in LOCAL_AUTOMATION_ACTIONS | LOCAL_VISUAL_RESULTS
            )
            if mac_result.action_name in LOCAL_VISUAL_RESULTS:
                effects.clear_last_input = True
            if mac_result.action_name in {"inspect_document", "extract_document_tables"} and not dry_run:
                data = mac_result.data
                source = data.pop("_source_fingerprint", None) if isinstance(data, dict) else None
                now = self._clock() if self._clock is not None else time.monotonic()
                session.document_reference = (
                    (session.session_key, session.mode, now + 120, source)
                    if session.session_key and session.mode != "private" and mac_result.success and source else None
                )
            if mac_result.action_name.startswith("workspace_"):
                effects.clear_last_input = True
                if mac_result.success and not mac_result.simulated and isinstance(mac_result.data, dict):
                    effects.public_speech = {
                        "workspace_mkdir": "I created the requested workspace folder.",
                        "workspace_write": "I created the requested workspace file.",
                        "workspace_append": "I appended the requested content to the workspace file.",
                        "workspace_update": "I updated the requested workspace file.",
                        "workspace_copy": "I copied the requested workspace file.",
                        "workspace_move": "I moved the requested workspace file.",
                    }.get(mac_result.action_name, "I’ve displayed the workspace result.")
                elif not mac_result.success and not mac_result.requires_confirmation:
                    effects.public_speech = "I couldn’t verify that workspace operation."
            if mac_result.requires_confirmation:
                import hashlib
                import json
                from secrets import token_hex

                now = self._clock() if self._clock is not None else time.monotonic()
                args_copy = dict(mac_result.confirmation_args)
                effects.set_pending = {
                    "type": "macos_action",
                    "name": mac_result.action_name,
                    "args": args_copy,
                    "target": str(args_copy.get("app_name") or args_copy.get("path") or mac_result.action_name),
                    "arg_digest": hashlib.sha256(
                        f"{mac_result.action_name}:{json.dumps(args_copy, sort_keys=True)}".encode("utf-8")
                    ).hexdigest(),
                    "token": token_hex(12),
                    "session_key": getattr(session, "session_key", ""),
                    "expires": now + 30,
                }
            elif mac_result.success and not getattr(mac_result, "simulated", False):
                last_args = {}
                if isinstance(mac_result.data, dict):
                    app_name = mac_result.data.get("application") or mac_result.data.get("app_name")
                    verified = mac_result.data.get("verified") is True
                    app_operation = mac_result.action_name in {
                        "launch_app", "switch_app", "quit_app", "quit_app_graceful",
                        "hide_app", "unhide_app", "is_app_running", "minimize_window",
                        "restore_window", "position_window", "fullscreen_window",
                        "zoom_window", "focus_window",
                    }
                    if app_name and (verified or not app_operation):
                        last_args["app_name"] = app_name
                    if not app_operation or (app_name and verified):
                        session.last_action = {"name": mac_result.action_name, "args": last_args}
            if mac_result.action_name == "clarify":
                suggested_cmd = (
                    mac_result.data.get("suggested_command")
                    if isinstance(mac_result.data, dict)
                    else None
                )
                return respond(
                    _app.format_action_result(mac_result),
                    verification=Verification(Requirement.AMBIGUOUS, EvidenceState.UNAVAILABLE, action=suggested_cmd),
                )
            receipt = operation_receipt(mac_result) if mac_result.action_name == "launch_app" else None
            return respond(_app.format_action_result(mac_result), verification=receipt)

        document_followup = {
            "summarize this document": "summary", "what is its deadline": "deadline",
            "extract its table": "table",
        }.get(lower_input.rstrip(".?!"))
        if document_followup is not None:
            from friday.macos.registry import ActionResult
            from friday.runtime_mode import is_private_mode

            effects.local_only = effects.clear_last_input = True
            if dry_run:
                return respond("Document follow-up preview. No file was read.")
            now = self._clock() if self._clock is not None else time.monotonic()
            reference = session.document_reference
            if (
                reference is None or not session.session_key or is_private_mode() or session.mode == "private"
                or reference[:2] != (session.session_key, session.mode) or now >= reference[2]
            ):
                session.document_reference = None
                return respond("Select the exact workspace document to use in this conversation.")
            result = _app.default_registry.execute(
                "read_selected_document", source=reference[3], operation=document_followup,
            )
            if not result.success:
                session.document_reference = None
                return respond(result.error or "The selected document could not be verified.")
            if document_followup == "table":
                return respond(_app.format_action_result(ActionResult(
                    success=True, action_name="extract_document_tables", data=result.data,
                )))
            return respond(result.data["response"])

        # Deterministic workspace pre-pass: route supported file operations before
        # reasoning or model selection so creation, reading, listing and updates
        # never fall through to Ollama or a language-model guess.
        if (parse_workspace_command(user_input) is not None
                or classify_sensitive_region_preview(user_input) is not None):
            matched_ws, ws_result = _app.route_macos_intent(
                user_input,
                dry_run=dry_run,
                session_key=getattr(session, "session_key", None),
                last_action=getattr(session, "last_action", None),
            )
            if matched_ws and ws_result is not None:
                return _handle_mac_result(ws_result)

        # ── Capability awareness & independent suggestions ─────────────────
        # Answer "what can you do / your limitations / offline abilities" from
        # verified runtime state, and offer concrete suggestions without asking
        # for unnecessary clarification. Both are deterministic (0 model calls).
        capability_answer = _app.answer_capability_question(user_input)
        if capability_answer is not None:
            return respond(capability_answer, verification=Verification(
                Requirement.CAPABILITY, EvidenceState.DETERMINISTIC,
            ))
        if _app.is_suggestion_request(user_input):
            return respond(_app.suggest_productive())

        # ── Proactive Intelligence (Phase 8 M2) ────────────────────────────
        # Context-aware proactive suggestions, reminders, follow-ups and
        # health alerts.  Advisory-only: never authorizes or executes actions.
        # Reminders require explicit propose-then-confirm approval.
        # ProactiveTaskStore requires memory persistence; skip when disabled/private.
        # Construct the persistent layer only for proactive requests so ordinary
        # turns (document inspection, Q&A, etc.) do not create proactive task
        # stores or workspace artifacts as a side effect.
        proactive_request = bool(re.search(
            r"\b(remind me|set a reminder|reminder to|confirm reminder|"
            r"proactive|suggestions?|what should i do|what can you suggest)\b",
            lower_input,
        ))
        pi = None
        if proactive_request and _app.is_memory_enabled() and session.mode != "private":
            from friday.proactive.intelligence import get_proactive_intelligence
            pi = get_proactive_intelligence(session.session_key)

        if pi is not None:
            # User-authorized reminder: "remind me to X at Y"
            if re.search(r"\b(remind me|set a reminder|reminder to)\b", lower_input):
                proposal = pi.propose_reminder(user_input)
                if proposal.get("status") == "needs_clarification":
                    return respond(
                        proposal.get("clarification_prompt", "Could you specify a date or time?"),
                    )
                if proposal.get("status") == "proposed":
                    return respond(
                        f"I can remind you: “{proposal.get('message')}” at "
                        f"{proposal.get('run_at_iso')} ({proposal.get('timezone_name')}). "
                        f"Say 'confirm reminder' to create it.",
                    )
                if proposal.get("status") == "error":
                    return respond(proposal.get("error", "Reminder error."))
                if proposal.get("status") == "disabled":
                    return respond(
                        "Reminders are disabled. Enable proactive reminders first.",
                    )
                return respond("I couldn't parse that reminder. Try 'remind me to call Mom in 30 minutes'.")

            # Explicit reminder confirmation: "confirm reminder"
            if re.search(r"\bconfirm reminder\b", lower_input):
                return respond(
                    "Please repeat your reminder request (e.g. 'remind me to call Mom at 5pm'), "
                    "then say 'confirm reminder' to create it.",
                )

            # Proactive suggestions: "what should I do", "give me suggestions"
            if re.search(r"\b(proactive|suggestions?|what should i do|what can you suggest)\b", lower_input):
                suggestions = pi.suggest(limit=3)
                if suggestions:
                    lines = [f"• {s.title}: {s.detail}" for s in suggestions]
                    return respond(
                        "Here are a few suggestions:\n" + "\n".join(lines) +
                        "\nThese are advisory only — I won't act on them without your approval.",
                    )
                return respond(
                    "No active suggestions right now. Enable proactive suggestions to receive them.",
                )

            # Follow-ups for unfinished objectives
            follow_ups = pi.follow_ups(limit=2)
            if follow_ups:
                lines = [f"• {f['objective']}" for f in follow_ups]
                return respond(
                    "You have unfinished objectives:\n" + "\n".join(lines) +
                    "\nWould you like to continue any of these?",
                )

        # ── Unified model selection (Phase 1.4) ────────────────────────────
        # Single authoritative model-selector component that evaluates deterministic
        # solvability, privacy classification, connectivity, and resource constraints.
        # Strategy hierarchy: DETERMINISTIC → LOCAL_OLLAMA → CLOUD → LIMITATION.
        # Deterministic requests bypass unnecessary model calls; private/sensitive
        # requests remain local or return truthful limitation.
        interpretation_category = interpretation.category
        decision: SelectionDecision = self._model_selector.select(
            interpretation, user_input,
        )

        # Store the strategy for the model request
        self._last_model_strategy = decision.strategy

        from friday.macos.router import _settings_intent, desktop_read_action

        explicit_mac_setting = bool(_settings_intent(user_input) or desktop_read_action(user_input))

        # Execute the selected strategy
        if decision.strategy == SelectionStrategy.DETERMINISTIC:
            if not explicit_mac_setting:
                # Deterministic reasoning succeeded; return the answer without model call
                # Re-use the existing reasoner for consistency with Phase 1.3 behavior
                reasoning = self._reasoner.reason(user_input)
                if reasoning.strategy == Strategy.DETERMINISTIC and (
                    reasoning.is_answerable or reasoning.quality == ResultQuality.ESTIMATE
                ):
                    return reasoned(reasoning)
            # Fall through if deterministic not answerable despite selector decision

        elif decision.strategy == SelectionStrategy.LIMITATION:
            # Truthful limitation response, 0 model calls
            return respond("I don't have a reliable answer for that yet.")

        # LOCAL_OLLAMA and CLOUD strategies fall through to model request below
        # If deterministic was selected but not answerable, continue to below checks

        # ── Bounded deterministic reasoning (Phase 1.3) ────────────────────
        # Falls through here if ModelSelector selected DETERMINISTIC but reasoner
        # found it not answerable; or for categories the selector didn't cover.
        if not explicit_mac_setting and interpretation_category in (
            IntentCategory.MATHEMATICAL, IntentCategory.EDUCATIONAL_FACTUAL,
            IntentCategory.ORDINARY_CONVERSATION, IntentCategory.AMBIGUOUS,
        ):
            reasoning = self._reasoner.reason(user_input)
            if reasoning.strategy == Strategy.DETERMINISTIC and (
                reasoning.is_answerable or reasoning.quality == ResultQuality.ESTIMATE
            ):
                return reasoned(reasoning)

        if interpretation_category == IntentCategory.EDUCATIONAL_FACTUAL:
            return request_model(history)

        if starts_new_topic(user_input):
            effects.clear_history = True
            return request_model([])
        if is_correction(user_input) or is_conversational_followup(user_input):
            model_request = self._model_request(user_input, history)
            if model_request.local_context:
                return request_model(history, prepared=model_request)
            return respond("What would you like FRIDAY to refer to?")
        if interpretation.category == IntentCategory.AMBIGUOUS and interpretation.ambiguous:
            return respond(interpretation.clarification or "Could you clarify what you'd like?",
                           verification=Verification(Requirement.AMBIGUOUS, EvidenceState.UNAVAILABLE))
        if interpretation.category == IntentCategory.SESSION_CONTROL:
            return respond(self._apply_session_control(interpretation.requested_operation, effects))
        if interpretation.category in (
            IntentCategory.EXPLICIT_ACTION, IntentCategory.INDIRECT_ACTION
        ) and interpretation.requested_operation == "launch_app":
            app = next((e.value for e in interpretation.entities
                        if e.type == EntityType.APPLICATION), None)
            if app:
                # Language-aware authorization guard: mentioning an action is
                # not authorization. Explanations / translations / negated /
                # hypothetical / quoted / ambiguous requests never dispatch.
                from friday.authorization_guard import is_executable_request

                if not is_executable_request(user_input):
                    return respond(_app.localized_ack(
                        user_input,
                        "That looks like an explanation or non-executable request, "
                        "so I won't run anything. If you want me to open an app, "
                        "tell me explicitly.",
                        "यह एक व्याख्या या गैर-कार्यान्वित अनुरोध लगता है, "
                        "इसलिए मैं कुछ नहीं चलाऊँगी। अगर आप ऐप खोलना चाहते हैं, "
                        "तो स्पष्ट रूप से कहें।",
                    ))
                return respond(self._launch_app(app, dry_run=dry_run, session=session))
        if interpretation.category == IntentCategory.SYSTEM_INFORMATION \
                and interpretation.requested_operation:
            if interpretation.requested_operation == "ram_ambiguous":
                return respond(
                    interpretation.clarification
                    or "Do you mean total RAM, available RAM, or current memory usage?",
                    verification=Verification(Requirement.AMBIGUOUS, EvidenceState.UNAVAILABLE, action="ram_ambiguous"),
                )
            effects.local_only = True
            return respond(self._system_resource(interpretation.requested_operation, dry_run=dry_run))

        # Farewell ends a voice session cleanly (localized, H.5 §9).
        if _app.is_farewell(user_input) and mic_active:
            return respond(_app.localized_ack(
                user_input,
                "Goodbye — take care. I'll be right here whenever you need me.",
                "अलविदा — अपना ख़्याल रखिए। जब भी ज़रूरत हो, मैं यहीं हूँ।",
            ), terminate=True)

        if _app.is_do_anything(user_input):
            return respond(_app.spontaneous_contribution())

        if _app.is_summary_request(user_input):
            return respond(_app.summarize_conversation(history))

        compound = _app.handle_compound(user_input)
        if compound:
            return respond(compound)

        calendar_answer = _app.answer_calendar_question(user_input, clock=self._clock)
        if calendar_answer:
            return reasoned(ReasoningResult(
                ProblemCategory.TEMPORAL, Strategy.DETERMINISTIC, calendar_answer,
                verified=True, quality=ResultQuality.EXACT,
            ))

        if _app.is_memory_enabled() and _app.parse_memory_command(user_input)[0] == "forget_all":
            effects.set_pending = {"type": "memory_clear", "expires": time.monotonic() + 30}
            return respond("Confirm forgetting all memories and preferences by typing yes.")

        if session.mode == "private" and re.fullmatch(r"(?:what is|what's) my (?:budget|goal|target|savings)[?.!]*", phrase):
            effects.local_only = effects.clear_last_input = True
            effects.retain_response = False
            return respond("Saved memory is unavailable in private mode.", verification=Verification(
                Requirement.PERSONAL_MEMORY, EvidenceState.UNAVAILABLE))
        explicit_memory_response = _app.handle_explicit_memory(user_input)
        if explicit_memory_response:
            if explicit_memory_response.startswith(("I found conflicting saved", "I don't know your", "Persistent memory is disabled")):
                effects.local_only = effects.clear_last_input = True
                effects.retain_response = False
                state = EvidenceState.CONTRADICTORY if "conflicting" in explicit_memory_response else EvidenceState.UNAVAILABLE
                return respond(explicit_memory_response, verification=Verification(Requirement.PERSONAL_MEMORY, state))
            if explicit_memory_response.startswith("Your "):
                effects.local_only = True
                effects.clear_last_input = True
                label = re.fullmatch(r"Your (budget|goal|target|savings) is \d{1,12}(?:\.\d{1,6})?\.", explicit_memory_response)
                reference = FactualReference(session.mode, memory_label=label[1]) if label and session.mode != "private" else None
                return respond(explicit_memory_response, verification=Verification(
                    Requirement.PERSONAL_MEMORY, EvidenceState.MEMORY, reference=reference))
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
                    return respond(calc_resp, verification=Verification(Requirement.CALCULATION, EvidenceState.DETERMINISTIC))
                except (ValueError, ArithmeticError):
                    return reasoned(ReasoningResult(
                        ProblemCategory.ARITHMETIC, Strategy.LIMITATION,
                        "I couldn’t calculate that as a bounded real-number expression.",
                        quality=ResultQuality.INVALID,
                    ))

        if decision.intent == "set_mode":
            mode_arg = decision.plan[0].args.get("mode", "hybrid") if decision.plan else "hybrid"
            effects.set_mode = mode_arg
            effects.clear_history = True
            effects.clear_last_input = True
            return respond(f"Friday operating mode switched to {mode_arg.upper()}.")

        plugin_response = _app.handle_plugin(user_input)
        if plugin_response:
            return respond(plugin_response)

        _lower_in = user_input.lower().strip()
        _sys_terms = ("battery", "cpu", "ram", "disk", "location", "weather", "time", "date", "day", "ip", "os", "operating", "system", "processor", "storage", "architecture")
        if (
            any(_lower_in.startswith(p) for p in ("what is my ", "what's my ", "do you remember ", "what did i say about "))
            and not any(t in _lower_in for t in _sys_terms)
        ):
            from friday.memory.memory_manager import retrieve_memory

            effects.local_only = True
            effects.clear_last_input = True
            hits = [] if session.mode == "private" else retrieve_memory(user_input, limit=1)
            if hits and (note := hits[0][1].strip()):
                return respond(f'I found this saved note: "{note}"', verification=Verification(
                    Requirement.PERSONAL_MEMORY, EvidenceState.MEMORY,
                ))
            return respond(_app.localized_ack(
                user_input, "I don’t have a relevant saved memory for that.",
                "उस बारे में मेरे पास कोई संबंधित सहेजी हुई जानकारी नहीं है।",
            ), verification=Verification(Requirement.PERSONAL_MEMORY, EvidenceState.UNAVAILABLE))

        # H.3: legacy dispatch boundary defense. A non-executable phrasing that
        # merely mentions an action (explanation / translation / quote / negation
        # / hypothetical / embedded / ambiguous) must never reach the legacy
        # executor. The original user input is the only authorization source.
        from friday.authorization_guard import blocks_dispatch

        if blocks_dispatch(user_input):
            return respond(_app.localized_ack(
                user_input,
                "That looks like an explanation or non-executable request, so I "
                "won't run anything. Tell me explicitly if you want me to do it.",
                "यह एक व्याख्या या गैर-कार्यान्वित अनुरोध लगता है, इसलिए मैं "
                "कुछ नहीं चलाऊँगी। अगर आप चाहते हैं कि मैं यह करूँ, तो स्पष्ट "
                "रूप से कहें।",
            ))

        # Canonical session, app and resource handlers retain priority.
        matched_mac, mac_result = _app.route_macos_intent(
            corrected if corrected != user_input.strip() else user_input,
            dry_run=dry_run,
            session_key=getattr(session, "session_key", None),
            last_action=getattr(session, "last_action", None),
        )
        if matched_mac and mac_result is not None:
            return _handle_mac_result(mac_result)

        result = _app.execute_command(user_input, deterministic_only=True, dry_run=dry_run)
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
                        from friday.security.privacy_guard import validate_workspace_path

                        filename = _app.extract_filename(user_input)
                        if validate_workspace_path(filename).is_dir():
                            effects.set_pending = {"type": "delete_folder", "file": filename}
                        else:
                            effects.set_pending = {"type": "delete_file", "file": filename}
                    else:
                        effects.clear_pending = True
                return respond(result["message"])
            from friday.intent_parser import detect_intent

            effects.local_only = detect_intent(user_input) in {
                "read_file", "list_files", "create_file", "create_folder",
                "open_file", "delete_file", "delete_folder", "restore_file", "list_trash", "empty_trash",
            }
            return respond(result)

        runtime_answer = _app.answer_runtime_state_question(user_input)
        if runtime_answer:
            return respond(runtime_answer)

        # Ordinary conversation: exactly one model invocation (executed by app).
        return request_model(history)


def get_core() -> CognitiveCore:
    """Return the process-wide singleton cognitive core."""
    global _CORE
    try:
        return _CORE
    except NameError:
        _CORE = CognitiveCore()
        return _CORE


_CORE: CognitiveCore
