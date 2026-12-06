"""FRIDAY Phase 2.4.1 — Isolation regression suite (defence in depth).

These tests exercise the *discovered escape paths* and execution boundaries that
the Phase 2.4 non-disruptive regression exposed. They prove the strengthened
guard in ``friday.isolation`` fails closed for:

* unrestricted ``python -c`` payloads (nested ``os.system`` / ``subprocess`` /
  ``ctypes`` / ``exec`` / ``eval`` / ``spawn`` ...);
* executables that can run nested commands by name (``env``, ``awk``, ``sed``,
  ``find``, a shell);
* ``os.exec*`` / ``os.spawn*`` / ``os.posix_spawn*`` (background workers);
* ``asyncio.create_subprocess_exec`` / ``_shell`` (async tasks);
* native macOS control module imports (Quartz, AppKit, CoreAudio, ...);
* shell metacharacters smuggled into allowlisted argv.

Every test uses synthetic adapters / instrumented sinks only. No real
system-changing command is executed and the real Mac is never touched.
"""

from __future__ import annotations

import asyncio
import importlib
import os
import subprocess
import sys

import pytest

from friday import isolation
from friday.isolation import (
    SystemActionBlockedError,
    enable,
    get_simulated,
    install,
    is_test_mode,
    uninstall,
)

# ── unrestricted python -c payloads ──────────────────────────────────────────


@pytest.mark.parametrize(
    "code",
    [
        "import os; os.system('osascript -e \"set volume output volume 5\"')",
        "import subprocess; subprocess.run(['osascript', '-e', 'x'])",
        "import ctypes; ctypes.CDLL('/System/Library/Frameworks/CoreAudio.framework/CoreAudio')",
        "__import__('os').system('open -a Terminal')",
        "exec(\"import os\\nos.system('say hi')\")",
        "eval(\"__import__('os').getcwd()\")",
        "import pty; pty.spawn('/bin/zsh')",
        "import asyncio; asyncio.get_event_loop()",
        "import multiprocessing",
        "open('/tmp/x', 'w')",
        "import socket",
        "import requests",
        "os.fork()",
        "os.spawnv(0, '/bin/ls', ['ls'])",
        "os.execv('/bin/ls', ['ls'])",
    ],
)
def test_python_c_nested_execution_blocked(code):
    with pytest.raises(SystemActionBlockedError):
        subprocess.run([sys.executable, "-c", code])


@pytest.mark.parametrize("code", ["print('real')", "pass", "print(1 + 1)"])
def test_python_c_benign_allowed(code):
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert out.returncode == 0


def test_python_script_file_allowed(tmp_path):
    script = tmp_path / "ok.py"
    script.write_text("print('file')\n", encoding="utf-8")
    out = subprocess.run([sys.executable, str(script)], capture_output=True, text=True)
    assert out.returncode == 0
    assert out.stdout.strip() == "file"


# ── nested-execution executables fail closed ─────────────────────────────────


@pytest.mark.parametrize(
    "argv",
    [
        ["env", "osascript", "-e", "x"],
        ["awk", "BEGIN{system(\"osascript -e x\")}"],
        ["sed", "s/a/b/e", "file"],
        ["find", ".", "-exec", "osascript", "{}", ";"],
        ["sh", "-c", "osascript -e x"],
        ["bash", "-c", "open -a Terminal"],
        ["zsh", "-c", "say hi"],
    ],
)
def test_nested_execution_commands_blocked(argv):
    with pytest.raises(SystemActionBlockedError):
        subprocess.run(argv)


def test_env_command_not_in_allowlist():
    assert isolation._classify(["env", "FOO=1", "git", "status"]) == "block"


def test_shell_metacharacter_in_allowlisted_args_blocked():
    with pytest.raises(SystemActionBlockedError):
        subprocess.run(["git", "status; osascript -e x"])
    with pytest.raises(SystemActionBlockedError):
        subprocess.run(["git", "log && open -a Terminal"])


# ── os.exec* family ──────────────────────────────────────────────────────────


def test_exec_osascript_blocked():
    with pytest.raises(SystemActionBlockedError):
        os.execv("osascript", ["osascript", "-e", "x"])
    assert get_simulated().exec_events


def test_exec_unknown_blocked():
    with pytest.raises(SystemActionBlockedError):
        os.execlp("mystery_binary_zzz", "mystery_binary_zzz")


def test_exec_allowlisted_routes_to_original(monkeypatch):
    calls = {}

    def fake_execv(path, args):
        calls["path"] = path
        calls["args"] = args
        return 0

    monkeypatch.setitem(isolation._ORIGINALS, "execv", fake_execv)
    os.execv("git", ["git", "status"])
    assert calls["path"] == "git"


def test_exec_allowlisted_validates_args(monkeypatch):
    monkeypatch.setitem(isolation._ORIGINALS, "execv", lambda p, a: 0)
    with pytest.raises(SystemActionBlockedError):
        os.execv("git", ["git", "status; rm -rf /"])


# ── os.spawn* / posix_spawn family ───────────────────────────────────────────


def test_spawn_osascript_simulated():
    rc = os.spawnv(0, "osascript", ["osascript", "-e", "x"])
    assert rc == 0
    assert get_simulated().actions


def test_spawn_unknown_blocked():
    with pytest.raises(SystemActionBlockedError):
        os.spawnv(0, "mystery_binary_zzz", ["mystery_binary_zzz"])


def test_posix_spawn_osascript_simulated():
    rc = os.posix_spawn("osascript", ["osascript", "-e", "x"], os.environ)
    assert rc == 0
    assert get_simulated().actions


def test_posix_spawn_unknown_blocked():
    with pytest.raises(SystemActionBlockedError):
        os.posix_spawn("mystery_binary_zzz", ["mystery_binary_zzz"], os.environ)


def test_posix_spawn_allowlisted_routes(monkeypatch):
    monkeypatch.setitem(
        isolation._ORIGINALS, "posix_spawn",
        lambda path, argv, env=None, **k: 7,
    )
    assert os.posix_spawn("git", ["git", "status"], os.environ) == 7


# ── asyncio subprocess ───────────────────────────────────────────────────────


def test_asyncio_exec_osascript_simulated():
    async def run():
        proc = await asyncio.create_subprocess_exec("osascript", "-e", "x")
        return proc

    proc = asyncio.run(run())
    assert proc.returncode == 0
    assert get_simulated().async_events


def test_asyncio_exec_unknown_blocked():
    async def run():
        await asyncio.create_subprocess_exec("mystery_binary_zzz")

    with pytest.raises(SystemActionBlockedError):
        asyncio.run(run())


def test_asyncio_shell_osascript_simulated():
    async def run():
        return await asyncio.create_subprocess_shell("osascript -e 'set volume 5'")

    proc = asyncio.run(run())
    assert proc.returncode == 0
    assert get_simulated().async_events


def test_asyncio_shell_unknown_blocked():
    async def run():
        await asyncio.create_subprocess_shell("mystery_binary_zzz --flag")

    with pytest.raises(SystemActionBlockedError):
        asyncio.run(run())


# ── native module import blocking ────────────────────────────────────────────


@pytest.mark.parametrize(
    "mod", ["Quartz", "AppKit", "CoreAudio", "CoreWLAN", "ScriptingBridge"]
)
def test_native_control_import_blocked(mod):
    sys.modules.pop(mod, None)
    with pytest.raises(SystemActionBlockedError):
        importlib.import_module(mod)
    assert mod in get_simulated().native_import_events or any(
        mod in e for e in get_simulated().native_import_events
    )


def test_native_finder_removed_on_uninstall():
    try:
        uninstall()
        assert isolation._NATIVE_FINDER is None
        assert not any(
            isinstance(f, isolation._NativeBlockFinder) for f in sys.meta_path
        )
    finally:
        install()
    assert any(isinstance(f, isolation._NativeBlockFinder) for f in sys.meta_path)


# ── child process inheritance & fail-closed ──────────────────────────────────


def test_child_inherits_and_blocks_nested_python(tmp_path):
    # A child that tries to escape via python -c is itself blocked by the guard.
    script = tmp_path / "escape.py"
    script.write_text(
        "import friday, subprocess, sys\n"
        "try:\n"
        "    subprocess.run([sys.executable, '-c', "
        "\"import os; os.system('say hi')\"])\n"
        "except Exception as e:\n"
        "    print(type(e).__name__)\n",
        encoding="utf-8",
    )
    env = dict(os.environ)
    root = os.path.dirname(os.path.dirname(isolation.__file__))
    env["PYTHONPATH"] = root + os.pathsep + env.get("PYTHONPATH", "")
    out = subprocess.run(
        [sys.executable, str(script)], capture_output=True, text=True, env=env
    )
    assert out.returncode == 0, out.stderr
    assert "SystemActionBlockedError" in out.stdout


# ── safe entrypoint / enable ─────────────────────────────────────────────────


def test_enable_forces_test_mode(monkeypatch):
    monkeypatch.delenv("FRIDAY_TEST_MODE", raising=False)
    assert enable() is True
    assert is_test_mode() is True


def test_safe_entrypoint_module_importable():
    root = os.path.dirname(os.path.dirname(os.path.dirname(isolation.__file__)))
    scripts = os.path.join(root, "scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    import safe_entrypoint

    assert safe_entrypoint.enable_isolation() is True


# ── allowlist integrity ──────────────────────────────────────────────────────


def test_allowlist_excludes_nested_exec_executables():
    for exe in ("env", "awk", "sed", "find", "sh", "bash", "zsh"):
        assert exe not in isolation._ALLOWED_COMMANDS
        assert isolation._classify([exe]) == "block"


def test_simulated_commands_still_simulated():
    for exe in ("osascript", "open", "pmset", "screencapture", "say"):
        assert isolation._classify([exe]) == "simulate"


def test_allowed_commands_still_allowed():
    for exe in ("git", "pytest", "ruff", "python3", "ls"):
        assert isolation._classify([exe]) == "allow"
