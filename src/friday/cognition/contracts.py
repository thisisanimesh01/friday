"""Typed internal contracts for the FRIDAY Unified Cognitive Core (Phase 1.1).

These dataclasses are the authoritative internal vocabulary shared by the text
and voice entry points. They are intentionally small, typed, and side-effect
free so specialized components (routing, memory, tools, model, audio) can
coordinate without duplicating each other's responsibilities.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import TYPE_CHECKING, Any, Optional

if TYPE_CHECKING:
    from friday.cognition.reasoning_contracts import CalculationContext
    from friday.cognition.verification import Verification
    from friday.macos.desktop_context import DesktopSession
    from friday.network.lookup import Report


class Modality(str, Enum):
    """How the user's turn was captured."""

    TEXT = "text"
    VOICE = "voice"


class TurnKind(str, Enum):
    """The authoritative decision for a single turn."""

    RESPOND = "respond"   # deterministic response text is ready to display
    MODEL = "model"       # ordinary conversation -> one model invocation
    EXIT = "exit"         # terminate the session cleanly


class ModelStrategy(str, Enum):
    """The model execution strategy selected by the model_selector."""

    DETERMINISTIC = "deterministic"
    LOCAL_OLLAMA = "local_ollama"
    CLOUD = "cloud"
    LIMITATION = "limitation"


@dataclass
class UserInput:
    """A single user turn plus how it was captured."""

    text: str
    modality: Modality = Modality.TEXT


@dataclass
class SessionContext:
    """Bounded per-session state the core reads and updates consistently."""

    conversation_history: list[tuple[str, str]] = field(default_factory=list)
    pending_action: Optional[dict] = None
    last_input: Optional[str] = None
    mode: str = "hybrid"
    mic_active: bool = False
    voice_active: bool = False
    input_source: str = "text"
    desktop_session: Optional["DesktopSession"] = field(default=None, repr=False)
    previous_verification: Verification | None = field(default=None, repr=False)
    calculation: CalculationContext | None = field(default=None, repr=False)
    user_initiated: bool = field(default=False, repr=False)
    session_key: str = ""
    ocr_state: Any = field(default=None, repr=False)
    document_reference: tuple[str, str, float, tuple] | None = field(default=None, repr=False)
    last_action: Optional[dict[str, Any]] = field(default=None, repr=False)


@dataclass
class ModelRequest:
    """A single, consistent model invocation request."""

    prompt: str
    local_context: str = ""
    # Bounded language interpretation for this turn (H.2). ``None`` means the
    # entry point should apply the session default (English-only unless the
    # multilingual mode is explicitly enabled).
    language: Optional["object"] = None
    # Model execution strategy selected by the unified model_selector (Phase 1.4).
    strategy: Optional[ModelStrategy] = None


@dataclass
class ProposedAction:
    """A tool action that has been *proposed* but not necessarily executed."""

    name: str
    args: dict[str, Any] = field(default_factory=dict)
    requires_confirmation: bool = False


@dataclass
class AuthorizationResult:
    """Independent, fail-closed authorization outcome (never LLM-controlled)."""

    authorized: bool
    reason: str = ""


@dataclass
class ExecutionResult:
    """A verified execution outcome; ``verified`` means a real result was observed."""

    ok: bool
    output: str
    verified: bool = False


@dataclass
class TurnEffects:
    """State changes the core requests the entry point to apply."""

    voice_active: Optional[bool] = None
    mic_active: Optional[bool] = None
    set_mode: Optional[str] = None
    clear_history: bool = False
    set_pending: Optional[dict] = None
    clear_pending: bool = False
    last_input: Optional[str] = None
    clear_last_input: bool = False
    speak: bool = False
    local_only: bool = False
    public_speech: str | None = None
    retain_response: bool = True
    calculation: CalculationContext | None = field(default=None, repr=False)


@dataclass
class TurnOutcome:
    """The authoritative result of one cognitive turn."""

    kind: TurnKind
    response: Optional[str] = None
    model_request: Optional[ModelRequest] = None
    effects: TurnEffects = field(default_factory=TurnEffects)
    record: bool = False
    terminate: bool = False
    timing_ms: float = 0.0
    verification: Verification | None = None
    retrieval: Report | None = field(default=None, repr=False)
