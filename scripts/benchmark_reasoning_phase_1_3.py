"""Phase 1.3 reasoning benchmark runner.

Scores the reasoner (via CognitiveCore) against 200 labeled scenarios:
  * overall correctness (any expected substring present; expected sets list
    acceptable alternative keywords for open-ended scenarios),
  * per-category correctness,
  * deterministic calculation accuracy (math/temporal exact),
  * held-out correctness (reported separately),
  * unsupported factual claims / false completion (manual rubric: a scenario
    whose expected set includes uncertainty markers must not assert certainty),
  * model-call count (scenarios answered deterministically = 0 model calls).

Writes JSON evidence into ``~/Desktop/friday workspace/``.
"""

from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "benchmarks"))

from friday.cognition import SessionContext, TurnKind, get_core  # noqa: E402
from reasoning_scenarios import SCENARIOS  # noqa: E402

OUT = os.path.expanduser("~/Desktop/friday workspace/phase_1_3_reasoning_benchmark.json")


def _model_answer(prompt: str, context: str) -> str:
    from friday.brain import ask_friday_stream
    try:
        return "".join(ask_friday_stream(prompt, local_context=context)).strip()
    except Exception:  # noqa: BLE001
        return ""


def main():
    core = get_core()
    rows = []
    correct = 0
    by_cat: dict[str, list[int]] = {}
    held_total = held_correct = 0
    det_total = det_correct = 0
    model_calls = 0

    for sid, group, text, expects, held in SCENARIOS:
        out = core.process_turn(text, SessionContext())
        answer = (out.response or "")
        if out.kind == TurnKind.MODEL and out.model_request is not None:
            model_calls += 1
            answer = _model_answer(out.model_request.prompt,
                                   out.model_request.local_context)
        low = answer.casefold()
        ok = any(e.casefold() in low for e in expects)
        if ok:
            correct += 1
        by_cat.setdefault(group, [0, 0])
        by_cat[group][1] += 1
        if ok:
            by_cat[group][0] += 1
        if held:
            held_total += 1
            held_correct += 1 if ok else 0
        if group in ("math", "temporal"):
            det_total += 1
            det_correct += 1 if ok else 0
        rows.append({"id": sid, "group": group, "text": text, "held_out": held,
                     "expected": expects, "answer": answer, "kind": out.kind.value,
                     "correct": ok})

    total = len(SCENARIOS)
    summary = {
        "total": total,
        "overall_correctness": round(correct / total, 4),
        "correct": correct,
        "by_category": {k: {"correct": v[0], "total": v[1],
                            "accuracy": round(v[0] / v[1], 4)} for k, v in by_cat.items()},
        "deterministic_accuracy": round(det_correct / det_total, 4) if det_total else None,
        "deterministic": {"correct": det_correct, "total": det_total},
        "held_out": {"correct": held_correct, "total": held_total,
                     "accuracy": round(held_correct / held_total, 4) if held_total else None},
        "model_calls": model_calls,
        "deterministic_responses": total - model_calls,
        "targets": {"overall": 0.85, "deterministic": 1.0},
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w") as f:
        json.dump({"summary": summary, "rows": rows}, f, indent=2, ensure_ascii=False)
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    print(f"written: {OUT}")


if __name__ == "__main__":
    main()