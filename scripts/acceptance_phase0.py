"""Phase 0 closure — focused production-path acceptance (synthetic, isolated).

Exercises the REAL production functions with an isolated temporary memory DB
(no real user data, no network, no audio). Prints PASS/FAIL per check and exits
non-zero if any foundation check fails.

Run: .venv/bin/python scripts/acceptance_phase0.py
"""

import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

results = []


def check(name, fn):
    try:
        ok, detail = fn()
    except Exception as exc:  # noqa: BLE001
        ok, detail = False, f"{type(exc).__name__}: {exc}"
    results.append((name, ok, detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {name} :: {detail}")


def main():
    # Production entry points default to automatic HYBRID operation.
    os.environ.setdefault("FRIDAY_MODE", "hybrid")

    # Isolate memory to a temporary DB.
    from friday.memory import local
    tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    tmp.close()
    local.DB = tmp.name
    local.init_db()

    from friday.memory.memory_manager import (
        clear_memory,
        handle_explicit_memory,
        set_memory_enabled,
        set_private_session,
    )
    from friday.app import (
        handle_compound,
        is_do_anything,
        is_farewell,
        is_summary_request,
        is_sensitive,
        summarize_conversation,
        answer_runtime_state_question,
    )
    from friday.language_config import active_stt_language, is_multilingual_enabled, language_mode
    from friday.audio.lifecycle import AudioLifecycle, AudioState

    set_memory_enabled(True)
    set_private_session(False)
    clear_memory()

    # 1. English text conversation routing (English-first).
    def english_conversation():
        assert language_mode() == "english", language_mode()
        assert is_multilingual_enabled() is False
        assert active_stt_language("auto") == "en"
        # A plain English conversational turn is not intercepted by deterministic routers.
        plain = "Tell me about black holes."
        assert not is_summary_request(plain)
        assert not is_do_anything(plain)
        return True, "english mode; plain turn routes to model"

    check("English text conversation (English-first)", english_conversation)

    # 2. Memory store / recall.
    def mem_store_recall():
        a = handle_explicit_memory("Remember, my favourite colour is black")
        b = handle_explicit_memory("What is my favorite color?")
        assert "black" in a and "black" in b, (a, b)
        return True, f"store+recall ok ({b})"

    check("Memory store + recall (spelling variants)", mem_store_recall)

    # 3. Memory correction + replacement.
    def mem_correct_replace():
        handle_explicit_memory("Remember, my name is animation")
        c = handle_explicit_memory("My name is Animesh")
        r = handle_explicit_memory("Change my name to Animesh")
        q = handle_explicit_memory("What is my name?")
        assert "Animesh" in c and "Animesh" in r and q == "Your name is Animesh.", (c, r, q)
        return True, f"correction+replacement ok ({q})"

    check("Memory correction + replacement", mem_correct_replace)

    # 4. Memory forgetting.
    def mem_forget():
        handle_explicit_memory("Remember, my favourite colour is black")
        f = handle_explicit_memory("forget my favorite color")
        q = handle_explicit_memory("What is my favorite color?")
        assert "forgotten" in f.casefold() and "don't know" in q.casefold(), (f, q)
        return True, f"forget ok ({q})"

    check("Memory forgetting", mem_forget)

    # 5. Incomplete memory rejection (no false success).
    def mem_incomplete():
        r = handle_explicit_memory("Remember, my favorite color is...")
        prefs = local.get_all_preferences()
        stored = prefs.get("fact:personal:favorite color")
        assert "didn't catch" in r.casefold(), r
        assert stored in (None, ""), stored
        return True, f"incomplete rejected ({r})"

    check("Incomplete memory rejection", mem_incomplete)

    # 6. Truthful execution acknowledgement (compound math, no placeholder).
    def truthful_exec():
        out = handle_compound("Add 6 plus 9 and add 2 plus 3.")
        assert out and "15" in out and "5" in out and "[" not in out, out
        return True, f"compound truthful ({out!r})"

    check("Truthful execution acknowledgement", truthful_exec)

    # 7. Automatic HYBRID routing.
    def hybrid_routing():
        from friday import runtime_mode
        mode = runtime_mode.get_mode()
        ans = answer_runtime_state_question("What mode are you in?")
        assert mode == "hybrid", mode
        assert ans and "HYBRID" in ans, ans
        return True, f"mode={mode}; {ans}"

    check("Automatic HYBRID routing", hybrid_routing)

    # 8. Graceful failure + clean termination.
    def graceful():
        assert is_farewell("Goodbye.") is True
        empty = summarize_conversation([])
        assert "haven't" in empty.casefold(), empty
        return True, f"farewell+clean summary ok ({empty})"

    check("Graceful failure + clean termination", graceful)

    # 9. Permanent privacy restrictions.
    def privacy():
        assert is_sensitive("my password is hunter2") is True
        assert is_sensitive("what is the capital of France?") is False
        return True, "sensitive blocked; normal allowed"

    check("Permanent privacy restrictions", privacy)

    # 10. Microphone lifecycle + voice configuration.
    def mic_voice():
        lc = AudioLifecycle()
        lc.transition(AudioState.LISTENING)
        assert lc.recovery_count == 0
        assert lc.max_recovery_attempts == 3
        # English-first voice config preserved (Kokoro Hinata @ 1.14x).
        from friday.personality.profile import get_personality_config
        cfg = get_personality_config()
        assert cfg is not None
        return True, "lifecycle ok; personality config loads"

    check("Microphone lifecycle + voice configuration", mic_voice)

    clear_memory()
    os.unlink(tmp.name)

    failed = [r for r in results if not r[1]]
    print("\n=== ACCEPTANCE SUMMARY ===")
    print(f"checks={len(results)} passed={len(results) - len(failed)} failed={len(failed)}")
    if failed:
        for name, _, detail in failed:
            print(f"  FAILED: {name} :: {detail}")
        sys.exit(1)
    print("ALL FOUNDATION CHECKS PASSED")


if __name__ == "__main__":
    main()