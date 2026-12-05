"""Regression tests for Friday CLI launcher and core dependencies."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from friday import __version__
from friday.cli import build_parser


def test_core_dependencies_importable():
    """Verify essential runtime libraries required by Friday import cleanly."""
    import bs4
    import groq
    import numpy
    import psutil
    import requests

    assert hasattr(requests, "get")
    assert hasattr(bs4, "BeautifulSoup")
    assert hasattr(numpy, "ndarray")
    assert hasattr(groq, "Groq")
    assert hasattr(psutil, "process_iter")


def test_cli_parser_activation_argument():
    """Verify that 'm' (manual/interactive) is accepted as activation argument."""
    parser = build_parser()
    args = parser.parse_args(["m"])
    assert args.activation == "m"

    # With no positional arg, activation defaults to None
    args_empty = parser.parse_args([])
    assert args_empty.activation is None


def test_cli_parser_version_flag(capsys):
    """Verify --version returns Friday version and exits with 0."""
    parser = build_parser()
    with pytest.raises(SystemExit) as exc:
        parser.parse_args(["--version"])
    assert exc.value.code == 0
    captured = capsys.readouterr()
    assert __version__ in captured.out


def test_cli_parser_help_flag(capsys):
    """Verify --help and -h return usage documentation."""
    parser = build_parser()
    with pytest.raises(SystemExit) as exc:
        parser.parse_args(["-h"])
    assert exc.value.code == 0
    captured = capsys.readouterr()
    assert "usage: friday" in captured.out
    assert "activation" in captured.out or "optional 'm' shortcut" in captured.out.lower()


def test_cli_launcher_invocation_subprocesses():
    """Verify executing python main.py with --version and -h runs successfully in subprocess."""
    repo_root = Path(__file__).resolve().parent.parent
    main_py = repo_root / "main.py"
    assert main_py.exists()

    # Test main.py --version
    res_version = subprocess.run(
        [sys.executable, str(main_py), "--version"],
        capture_output=True,
        text=True,
        cwd=str(repo_root),
        check=False,
    )
    assert res_version.returncode == 0
    assert __version__ in res_version.stdout

    # Test main.py -h
    res_help = subprocess.run(
        [sys.executable, str(main_py), "-h"],
        capture_output=True,
        text=True,
        cwd=str(repo_root),
        check=False,
    )
    assert res_help.returncode == 0
    assert "usage: friday" in res_help.stdout


def test_core_package_modules_import_cleanly():
    """Verify all internal Friday modules import using proper package namespace."""
    import friday
    import friday.app
    import friday.brain
    import friday.browser.engine
    import friday.browser.security
    import friday.browser_manager
    import friday.cli
    import friday.commands
    import friday.contacts
    import friday.intent_parser
    import friday.llm_router
    import friday.logger
    import friday.macos.applescript_automation
    import friday.macos.apps_windows
    import friday.macos.desktop_context
    import friday.macos.document_intelligence
    import friday.macos.media_capture
    import friday.macos.ocr
    import friday.macos.redaction
    import friday.macos.registry
    import friday.macos.router
    import friday.macos.shortcuts_automation
    import friday.macos.system_settings
    import friday.macos.workflows
    import friday.maps
    import friday.memory.intelligence
    import friday.memory.local
    import friday.memory.memory_manager
    import friday.memory.sync
    import friday.network.credentials
    import friday.network.gateway
    import friday.network.realtime
    import friday.network.research
    import friday.network.search
    import friday.network.website
    import friday.news
    import friday.personality
    import friday.plugin_loader
    import friday.reminder
    import friday.runtime_mode
    import friday.sandbox.file_manager
    import friday.security.action_guard
    import friday.security.path_validator
    import friday.security.permission_manager
    import friday.security.privacy_guard
    import friday.time_date
    import friday.weather

    assert friday.__version__ is not None
    assert callable(friday.cli.main)
    assert callable(friday.app.run_friday)


def test_cli_launcher_from_diverse_working_directories(tmp_path):
    """Verify executing main.py works seamlessly from home, workspace, or arbitrary temp directories."""
    repo_root = Path(__file__).resolve().parent.parent
    main_py = repo_root / "main.py"

    candidate_dirs = [
        str(Path.home()),
        str(repo_root),
        str(tmp_path),
    ]

    for cwd in candidate_dirs:
        # Check --version
        proc_v = subprocess.run(
            [sys.executable, str(main_py), "--version"],
            capture_output=True,
            text=True,
            cwd=cwd,
            check=False,
        )
        assert proc_v.returncode == 0, f"Failed --version from {cwd}: {proc_v.stderr}"
        assert __version__ in proc_v.stdout

        # Check -h
        proc_h = subprocess.run(
            [sys.executable, str(main_py), "-h"],
            capture_output=True,
            text=True,
            cwd=cwd,
            check=False,
        )
        assert proc_h.returncode == 0, f"Failed -h from {cwd}: {proc_h.stderr}"
        assert "usage: friday" in proc_h.stdout

        # Check interactive dry-run 'm' with empty stdin (instant exit).
        # Isolate from host audio hardware so a real microphone cannot make the
        # CLI block on capture; this exercises the deterministic no-mic fallback.
        shadow = tmp_path / "no_audio_shadow"
        shadow.mkdir(exist_ok=True)
        (shadow / "sounddevice.py").write_text(
            "raise ImportError('audio hardware disabled for test isolation')\n"
        )
        env = dict(os.environ)
        env["PYTHONPATH"] = str(shadow) + os.pathsep + env.get("PYTHONPATH", "")
        proc_m = subprocess.run(
            [sys.executable, str(main_py), "m"],
            input="",
            capture_output=True,
            text=True,
            cwd=cwd,
            env=env,
            # Bounded cold-start budget: the app imports the full audio/LLM
            # stack, which can exceed 10 s under heavy system swap (8 GB M1).
            # The assertion (clean exit + expected banner) is unchanged.
            timeout=25,
            check=False,
        )
        assert proc_m.returncode == 0, f"Failed 'm' activation from {cwd}: {proc_m.stderr}"
        assert "FRIDAY" in proc_m.stdout or "admin:" in proc_m.stdout

