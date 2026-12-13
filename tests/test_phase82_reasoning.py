"""Held-out deterministic cases through the shared production turn and CLI."""

import os
import subprocess
import sys
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from friday.audio.speech_pipeline import MultilingualSpeechPipeline
from friday.audio.stt import TranscriptionResult
from friday.cognition.contracts import SessionContext, TurnKind
from friday.cognition.core import CognitiveCore
from friday.cognition.reasoning_contracts import CalculationContext, ResultQuality
from friday.cognition.verification import EvidenceState, Requirement
from friday.macos.registry import default_registry
from friday.plugins.framework import SafeCalculator


@pytest.mark.parametrize(("prompt", "answer", "quality"), [
    ("Calculate (6 + 4) * 2^3", "80", "exact"),
    ("Calculate twenty-three multiplied by seventeen.", "391", "exact"),
    ("What is -0.1 + 0.3?", "0.2", "exact"),
    ("Calculate 7 / 12 + 1 / 6", "0.75", "exact"),
    ("Calculate 1 / 3", "1/3", "exact"),
    ("Square root of 2", "Approximately 1.414", "rounded"),
    ("8500 ka 15 percent kitna hai?", "1275", "exact"),
    ("५००० में १८% जोड़ दो।", "5900", "exact"),
    ("Percentage change from 80 to 100", "25%", "exact"),
    ("15% discount on 240", "204", "exact"),
    ("118 including 18% tax", "100", "exact"),
    ("Compare 2/3 and 0.65", "2/3 is greater", "exact"),
    ("Median of -3, 8, 9, 12", "8.5", "exact"),
    ("Mean of 1/3, 2/3, 1", "2/3", "exact"),
    ("Maximum of -1, -5, -2", "-1", "exact"),
    ("Minimum of 2, 7, -4", "-4", "exact"),
    ("72 Fahrenheit ko Celsius mein convert karo.", "200/9", "exact"),
    ("Convert -40 Celsius to Fahrenheit", "-40 Fahrenheit", "exact"),
    ("Convert 1 GiB to MB", "1073.741824 MB", "exact"),
    ("Convert 1 GB to MB", "1000 MB", "exact"),
    ("Convert 300 cm to m", "3 m", "exact"),
    ("Convert 500 g to kg", "0.5 kg", "exact"),
    ("Convert 1 m² to cm2", "10000 cm2", "exact"),
    ("Convert 2 liters to ml", "2000 ml", "exact"),
    ("Convert 2 hours to minutes", "120 minutes", "exact"),
    ("Convert 2 months to days", "About 60 days", "estimate"),
    ("Convert 2 years to months", "24 months", "exact"),
    ("Mean of 1,234", "omit digit grouping", "ambiguous"),
    ("Is 2024 a leap year?", "is a leap year", "exact"),
    ("Convert 2 USD to EUR", "current exchange rate", "external_evidence"),
    ("Convert 2 meters to kilograms", "different quantities", "unsupported"),
    ("Days between 2024-02-28 and 2024-03-01", "2 days", "exact"),
    ("Age from 2000-06-15 as of 2024-06-14", "23 completed years", "exact"),
    ("Add 1 month to 2024-01-31", "2024-02-29", "exact"),
    ("Subtract 1 day from 2024-03-01", "2024-02-29", "exact"),
    ("Time difference between 09:15 and 14:45", "5 hours and 30 minutes", "exact"),
    ("Convert 3 PM PST to IST", "IANA time zones", "ambiguous"),
    ("Convert 2024-03-10 10:00 UTC to Asia/Kolkata", "15:30 +0530", "exact"),
    ("Convert 2024-11-03 01:30 America/New_York to UTC", "occurs twice", "ambiguous"),
    ("Convert 2024-03-10 02:30 America/New_York to UTC", "does not occur", "invalid"),
    ("Days between 03/04/2024 and 04/05/2024", "YYYY-MM-DD", "ambiguous"),
    ("Add 1 day to 2023-02-29", "invalid", "invalid"),
    ("Calculate 5 / 0", "Division by zero", "invalid"),
    ("Calculate 2 +", "couldn’t calculate", "invalid"),
    ("Calculate infinity", "complete numerical expression", "invalid"),
    ("Calculate 2 ^ 999999", "couldn’t calculate", "invalid"),
    ("Calculate 3 + 4; open Calculator", "complete numerical expression", "invalid"),
])
def test_held_out_reasoning_in_production_turn(prompt, answer, quality, monkeypatch):
    dispatch = Mock(side_effect=AssertionError("Numerical question reached the action registry"))
    monkeypatch.setattr(default_registry, "execute", dispatch)
    outcome = CognitiveCore().process_turn(prompt, SessionContext())
    assert outcome.kind == TurnKind.RESPOND
    assert outcome.model_request is None
    assert answer.casefold() in outcome.response.casefold()
    assert outcome.verification.quality == ResultQuality(quality)
    if quality in {"exact", "rounded"}:
        assert outcome.verification.state == EvidenceState.DETERMINISTIC
    else:
        assert outcome.verification.state != EvidenceState.DETERMINISTIC
    dispatch.assert_not_called()


def test_verified_number_chain_and_no_conversation_history_reuse(monkeypatch):
    core = CognitiveCore()
    session = SessionContext()
    provider = Mock(return_value=iter(("Fixture chat answer.",)))
    monkeypatch.setattr("friday.brain.ask_friday_stream", provider)
    monkeypatch.setattr("friday.model_residency.get_residency_manager",
                        lambda: SimpleNamespace(resident_model=None))
    stt = Mock()
    pipeline = MultilingualSpeechPipeline(core=core, stt_engine=stt, tts=SimpleNamespace(synthesize=lambda *_: None))

    def speak(text):
        stt.transcribe_pcm16.return_value = TranscriptionResult(text, "en", 1.0, confidence=0.98)
        return pipeline.process(bytes(3200), session=session)

    assert speak("What is 15% of 8500?").response_text == "15 * 8500 / 100 = 1275"
    assert speak("Subtract that from the original amount.").response_text == "7225"
    assert speak("पिछले जवाब को दो से भाग करो।").response_text == "3612.5"
    assert session.conversation_history == []
    assert speak("Let's talk about hiking.").model_calls == 1
    assert "Which number" in speak("Divide the result by five.").response_text
    provider.assert_called_once()


def test_expired_or_fabricated_values_cannot_ground_calculation():
    session = SessionContext(conversation_history=[("Tell me a story.", "There were 999999 apples.")],
                             calculation=CalculationContext(Fraction(42), None, 0.0))
    outcome = CognitiveCore().process_turn("Subtract 2 from that.", session)
    assert outcome.verification.quality == ResultQuality.AMBIGUOUS
    assert outcome.effects.calculation is None
    assert "999999" not in outcome.response


def test_private_result_has_no_speech_or_history():
    outcome = CognitiveCore().process_turn("Calculate 19 * 17", SessionContext(mode="private"))
    assert outcome.response == "19 * 17 = 323"
    assert not outcome.effects.retain_response and outcome.effects.local_only
    assert outcome.effects.public_speech is None


@pytest.mark.parametrize("expression", ["1e309", "True + 1", "(-4)**0.5", "10**-1000000", "__import__(1)"])
def test_shared_calculator_rejects_unsafe_numbers_and_nodes(expression):
    with pytest.raises((ValueError, ArithmeticError)):
        SafeCalculator.evaluate(expression)


def test_currency_policy_requires_external_evidence():
    outcome = CognitiveCore().process_turn("Exchange rate from USD to INR", SessionContext())
    assert outcome.verification.requirement == Requirement.CURRENT_EVIDENCE
    assert outcome.model_request is None


def test_real_cli_keeps_calculation_state_between_turns(tmp_path):
    root = Path(__file__).resolve().parents[1]
    completed = subprocess.run(
        [sys.executable, str(root / "main.py"), "--mode", "offline", "--no-memory"],
        input="What is 15% of 8500?\nSubtract that from the original amount.\nExit\n",
        text=True, capture_output=True, timeout=25, cwd=root,
        env={**os.environ, "HOME": str(tmp_path), "PYTHON_DOTENV_DISABLED": "1"},
    )
    assert completed.returncode == 0, completed.stderr
    assert "1275" in completed.stdout and "7225" in completed.stdout


@pytest.mark.parametrize(("prompt", "expected"), [
    ("Calculate 379 times 821.", str(379 * 821)),
    ("What is 18 percent of 45000?", "8100"),
    ("2500 ka 18 percent kitna hai?", "450"),
    ("125 को 8 से गुणा करो।", "1000"),
    ("Convert five kilometres into metres.", "5000 metres"),
    ("तीन घंटे में कितने मिनट होते हैं?", "180 मिनट"),
    ("सात दिन में कितने घंटे होते हैं?", "168 घंटे"),
    ("१२ को चार से भाग करो।", "3"),
    ("Convert -1.5 hours to minutes", "-90 minutes"),
    ("Convert 3 feet to inches", "36 inches"),
    ("Days between 2024-12-31 and 2025-01-01 inclusive", "2 days"),
    ("Days between 2024-12-31 and 2025-01-01 exclusive", "1 day"),
    ("Show steps for 2 + 3 * 4", "3 * 4 = 12 → 2 + 3 * 4 = 14"),
])
def test_multilingual_and_boundary_cases(prompt, expected):
    outcome = CognitiveCore().process_turn(prompt, SessionContext())
    assert outcome.model_request is None
    assert expected in outcome.response
    assert outcome.verification.state == EvidenceState.DETERMINISTIC


def test_local_clock_and_verified_context():
    from datetime import datetime

    core = CognitiveCore(clock=lambda: datetime.fromisoformat("2024-12-31T23:55:00-08:00"))
    session = SessionContext()

    def turn(prompt):
        outcome = core.process_turn(prompt, session)
        assert outcome.model_request is None
        session.calculation = outcome.effects.calculation
        return outcome.response

    assert "1 day" in turn("Days until 2025-01-01")
    assert "400" in turn("Calculate 25 times 16")
    assert turn("Now add 20 to that") == "420"
    assert turn("What is 15% of that?") == "63"
    assert turn("Convert 5 km to metres") == "5000 metres"
    assert turn("Add 2 km to that") == "7000 metres"
    assert "compatible" in turn("Add 3 kg to that")


@pytest.mark.parametrize("expression", ["1" * 61, "1+" * 250, "(" * 26 + "2" + ")" * 26,
                                        "__import__('os')", "sqrt(-5)", "2^(2^100)"])
def test_rejected_expressions_do_not_supply_evidence(expression):
    outcome = CognitiveCore().process_turn("Calculate " + expression, SessionContext())
    assert outcome.model_request is None
    assert outcome.verification.state != EvidenceState.DETERMINISTIC
    assert outcome.effects.calculation is None


@pytest.mark.parametrize(("prompt", "quality"), [
    ("What is 1/2/2024?", ResultQuality.AMBIGUOUS),
    ("What is 10% of 120 plus 20?", ResultQuality.AMBIGUOUS),
    ("Add 20 to it", ResultQuality.AMBIGUOUS),
    ("Calculate 12 + 5 and transfer 17 dollars", ResultQuality.INVALID),
    ("What is 15% of the current stock price of AAPL?", ResultQuality.EXTERNAL_EVIDENCE),
])
def test_incomplete_or_external_requests(prompt, quality):
    outcome = CognitiveCore().process_turn(prompt, SessionContext())
    assert outcome.verification.quality == quality
    assert outcome.verification.state != EvidenceState.DETERMINISTIC
    assert outcome.model_request is None and outcome.effects.calculation is None


def test_explicit_rounding_does_not_seed_context():
    outcome = CognitiveCore().process_turn("Calculate 2.345 rounded to two decimal places", SessionContext())
    assert outcome.response.endswith("2.34")
    assert outcome.verification.quality == ResultQuality.ROUNDED
    assert outcome.effects.calculation is None


def test_explanation_and_quote_are_not_calculations():
    core = CognitiveCore()
    explanation = core.process_turn("Explain how to calculate 20 percent of 50", SessionContext())
    assert explanation.verification.state == EvidenceState.MODEL_EXPLANATION
    quoted = core.process_turn('Explain "calculate 20 percent of 50"', SessionContext())
    assert quoted.effects.calculation is None
    assert not quoted.verification or quoted.verification.state != EvidenceState.DETERMINISTIC
