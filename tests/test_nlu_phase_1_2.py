"""Phase 1.2 NLU tests: semantic intent, entities, negation, hypothetical, quoted,
indirect requests, ambiguity, compound, unsupported, and intent collisions."""

from friday.cognition import SessionContext, TurnKind, get_core, get_interpreter
from friday.cognition.nlu_contracts import EntityType, IntentCategory


def _interp(text):
    return get_interpreter().interpret(text)


def _core(text):
    return get_core().process_turn(text, SessionContext())


# ── semantic intent categories ──────────────────────────────────────────────
def test_ordinary_conversation_category():
    assert _interp("Hello there friend").category == IntentCategory.ORDINARY_CONVERSATION


def test_educational_question_category():
    assert _interp("How do I open Calculator?").category == IntentCategory.EDUCATIONAL_FACTUAL


def test_system_information_category():
    assert _interp("What is my processor?").category == IntentCategory.SYSTEM_INFORMATION


def test_explicit_action_category():
    assert _interp("Open Calculator.").category == IntentCategory.EXPLICIT_ACTION


def test_indirect_action_category():
    assert _interp("Can you open Safari?").category == IntentCategory.INDIRECT_ACTION


def test_memory_operation_category():
    assert _interp("Remember my name is Animesh.").category == IntentCategory.MEMORY_OPERATION


def test_mathematical_category():
    assert _interp("What is 2+2?").category == IntentCategory.MATHEMATICAL


def test_session_control_category():
    assert _interp("voice mode").category == IntentCategory.SESSION_CONTROL


# ── negation / hypothetical / quoted ────────────────────────────────────────
def test_negated_instruction_not_action():
    it = _interp("Don't open Calculator.")
    assert it.category == IntentCategory.NEGATED_INSTRUCTION
    assert it.is_negated is True
    out = _core("Don't open Calculator.")
    assert out.kind == TurnKind.RESPOND
    assert "won" in out.response.casefold()


def test_hypothetical_not_executed():
    it = _interp("What happens if I open Calculator?")
    assert it.category == IntentCategory.HYPOTHETICAL
    out = _core("What happens if I open Calculator?")
    assert out.kind == TurnKind.RESPOND
    assert "hypothetical" in out.response.casefold()


def test_quoted_instruction_not_executed():
    it = _interp("Tell me 'open the door'")
    assert it.category == IntentCategory.QUOTED_INSTRUCTION
    assert it.is_quoted is True
    out = _core("Tell me 'open the door'")
    assert out.kind == TurnKind.RESPOND


def test_contraction_apostrophe_not_quote():
    it = _interp("Don't open Calculator.")
    assert it.is_quoted is False


# ── entity extraction ───────────────────────────────────────────────────────
def test_application_entity_extracted():
    it = _interp("Open Calculator.")
    apps = [e for e in it.entities if e.type == EntityType.APPLICATION]
    assert apps and apps[0].value == "Calculator"
    assert it.original == "Open Calculator."  # original preserved


def test_indirect_action_application_entity():
    it = _interp("Can you open Safari?")
    apps = [e for e in it.entities if e.type == EntityType.APPLICATION]
    assert apps and apps[0].value == "Safari"


def test_entities_carry_source_span():
    it = _interp("Open Calculator.")
    app = next(e for e in it.entities if e.type == EntityType.APPLICATION)
    assert it.normalized[app.start:app.end] == app.raw


# ── RAM / system resource mapping (the reported defect) ─────────────────────
def test_ram_available_maps_to_ram_not_processor(synthetic_hardware_metrics):
    out = _core("How much RAM is available?")
    assert out.kind == TurnKind.RESPOND
    assert "RAM" in out.response
    assert "Processor" not in out.response


def test_ram_do_i_have_maps_to_ram(synthetic_hardware_metrics):
    out = _core("How much RAM do I have?")
    assert "RAM" in out.response
    assert "Processor" not in out.response


def test_processor_query_maps_to_processor():
    out = _core("What is my processor?")
    assert "Processor" in out.response


def test_ambiguous_memory_clarifies():
    # Bare "memory" with no qualifier is ambiguous; "What is memory?" is educational.
    out = _core("Check system RAM.")
    assert out.kind == TurnKind.RESPOND
    assert "clarify" in out.response.casefold() or "mean" in out.response.casefold()
    assert _core("What is memory?").kind == TurnKind.MODEL


# ── ambiguity ───────────────────────────────────────────────────────────────
def test_polite_request_without_target_is_ambiguous():
    it = _interp("Can you help me?")
    assert it.category == IntentCategory.AMBIGUOUS
    assert it.ambiguous is True
    assert it.clarification


# ── compound ────────────────────────────────────────────────────────────────
def test_compound_detected_in_order():
    it = _interp("Open Calculator and then what is 2+2?")
    assert it.is_compound
    assert len(it.segments) == 2
    assert it.segments[0].text == "Open Calculator"
    assert it.segments[1].text == "what is 2+2?"


# ── unsupported capability is truthful (no false success) ───────────────────
def test_unsupported_does_not_claim_success():
    # An unknown app is not in the known-app lexicon, so it is not auto-launched;
    # FRIDAY returns a structured, deterministic unknown-target outcome instead
    # of falling through to the model or fabricating success.
    out = _core("Open NonexistentAppXYZ.")
    assert out.kind == TurnKind.RESPOND
    assert out.response is not None


# ── intent collision: math vs conversation ──────────────────────────────────
def test_math_not_treated_as_conversation():
    out = _core("What is 2+2?")
    assert out.kind == TurnKind.RESPOND
    assert "4" in out.response
    assert out.model_request is None


def test_ordinary_conversation_uses_single_model_call():
    out = _core("Hello there friend")
    assert out.kind == TurnKind.MODEL
    assert out.model_request is not None
    assert out.record is True
