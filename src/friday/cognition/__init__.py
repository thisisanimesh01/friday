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

__all__ = [
    "AuthorizationResult",
    "CognitiveCore",
    "ExecutionResult",
    "Modality",
    "ModelRequest",
    "ProposedAction",
    "SessionContext",
    "TurnEffects",
    "TurnKind",
    "TurnOutcome",
    "UserInput",
    "get_core",
]
