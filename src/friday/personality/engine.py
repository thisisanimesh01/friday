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
from typing import Iterator, Optional, Sequence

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

_EMOTION_CLAIM_REWRITES: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(
            r"\bI (?:truly|genuinely|really) feel (?:so )?(?:excited|happy|glad|thrilled|delighted) to\b",
            re.IGNORECASE,
        ),
        "I'm glad to",
    ),
    (
        re.compile(
            r"\bI (?:truly|genuinely|really) feel (?:so )?(?:sad|bad|sorry) (?:that|about|for)\b",
            re.IGNORECASE,
        ),
        "I understand",
    ),
    (
        re.compile(
            r"\bI (?:have|experience) (?:real|genuine) (?:human )?(?:feelings|emotions)\b",
            re.IGNORECASE,
        ),
        "I don't have human feelings",
    ),
    (
        re.compile(r"\bI(?:'m| am) (?:conscious|sentient|alive)\b", re.IGNORECASE),
        "I'm an AI assistant",
    ),
    (
        re.compile(
            r"\bI(?:'m| am) feeling (?:sad|happy|hurt|lonely|angry) myself\b",
            re.IGNORECASE,
        ),
        "I don't experience personal feelings",
    ),
    (
        re.compile(r"\bI (?:truly|genuinely|really) feel\b", re.IGNORECASE),
        "I want to help, and",
    ),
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
    r"\b(?:shipped|merged|released|passed all|milestone|finally fixed|we did it|accepted|i won|i passed|celebrat\w*)\b",
    re.IGNORECASE,
)

_EXCITEMENT_HINTS_RE = re.compile(
    r"\b(?:excited|can'?t wait|so hyped|hyped|stoked|thrilled|pumped|looking forward)\b",
    re.IGNORECASE,
)

_DISAPPOINTMENT_HINTS_RE = re.compile(
    r"\b(?:disappointed|let down|discouraged|bummed|underwhelmed|nirash|निराश)\b",
    re.IGNORECASE,
)

_URGENCY_HINTS_RE = re.compile(
    r"\b(?:urgent(?:ly)?|asap|right now|immediately|deadline|time[- ]sensitive|hurry|quick(?:ly)?)\b",
    re.IGNORECASE,
)

_NEGATED_EMOTION_RE = re.compile(
    r"\b(?:i'?m not|i am not|not feeling|not actually)\s+(?:sad|angry|upset|stressed|frustrated|tired|confused|worried|anxious|happy|excited)\b",
    re.IGNORECASE,
)

_FOLLOWUP_CONTINUATION_RE = re.compile(
    r"^(?:and|also|what about|how about|why|still|yeah|yes|no|sorry|thanks|that|it)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class EmotionalContext:
    """Structured, session-local emotional context (uncertain inference, never a diagnosis)."""

    cue: str
    confidence: float
    source: str
    relevant_context: str
    recommended_style: ResponseStyle
    is_ambiguous: bool = False
    secondary_cue: Optional[str] = None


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
    emotional_context: Optional[EmotionalContext] = None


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


def _rewrite_emotion_claims(text: str) -> str:
    result = text
    for pattern, replacement in _EMOTION_CLAIM_REWRITES:
        result = pattern.sub(replacement, result)
    return result


class PersonalityEngine:
    """Coordinates FRIDAY's identity, contextual style, and anti-repetition."""

    def analyze_emotional_context(
        self,
        user_input: str,
        *,
        local_context: str = "",
        history: Sequence[tuple[str, str]] = (),
        is_security: bool = False,
    ) -> EmotionalContext:
        """Analyze emotional context for a single turn without persisting emotional state."""
        from friday.conversation import CueSource, EmotionalCue, interpret_emotional_cue

        text = (user_input or "").strip()
        signal = interpret_emotional_cue(text, local_context)

        # Bounded relevant context only for short follow-ups; never carry stale emotion into unrelated topics.
        relevant = ""
        if history and len(text.split()) <= 8 and _FOLLOWUP_CONTINUATION_RE.search(text):
            last_user, _ = history[-1]
            relevant = str(last_user or "")[:120]
        elif local_context and len(text.split()) <= 8 and _FOLLOWUP_CONTINUATION_RE.search(text):
            relevant = local_context.splitlines()[-1][:120]

        cue_val = signal.cue
        source_val = signal.source.value
        is_ambiguous = False
        secondary: Optional[str] = signal.secondary.value if signal.secondary else None

        # Non-user or suppressed sources (quoted, attributed, hypothetical, negated) -> neutral, low confidence.
        if signal.source in {CueSource.QUOTED, CueSource.ATTRIBUTED}:
            return EmotionalContext(
                cue="neutral",
                confidence=0.2,
                source=source_val,
                relevant_context=relevant,
                recommended_style=ResponseStyle.CASUAL,
                is_ambiguous=False,
                secondary_cue=cue_val.value if cue_val != EmotionalCue.NEUTRAL else None,
            )
        if signal.source == CueSource.UNCERTAIN and cue_val != EmotionalCue.NEUTRAL:
            return EmotionalContext(
                cue="uncertainty",
                confidence=0.25,
                source="hypothetical",
                relevant_context=relevant,
                recommended_style=ResponseStyle.CASUAL,
                is_ambiguous=True,
                secondary_cue=cue_val.value,
            )
        if _NEGATED_EMOTION_RE.search(text) and cue_val == EmotionalCue.NEUTRAL:
            return EmotionalContext(
                cue="neutral",
                confidence=0.8,
                source="negated",
                relevant_context=relevant,
                recommended_style=ResponseStyle.CASUAL,
                is_ambiguous=False,
            )

        # Sarcasm -> nonliteral frustration/uncertainty, never happiness
        if cue_val == EmotionalCue.SARCASTIC:
            return EmotionalContext(
                cue="frustration",
                confidence=0.45,
                source="sarcastic",
                relevant_context=relevant,
                recommended_style=ResponseStyle.CONCISE_FACTUAL,
                is_ambiguous=True,
                secondary_cue="uncertainty",
            )

        # Map base cues + Phase 11.2 fine-grained contexts
        if cue_val == EmotionalCue.HAPPY:
            if _MILESTONE_HINTS_RE.search(text):
                mapped_cue = "celebration"
            elif _EXCITEMENT_HINTS_RE.search(text):
                mapped_cue = "excitement"
            else:
                mapped_cue = "happiness"
            rec_style = ResponseStyle.CASUAL
        elif cue_val == EmotionalCue.SAD:
            mapped_cue = "disappointment" if _DISAPPOINTMENT_HINTS_RE.search(text) else "sadness"
            rec_style = ResponseStyle.SUPPORTIVE
        elif cue_val == EmotionalCue.FRUSTRATED or cue_val == EmotionalCue.ANGRY:
            mapped_cue = "frustration"
            rec_style = ResponseStyle.SUPPORTIVE
        elif cue_val == EmotionalCue.STRESSED:
            if _URGENCY_HINTS_RE.search(text) and "stressed" not in text.lower():
                mapped_cue = "urgency"
                rec_style = ResponseStyle.CONCISE_FACTUAL
            else:
                mapped_cue = "stress"
                rec_style = ResponseStyle.SUPPORTIVE
        elif cue_val == EmotionalCue.TIRED:
            mapped_cue = "fatigue"
            rec_style = ResponseStyle.SUPPORTIVE
        elif cue_val == EmotionalCue.CONFUSED:
            mapped_cue = "confusion"
            rec_style = ResponseStyle.TECHNICAL
        elif cue_val in {EmotionalCue.MIXED, EmotionalCue.UNCERTAIN}:
            mapped_cue = "uncertainty"
            if signal.secondary in {
                EmotionalCue.SAD,
                EmotionalCue.FRUSTRATED,
                EmotionalCue.STRESSED,
                EmotionalCue.TIRED,
                EmotionalCue.ANGRY,
            }:
                rec_style = ResponseStyle.SUPPORTIVE
            else:
                rec_style = ResponseStyle.CASUAL
            is_ambiguous = True
        elif cue_val == EmotionalCue.PLAYFUL:
            mapped_cue = "happiness"
            rec_style = ResponseStyle.CASUAL
        elif _URGENCY_HINTS_RE.search(text) and not is_security:
            mapped_cue = "urgency"
            rec_style = ResponseStyle.CONCISE_FACTUAL
            source_val = "inferred"
        elif _MILESTONE_HINTS_RE.search(text):
            mapped_cue = "celebration"
            rec_style = ResponseStyle.CASUAL
            source_val = "inferred"
        else:
            mapped_cue = "neutral"
            rec_style = ResponseStyle.CASUAL

        if mapped_cue == "neutral":
            confidence = 0.5
        elif source_val == "explicit":
            confidence = 0.85
        elif is_ambiguous:
            confidence = 0.4
        else:
            confidence = 0.65

        return EmotionalContext(
            cue=mapped_cue,
            confidence=confidence,
            source=source_val,
            relevant_context=relevant,
            recommended_style=rec_style,
            is_ambiguous=is_ambiguous,
            secondary_cue=secondary,
        )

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
        )

        turn_type = classify_turn(text, local_context)
        emo_ctx = self.analyze_emotional_context(
            text, local_context=local_context, history=history, is_security=is_security,
        )
        hum_assessment = assess_humour(text, local_context)
        prefs = get_preferences()
        rep = detect_repetition(text, local_context)
        style_fb = set(detect_style_feedback(text))

        serious = (
            is_serious
            or is_security
            or bool(_SERIOUS_HINTS_RE.search(text))
            or emo_ctx.cue == "urgency"
        )
        supportive = (
            not is_security
            and emo_ctx.source in {"explicit", "inferred"}
            and (
                emo_ctx.cue in {"frustration", "sadness", "stress", "fatigue", "disappointment"}
                or (
                    emo_ctx.cue == "uncertainty"
                    and emo_ctx.secondary_cue in {"sad", "frustrated", "stressed", "tired", "angry"}
                )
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
            emotional_context=emo_ctx,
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
        if suppress_honorific:
            cleaned = suppress_honorifics(cleaned)
        if not preserve_exact:
            stripped = _ROBOTIC_OPENERS_RE.sub("", cleaned, count=1).strip()
            if stripped:
                cleaned = stripped
            cleaned = _rewrite_emotion_claims(cleaned)
        return cleaned

    def finalize_stream(
        self,
        chunks: Iterator[str],
        *,
        suppress_honorific: bool = False,
    ) -> Iterator[str]:
        """Finalize streamed text consistently with ask_friday() without stalling safe chunks."""
        from friday.conversation import suppress_honorifics

        _CANDIDATE_PREFIX_RE = re.compile(
            r"^\s*(?:certainly|of course|sure|absolutely|great\b|excellent\b|wonderful\b|awesome\b|as an ai|"
            r"i\s+(?:truly|genuinely|really)\s+feel|i\s+(?:have|experience)\s+(?:real|genuine)|"
            r"i(?:'m| am)\s+(?:conscious|sentient|alive|feeling))",
            re.IGNORECASE,
        )
        _PARTIAL_PREFIX_WORDS = ("certainly", "of", "sure", "absolutely", "great", "excellent", "wonderful", "awesome", "as", "i")

        buffer = ""
        boundary_re = re.compile(r"(?<=[.!?])\s+|\n+")
        for chunk in chunks:
            if not chunk:
                continue
            buffer += chunk
            # Only hold buffer if it matches or is a short prefix of a robotic/emotion-claim phrase
            stripped_lower = buffer.lstrip().lower()
            is_short_partial = len(stripped_lower) < 24 and any(
                w.startswith(stripped_lower) for w in _PARTIAL_PREFIX_WORDS
            )
            if _CANDIDATE_PREFIX_RE.match(buffer) or is_short_partial:
                if len(buffer) < 120 and not boundary_re.search(buffer):
                    continue
            polished = self.finalize_response(buffer, suppress_honorific=suppress_honorific)
            if suppress_honorific:
                polished = suppress_honorifics(polished)
            # Preserve trailing space if buffer had trailing space and polished stripped it
            if buffer.endswith(" ") and polished and not polished.endswith(" "):
                polished += " "
            if buffer.startswith(" ") and polished and not polished.startswith(" "):
                polished = " " + polished
            buffer = ""
            if polished:
                yield polished
        if buffer:
            polished = self.finalize_response(buffer, suppress_honorific=suppress_honorific)
            if buffer.startswith(" ") and polished and not polished.startswith(" "):
                polished = " " + polished
            if polished:
                yield polished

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
