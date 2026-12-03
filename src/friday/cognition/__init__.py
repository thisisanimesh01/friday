"""FRIDAY Unified Cognitive Core (Phase 1.1).

Authoritative cognitive pipeline shared by text and voice. See
:mod:`friday.cognition.core` and :mod:`friday.cognition.contracts`.
"""

from friday.cognition.contracts import (
    AuthorizationResult,
    ExecutionResult,
    Modality,
    ModelRequest,
    ProposedAction,
    SessionContext,
    TurnEffects,
    TurnKind,
    TurnOutcome,
    UserInput,
)
from friday.cognition.core import CognitiveCore, get_core
from friday.cognition.nlu import NaturalLanguageInterpreter, get_interpreter
from friday.cognition.nlu_contracts import (
    CompoundSegment,
    Entity,
    EntityType,
    IntentCategory,
    Interpretation,
)
from friday.cognition.reasoning import Reasoner, get_reasoner
from friday.cognition.reasoning_contracts import (
    KnownFact,
    ProblemCategory,
    ReasoningResult,
    Strategy,
)

__all__ = [
    "AuthorizationResult",
    "CognitiveCore",
    "CompoundSegment",
    "Entity",
    "EntityType",
    "ExecutionResult",
    "IntentCategory",
    "Interpretation",
    "KnownFact",
    "Modality",
    "ModelRequest",
    "NaturalLanguageInterpreter",
    "ProblemCategory",
    "ProposedAction",
    "Reasoner",
    "ReasoningResult",
    "SessionContext",
    "Strategy",
    "TurnEffects",
    "TurnKind",
    "TurnOutcome",
    "UserInput",
    "get_core",
    "get_interpreter",
    "get_reasoner",
]
