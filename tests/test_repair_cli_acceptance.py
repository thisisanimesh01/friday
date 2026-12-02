import os
import subprocess
import sys
from pathlib import Path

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
    monkeypatch.setattr(app, "execute_command", lambda *_: "No legacy action.")
    turns = iter(("sleep", "no", "sleep", "yes", "yes", "exit"))
    monkeypatch.setattr("builtins.input", lambda _: next(turns))
    app.run_friday()
    assert "Confirmation required" in capsys.readouterr().out
    sleep.assert_called_once_with()


def test_explicit_project_fact_survives_immediate_exit_and_forget(tmp_path):
    import shutil

    root = Path(__file__).resolve().parents[1]
    shutil.copy(root / "main.py", tmp_path / "main.py")
    shutil.copytree(root / "src", tmp_path / "src", ignore=shutil.ignore_patterns("*.db", "__pycache__"))
    home = tmp_path / "home"
    home.mkdir()

    def run(*turns):
        response = subprocess.run(
            [sys.executable, str(tmp_path / "main.py"), "--mode", "offline"],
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
