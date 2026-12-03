"""Phase 1.3 reasoning tests: deterministic math, unit conversion, word problems,
logic, and that ordinary conversation keeps a single model call."""

from friday.cognition import SessionContext, TurnKind, get_core, get_reasoner
from friday.cognition.reasoning_contracts import ProblemCategory, Strategy


def _core(text):
    return get_core().process_turn(text, SessionContext())


def _reason(text):
    return get_reasoner().reason(text)


def test_percentage():
    r = _reason("What is 15% of 200?")
    assert r.strategy == Strategy.DETERMINISTIC and r.verified
    assert "30" in r.answer


def test_power_word():
    r = _reason("What is 2 to the power of 10?")
    assert "1024" in r.answer


def test_sqrt():
    r = _reason("What is the square root of 144?")
    assert "12" in r.answer


def test_factorial():
    r = _reason("What is 5 factorial?")
    assert "120" in r.answer


def test_ratio():
    r = _reason("What is the ratio of 3 to 12?")
    assert "1:4" in r.answer


def test_unit_conversion():
    r = _reason("Convert 10 kilometers to miles.")
    assert r.category == ProblemCategory.UNIT_CONVERSION
    assert "miles" in r.answer


def test_speed_word_problem():
    r = _reason("A train travels 60 km in 1.5 hours. What is its speed?")
    assert r.category == ProblemCategory.WORD_PROBLEM
    assert "m/s" in r.answer


def test_division_by_zero():
    out = _core("What is 100 divided by 0?")
    assert out.kind == TurnKind.RESPOND
    assert "zero" in out.response.casefold() or "undefined" in out.response.casefold()


def test_logic_no_entailment():
    r = _reason("If all roses are flowers and some flowers fade quickly, do all roses fade quickly?")
    assert r.category == ProblemCategory.LOGICAL
    assert "No" in r.answer


def test_logic_entailment():
    r = _reason("All dogs are mammals. All mammals are animals. Therefore all dogs are animals?")
    assert "Yes" in r.answer


def test_ordinary_conversation_single_model_call():
    out = _core("Hello there friend")
    assert out.kind == TurnKind.MODEL
    assert out.model_request is not None


def test_math_uses_deterministic_not_model():
    out = _core("What is 2+2?")
    assert out.kind == TurnKind.RESPOND
    assert "4" in out.response
    assert out.model_request is None


def test_reasoner_is_stateless_reused():
    assert get_reasoner() is get_reasoner()
