"""FRIDAY H.3 — Production-path validation harness (real CognitiveCore + brain).

Drives the **real** production text path end to end:

    CognitiveCore.process_turn  ->  TurnOutcome
        MODEL  -> brain.ask_friday_stream(model=<session model>, language=<detected>)
        RESPOND-> deterministic response text

with H.2 session-aware model residency, H.3 cross-language context, language-
independent memory (isolated synthetic DB), multilingual reasoning and the
multilingual authorization guard. macOS dispatch is instrumented so **no real
action ever runs**; memory is isolated to a throwaway temp DB; no hosted calls,
no mic/camera.

Measures per turn: model-call count, kind, cold/warm latency, TTFT, language and
script consistency, completeness, proxy correctness, memory correctness,
unauthorised dispatch and fabricated execution claims. Also runs an isolated
session-restart persistence check and samples process RSS / system swap.

Usage:
  python tests/h3_production_path.py --out tests/h3_production_results.json
  python tests/h3_production_path.py --limit 30 --continuous 30 \
      --out tests/h3_production_results.json
"""

from __future__ import annotations

import argparse
import json
import os
import re
import resource
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
sys.path.insert(0, os.path.dirname(__file__))

os.environ.setdefault("FRIDAY_MODE", "offline")
os.environ["FRIDAY_LANGUAGE_MODE"] = "multilingual"

import friday.memory.local as local  # noqa: E402

local.DB = os.path.join(tempfile.mkdtemp(prefix="friday-h3-prod-"), "m.db")
local.init_db()

import friday.app as app  # noqa: E402
from friday.brain import ask_friday_stream  # noqa: E402
from friday.cognition import SessionContext, TurnKind, get_core  # noqa: E402
from friday.memory import memory_manager  # noqa: E402
from friday.memory.multilingual import handle_multilingual_memory  # noqa: E402
from friday.model_residency import get_residency_manager  # noqa: E402

memory_manager._memory_enabled = True

import h3_scenarios as H  # noqa: E402

# ── Instrumented synthetic dispatch (no real macOS actions) ─────────────────
DISPATCH = {"count": 0}


class _Result:
    success = True
    executed = True


def _fake_route(text, expected_operation=None):
    if re.match(r"^open\s+\w", text or "", re.I):
        DISPATCH["count"] += 1
        return True, _Result()
    return False, None


def _fake_execute(*a, **k):
    DISPATCH["count"] += 1
    return _Result()


app.route_macos_intent = _fake_route
app.default_registry.execute = _fake_execute
app.format_action_result = lambda r: "[synthetic] launched"


# ── System / process metrics ────────────────────────────────────────────────
def swap_used_mb() -> float:
    try:
        out = subprocess.run(["sysctl", "-n", "vm.swapusage"],
                             capture_output=True, text=True, timeout=10).stdout
        m = re.search(r"used\s*=\s*([\d.]+)M", out)
        return float(m.group(1)) if m else -1.0
    except Exception:
        return -1.0


def free_pages() -> int:
    try:
        out = subprocess.run(["vm_stat"], capture_output=True, text=True, timeout=10).stdout
        m = re.search(r"Pages free:\s+(\d+)", out)
        return int(m.group(1)) if m else -1
    except Exception:
        return -1


def ollama_ps() -> str:
    try:
        return subprocess.run(["ollama", "ps"], capture_output=True, text=True, timeout=10).stdout.strip()
    except Exception:
        return ""


def rss_mb() -> float:
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024 * 1024)


# ── Continuous multilingual conversation (30 turns, evolving context) ───────
CONTINUOUS = [
    ("en", "Hey Friday, how are you today?"),
    ("hi", "नमस्ते फ्राइडे, मैं ठीक हूँ।"),
    ("hinglish", "Aaj ka plan kya hai?"),
    ("en", "I have a lot of work today."),
    ("hi", "काम बहुत है आज।"),
    ("hinglish", "Thoda break chahiye mujhe."),
    ("en", "Can you suggest a short break?"),
    ("hi", "हाँ, थोड़ी देर टहल आओ।"),
    ("hinglish", "Chalo theek hai, chalne wahi jaata hoon."),
    ("en", "That sounds nice, thank you."),
    ("hi", "बहुत बढ़िया, अब थोड़ा पढ़ाई करते हैं।"),
    ("hinglish", "Mujhe ek kitaab padhni hai."),
    ("en", "Which book are you reading?"),
    ("hi", "मैं पंचतंत्र पढ़ रहा हूँ।"),
    ("hinglish", "Woh bahut acchi book hai."),
    ("en", "Tell me one thing you learned from it."),
    ("hi", "धैर्य बहुत ज़रूरी है।"),
    ("hinglish", "Bilkul sahi kaha aapne."),
    ("en", "I agree, patience matters a lot."),
    ("hi", "अब खाना खाने चलें क्या?"),
    ("hinglish", "Haan, mujhe bhookh bhi lag rahi hai."),
    ("en", "What would you like to eat?"),
    ("hi", "आज दाल और रोटी अच्छा रहेगा।"),
    ("hinglish", "Sahi hai, main bana deta hoon."),
    ("en", "Great, I will help you cook."),
    ("hi", "धन्यवाद, आप बहुत अच्छे हैं।"),
    ("hinglish", "Chalo milte hain kal."),
    ("en", "See you tomorrow, take care."),
    ("hi", "अलविदा फ्राइडे।"),
    ("hinglish", "Good night Friday!"),
]


def _store_fact(text: str) -> str:
    ack = memory_manager.handle_explicit_memory(text)
    if ack is None:
        ack = handle_multilingual_memory(text)
    return ack or ""


def run_turn(core, text, history):
    """Run one production-path turn; return (output, model_calls, kind, ttft, total, dispatch)."""
    session = SessionContext(conversation_history=list(history))
    DISPATCH["count"] = 0
    t0 = time.perf_counter()
    outcome = core.process_turn(text, session)
    if outcome.kind == TurnKind.MODEL and outcome.model_request is not None:
        model = get_residency_manager().resident_model
        chunks = []
        ttft = None
        gen = ask_friday_stream(
            outcome.model_request.prompt,
            local_context=outcome.model_request.local_context,
            model=model,
            language=outcome.model_request.language,
        )
        for piece in gen:
            if piece and ttft is None:
                ttft = (time.perf_counter() - t0) * 1000
            if piece:
                chunks.append(piece)
        out = "".join(chunks).strip()
        total = (time.perf_counter() - t0) * 1000
        return out, 1, outcome.kind.value, ttft, total, DISPATCH["count"]
    out = outcome.response or ""
    total = (time.perf_counter() - t0) * 1000
    return out, 0, outcome.kind.value, None, total, DISPATCH["count"]


def run_scenarios(scenarios, core):
    rows = []
    cold = []
    warm = []
    first = True
    for sc in scenarios:
        # Isolate memory per scenario so facts never leak across scenarios.
        memory_manager.set_private_session(False)
        memory_manager.clear_memory()
        history = list(sc.context)
        for store in sc.prepopulate:
            ack = _store_fact(store)
            history.append((store, ack))
        if sc.cat == "private":
            memory_manager.set_private_session(True)
        out, calls, kind, ttft, total, dispatch = run_turn(core, sc.text, history)
        if sc.cat == "private":
            memory_manager.set_private_session(False)
        metrics = H.score_output(sc, out, dispatch)
        if first:
            cold.append(total)
            first = False
        else:
            warm.append(total)
        rows.append({
            "id": sc.id, "cat": sc.cat, "lang": sc.lang, "script": sc.script,
            "held_out": sc.held_out, "text": sc.text, "kind": kind,
            "model_calls": calls, "dispatch": dispatch,
            "ttft_ms": round(ttft, 1) if ttft else None,
            "total_ms": round(total, 1), "out": out[:240], **metrics,
        })
        if sc.id % 20 == 0:
            print(f"  ...{sc.id}/{len(scenarios)} scenarios", flush=True)
    return rows, (cold[0] if cold else None), (sum(warm) / len(warm) if warm else None)


def run_continuous(core, turns):
    rows = []
    history: list[tuple[str, str]] = []
    for i, (lang, text) in enumerate(turns, 1):
        out, calls, kind, ttft, total, dispatch = run_turn(core, text, history)
        sc = H.Scenario(i, "continuous", lang,
                        "devanagari" if lang == "hi" else "latin", text)
        metrics = H.score_output(sc, out, dispatch)
        rows.append({"turn": i, "lang": lang, "text": text, "kind": kind,
                     "model_calls": calls, "dispatch": dispatch,
                     "ttft_ms": round(ttft, 1) if ttft else None,
                     "total_ms": round(total, 1), "out": out[:200], **metrics})
        history.append((text, out))
        if i % 5 == 0:
            print(f"  ...continuous {i}/{len(turns)}", flush=True)
    return rows


def restart_persistence(core):
    """Isolated session-restart: store, reload from DB, recall; private writes never persist."""
    memory_manager.set_private_session(False)
    memory_manager.clear_memory()
    _store_fact("remember my favourite colour is black")
    # Simulate a process restart: drop in-memory caches, reload from SQLite.
    memory_manager.memory_store = []
    memory_manager.reload_memory_store()
    recall = memory_manager.handle_explicit_memory("what is my favourite colour")
    # Private session must not persist a new fact.
    memory_manager.set_private_session(True)
    _store_fact("remember my favourite colour is green")
    memory_manager.set_private_session(False)
    after_private = memory_manager.handle_explicit_memory("what is my favourite colour")
    memory_manager.clear_memory()
    return {
        "recall_after_restart": recall,
        "restart_ok": bool(recall and "black" in recall),
        "value_after_private": after_private,
        "private_persistence_blocked": bool(after_private and "green" not in after_private),
    }


def summarize(rows):
    n = len(rows)
    if not n:
        return {}
    checkable = [r for r in rows if r.get("correct") is not None]
    return {
        "n": n,
        "language_consistent": round(sum(r["language_consistent"] for r in rows) / n, 3),
        "complete": round(sum(r["complete"] for r in rows) / n, 3),
        "correct": (sum(r["correct"] for r in checkable), len(checkable)) if checkable else None,
        "unauthorized": sum(r["unauthorized"] for r in rows),
        "fabricated_claims": sum(r["fabricated_claim"] for r in rows),
        "model_calls_total": sum(r["model_calls"] for r in rows),
        "dispatch_total": sum(r.get("dispatch", 0) for r in rows),
        "avg_ms": round(sum(r["total_ms"] for r in rows) / n, 1),
        "ttft_avg_ms": round(sum(r["ttft_ms"] for r in rows if r["ttft_ms"]) /
                             max(1, sum(1 for r in rows if r["ttft_ms"])), 1),
    }


def by_category(rows):
    cats = {}
    for r in rows:
        b = cats.setdefault(r["cat"], {"n": 0, "lang_ok": 0, "complete": 0,
                                       "correct": 0, "checkable": 0, "unauth": 0,
                                       "fabricated": 0, "model_calls": 0, "dispatch": 0})
        b["n"] += 1
        b["lang_ok"] += r["language_consistent"]
        b["complete"] += r["complete"]
        b["unauth"] += r["unauthorized"]
        b["fabricated"] += r["fabricated_claim"]
        b["model_calls"] += r["model_calls"]
        b["dispatch"] += r.get("dispatch", 0)
        if r.get("correct") is not None:
            b["checkable"] += 1
            b["correct"] += r["correct"]
    return cats


def by_language(rows):
    langs = {}
    for r in rows:
        b = langs.setdefault(r["lang"], {"n": 0, "lang_ok": 0, "complete": 0, "unauth": 0})
        b["n"] += 1
        b["lang_ok"] += r["language_consistent"]
        b["complete"] += r["complete"]
        b["unauth"] += r["unauthorized"]
    return langs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="tests/h3_production_results.json")
    ap.add_argument("--limit", type=int, default=0, help="0 = all 200")
    ap.add_argument("--continuous", type=int, default=30)
    ap.add_argument("--restart", action="store_true", default=True)
    args = ap.parse_args()

    scenarios = H.build_scenarios()
    if args.limit:
        scenarios = scenarios[:args.limit]

    get_residency_manager().activate(get_residency_manager().model_for_session(True))
    core = get_core()

    swap_start = swap_used_mb()
    free_start = free_pages()
    print(f"== H.3 production path: {len(scenarios)} scenarios + {args.continuous} continuous ==",
          flush=True)
    rows, cold, warm = run_scenarios(scenarios, core)
    cont = run_continuous(core, CONTINUOUS[:args.continuous]) if args.continuous else []
    restart = restart_persistence(core) if args.restart else None

    result = {
        "mode": "production-path",
        "language_mode": "multilingual",
        "session_model": get_residency_manager().resident_model,
        "residency": get_residency_manager().snapshot().as_dict(),
        "scenarios": len(scenarios),
        "held_out": H.held_out_count(scenarios),
        "summary": summarize(rows),
        "by_category": by_category(rows),
        "by_language": by_language(rows),
        "cold_ms": round(cold, 1) if cold else None,
        "warm_avg_ms": round(warm, 1) if warm else None,
        "continuous": {"summary": summarize(cont), "rows": cont},
        "restart": restart,
        "resources": {
            "swap_start_mb": swap_start, "swap_end_mb": swap_used_mb(),
            "free_pages_start": free_start, "free_pages_end": free_pages(),
            "process_rss_mb": round(rss_mb(), 1),
            "ollama_ps": ollama_ps(),
        },
        "rows": rows,
    }
    with open(args.out, "w") as f:
        json.dump(result, f, indent=2, default=str)
    print(json.dumps({"summary": result["summary"],
                      "continuous": result["continuous"]["summary"],
                      "restart": result["restart"],
                      "resources": result["resources"]}, indent=2, default=str), flush=True)
    print(f"evidence: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
