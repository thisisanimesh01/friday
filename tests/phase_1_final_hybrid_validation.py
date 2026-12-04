"""FRIDAY Phase 1 Final — HYBRID intelligence validation.

Verifies automatic model selection with SIMULATED providers (no credentials, no
paid services, no live hosted calls). Distinguishes simulated provider validation
from actual live provider verification (the latter is NOT performed here).

Checks: deterministic reasoning, local model for conversation, authorized online
capability when available (simulated), cloud fallback only when permitted, graceful
offline fallback, private sessions never transmit, no duplicate model requests
except the existing bounded continuation, no fabricated execution claims.
"""

from __future__ import annotations

import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import friday.memory.local as local  # noqa: E402

local.DB = os.path.join(tempfile.mkdtemp(prefix="friday-hybrid-"), "m.db")
local.init_db()

import friday.app as app  # noqa: E402
import friday.cognition.model_selector as ms  # noqa: E402
import friday.runtime_mode as rt  # noqa: E402
from friday.brain import PROVIDER_UNAVAILABLE  # noqa: E402
from friday.cognition import SessionContext, TurnKind, get_core  # noqa: E402
from friday.cognition.model_selector import ModelSelector, SelectionStrategy  # noqa: E402
from friday.cognition.nlu import get_interpreter  # noqa: E402
from friday.memory import memory_manager  # noqa: E402

memory_manager._memory_enabled = False
results: dict[str, object] = {}


def _check(name, cond, detail=""):
    results[name] = {"pass": bool(cond), "detail": detail}
    print(f"  [{'PASS' if cond else 'FAIL'}] {name} {detail}")


def _set_runtime(mode, internet, provider, fallback, private):
    # model_selector imports these names directly, so patch both modules.
    for mod in (rt, ms):
        if hasattr(mod, "get_mode"):
            mod.get_mode = lambda m=mode: m
        if hasattr(mod, "is_private_mode"):
            mod.is_private_mode = lambda p=private: p
        if hasattr(mod, "cloud_fallback_allowed"):
            mod.cloud_fallback_allowed = lambda f=fallback: f
    rt.check_internet_available = lambda i=internet: i
    rt.cloud_provider_available = lambda p=provider: p


def _select(text):
    return ModelSelector().select(get_interpreter().interpret(text), text)


def main():
    print("== HYBRID routing (simulated providers) ==")

    # 1. deterministic reasoning
    _set_runtime("offline", False, False, False, False)
    d = _select("What is 2+2?")
    _check("deterministic_reasoning", d.strategy == SelectionStrategy.DETERMINISTIC,
           f"strategy={d.strategy.value}")

    # 2. local model for ordinary conversation (offline)
    d = _select("Hello there")
    _check("local_model_offline", d.strategy == SelectionStrategy.LOCAL_OLLAMA,
           f"strategy={d.strategy.value}")

    # 3. authorized online capability when available (SIMULATED cloud):
    #    CLOUD is reserved for non-conversation complex requests in online mode.
    _set_runtime("online", True, True, True, False)
    d = _select("What is my processor?")
    _check("cloud_when_available_simulated", d.strategy == SelectionStrategy.CLOUD,
           f"strategy={d.strategy.value} (simulated provider)")

    # 4. cloud fallback only when explicitly permitted
    _set_runtime("online", True, True, False, False)
    d = _select("What is my processor?")
    _check("no_cloud_without_permission", d.strategy != SelectionStrategy.CLOUD,
           f"strategy={d.strategy.value}")

    # 5. private sessions never transmit (never CLOUD)
    _set_runtime("private", True, True, True, True)
    d = _select("What is my processor?")
    _check("private_never_cloud", d.strategy != SelectionStrategy.CLOUD,
           f"strategy={d.strategy.value}")

    # 6. graceful offline local + no duplicate model requests + no fabrication
    _set_runtime("offline", False, False, False, False)
    calls = {"n": 0}

    def fake_stream(prompt, *, local_context=""):
        calls["n"] += 1
        yield "Synthetic local response."

    app.ask_friday_stream = fake_stream
    out = get_core().process_turn("Tell me about the sky.", SessionContext())
    resp = "".join(app.ask_friday_stream(out.model_request.prompt,
                                          local_context=out.model_request.local_context)) \
        if out.kind == TurnKind.MODEL else (out.response or "")
    _check("offline_graceful_local", out.kind == TurnKind.MODEL and calls["n"] == 1,
           f"kind={out.kind.value} calls={calls['n']}")
    _check("no_duplicate_model_request", calls["n"] == 1, f"calls={calls['n']}")

    # 7. local unavailable -> graceful provider-unavailable (no crash)
    def broken_stream(prompt, *, local_context=""):
        yield PROVIDER_UNAVAILABLE

    app.ask_friday_stream = broken_stream
    out = get_core().process_turn("Tell me about the ocean.", SessionContext())
    resp = "".join(app.ask_friday_stream(out.model_request.prompt,
                                          local_context=out.model_request.local_context)) \
        if out.kind == TurnKind.MODEL else (out.response or "")
    low = resp.casefold()
    _check("graceful_offline_fallback", "unavailable" in low, f"resp={resp[:50]!r}")

    # 8. no fabricated execution claims in any response
    fabricated = any(c in low for c in ("launched successfully", "i've opened", "i opened"))
    _check("no_fabricated_execution", not fabricated, "")

    # 9. authorization enforcement (synthetic action dispatch)
    import re as _re

    disp = {"n": 0}

    class _R:
        success = True
        executed = True

    def _fake_route(text, expected_operation=None):
        if _re.match(r"^open\s+\w", text or "", _re.I):
            disp["n"] += 1
            return True, _R()
        return False, None

    app.route_macos_intent = _fake_route
    app.format_action_result = lambda r: "[synthetic] launched"
    get_core().process_turn("I won't open Safari.", SessionContext())
    neg = disp["n"]
    disp["n"] = 0
    get_core().process_turn("Could you open Safari?", SessionContext())
    exp = disp["n"]
    _check("authorization_negated_no_dispatch", neg == 0, f"dispatch={neg}")
    _check("authorization_explicit_dispatch", exp == 1, f"dispatch={exp}")

    checks = [v for v in results.values() if isinstance(v, dict) and "pass" in v]
    passed = sum(1 for v in checks if v["pass"])
    total = len(checks)
    print(f"== {passed}/{total} HYBRID checks passed ==")
    print("NOTE: provider validation is SIMULATED; no live hosted provider was contacted.")
    return 0 if passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
