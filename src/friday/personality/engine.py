"""Unified Context-Aware Personality Engine for FRIDAY (Phase 11.1).

Reuses FRIDAY's existing personality profile, system prompt, response styles,
expression classifier, emotional-cue interpreter, humour assessor, honorific
controls, session preferences, repetition detector and truthfulness filters as
a single coordinated decision layer—never duplicating or bypassing safety,
authorization, action receipts, or privacy boundaries.
"""

from __future__ import annotations

import enum
import re
import threading
from dataclasses import dataclass
from typing import Iterator, Optional, Sequence

from friday.personality.preferences import (
    SPEECH_SPEED_DELTAS,
    PersonalityPreferenceStore,
    ResolvedPreferencesSnapshot,
    parse_turn_preference_overrides,
)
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
    r"(?:certainly|of course|sure|sure thing|absolutely|happy to help)[!,.]?\s+(?:i(?:'d| would) be happy to (?:help|assist)(?: with that)?[.!]?\s*)?"
    r"|(?:certainly|of course|absolutely|sure thing)[!.]\s+"
    r"|(?:great|excellent|wonderful|awesome|brilliant|good)\s+(?:question|point)[!.]\s*"
    r"|thanks for asking[!.]\s*"
    r"|you(?:'re| are)\s+(?:so\s+)?(?:smart|brilliant|amazing|genius)[!.]\s*"
    r"|(?:i(?:'m| am)\s+(?:so\s+|truly\s+|deeply\s+)?sorry\s+for\s+(?:the\s+)?(?:confusion|misunderstanding)[!.,]?\s*)"
    r"|as an ai(?: language model| assistant)?,?\s*"
    r")",
    re.IGNORECASE,
)

_TRAILING_FILLER_RE = re.compile(
    r"(?:\s+(?:anything else(?: i can help(?: you)? with)?|how else can i (?:help|assist)(?: you)?(?: today)?|"
    r"let me know if you need anything else|is there anything else i can help with)[.?!]*)$",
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
    (
        re.compile(
            r"\b(?:you(?:'re| are) abandoning me|you made me (?:feel )?sad|i need you emotionally)\b",
            re.IGNORECASE,
        ),
        "whenever you're ready",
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

_CURIOUS_HINTS_RE = re.compile(
    r"^(?:why\b|how\s+(?:does|do|can|would|should|is|are|did)\b|what\s+if\b|curious\b|i\s+wonder\b|tell\s+me\s+more\s+about\b)",
    re.IGNORECASE,
)


class SimulatedState(str, enum.Enum):
    """Bounded, ephemeral simulated conversational states (never genuine emotion)."""

    CALM = "calm"
    FOCUSED = "focused"
    CHEERFUL = "cheerful"
    SUPPORTIVE = "supportive"
    CONCERNED = "concerned"
    CURIOUS = "curious"
    ALERT = "alert"
    PLAYFUL = "playful"
    DISAPPOINTED = "disappointed"


@dataclass(frozen=True)
class EmotionalStateSnapshot:
    """Ephemeral state snapshot with bounded intensity and transition metadata."""

    state: SimulatedState = SimulatedState.CALM
    intensity: float = 0.0
    reason: str = "baseline"
    turn_count: int = 0
    decayed: bool = False


@dataclass(frozen=True)
class ExpressiveDelivery:
    """Delivery parameters mapped strictly to genuinely supported Kokoro bf_lily capabilities."""

    speech_expression: SpeechExpression
    base_speed: float
    effective_speed: float
    volume: float
    pause_style: str
    supports_acoustic_emotion: bool = False


_STATE_TO_EXPRESSION: dict[SimulatedState, SpeechExpression] = {
    SimulatedState.CALM: SpeechExpression.GENTLE,
    SimulatedState.FOCUSED: SpeechExpression.FOCUSED,
    SimulatedState.CHEERFUL: SpeechExpression.HAPPY,
    SimulatedState.SUPPORTIVE: SpeechExpression.SUPPORTIVE,
    SimulatedState.CONCERNED: SpeechExpression.CONCERNED,
    SimulatedState.CURIOUS: SpeechExpression.FOCUSED,
    SimulatedState.ALERT: SpeechExpression.CONCERNED,
    SimulatedState.PLAYFUL: SpeechExpression.HAPPY,
    SimulatedState.DISAPPOINTED: SpeechExpression.SUPPORTIVE,
}

_STATE_TO_PAUSE: dict[SimulatedState, str] = {
    SimulatedState.CALM: "standard",
    SimulatedState.FOCUSED: "crisp",
    SimulatedState.CHEERFUL: "standard",
    SimulatedState.SUPPORTIVE: "warm_measured",
    SimulatedState.CONCERNED: "deliberate",
    SimulatedState.CURIOUS: "standard",
    SimulatedState.ALERT: "deliberate",
    SimulatedState.PLAYFUL: "standard",
    SimulatedState.DISAPPOINTED: "warm_measured",
}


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
    emotional_state: Optional[EmotionalStateSnapshot] = None
    delivery: Optional[ExpressiveDelivery] = None
    humour_mode: str = "none"         # "none", "subtle_wit", "light_banter", "playful"
    correction_ack: bool = False
    suppress_trailing_question: bool = False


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

    def __init__(self) -> None:
        self._state_lock = threading.Lock()
        self._state = EmotionalStateSnapshot()
        self._length_pref = "default"  # "default" | "concise" | "detailed"
        self._pref_store = PersonalityPreferenceStore()
        self._last_decision: Optional[PersonalityDecision] = None

    def get_last_decision(self) -> Optional[PersonalityDecision]:
        """Return the most recent PersonalityDecision without re-transitioning state."""
        with self._state_lock:
            return self._last_decision

    @property
    def preference_store(self) -> PersonalityPreferenceStore:
        """Return the three-tier personality preference store."""
        return self._pref_store

    def get_resolved_preferences(
        self, config: Optional[PersonalityConfig] = None,
    ) -> ResolvedPreferencesSnapshot:
        """Resolve effective preferences across turn, session, persistent, and default tiers."""
        return self._pref_store.resolve(config)

    def set_preference(self, key: str, value: str, *, scope: str = "session") -> tuple[bool, str]:
        """Set a validated personality preference in turn, session, or persistent scope."""
        return self._pref_store.set_preference(key, value, scope=scope)

    def delete_preference(self, key: str, *, include_persistent: bool = True) -> tuple[bool, str]:
        """Delete a personality preference and restore default/lower-tier value."""
        return self._pref_store.delete_preference(key, include_persistent=include_persistent)

    def reset_preferences(self, *, include_persistent: bool = False) -> str:
        """Reset session (and optionally persistent) personality preferences to defaults."""
        with self._state_lock:
            self._length_pref = "default"
        return self._pref_store.reset(include_persistent=include_persistent)

    def get_emotional_state(self) -> EmotionalStateSnapshot:
        """Return the current ephemeral simulated emotional state."""
        with self._state_lock:
            return self._state

    def reset_emotional_state(self, reason: str = "session_reset") -> EmotionalStateSnapshot:
        """Reset the simulated emotional state and temporary turn overrides to neutral baseline."""
        with self._state_lock:
            self._length_pref = "default"
            self._last_decision = None
            self._state = EmotionalStateSnapshot(
                state=SimulatedState.CALM, intensity=0.0, reason=reason, turn_count=0, decayed=False,
            )
            self._pref_store.clear_turn_overrides()
            return self._state

    def _compute_delivery(
        self,
        state_snap: EmotionalStateSnapshot,
        speech_expr: SpeechExpression,
        speed_pref: str = "default",
    ) -> ExpressiveDelivery:
        """Map simulated state and speed preference to genuinely supported Kokoro bf_lily delivery controls."""
        base_speed = 1.15
        rate_mult = 1.0
        volume = 1.0
        try:
            from friday.audio.expression import EXPRESSION_PROFILES

            tuning = EXPRESSION_PROFILES.get(speech_expr)
            if tuning is not None:
                rate_mult = float(tuning.rate_multiplier)
                volume = float(tuning.volume)
        except Exception:
            pass
        pref_delta = SPEECH_SPEED_DELTAS.get(speed_pref, 0.0)
        scaled = base_speed * (1.0 + (rate_mult - 1.0) * state_snap.intensity) + pref_delta
        effective_speed = round(max(0.96, min(1.24, scaled)), 2)
        return ExpressiveDelivery(
            speech_expression=speech_expr,
            base_speed=base_speed,
            effective_speed=effective_speed,
            volume=volume,
            pause_style=_STATE_TO_PAUSE.get(state_snap.state, "standard"),
            supports_acoustic_emotion=False,
        )

    def _transition_state(
        self,
        text: str,
        *,
        style: ResponseStyle,
        emo_ctx: EmotionalContext,
        outcome_status: Optional[str],
        is_security: bool,
        serious: bool,
        humour: str,
        neutral_mode: bool,
    ) -> EmotionalStateSnapshot:
        """Compute bounded, smooth state transition with decay toward CALM."""
        import os

        if neutral_mode or os.getenv("FRIDAY_NEUTRAL_STATE", "").strip().lower() in {"1", "true", "on"}:
            return self.reset_emotional_state("neutral_mode")

        with self._state_lock:
            prev = self._state
            target_state: Optional[SimulatedState] = None
            target_intensity = 0.0
            reason = "baseline"

            # 1. Highest priority: security / serious / urgency -> ALERT or CONCERNED
            if is_security or outcome_status == "security_warning":
                target_state = SimulatedState.ALERT
                target_intensity = 0.75
                reason = "security_alert"
            elif emo_ctx.cue == "urgency" or serious:
                target_state = SimulatedState.ALERT if emo_ctx.cue == "urgency" else SimulatedState.CONCERNED
                target_intensity = 0.65
                reason = "urgency_or_serious"
            # 2. Verified task outcomes
            elif outcome_status in {"failed", "error", "blocked"}:
                target_state = SimulatedState.DISAPPOINTED
                target_intensity = 0.55
                reason = "task_failure"
            elif outcome_status in {"succeeded", "completed", "verified"}:
                target_state = SimulatedState.CHEERFUL
                target_intensity = 0.60
                reason = "verified_success"
            # 3. Expressive user emotional contexts (explicit / inferred only)
            elif emo_ctx.source in {"explicit", "inferred"} and emo_ctx.cue != "neutral":
                if emo_ctx.cue in {"celebration", "excitement", "happiness"}:
                    target_state = SimulatedState.CHEERFUL
                    target_intensity = 0.70 if emo_ctx.cue == "celebration" else 0.55
                    reason = f"context_{emo_ctx.cue}"
                elif emo_ctx.cue in {"frustration", "sadness", "stress", "fatigue", "disappointment"}:
                    target_state = SimulatedState.SUPPORTIVE
                    target_intensity = 0.70 if emo_ctx.source == "explicit" else 0.55
                    reason = f"context_{emo_ctx.cue}"
                elif emo_ctx.cue == "confusion":
                    target_state = SimulatedState.FOCUSED
                    target_intensity = 0.55
                    reason = "context_confusion"
                elif emo_ctx.cue == "uncertainty" and emo_ctx.secondary_cue in {"sad", "frustrated", "stressed", "tired", "angry"}:
                    target_state = SimulatedState.SUPPORTIVE
                    target_intensity = 0.50
                    reason = "mixed_supportive"
            # 4. Technical / exploratory / playful conversational turns
            elif style == ResponseStyle.TECHNICAL:
                target_state = SimulatedState.FOCUSED
                target_intensity = 0.50
                reason = "technical_focus"
            elif _CURIOUS_HINTS_RE.search(text):
                target_state = SimulatedState.CURIOUS
                target_intensity = 0.45
                reason = "exploratory_curiosity"
            elif humour == "light" and style == ResponseStyle.CASUAL and prev.state not in {SimulatedState.SUPPORTIVE, SimulatedState.CONCERNED, SimulatedState.ALERT}:
                target_state = SimulatedState.PLAYFUL
                target_intensity = 0.45
                reason = "light_playful"

            # Anti-whiplash: do not jump from SUPPORTIVE/CONCERNED directly to PLAYFUL/CHEERFUL on ambiguous turns
            if (
                prev.state in {SimulatedState.SUPPORTIVE, SimulatedState.CONCERNED}
                and prev.intensity >= 0.45
                and target_state in {SimulatedState.PLAYFUL, SimulatedState.CHEERFUL}
                and (emo_ctx.is_ambiguous or emo_ctx.confidence < 0.6)
            ):
                target_state = None

            if target_state is not None:
                # Smoothly clamp intensity within [0.0, 0.85]
                bounded = round(max(0.0, min(0.85, target_intensity)), 2)
                self._state = EmotionalStateSnapshot(
                    state=target_state,
                    intensity=bounded,
                    reason=reason,
                    turn_count=0 if target_state != prev.state else prev.turn_count + 1,
                    decayed=False,
                )
                return self._state

            # Unrelated neutral turn (no relevant_context): decay/reset cleanly so stale mood doesn't linger
            if not emo_ctx.relevant_context and prev.state != SimulatedState.CALM:
                next_intensity = round(max(0.0, prev.intensity - 0.35), 2)
                if next_intensity < 0.2:
                    self._state = EmotionalStateSnapshot(
                        state=SimulatedState.CALM,
                        intensity=0.0,
                        reason="decay_toward_calm",
                        turn_count=0,
                        decayed=True,
                    )
                else:
                    self._state = EmotionalStateSnapshot(
                        state=prev.state,
                        intensity=next_intensity,
                        reason="decay_step",
                        turn_count=prev.turn_count + 1,
                        decayed=True,
                    )
                return self._state

            self._state = EmotionalStateSnapshot(
                state=SimulatedState.CALM, intensity=0.0, reason="baseline", turn_count=prev.turn_count + 1, decayed=False,
            )
            return self._state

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
            detect_negative_feedback,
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
        neg_fb = detect_negative_feedback(text, local_context)
        correction_ack = neg_fb is not None or bool(
            re.search(
                r"\b(?:you\s+misunderstood|not\s+what\s+i\s+(?:asked|meant)|you\s+got\s+that\s+wrong|that'?s\s+wrong)\b",
                text,
                re.IGNORECASE,
            )
        )

        turn_overrides = parse_turn_preference_overrides(text)
        if turn_overrides:
            self._pref_store.set_turn_overrides(turn_overrides)
        turn_brief_hint = bool(
            re.search(
                r"\b(?:briefly|in\s+brief|concisely|short\s+answer|tl;?dr)\b",
                text,
                re.IGNORECASE,
            )
        )
        explicit_session_short = bool(
            re.search(
                r"\b(?:keep\s+(?:it|responses?|answers?|replies?)\s+(?:short|brief|concise)|"
                r"be\s+(?:more\s+)?concise|shorter\s+(?:answers?|responses?|replies?))\b",
                text,
                re.IGNORECASE,
            )
        )

        with self._state_lock:
            if StyleFeedback.TALK_NORMALLY in style_fb:
                self._length_pref = "default"
                self._pref_store.delete_preference("response_length", include_persistent=False)
            elif StyleFeedback.KEEP_SHORT in style_fb and "response_length" not in turn_overrides and explicit_session_short:
                self._length_pref = "concise"
                self._pref_store.set_preference("response_length", "concise", scope="session")
            elif StyleFeedback.EXPLAIN_DETAIL in style_fb and "response_length" not in turn_overrides:
                self._length_pref = "detailed"
                self._pref_store.set_preference("response_length", "detailed", scope="session")
            active_length_pref = self._length_pref

        resolved_prefs = self._pref_store.resolve(cfg)
        if turn_overrides:
            self._pref_store.clear_turn_overrides()

        pref_length = resolved_prefs.get("response_length")
        pref_tech_depth = resolved_prefs.get("technical_depth")
        pref_formality = resolved_prefs.get("formality")
        pref_humour = resolved_prefs.get("humour")
        pref_warmth = resolved_prefs.get("warmth")
        pref_honorific = resolved_prefs.get("honorific_frequency")
        pref_speed = resolved_prefs.get("speech_delivery_speed")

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

        # 2. Length adaptation (honors 3-tier preferences + per-turn style)
        if (
            pref_length == "concise"
            or active_length_pref == "concise"
            or turn_brief_hint
            or StyleFeedback.KEEP_SHORT in style_fb
            or style in {
                ResponseStyle.TASK_ACK,
                ResponseStyle.TASK_SUCCESS,
                ResponseStyle.GREETING,
                ResponseStyle.SECURITY_WARNING,
            }
        ):
            length = "concise"
        elif pref_length == "detailed" or active_length_pref == "detailed" or StyleFeedback.EXPLAIN_DETAIL in style_fb or style == ResponseStyle.TECHNICAL:
            length = "detailed"
        else:
            length = "adaptive"

        # 3. Formality & warmth
        if is_security or style == ResponseStyle.SECURITY_WARNING:
            formality = "formal"
        elif pref_formality in {"formal", "casual", "balanced"}:
            formality = pref_formality
        elif prefs.formality == "formal" or style == ResponseStyle.TECHNICAL:
            formality = "formal"
        elif prefs.formality == "casual" or style == ResponseStyle.CASUAL:
            formality = "casual"
        else:
            formality = "balanced"

        if style in {ResponseStyle.SECURITY_WARNING, ResponseStyle.CONCISE_FACTUAL}:
            warmth = "calm"
        elif pref_warmth in {"calm", "warm", "supportive"}:
            warmth = pref_warmth
        elif style in {ResponseStyle.SUPPORTIVE, ResponseStyle.TASK_FAILURE}:
            warmth = "supportive"
        else:
            warmth = "warm" if cfg.friendliness != "neutral" else "calm"

        # 4. Humour gating (never during serious, supportive, failure, security, correction, or stop_joking)
        hum_intent = str(getattr(getattr(hum_assessment, "intent", None), "value", "")).lower()
        if (
            prefs.stop_joking
            or prefs.tone == "serious"
            or pref_humour == "off"
            or serious
            or correction_ack
            or style in {
                ResponseStyle.SECURITY_WARNING,
                ResponseStyle.TASK_FAILURE,
                ResponseStyle.SUPPORTIVE,
                ResponseStyle.TASK_ACK,
            }
            or hum_intent == "suppress"
        ):
            humour = "none"
            humour_mode = "none"
        elif hum_intent in {"playful_tone", "explicit_request"} or pref_humour == "light":
            humour = "light"
            humour_mode = "playful" if hum_intent in {"playful_tone", "explicit_request"} else "light_banter"
        elif (prefs.tone == "playful" or hum_intent == "light_banter") and style == ResponseStyle.CASUAL:
            humour = "light"
            humour_mode = "light_banter"
        else:
            humour = "subtle"
            humour_mode = "subtle_wit"

        # 5. Address policy: Boss/Sir occasionally; Animesh rarely and contextually
        recent_addressed = any(_ADDRESS_IN_TEXT_RE.search(r) for r in recent_replies[-2:])
        recent_animesh = any("animesh" in r.casefold() for r in recent_replies)
        effective_honorific = pref_honorific if pref_honorific != "default" else prefs.honorific
        if effective_honorific == "suppress" or recent_addressed or style in {
            ResponseStyle.SECURITY_WARNING,
            ResponseStyle.TASK_FAILURE,
        }:
            address_mode = "none"
        elif (
            not recent_animesh
            and (style == ResponseStyle.SUPPORTIVE or bool(_MILESTONE_HINTS_RE.search(text)))
        ):
            address_mode = "animesh_rare"
        elif effective_honorific == "reduce":
            address_mode = "none" if recent_replies else "boss_or_sir"
        else:
            address_mode = "boss_or_sir"

        # 6. Anti-repetition flags
        suppress_greeting = any(_GREETING_RE.match(r) for r in recent_replies) or getattr(rep, "has_repetition", False)
        suppress_self_intro = not bool(_IDENTITY_QUERY_RE.search(text))
        suppress_trailing_question = StyleFeedback.STOP_QUESTIONS in style_fb or not text.endswith("?")

        # 7. Simulated emotional state & expressive delivery (bounded, ephemeral)
        state_snap = self._transition_state(
            text,
            style=style,
            emo_ctx=emo_ctx,
            outcome_status=outcome_status,
            is_security=is_security,
            serious=serious,
            humour=humour,
            neutral_mode=bool(prefs.tone == "serious" and cfg.personality_type == "professional"),
        )
        if correction_ack and state_snap.state not in {SimulatedState.ALERT, SimulatedState.CONCERNED}:
            state_snap = EmotionalStateSnapshot(
                state=SimulatedState.FOCUSED,
                intensity=0.45,
                reason="user_correction",
                turn_count=0,
                decayed=False,
            )
            with self._state_lock:
                self._state = state_snap
        speech_expr = (
            _STATE_TO_EXPRESSION[state_snap.state]
            if state_snap.state != SimulatedState.CALM
            else STYLE_TO_EXPRESSION_MAP.get(style, SpeechExpression.GENTLE)
        )
        if style == ResponseStyle.SECURITY_WARNING:
            speech_expr = SpeechExpression.CONCERNED
        delivery = self._compute_delivery(state_snap, speech_expr, speed_pref=pref_speed)

        # 8. Compact prompt guidance (subordinate to safety/truthfulness)
        depth_part = f" technical_depth={pref_tech_depth};" if pref_tech_depth != "default" else ""
        parts = [
            f"Style={style.value}; state={state_snap.state.value}({state_snap.intensity:.2f}); "
            f"length={length};{depth_part} formality={formality}; warmth={warmth}; humour={humour_mode}."
        ]
        if address_mode == "boss_or_sir":
            parts.append("Use an occasional address only when natural, never on every turn.")
        elif address_mode == "animesh_rare":
            parts.append("You may use the owner's first name once here if natural; otherwise keep it spare.")
        else:
            parts.append("Omit personal forms of address on this turn.")

        if length == "concise":
            parts.append("Keep the reply concise (1 to 2 short sentences; no preamble or filler).")
        if suppress_greeting:
            parts.append("Skip greetings; continue directly.")
        if suppress_self_intro:
            parts.append("Do not re-introduce yourself.")
        if correction_ack:
            parts.append("Acknowledge the misunderstanding directly without defensiveness or over-apologizing, and correct course.")
        if suppress_trailing_question:
            parts.append("Do not tack on unnecessary trailing questions.")
        parts.append(
            "Speak naturally in crisp, speech-friendly prose—avoid bulleted walls, parentheticals, "
            "flattery, generic chatbot openers, excessive enthusiasm, unnecessary emojis, "
            "robotic acknowledgements, guilt-inducing phrasing, and claims of genuine emotion or consciousness; "
            "never assume the owner's feelings or encourage emotional dependency."
        )

        effective_lang = (language or "en").strip().lower() or "en"
        decision = PersonalityDecision(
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
            emotional_state=state_snap,
            delivery=delivery,
            humour_mode=humour_mode,
            correction_ack=correction_ack,
            suppress_trailing_question=suppress_trailing_question,
        )
        with self._state_lock:
            self._last_decision = decision
        return decision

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
            if decision is None or decision.suppress_trailing_question:
                without_filler = _TRAILING_FILLER_RE.sub("", cleaned).strip()
                if without_filler:
                    cleaned = without_filler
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
        emitted_any = False
        for chunk in chunks:
            if not chunk:
                continue
            buffer += chunk
            # Only hold buffer if it matches or is a short prefix of a robotic/emotion-claim phrase
            if not emitted_any:
                stripped_lower = buffer.lstrip().lower()
                is_short_partial = len(stripped_lower) < 24 and any(
                    w.startswith(stripped_lower) for w in _PARTIAL_PREFIX_WORDS
                )
                if _CANDIDATE_PREFIX_RE.match(buffer) or is_short_partial:
                    if len(buffer) < 120 and not boundary_re.search(buffer):
                        continue
            if not buffer.strip():
                # Preserve whitespace-only chunks (e.g. " " between "Alan" and "Turing"
                # or "the" and "1950s") instead of letting finalize_response strip them.
                if emitted_any or not _CANDIDATE_PREFIX_RE.match(buffer):
                    yield buffer
                    buffer = ""
                continue
            leading_ws = buffer[:len(buffer) - len(buffer.lstrip())]
            trailing_ws = buffer[len(buffer.rstrip()):]
            polished = self.finalize_response(buffer, suppress_honorific=suppress_honorific)
            if suppress_honorific:
                polished = suppress_honorifics(polished)
            if polished:
                if leading_ws and not polished[0].isspace():
                    polished = leading_ws + polished
                if trailing_ws and not polished[-1].isspace():
                    polished = polished + trailing_ws
                emitted_any = True
                yield polished
            buffer = ""
        if buffer:
            if not buffer.strip():
                yield buffer
            else:
                leading_ws = buffer[:len(buffer) - len(buffer.lstrip())]
                trailing_ws = buffer[len(buffer.rstrip()):]
                polished = self.finalize_response(buffer, suppress_honorific=suppress_honorific)
                if suppress_honorific:
                    polished = suppress_honorifics(polished)
                if polished:
                    if leading_ws and not polished[0].isspace():
                        polished = leading_ws + polished
                    if trailing_ws and not polished[-1].isspace():
                        polished = polished + trailing_ws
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
