"""Typed reasoning contracts for the FRIDAY cognitive core (Phase 1.3).

The :class:`ReasoningResult` is the bounded output of the reasoning layer. It is
side-effect free: it *describes* a verified answer (or a truthful limitation) and
never executes tools or authorizes actions. The cognitive core turns an accepted
result into exactly one :class:`~friday.cognition.contracts.TurnOutcome`.

Lifecycle (bounded): interpret request -> identify problem -> select strategy ->
evaluate evidence -> verify result -> respond. Internal traces are not exposed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from fractions import Fraction
from typing import Optional


class ProblemCategory(str, Enum):
    ARITHMETIC = "arithmetic"
    UNIT_CONVERSION = "unit_conversion"
    WORD_PROBLEM = "word_problem"
    LOGICAL = "logical"
    ANALYTICAL = "analytical"
    TEMPORAL = "temporal"
    DECISION = "decision"
    INSUFFICIENT = "insufficient"


class Strategy(str, Enum):
    DETERMINISTIC = "deterministic"   # safe calculator / unit tables / calendar
    MODEL = "model"                   # bounded model reasoning (open-ended)
    CLARIFY = "clarify"               # materially underspecified
    LIMITATION = "limitation"         # no reliable answer available


class ResultQuality(str, Enum):
    EXACT = "exact"
    ROUNDED = "rounded"
    ESTIMATE = "estimate"
    AMBIGUOUS = "ambiguous"
    INVALID = "invalid"
    UNSUPPORTED = "unsupported"
    EXTERNAL_EVIDENCE = "external_evidence"


@dataclass(frozen=True, slots=True)
class CalculationContext:
    value: Fraction
    original: Fraction | None
    expires_at: float
    unit: str = ''
    mode: str | None = None
    expression: str | None = field(default=None, repr=False)


@dataclass(frozen=True)
class KnownFact:
    """A fact used in reasoning, with its source."""

    text: str
    source: str  # user | system | tool | derived


@dataclass
class ReasoningResult:
    """Bounded reasoning outcome (never executed, never authorizing)."""

    category: ProblemCategory
    strategy: Strategy
    answer: Optional[str] = None
    verified: bool = False
    facts: list[KnownFact] = field(default_factory=list)
    assumptions: list[str] = field(default_factory=list)
    constraints: list[str] = field(default_factory=list)
    candidates: list[str] = field(default_factory=list)
    uncertainty: Optional[str] = None
    steps: list[str] = field(default_factory=list)
    quality: ResultQuality | None = None
    value: Fraction | None = None
    original: Fraction | None = None
    unit: str = ''
    context_deadline: float | None = None
    expression: str | None = field(default=None, repr=False)
    provenance: str = "deterministic"  # deterministic | model

    @property
    def is_answerable(self) -> bool:
        return self.answer is not None and self.verified
