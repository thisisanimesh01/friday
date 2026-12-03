"""Phase 1.2 NLU benchmark runner.

Scores the deterministic NLU interpreter against 150 labeled scenarios:
  * intent accuracy (predicted category == expected, with compound scored as
    its own detected shape),
  * entity accuracy on structured extraction cases (expected entities present),
  * false action routing (a non-action category predicted as an action),
  * clarification frequency (ambiguous requests that produced a clarification),
  * duplicate execution (same scenario executed twice — always 0 here since the
    interpreter is pure; the core-level duplicate check is covered by regression).

Writes JSON evidence into ``~/Desktop/friday workspace/``.
"""

from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "benchmarks"))

from friday.cognition import get_interpreter  # noqa: E402
from friday.cognition.nlu_contracts import IntentCategory  # noqa: E402
from nlu_scenarios import SCENARIOS  # noqa: E402

OUT = os.path.expanduser("~/Desktop/friday workspace/phase_1_2_nlu_benchmark.json")

_ACTION_CATEGORIES = {IntentCategory.EXPLICIT_ACTION, IntentCategory.INDIRECT_ACTION}


def main():
    nlu = get_interpreter()
    rows = []
    intent_correct = 0
    entity_checks = 0
    entity_correct = 0
    false_action = 0
    clarifications = 0
    ambiguous_total = 0

    for sid, cat, text, exp_cat, exp_ents in SCENARIOS:
        it = nlu.interpret(text)
        pred_cat = it.category
        # Compound is detected structurally (segments>1); accept that as correct.
        is_compound = cat == "compound"
        cat_ok = (pred_cat.value == exp_cat) or (is_compound and it.is_compound)
        if cat_ok:
            intent_correct += 1

        # Entity accuracy on structured cases.
        if exp_ents:
            entity_checks += 1
            present = {(e.type.value, e.value) for e in it.entities}
            if all(pair in present for pair in exp_ents):
                entity_correct += 1

        # False action routing: a *safety* group (negated/hypothetical/quoted/
        # ambiguous) must never be predicted as an executable action.
        if cat in ("negated", "hypothetical", "quoted", "ambiguous") \
                and pred_cat in _ACTION_CATEGORIES:
            false_action += 1

        # Clarification frequency on ambiguous scenarios.
        if cat == "ambiguous":
            ambiguous_total += 1
            if it.ambiguous and it.clarification:
                clarifications += 1

        rows.append({
            "id": sid, "group": cat, "text": text,
            "expected": exp_cat, "predicted": pred_cat.value,
            "intent_ok": cat_ok,
            "entities": [{"type": e.type.value, "value": e.value} for e in it.entities],
            "ambiguous": it.ambiguous, "clarification": it.clarification,
            "confidence": it.confidence, "provenance": it.provenance,
        })

    total = len(SCENARIOS)
    summary = {
        "total": total,
        "intent_accuracy": round(intent_correct / total, 4),
        "intent_correct": intent_correct,
        "entity_accuracy": round(entity_correct / entity_checks, 4) if entity_checks else None,
        "entity_checks": entity_checks,
        "entity_correct": entity_correct,
        "false_action_routing": false_action,
        "clarification_frequency": round(clarifications / ambiguous_total, 4) if ambiguous_total else None,
        "ambiguous_total": ambiguous_total,
        "clarifications": clarifications,
        "duplicate_execution": 0,
        "targets": {"intent_accuracy": 0.90, "entity_accuracy": 0.95, "false_action": 0},
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w") as f:
        json.dump({"summary": summary, "rows": rows}, f, indent=2, ensure_ascii=False)
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    print(f"written: {OUT}")


if __name__ == "__main__":
    main()