"""FRIDAY conversation helpers (Phase 2.2 expression; 2.3 emotional cues; 2.4 humour)."""

from friday.conversation.emotional_cues import (
    CueSource,
    EmotionalCue,
    EmotionalSignal,
    emotional_guidance,
    interpret_emotional_cue,
)
from friday.conversation.expression import (
    StyleFeedback,
    TurnType,
    classify_turn,
    detect_style_feedback,
    expression_guidance,
    fix_honorific_expressions,
    scan_feedback,
)
from friday.conversation.humour import (
    HumourAssessment,
    HumourIntent,
    HumourMode,
    assess_humour,
    honorific_guidance,
    humour_guidance,
    spontaneity_guidance,
)
from friday.conversation.truthfulness import (
    TRUTHFULNESS_GUIDANCE,
    contains_unsupported_human_experience,
    correct_unsupported_claims,
)

__all__ = [
    "CueSource",
    "EmotionalCue",
    "EmotionalSignal",
    "TRUTHFULNESS_GUIDANCE",
    "HumourAssessment",
    "HumourIntent",
    "HumourMode",
    "StyleFeedback",
    "TurnType",
    "assess_humour",
    "classify_turn",
    "contains_unsupported_human_experience",
    "correct_unsupported_claims",
    "detect_style_feedback",
    "emotional_guidance",
    "expression_guidance",
    "fix_honorific_expressions",
    "honorific_guidance",
    "humour_guidance",
    "interpret_emotional_cue",
    "scan_feedback",
    "spontaneity_guidance",
]