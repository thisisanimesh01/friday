"""Unified Context-Aware Personality Engine for FRIDAY (Phase 11.1).

Reuses FRIDAY's existing personality profile, system prompt, response styles,
expression classifier, emotional-cue interpreter, humour assessor, honorific
controls, session preferences, repetition detector and truthfulness filters as
a single coordinated decision layer—never duplicating or bypassing safety,
authorization, action receipts, or privacy boundaries.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional, Sequence

from friday.personality.profile import PersonalityConfig, get_personality_config
from friday.personality.response_style import (
    STYLE_TO_EXPRESSION_MAP,
    ResponseStyle,
    SpeechExpression,
    sanitize_terminal_text,
)

# Phrases that reflect robotic boilerplate, excessive flattery, or claims of
# genuine human emotion/consciousness. Stripped only from conversational prose
# (never from action receipts, confirmation codes, or security warnings).
_ROBOTIC_OPENERS_RE = re.compile(
    r"^(?:"
    r"(?:certainly|of course|sure|absolutely)[!,.]?\s+(?:i(?:'d| would) be happy to (?:help|assist)(?: with that)?[.!]?\s*)"
    r"|(?:great|excellent|wonderful|awesome)\s+question[!.]\s*"
    r"|as an ai(?: language model| assistant)?,?\s*"
    r")",
    re.IGNORECASE,
)

_EMOTION_CLAIM_RE = re.compile(
    r"\b(?:i (?:truly|genuinely|really) feel|i have (?:real|genuine) (?:feelings|emotions)|"
    r"i am (?:conscious|sentient|alive)|i(?:'m| am) feeling (?:sad|happy|hurt|lonely|angry) myself)\b",
    re.IGNORECASE,
)

_GREETING_RE = re.compile(
    r"^\s*(?:hi|hello|hey|(?:good\s+)?(?:morning|afternoon|evening)|greetings|namaste)\b",
    re.IGNORECASE,
)

_IDENTITY_QUERY_RE = re.compile(
    r"\b(?:who are you|what(?:'s| is) your name|introduce yourself)\b",
    re.IGNORECASE,
)

_ADDRESS_IN_TEXT_RE = re.compile(r"\b(?:boss|sir|animesh)\b", re.IGNORECASE)

_SERIOUS_HINTS_RE = re.compile(
    r"\b(?:emergency|urgent|critical|breach|compromised|deleted|data loss|security|incident|hospital|medical|crisis|grief|bereavement)\b",
    re.IGNORECASE,
)

_SUPPORTIVE_HINTS_RE = re.compile(
    r"\b(?:stressed|overwhelmed|exhausted|burned out|burnt out|anxious|worried|frustrated|stuck|rough day|bad day|tired)\b",
    re.IGNORECASE,
)

_TECHNICAL_HINTS_RE = re.compile(
    r"\b(?:stack ?trace|traceback|exception|compile|algorithm|architecture|latency|memory leak|refactor|async|mutex|thread|kubernetes|sql|python|swift|debug|regex|http|tcp|dns|api|cli|ci)\b",
    re.IGNORECASE,
)

_MILESTONE_HINTS_RE = re.compile(
    r"\b(?:shipped|merged|released|passed all|milestone|finally fixed|we did it|accepted)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class PersonalityDecision:
    """Single-turn personality and style decision."""

    style: ResponseStyle
    speech_expression: SpeechExpression
    length: str          # "concise", "adaptive", "detailed"
    formality: str       # "casual", "balanced", "formal"
    warmth: str          # "calm", "warm", "supportive"
    humour: str          # "none", "subtle", "light"
    address_mode: str    # "none", "boss_or_sir", "animesh_rare"
    suppress_greeting: bool
    suppress_self_intro: bool
    language: str
    prompt_guidance: str


def _recent_assistant_replies(
    history: Sequence[tuple[str, str]] = (),
    local_context: str = "",
) -> list[str]:
    replies = [str(a) for _, a in history if a]
    if local_context:
        for line in local_context.splitlines():
            stripped = line.strip()
            if stripped.lower().startswith(("assistant:", "friday:")):
                replies.append(stripped.split(":", 1)[1].strip())
    return replies[-4:]


class PersonalityEngine:
    """Coordinates FRIDAY's identity, contextual style, and anti-repetition."""

    def decide(
        self,
        user_input: str,
        *,
        local_context: str = "",
        history: Sequence[tuple[str, str]] = (),
        outcome_status: Optional[str] = None,
        is_security: bool = False,
        is_serious: bool = False,
        language: str = "en",
        config: Optional[PersonalityConfig] = None,
    ) -> PersonalityDecision:
        """Produce a deterministic, bounded personality decision for this turn."""
        cfg = config or get_personality_config()
        text = (user_input or "").strip()
        recent_replies = _recent_assistant_replies(history, local_context)

        # Reuse existing conversation analyzers without duplicating logic.
        from friday.conversation import (
            StyleFeedback,
            assess_humour,
            classify_turn,
            detect_repetition,
            detect_style_feedback,
            get_preferences,
            interpret_emotional_cue,
        )

        turn_type = classify_turn(text, local_context)
        emo = interpret_emotional_cue(text, local_context)
        hum_assessment = assess_humour(text, local_context)
        prefs = get_preferences()
        rep = detect_repetition(text, local_context)
        style_fb = set(detect_style_feedback(text))

        serious = (
            is_serious
            or is_security
            or bool(_SERIOUS_HINTS_RE.search(text))
            or getattr(emo, "is_serious", False)
            or getattr(emo, "cue", None) is not None and str(getattr(emo.cue, "value", emo.cue)) in {"distressed", "grief", "crisis", "urgent"}
        )
        supportive = (
            not is_security
            and (
                bool(_SUPPORTIVE_HINTS_RE.search(text))
                or str(getattr(emo.cue, "value", emo.cue)) in {"frustrated", "tired", "anxious", "sad", "overwhelmed"}
            )
        )

        # 1. Contextual style selection
        if is_security or outcome_status == "security_warning":
            style = ResponseStyle.SECURITY_WARNING
        elif outcome_status in {"failed", "error", "blocked"}:
            style = ResponseStyle.TASK_FAILURE
        elif outcome_status in {"succeeded", "completed", "verified"}:
            style = ResponseStyle.TASK_SUCCESS
        elif outcome_status in {"received", "pending", "executing", "confirmation_required"}:
            style = ResponseStyle.TASK_ACK
        elif serious:
            style = ResponseStyle.SECURITY_WARNING if is_security else ResponseStyle.CONCISE_FACTUAL
        elif supportive:
            style = ResponseStyle.SUPPORTIVE
        elif _GREETING_RE.match(text) and len(text.split()) <= 6:
            style = ResponseStyle.GREETING
        elif _TECHNICAL_HINTS_RE.search(text) or getattr(turn_type, "value", "") in {"technical", "explanation"}:
            style = ResponseStyle.TECHNICAL
        else:
            style = ResponseStyle.CASUAL

        # 2. Length adaptation
        if StyleFeedback.KEEP_SHORT in style_fb or cfg.verbosity == "concise" or style in {
            ResponseStyle.TASK_ACK,
            ResponseStyle.TASK_SUCCESS,
            ResponseStyle.GREETING,
            ResponseStyle.SECURITY_WARNING,
        }:
            length = "concise"
        elif StyleFeedback.EXPLAIN_DETAIL in style_fb or cfg.verbosity == "detailed" or style == ResponseStyle.TECHNICAL:
            length = "detailed"
        else:
            length = "adaptive"

        # 3. Formality & warmth
        if prefs.formality == "formal" or style in {ResponseStyle.SECURITY_WARNING, ResponseStyle.TECHNICAL}:
            formality = "formal"
        elif prefs.formality == "casual" or style == ResponseStyle.CASUAL:
            formality = "casual"
        else:
            formality = "balanced"

        if style in {ResponseStyle.SUPPORTIVE, ResponseStyle.TASK_FAILURE}:
            warmth = "supportive"
        elif style in {ResponseStyle.SECURITY_WARNING, ResponseStyle.CONCISE_FACTUAL}:
            warmth = "calm"
        else:
            warmth = "warm" if cfg.friendliness != "neutral" else "calm"

        # 4. Humour gating (never during serious, supportive, failure, security, or stop_joking)
        hum_intent = str(getattr(getattr(hum_assessment, "intent", None), "value", "")).lower()
        if (
            prefs.stop_joking
            or prefs.tone == "serious"
            or cfg.humor == "off"
            or serious
            or style in {
                ResponseStyle.SECURITY_WARNING,
                ResponseStyle.TASK_FAILURE,
                ResponseStyle.SUPPORTIVE,
                ResponseStyle.TASK_ACK,
            }
            or hum_intent == "suppress"
        ):
            humour = "none"
        elif (cfg.humor == "light" or prefs.tone == "playful") and style == ResponseStyle.CASUAL:
            humour = "light"
        else:
            humour = "subtle"

        # 5. Address policy: Boss/Sir occasionally; Animesh rarely and contextually
        recent_addressed = any(_ADDRESS_IN_TEXT_RE.search(r) for r in recent_replies[-2:])
        recent_animesh = any("animesh" in r.casefold() for r in recent_replies)
        if prefs.honorific == "suppress" or recent_addressed or style in {
            ResponseStyle.SECURITY_WARNING,
            ResponseStyle.TASK_FAILURE,
        }:
            address_mode = "none"
        elif (
            not recent_animesh
            and (style == ResponseStyle.SUPPORTIVE or bool(_MILESTONE_HINTS_RE.search(text)))
        ):
            address_mode = "animesh_rare"
        elif prefs.honorific == "reduce":
            address_mode = "none" if recent_replies else "boss_or_sir"
        else:
            address_mode = "boss_or_sir"

        # 6. Anti-repetition flags
        suppress_greeting = any(_GREETING_RE.match(r) for r in recent_replies) or getattr(rep, "has_repetition", False)
        suppress_self_intro = not bool(_IDENTITY_QUERY_RE.search(text))

        # 7. Compact prompt guidance (subordinate to safety/truthfulness)
        parts = [
            f"Style={style.value}; length={length}; formality={formality}; warmth={warmth}; humour={humour}."
        ]
        if address_mode == "boss_or_sir":
            parts.append("Use an occasional address only when natural, never on every turn.")
        elif address_mode == "animesh_rare":
            parts.append("You may use the owner's first name once here if natural; otherwise keep it spare.")
        else:
            parts.append("Omit personal forms of address on this turn.")

        if suppress_greeting:
            parts.append("Skip greetings; continue directly.")
        if suppress_self_intro:
            parts.append("Do not re-introduce yourself.")
        parts.append(
            "Avoid flattery, robotic acknowledgements, and claims of genuine emotion or consciousness; "
            "never assume the owner's feelings or encourage emotional dependency."
        )

        speech_expr = STYLE_TO_EXPRESSION_MAP.get(style, SpeechExpression.NEUTRAL)
        effective_lang = (language or "en").strip().lower() or "en"
        return PersonalityDecision(
            style=style,
            speech_expression=speech_expr,
            length=length,
            formality=formality,
            warmth=warmth,
            humour=humour,
            address_mode=address_mode,
            suppress_greeting=suppress_greeting,
            suppress_self_intro=suppress_self_intro,
            language=effective_lang,
            prompt_guidance=" ".join(parts),
        )

    def finalize_response(
        self,
        text: str,
        decision: Optional[PersonalityDecision] = None,
        *,
        suppress_honorific: bool = False,
        preserve_exact: bool = False,
    ) -> str:
        """Apply final personality consistency and safety polish without altering facts."""
        cleaned = sanitize_terminal_text(str(text or "")).strip()
        if not cleaned:
            return ""
        from friday.conversation import (
            correct_unsupported_claims,
            fix_honorific_expressions,
            suppress_honorifics,
        )

        cleaned = fix_honorific_expressions(correct_unsupported_claims(cleaned))
        if suppress_honorific or (decision and decision.address_mode == "none"):
            # Only strip honorifics automatically when explicitly suppressed by user preference.
            if suppress_honorific:
                cleaned = suppress_honorifics(cleaned)
        if not preserve_exact:
            stripped = _ROBOTIC_OPENERS_RE.sub("", cleaned, count=1).strip()
            if stripped:
                cleaned = stripped
            if _EMOTION_CLAIM_RE.search(cleaned):
                cleaned = _EMOTION_CLAIM_RE.sub("I'm here to help with", cleaned)
        return cleaned

    def format_offline_fallback(
        self,
        user_input: str,
        *,
        local_context: str = "",
        history: Sequence[tuple[str, str]] = (),
        language: str = "en",
    ) -> str:
        """Return a composed, honest offline fallback aligned with FRIDAY's personality."""
        decision = self.decide(
            user_input,
            local_context=local_context,
            history=history,
            language=language,
        )
        if decision.style == ResponseStyle.SUPPORTIVE:
            return "I can't reach my language model right now, so I don't want to guess. Tell me what you'd like to tackle first and we'll take it one step at a time."
        return "I can't reach a local or online language model right now, so I can't answer that yet. Local commands and workspace tools remain available."


_DEFAULT_ENGINE = PersonalityEngine()


def get_personality_engine() -> PersonalityEngine:
    """Return the shared Context-Aware Personality Engine instance."""
    return _DEFAULT_ENGINE
