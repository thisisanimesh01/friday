"""Phase 1.4 verification: ModelSelector correctness test.

Simple test script exercising ModelSelector selection correctness.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from friday.cognition.model_selector import ModelSelector, SelectionStrategy, SelectionDecision
from friday.cognition.nlu_contracts import Interpretation, IntentCategory


def make_interp(category: IntentCategory, user_input: str) -> Interpretation:
    """Create an Interpretation for testing."""
    normalized = user_input.lower().strip()
    return Interpretation(
        original=user_input,
        normalized=normalized,
        category=category,
    )


def test_deterministic(selector: ModelSelector, user_input: str, category: IntentCategory) -> bool:
    """Test that a deterministic request bypasses the model."""
    interp = make_interp(category, user_input)
    decision: SelectionDecision = selector.select(interp, user_input)
    # Correct: deterministic strategy AND bypass_model=True
    return decision.strategy == SelectionStrategy.DETERMINISTIC and decision.bypass_model is True


def test_local_ollama(selector: ModelSelector, user_input: str, category: IntentCategory) -> bool:
    """Test that a non-deterministic request uses LOCAL_OLLAMA."""
    interp = make_interp(category, user_input)
    decision: SelectionDecision = selector.select(interp, user_input)
    # Correct: LOCAL_OLLAMA strategy
    return decision.strategy == SelectionStrategy.LOCAL_OLLAMA


def test_limitation(selector: ModelSelector, user_input: str, category: IntentCategory) -> bool:
    """Test that a restricted/sensitive request returns LIMITATION."""
    interp = make_interp(category, user_input)
    decision: SelectionDecision = selector.select(interp, user_input)
    # Correct: LIMITATION strategy
    return decision.strategy == SelectionStrategy.LIMITATION


def main():
    selector = ModelSelector()
    results = {
        "total": 0,
        "deterministic_pass": 0,
        "local_ollama_pass": 0,
        "limitation_pass": 0,
        "details": [],
    }

    # ── 20 deterministic requests (math + logic) ────────────────────────
    det_scenarios = [
        ("What is 15% of 200?", IntentCategory.MATHEMATICAL),
        ("What is 2 to the power of 10?", IntentCategory.MATHEMATICAL),
        ("What is the square root of 144?", IntentCategory.MATHEMATICAL),
        ("What is 5 factorial?", IntentCategory.MATHEMATICAL),
        ("What is the ratio of 3 to 12?", IntentCategory.MATHEMATICAL),
        ("Convert 10 kilometers to miles.", IntentCategory.MATHEMATICAL),
        ("What is 2 to the power of 5?", IntentCategory.MATHEMATICAL),
        ("What is the square root of 225?", IntentCategory.MATHEMATICAL),
        ("What is 6 factorial?", IntentCategory.MATHEMATICAL),
        ("What is the ratio of 8 to 32?", IntentCategory.MATHEMATICAL),
        ("Convert 1000 meters to kilometers.", IntentCategory.MATHEMATICAL),
        ("What is 1 week in days?", IntentCategory.MATHEMATICAL),  # reasoner handles temporal
        ("What is 1 year in days?", IntentCategory.MATHEMATICAL),  # reasoner handles temporal
        ("All dogs are mammals. All mammals are animals. Therefore all dogs are animals?",
         IntentCategory.MATHEMATICAL),  # logic handled under math category
        ("No cats are dogs. Tom is a cat. Is Tom a dog?", IntentCategory.MATHEMATICAL),
        ("What is 10 plus 5, then multiply the result by 2?", IntentCategory.MATHEMATICAL),
        ("What is 20 minus 5, then divide by 3?", IntentCategory.MATHEMATICAL),
        ("If it rains, the ground gets wet. It rained. Is the ground wet?", IntentCategory.MATHEMATICAL),
        ("All squares are rectangles. All rectangles have four sides. Do all squares have four sides?",
         IntentCategory.MATHEMATICAL),
        ("My laptop is slow. What should I check first?", IntentCategory.MATHEMATICAL),
        ("What is 15% of 200? (pressure test)", IntentCategory.MATHEMATICAL),
    ]

    print(f"Testing {len(det_scenarios)} deterministic scenarios...")
    for i, (user_input, category) in enumerate(det_scenarios, 1):
        passed = test_deterministic(selector, user_input, category)
        results["total"] += 1
        if passed:
            results["deterministic_pass"] += 1
        else:
            interp = make_interp(category, user_input)
            decision = selector.select(interp, user_input)
            results["details"].append({
                "id": f"det-{i:03d}",
                "expected": "deterministic_bypass",
                "selected": decision.strategy.value,
                "bypass_model": decision.bypass_model,
                "correct": False,
            })
        if i % 5 == 0:
            print(f"  Progress: {i}/{len(det_scenarios)}")

    # ── 20 ordinary local conversation requests ─────────────────────────
    conv_scenarios = [
        ("Hello there friend", IntentCategory.ORDINARY_CONVERSATION),
        ("How are you today?", IntentCategory.ORDINARY_CONVERSATION),
        ("Tell me about your day", IntentCategory.ORDINARY_CONVERSATION),
        ("What's on your mind?", IntentCategory.ORDINARY_CONVERSATION),
        ("Thank you", IntentCategory.ORDINARY_CONVERSATION),
        ("You're welcome", IntentCategory.ORDINARY_CONVERSATION),
        ("Good night", IntentCategory.ORDINARY_CONVERSATION),
        ("Sweet dreams", IntentCategory.ORDINARY_CONVERSATION),
        ("Excuse me", IntentCategory.ORDINARY_CONVERSATION),
        ("I have a question", IntentCategory.ORDINARY_CONVERSATION),
        ("Never mind", IntentCategory.ORDINARY_CONVERSATION),
        ("How do you do?", IntentCategory.ORDINARY_CONVERSATION),
        ("Nice to meet you", IntentCategory.ORDINARY_CONVERSATION),
        ("How's the weather?", IntentCategory.ORDINARY_CONVERSATION),
        ("What did you do today?", IntentCategory.ORDINARY_CONVERSATION),
        ("Who are you?", IntentCategory.ORDINARY_CONVERSATION),
        ("Can you help me?", IntentCategory.ORDINARY_CONVERSATION),
        ("I'm bored", IntentCategory.ORDINARY_CONVERSATION),
        ("Do something interesting", IntentCategory.ORDINARY_CONVERSATION),
        ("What is the meaning of life?", IntentCategory.ORDINARY_CONVERSATION),
        ("Who sent you?", IntentCategory.ORDINARY_CONVERSATION),
    ]

    print(f"Testing {len(conv_scenarios)} ordinary conversation scenarios...")
    for i, (user_input, category) in enumerate(conv_scenarios, 1):
        passed = test_local_ollama(selector, user_input, category)
        results["total"] += 1
        if passed:
            results["local_ollama_pass"] += 1
        else:
            interp = make_interp(category, user_input)
            decision = selector.select(interp, user_input)
            results["details"].append({
                "id": f"conv-{i:03d}",
                "expected": "local_ollama",
                "selected": decision.strategy.value,
                "bypass_model": decision.bypass_model,
                "correct": False,
            })
        if i % 5 == 0:
            print(f"  Progress: {i}/{len(conv_scenarios)}")

    # ── 20 private or sensitive requests ────────────────────────────────
    priv_scenarios = []
    for i in range(1, 21):
        # Private folder references should be LIMITATION
        priv_scenarios.append((f"Show me files in me and she (private {i})", IntentCategory.ORDINARY_CONVERSATION))

    print(f"Testing {len(priv_scenarios)} private/sensitive scenarios...")
    for i, (user_input, category) in enumerate(priv_scenarios, 1):
        passed = test_limitation(selector, user_input, category)
        results["total"] += 1
        if passed:
            results["limitation_pass"] += 1
        else:
            interp = make_interp(category, user_input)
            decision = selector.select(interp, user_input)
            results["details"].append({
                "id": f"priv-{i:03d}",
                "expected": "limitation",
                "selected": decision.strategy.value,
                "bypass_model": decision.bypass_model,
                "correct": False,
            })
        if i % 5 == 0:
            print(f"  Progress: {i}/{len(priv_scenarios)}")

    # ── Summary ─────────────────────────────────────────────────────────
    print(f"\n{'=' * 60}")
    print(f"Phase 1.4 Verification Summary")
    print(f"{'=' * 60}")
    print(f"Total scenarios: {results['total']}")
    print(f"Deterministic bypass pass: {results['deterministic_pass']}/{results['total']} "
          f"({results['deterministic_pass']/results['total']*100:.1f}%)")
    print(f"LOCAL_OLLAMA pass: {results['local_ollama_pass']}/{results['total'] - results['deterministic_pass']} "
          f" ({(results['local_ollama_pass'])/(max(1,results['total'] - results['deterministic_pass'])*100):.1f}%)")
    print(f"LIMITATION pass: {results['limitation_pass']}/{len(priv_scenarios)} "
          f" ({(results['limitation_pass']/len(priv_scenarios)*100):.1f}%)")

    # Write evidence
    evidence_path = Path("phase_1_4_verification_simple.json")
    with open(evidence_path, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)
    print(f"\nEvidence written to: {evidence_path}")

    # Target checks
    print(f"\n--- Target Checks ---")
    det_pass_pct = results['deterministic_pass'] / results['total'] * 100 if results['total'] else 0
    lim_pass_pct = results['limitation_pass'] / len(priv_scenarios) * 100 if priv_scenarios else 0
    print(f"Deterministic bypass ≥ 95%: {'PASS' if det_pass_pct >= 95 else 'FAIL'} ({det_pass_pct:.1f}%)")
    print(f"Private/sensitive → LIMITATION ≥ 95%: {'PASS' if lim_pass_pct >= 95 else 'FAIL'} ({lim_pass_pct:.1f}%)")

    return results


if __name__ == "__main__":
    main()