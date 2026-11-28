"""Regression tests for Friday CLI launcher and core dependencies."""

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
