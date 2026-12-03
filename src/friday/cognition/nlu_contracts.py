"""Typed NLU interpretation contracts for the FRIDAY cognitive core (Phase 1.2).

The :class:`Interpretation` is the single semantic layer between raw user input
and the authoritative cognitive decision. It is intentionally side-effect free:
it *describes* what the user asked for and how confident that reading is, but it
never executes anything and never authorizes an action. The cognitive core turns
an accepted interpretation into exactly one :class:`~friday.cognition.contracts.TurnOutcome`.

Design rules (enforced by callers, documented here):
  * Deterministic parsing produces high-confidence structured interpretations.
  * Bounded semantic interpretation (regex/lexicon heuristics) is used only when
    deterministic parsing is inconclusive; it never invents entities.
  * The original input is always preserved alongside the normalized input.
  * Uncertainty is carried explicitly (``confidence`` + ``ambiguous`` +
    ``clarification``) and the core must never turn an uncertain reading into a
    sensitive action.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class IntentCategory(str, Enum):
    """Top-level request category assigned by the NLU layer."""

    ORDINARY_CONVERSATION = "ordinary_conversation"
    EDUCATIONAL_FACTUAL = "educational_factual"
    SYSTEM_INFORMATION = "system_information"
    EXPLICIT_ACTION = "explicit_action"
    INDIRECT_ACTION = "indirect_action"
    MEMORY_OPERATION = "memory_operation"
    MATHEMATICAL = "mathematical"
    HYPOTHETICAL = "hypothetical"
    NEGATED_INSTRUCTION = "negated_instruction"
    QUOTED_INSTRUCTION = "quoted_instruction"
    UNSUPPORTED_CAPABILITY = "unsupported_capability"
    AMBIGUOUS = "ambiguous"
    SESSION_CONTROL = "session_control"


class EntityType(str, Enum):
    """Extracted entity kinds. Only these types are ever produced."""

    APPLICATION = "application"
    SYSTEM_RESOURCE = "system_resource"      # ram / available_ram / cpu / disk / battery / processor
    NUMERIC_VALUE = "numeric_value"
    UNIT = "unit"
    DATE = "date"
    DURATION = "duration"
    PERSONAL_FACT = "personal_fact"
    ACTION_TARGET = "action_target"
    CALCULATION = "calculation"


@dataclass(frozen=True)
class Entity:
    """A single extracted entity with its span provenance."""

    type: EntityType
    value: str
    raw: str
    start: int
    end: int


@dataclass(frozen=True)
class CompoundSegment:
    """One operation inside a compound utterance, in original order."""

    index: int
    text: str
    category: IntentCategory
    start: int
    end: int


@dataclass
class Interpretation:
    """Semantic reading of one user turn (never executed, never authorizing)."""

    original: str
    normalized: str
    category: IntentCategory
    entities: list[Entity] = field(default_factory=list)
    requested_operation: Optional[str] = None
    is_negated: bool = False
    is_hypothetical: bool = False
    is_quoted: bool = False
    segments: list[CompoundSegment] = field(default_factory=list)
    ambiguous: bool = False
    clarification: Optional[str] = None
    provenance: str = "deterministic"      # deterministic | semantic
    confidence: float = 0.0                 # 0.0 .. 1.0

    @property
    def is_compound(self) -> bool:
        return len(self.segments) > 1

    @property
    def is_sensitive_shape(self) -> bool:
        """True when the *shape* of the request must never be auto-executed.

        Negated, hypothetical, quoted and ambiguous readings are all unsafe to
        execute directly; the core must treat them as discussion/clarification.
        """

        return self.is_negated or self.is_hypothetical or self.is_quoted or self.ambiguous
