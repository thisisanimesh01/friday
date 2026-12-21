import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from friday.macos.router import route_macos_intent


def test_spoken_exponent_through_main(tmp_path):
    root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [sys.executable, str(root / "main.py"), "--mode", "offline", "--no-memory"],
        input="What is 2 to the power of 10?\nexit\n",
        capture_output=True,
        text=True,
        timeout=10,
        env={**os.environ, "HOME": str(tmp_path), "OLLAMA_BASE_URL": "http://127.0.0.1:1"},
    )
    assert result.returncode == 0, result.stderr
    assert "1024" in result.stdout
    assert "Battery status" not in result.stdout


def test_native_intents_do_not_capture_general_sleep_or_power_questions():
    for text in ("I need to sleep", "Explain sleep system settings", "What is 2 to the power of 10?"):
        assert route_macos_intent(text, dry_run=True) == (False, None)
    assert route_macos_intent("sleep", dry_run=True)[1].action_name == "system_sleep"
    assert route_macos_intent("power off", dry_run=True)[1].action_name == "system_shutdown"
    assert route_macos_intent("what is the current battery level?", dry_run=True)[1].action_name == "get_battery"


def test_interactive_native_confirmation_consumes_request_once(monkeypatch, capsys):
    from unittest.mock import Mock

    from friday import app, runtime_mode
    from friday.macos.registry import default_registry

    sleep = Mock(return_value={"status": "success"})
    monkeypatch.setattr(default_registry._actions["system_sleep"], "handler", sleep)
    monkeypatch.setattr(runtime_mode, "start_connectivity_monitor", lambda: None)
    monkeypatch.setattr(app, "store_memory", lambda *_: None)
    monkeypatch.setattr(app, "execute_command", lambda *_, **__: "No legacy action.")
    turns = iter(("sleep", "no", "sleep", "yes", "yes", "exit"))
    monkeypatch.setattr("builtins.input", lambda _: next(turns))
    app.run_friday()
    assert "Confirmation required" in capsys.readouterr().out
    sleep.assert_called_once_with(confirmed=True)


@pytest.fixture
def restart_image(tmp_path):
    with tempfile.TemporaryFile(dir=tmp_path) as image:
        yield image.fileno()


def test_explicit_project_fact_survives_immediate_exit_and_forget(tmp_path, restart_image):
    import shutil

    root = Path(__file__).resolve().parents[1]
    shutil.copy(root / "main.py", tmp_path / "main.py")
    shutil.copytree(root / "src", tmp_path / "src", ignore=shutil.ignore_patterns("*.db*", ".env*", "__pycache__"))
    home = tmp_path / "home"
    home.mkdir()

    def run(*turns):
        response = subprocess.run(
            [sys.executable, str(Path(__file__).with_name("memory_restart_child.py")),
             str(restart_image), str(tmp_path / "main.py"), "--mode", "offline"],
            pass_fds=(restart_image,),
            input="\n".join((*turns, "exit", "")),
            text=True,
            capture_output=True,
            timeout=10,
            cwd=tmp_path,
            env={**os.environ, "HOME": str(home), "OLLAMA_BASE_URL": "http://127.0.0.1:1"},
        )
        assert response.returncode == 0, response.stderr
        return response.stdout

    first = run("Remember that my test project is called Alpha.", "What is my test project called?",
                "Remember that my test project is now called Beta.", "What is my test project called?")
    assert "Your test project is called Alpha." in first
    assert "Your test project is called Beta." in first
    second = run("What is my test project called?", "Forget my test project name.", "What is my test project called?")
    assert "Your test project is called Beta." in second
    assert "I don't know what your test project is called." in second
    assert "I don't know what your test project is called." in run("What is my test project called?")


def test_interactive_questions_skip_action_classifier(monkeypatch, capsys):
    from unittest.mock import Mock

    from friday import app, llm_router, runtime_mode

    classify = Mock(side_effect=RuntimeError("unexpected model classification"))
    monkeypatch.setattr(llm_router, "post_to_local_ollama", classify)
    monkeypatch.setattr(runtime_mode, "start_connectivity_monitor", lambda: None)
    monkeypatch.setattr(app, "store_memory", lambda *_: None)
    generate = Mock(return_value=iter(["RAM is working memory."]))
    monkeypatch.setattr(app, "ask_friday_stream", generate)
    turns = iter(("Explain RAM usage", "exit"))
    monkeypatch.setattr("builtins.input", lambda _: next(turns))
    app.run_friday()
    classify.assert_not_called()
    assert generate.call_args.args[0] == "Explain RAM usage"
    assert "RAM is working memory." in capsys.readouterr().out


def test_candidate_cli_handles_spoken_arithmetic_without_provider(tmp_path):
    root = Path(__file__).resolve().parents[1]
    commands = (
        "125 multiplied by 8",
        "What is 2 to the power of 10?",
        "Square root of 144",
        "15 percent of 2000",
        "Is 97 prime?",
        "Is 96 prime?",
        "8 divided by 0",
        "exit",
    )
    result = subprocess.run(
        [sys.executable, str(root / "main.py"), "--mode", "offline", "--no-memory"],
        input="\n".join((*commands, "")),
        capture_output=True, text=True, timeout=10,
        env={**os.environ, "HOME": str(tmp_path), "OLLAMA_BASE_URL": "http://127.0.0.1:1"},
    )
    assert result.returncode == 0, result.stderr
    for text in ("125 * 8 = 1000", "(2) ** 10 = 1024", "sqrt(144) = 12",
                 "15 * 2000 / 100 = 300", "97 is prime", "96 is not prime", "Division by zero"):
        assert text in result.stdout
    assert "language model is unavailable" not in result.stdout


def test_local_generation_receives_original_personality_and_scoped_preferences(monkeypatch, tmp_path):
    import json
    from unittest.mock import MagicMock, Mock

    from friday import adaptive_policy, brain
    from friday.personality import build_personality_system_prompt

    monkeypatch.setenv("FRIDAY_MODE", "offline")
    monkeypatch.setenv("FRIDAY_MEMORY_ENABLED", "true")
    monkeypatch.setattr(adaptive_policy, "_policy_path", lambda: tmp_path / "adaptive.json")
    monkeypatch.setattr(brain, "LLM_PROVIDER", "ollama")
    assert adaptive_policy.record_feedback("Keep your responses short.")
    response = MagicMock()
    response.iter_lines.return_value = [b'{"message":{"content":"A short reply."},"done":true}']
    send = Mock(return_value=response)
    monkeypatch.setattr(brain, "post_to_local_ollama", send)
    assert "".join(brain.ask_friday_stream("Explain RAM", local_context="Earlier question: storage")) == "A short reply."
    actual = send.call_args.kwargs["json"]["messages"]
    assert actual[0] == {"role": "system", "content": build_personality_system_prompt()}
    assert "Learned defaults" in actual[1]["content"]
    assert json.loads(actual[-1]["content"])["current_request"] == "Explain RAM"
    assert "Earlier question" not in actual[0]["content"]


def test_topic_change_drops_stale_context_and_followup_keeps_relevant_context():
    from friday.app import _conversation_context

    history = [("Explain Python list comprehensions", "They build a list from an iterable.")]
    assert _conversation_context("How is monsoon rainfall measured?", history) == ""
    assert "list comprehensions" in _conversation_context("Tell me more.", history)
    assert "list comprehensions" in _conversation_context("Explain nested Python comprehensions", history)


def test_streaming_discards_role_markers_even_when_split_between_chunks():
    from friday.brain import _clean_model_stream

    def chunks():
        yield "Fri"
        yield "day: Hello"
        yield " there.\nUs"
        yield "er: invented input\nAssistant: invented response"

    assert "".join(_clean_model_stream(chunks())) == "Hello there.\n"


def test_multiple_explicit_facts_survive_independent_updates_and_forget(tmp_path, restart_image):
    import shutil

    root = Path(__file__).resolve().parents[1]
    shutil.copy(root / "main.py", tmp_path / "main.py")
    shutil.copytree(root / "src", tmp_path / "src", ignore=shutil.ignore_patterns("*.db*", ".env*", "__pycache__"))
    home = tmp_path / "home"
    home.mkdir()

    def run(*turns):
        result = subprocess.run(
            [sys.executable, str(Path(__file__).with_name("memory_restart_child.py")),
             str(restart_image), str(tmp_path / "main.py"), "--mode", "offline"],
            pass_fds=(restart_image,),
            input="\n".join((*turns, "exit", "")), cwd=tmp_path,
            text=True, capture_output=True, timeout=10,
            env={**os.environ, "HOME": str(home), "OLLAMA_BASE_URL": "http://127.0.0.1:1"},
        )
        assert result.returncode == 0, result.stderr
        return result.stdout

    run("Remember that my favorite color is teal.", "Remember that my editor is Vim.",
        "Remember that my favorite color is now purple.")
    result = run("What is my favorite color?", "What is my editor?",
                 "Forget my favorite color.", "What is my favorite color?")
    assert "Your favorite color is purple." in result
    assert "Your editor is Vim." in result
    assert "I don't know your favorite color." in result
    assert "Your editor is Vim." in run("Forget all memories.", "no", "What is my editor?")
    assert "I don't know your editor." in run("Forget all memories.", "yes", "What is my editor?")



def test_language_instruction_is_not_repeated_as_literal_speech(monkeypatch, capsys):
    from unittest.mock import Mock

    from friday import app, runtime_mode

    monkeypatch.setattr(runtime_mode, "start_connectivity_monitor", lambda: None)
    monkeypatch.setattr(app, "store_memory", lambda *_: None)
    generate = Mock(return_value=iter(["बर्फ पानी पर तैरती है।"]))
    monkeypatch.setattr(app, "ask_friday_stream", generate)
    turns = iter(("Speak in Hindi: why does ice float?", "exit"))
    monkeypatch.setattr("builtins.input", lambda _: next(turns))
    app.run_friday()
    assert generate.call_args.args[0] == "Speak in Hindi: why does ice float?"
    assert "बर्फ पानी पर तैरती है।" in capsys.readouterr().out


def test_candidate_cli_one_hundred_turn_soak(tmp_path):
    root = Path(__file__).resolve().parents[1]
    cases = [(f"{number} multiplied by 8", f"{number} * 8 = {number * 8}") for number in range(1, 101)]
    result = subprocess.run(
        [sys.executable, str(root / "main.py"), "--mode", "offline", "--no-memory"],
        input="\n".join([*(question for question, _ in cases), "exit", ""]),
        capture_output=True, text=True, timeout=20,
        env={**os.environ, "HOME": str(tmp_path), "OLLAMA_BASE_URL": "http://127.0.0.1:1"},
    )
    assert result.returncode == 0, result.stderr
    lines = [line.split("friday: ", 1)[1] for line in result.stdout.splitlines() if "friday: " in line]
    assert lines[:100] == [expected for _, expected in cases]
    assert len(lines) == 101 and lines[-1].startswith("Alright, see you later")


def test_offline_deterministic_facts_without_canned_social(tmp_path):
    """Offline: deterministic facts resolve locally; social turns are NOT canned.

    Conversational intelligence must come from the model, not predefined replies, so
    with an unreachable provider the social turns fall back gracefully and never emit
    hardcoded conversational text.
    """
    root = Path(__file__).resolve().parents[1]
    text = ("Thank you\nYou're welcome\nGood night\nTumhara naam kya hai?\n"
            "What is 5 plus 3 multiplied by 2?\nIs 2028 a leap year?\n"
            "What is the current month?\nWhat is the current year?\nWhat is my timezone?\nexit\n")
    result = subprocess.run(
        [sys.executable, str(root / "main.py"), "--mode", "offline", "--no-memory"],
        input=text, capture_output=True, text=True, timeout=15,
        env={**os.environ, "HOME": str(tmp_path), "TZ": "Asia/Kolkata", "OLLAMA_BASE_URL": "http://127.0.0.1:1"},
    )
    assert result.returncode == 0, result.stderr
    # Deterministic factual helpers still answer offline.
    for fragment in ("5 + 3 * 2 = 11", "2028 is a leap year.",
                     "The current month is", "The current year is", "UTC+0530"):
        assert fragment in result.stdout
    # No hardcoded conversational replies (the removed anti-pattern).
    for canned in ("You're welcome.", "I appreciate it.", "Good night. Sleep well.",
                   "Mera naam Friday hai."):
        assert canned not in result.stdout
    # Offline social turns degrade gracefully rather than faking intelligence.
    assert "language model is unavailable" in result.stdout


def test_live_ollama_conversational_intelligence(tmp_path):
    """Live local Ollama must generate natural, context-aware conversational replies.

    Skips automatically when no local Ollama server is reachable (e.g. CI).
    """
    import urllib.request

    base = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
    try:
        with urllib.request.urlopen(f"{base}/api/tags", timeout=2) as resp:
            resp.read()
    except Exception:
        pytest.skip("No live local Ollama server available")

    root = Path(__file__).resolve().parents[1]
    text = ("Hi\nWho are you?\nHow are you?\nThank you!\n"
            "Tumhara naam kya hai?\nexit\n")
    result = subprocess.run(
        [sys.executable, str(root / "main.py"), "--mode", "hybrid", "--no-memory"],
        input=text, capture_output=True, text=True, timeout=90,
        env={**os.environ, "HOME": str(tmp_path), "OLLAMA_BASE_URL": base},
    )
    assert result.returncode == 0, result.stderr
    replies = [line.split("friday: ", 1)[1].strip()
               for line in result.stdout.splitlines() if "friday: " in line]
    assert len(replies) >= 5, result.stdout
    # Natural generation, not the removed canned strings.
    for canned in ("You're welcome.", "I appreciate it.", "Good night. Sleep well."):
        assert all(canned not in r for r in replies), result.stdout
    # Identity is conveyed naturally and the Hindi prompt is answered (in any script).
    joined = " ".join(replies).lower()
    assert "friday" in joined
    assert any("friday" in r.lower() or "फ़्राइडे" in r or "फ्राइडे" in r for r in replies)


def test_education_is_not_a_live_hardware_command():
    assert route_macos_intent("What is RAM?", dry_run=True) == (False, None)
    assert route_macos_intent("What is a battery?", dry_run=True) == (False, None)
    for text in ("Show system information", "What is my RAM usage?", "How much RAM is available?"):
        assert route_macos_intent(text, dry_run=True)[1].action_name == "get_hardware_metrics"
