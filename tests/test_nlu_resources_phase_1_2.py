"""Phase 1.2 acceptance regression: precise system-resource mapping.

Verifies installed vs available vs used RAM, utilization, processor, and that
"What is RAM?" routes to educational conversation (not clarification).
"""

from friday.cognition import SessionContext, TurnKind, get_core, get_interpreter
from friday.cognition.nlu_contracts import IntentCategory


def _core(text):
    return get_core().process_turn(text, SessionContext())


def _interp(text):
    return get_interpreter().interpret(text)


def test_available_ram_reports_available_not_installed(synthetic_hardware_metrics):
    out = _core("How much RAM is available?")
    assert out.kind == TurnKind.RESPOND
    assert "Available RAM" in out.response
    assert "Total installed" not in out.response
    assert "Processor" not in out.response


def test_how_much_ram_do_i_have_reports_installed(synthetic_hardware_metrics):
    out = _core("How much RAM do I have?")
    assert "Total installed RAM" in out.response
    assert "Processor" not in out.response


def test_total_ram_reports_installed(synthetic_hardware_metrics):
    out = _core("Show total RAM.")
    assert "Total installed RAM" in out.response


def test_memory_usage_reports_used_and_available(synthetic_hardware_metrics):
    out = _core("Check memory usage.")
    assert "Current memory usage" in out.response
    assert "used" in out.response
    assert "available" in out.response


def test_processor_query_reports_processor():
    out = _core("What is my processor?")
    assert "Processor" in out.response


def test_what_is_ram_is_educational_not_clarification():
    it = _interp("What is RAM?")
    assert it.category == IntentCategory.EDUCATIONAL_FACTUAL
    out = _core("What is RAM?")
    # Educational questions route to the model, never a clarification.
    assert out.kind == TurnKind.MODEL
    assert out.response is None


def test_what_is_memory_is_educational():
    it = _interp("What is memory?")
    assert it.category == IntentCategory.EDUCATIONAL_FACTUAL


def test_available_ram_pattern_does_not_match_installed():
    # "RAM is available" must map to available_ram, not ram_total.
    assert _interp("How much RAM is available?").requested_operation == "available_ram"
    assert _interp("How much RAM do I have?").requested_operation == "ram_total"
