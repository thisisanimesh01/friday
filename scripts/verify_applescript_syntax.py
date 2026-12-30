#!/usr/bin/env python3
"""Verify embedded AppleScript templates compile without executing them.

Templates are extracted with the ``ast`` module from ``_script(...)`` call
sites in ``src/friday/macos/apps_windows.py``.  Each template body is checked
by compiling PREAMBLE + body with osascript.  A deliberate ``error`` statement
is inserted after the preamble so execution halts before any template body
runs; this keeps the check syntax-only (no AppleScript mutation is executed).
"""
from __future__ import annotations

import ast
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TARGET = ROOT / "src" / "friday" / "macos" / "apps_windows.py"

PREAMBLE = (
    'set raw to system attribute("FRIDAY_PARAMS")\n'
    "set AppleScript's text item delimiters to character id 31\n"
    "set parts to text items of raw\n"
)
HALT = 'error "FRIDAY_APPLESCRIPT_SYNTAX_CHECK_ONLY"\n'

SYNTAX_ERROR_PATTERNS = (
    "syntax error",
    "script error: Expected",
)


def extract_templates(source: str) -> list[tuple[int, str]]:
    """Return (lineno, body) for every string literal passed to ``_script``."""
    tree = ast.parse(source)
    templates: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        if not (isinstance(node.func, ast.Name) and node.func.id == "_script"):
            continue
        if not node.args or not isinstance(node.args[0], ast.Constant):
            continue
        if not isinstance(node.args[0].value, str):
            continue
        templates.append((node.lineno, node.args[0].value))
    return templates


def syntax_problem(output: str) -> str | None:
    for pattern in SYNTAX_ERROR_PATTERNS:
        if pattern in output:
            return pattern
    return None


def check_template(body: str) -> tuple[bool, str]:
    full = PREAMBLE + HALT + body
    env = dict(os.environ)
    env["FRIDAY_PARAMS"] = "syntax-check"
    try:
        result = subprocess.run(
            ["osascript", "-e", full],
            capture_output=True,
            text=True,
            timeout=5,
            env=env,
        )
    except FileNotFoundError:
        return False, "osascript is not available"
    except subprocess.TimeoutExpired:
        return False, "osascript timed out"
    output = (result.stderr or "") + (result.stdout or "")
    problem = syntax_problem(output)
    if problem is not None:
        return False, f"SYNTAX PROBLEM: {output.strip()[:160]}"
    return True, "compiled OK (syntax-only)"


def main(argv: list[str]) -> int:
    targets = [Path(arg) for arg in argv[1:]] or [DEFAULT_TARGET]
    all_ok = True
    total = 0
    for target in targets:
        if not target.exists():
            print(f"{target}: file not found")
            all_ok = False
            continue
        templates = extract_templates(target.read_text())
        print(f"{target}: found {len(templates)} embedded AppleScript templates")
        for index, (lineno, body) in enumerate(templates, 1):
            total += 1
            ok, detail = check_template(body)
            status = "OK" if ok else "SYNTAX ERROR"
            print(f"  Template {index} (line {lineno}): {status} - {detail}")
            if not ok:
                all_ok = False
    print(f"Checked {total} template(s).")
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
