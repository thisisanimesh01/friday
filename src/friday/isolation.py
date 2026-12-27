"""Centralized, fail-closed automated-testing isolation for FRIDAY.

The user reported that unattended development and automated testing repeatedly
changed the Mac's appearance, volume and mute state and opened Terminal windows.
Root cause: large parts of the test suite call the real macOS action adapters
(``friday.macos.*``) directly, and those adapters shell out to ``osascript`` /
``pmset`` / ``networksetup`` / ``open`` / ``shortcuts`` without any mock.

This module installs a single, centralized guard at the OS execution boundary.
It is activated automatically whenever ``FRIDAY_TEST_MODE`` is truthy and is
inherited by child processes (CLI subprocess tests, background workers, async
tasks) because it is installed at package import time.

Behaviour while isolation is active (defence in depth):

* A small allowlist of non-disruptive development commands (git, pytest, ruff,
  python, ...) executes for real, **but only with validated arguments**: shell
  metacharacters and nested-execution payloads (``python -c`` that imports
  ``os``/``subprocess``/``ctypes`` or calls ``exec``/``eval``/``spawn`` ...) are
  rejected. Allowing an executable by name never permits unsafe nested
  execution.
* Known macOS system-control commands are routed to a deterministic in-memory
  simulator (:class:`SimulatedMacOS`). The requested action is recorded and
  simulated state is mutated; the real machine is never touched.
* ``os.exec*`` / ``os.spawn*`` / ``os.posix_spawn*`` and
  ``asyncio.create_subprocess_*`` are guarded too, so background workers and
  async tasks cannot escape the boundary.
* Importing native macOS control modules (Quartz, AppKit, CoreAudio, ...) is
  blocked, so native adapters cannot bypass the subprocess guard.
* Anything unclassified fails closed by raising :class:`SystemActionBlockedError`.

Normal user-operated FRIDAY runtime is unaffected: the guard is a no-op unless
``FRIDAY_TEST_MODE`` is set. Physical integration testing must be performed
separately, under explicit user authorization and supervision.

This is *process* isolation for the FRIDAY Python process and its children. It
is **not** an OS sandbox and it cannot constrain an independent coding agent
(e.g. Kilo Code) that runs its own shell outside this process; that requires
external command-approval configuration on the agent side.
"""

from __future__ import annotations

import asyncio
import os
import shlex
import subprocess
import sys
import threading
from dataclasses import dataclass, field
from typing import Any

__all__ = [
    "SystemActionBlockedError",
    "SimulatedMacOS",
    "is_test_mode",
    "install",
    "uninstall",
    "is_installed",
    "enable",
    "reset_simulated_state",
    "get_simulated",
    "simulated_action_count",
]

_TRUTHY = {"1", "true", "yes", "on"}

# Non-disruptive development / read-only commands that may run for real.
# NOTE: `env`, `awk`, `sed`, `find`, `sh`, `bash`, `zsh` are intentionally NOT
# here: each can execute nested/arbitrary commands (`env <cmd>`, `awk
# 'BEGIN{system(...)}'`, `find -exec`, `sed 'e'`, a shell) and therefore cannot
# be allowed by executable name alone. They fail closed.
_ALLOWED_COMMANDS: frozenset[str] = frozenset(
    {
        "git",
        "gh",
        "pytest",
        "ruff",
        "ls",
        "pwd",
        "which",
        "echo",
        "cat",
        "head",
        "tail",
        "grep",
        "rg",
        "true",
        "false",
        "test",
        "printenv",
        "date",
        "uname",
        "sw_vers",
        "df",
        "du",
        "ps",
        "whoami",
        "id",
        "shasum",
        "md5",
        "diff",
        "sort",
        "uniq",
        "wc",
        "cut",
        "tr",
        "jq",
        "sleep",
    }
)

# macOS system-control / native commands that must be simulated, never executed.
_SIMULATED_COMMANDS: frozenset[str] = frozenset(
    {
        "osascript",
        "open",
        "pmset",
        "networksetup",
        "blueutil",
        "brightness",
        "SwitchAudioSource",
        "system_profiler",
        "say",
        "afplay",
        "screencapture",
        "tccutil",
        "defaults",
        "launchctl",
        "killall",
        "pkill",
        "kill",
        "shortcuts",
        "swift",
        "xcrun",
        "caffeinate",
        "displayplacer",
        "code",
        "subl",
        "atom",
        "pgrep",
        "sysctl",
        "spotify",
    }
)

# Native macOS control modules blocked at import time (defence in depth so a
# native adapter cannot bypass the subprocess boundary). Deliberately excludes
# broad/benign frameworks (Foundation, Cocoa, objc) to avoid breaking unrelated
# imports; nothing in FRIDAY imports the blocked set.
_NATIVE_BLOCKED: frozenset[str] = frozenset(
    {
        "Quartz",
        "AppKit",
        "CoreAudio",
        "CoreGraphics",
        "CoreWLAN",
        "IOBluetooth",
        "SystemConfiguration",
        "IOKit",
        "ServiceManagement",
        "Carbon",
        "HIServices",
        "ScriptingBridge",
        "CoreDisplay",
        "AVFoundation",
        "ScreenCaptureKit",
    }
)

# Shell metacharacters that must never appear in an allowlisted argv (they only
# matter for nested execution; argv lists are not shell-interpreted, but we
# reject them as defence in depth).
_SHELL_META = (";", "&&", "||", "`", "$(")

# Substrings that make a `python -c` payload unsafe (nested execution / escape).
_PY_DANGEROUS = (
    "os.system",
    "os.popen",
    "subprocess",
    "exec(",
    "eval(",
    "ctypes",
    "pty.",
    "pty.spawn",
    "spawn",
    "__import__",
    "import os",
    "import subprocess",
    "import socket",
    "import requests",
    "import urllib",
    "import http",
    "import asyncio",
    "import multiprocessing",
    "open(",
    "socket.",
    "requests.",
    "urllib.",
    "http.client",
    "asyncio.",
    "multiprocessing.",
    "os.exec",
    "os.spawn",
    "os.fork",
    "compile(",
)


class SystemActionBlockedError(PermissionError):
    """Raised when an unclassified system-changing command is attempted."""


@dataclass
class SimulatedMacOS:
    """Deterministic, in-memory double for the macOS system-control surface.

    Tests interact with this state instead of the real machine. Every requested
    action is appended to :attr:`actions` so isolation can be verified.
    """

    appearance_dark: bool = False
    appearance_automatic: bool = False
    volume: int = 50
    muted: bool = False
    brightness: int = 75
    wifi_power: bool = True
    bluetooth_power: bool = True
    focus_mode: bool = False
    running_apps: list[str] = field(default_factory=lambda: ["Finder", "Terminal"])
    frontmost_app: str = "Finder"
    launched_apps: list[str] = field(default_factory=list)
    quit_apps: list[str] = field(default_factory=list)
    terminal_launches: list[str] = field(default_factory=list)
    notifications: list[dict[str, Any]] = field(default_factory=list)
    media_events: list[str] = field(default_factory=list)
    window_events: list[str] = field(default_factory=list)
    keystrokes: list[str] = field(default_factory=list)
    power_events: list[str] = field(default_factory=list)
    camera_events: list[str] = field(default_factory=list)
    screenshot_events: list[str] = field(default_factory=list)
    microphone_events: list[str] = field(default_factory=list)
    speaker_events: list[str] = field(default_factory=list)
    clipboard_events: list[str] = field(default_factory=list)
    browser_events: list[str] = field(default_factory=list)
    scheduled_events: list[str] = field(default_factory=list)
    network_events: list[str] = field(default_factory=list)
    shortcut_events: list[str] = field(default_factory=list)
    blocked_commands: list[str] = field(default_factory=list)
    exec_events: list[str] = field(default_factory=list)
    async_events: list[str] = field(default_factory=list)
    native_import_events: list[str] = field(default_factory=list)
    actions: list[list[str]] = field(default_factory=list)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def record(self, argv: list[str]) -> None:
        with self._lock:
            self.actions.append(list(argv))

    def reset(self) -> None:
        with self._lock:
            self.appearance_dark = False
            self.appearance_automatic = False
            self.volume = 50
            self.muted = False
            self.brightness = 75
            self.wifi_power = True
            self.bluetooth_power = True
            self.focus_mode = False
            self.running_apps = ["Finder", "Terminal"]
            self.frontmost_app = "Finder"
            for attr in (
                "launched_apps",
                "quit_apps",
                "terminal_launches",
                "notifications",
                "media_events",
                "window_events",
                "keystrokes",
                "power_events",
                "camera_events",
                "screenshot_events",
                "microphone_events",
                "speaker_events",
                "clipboard_events",
                "browser_events",
                "scheduled_events",
                "network_events",
                "shortcut_events",
                "blocked_commands",
                "exec_events",
                "async_events",
                "native_import_events",
                "actions",
            ):
                getattr(self, attr).clear()


_SIMULATED: SimulatedMacOS = SimulatedMacOS()
_STATE_LOCK = threading.Lock()
_ORIGINALS: dict[str, Any] = {}
_INSTALLED = False
_NATIVE_FINDER: Any = None


def is_test_mode() -> bool:
    """Return True when automated-testing isolation is requested."""
    return os.getenv("FRIDAY_TEST_MODE", "").strip().lower() in _TRUTHY


def get_simulated() -> SimulatedMacOS:
    """Return the process-wide simulated macOS state."""
    return _SIMULATED


def reset_simulated_state() -> None:
    """Reset all simulated state (used between tests for order independence)."""
    _SIMULATED.reset()


def simulated_action_count() -> int:
    """Return the number of recorded simulated actions."""
    return len(_SIMULATED.actions)


def is_installed() -> bool:
    return _INSTALLED


# ── Classification ───────────────────────────────────────────────────────────


def _classify(argv: list[str]) -> str:
    if not argv:
        return "block"
    exe = os.path.basename(str(argv[0]))
    low = exe.lower()
    if low.startswith("python"):
        return "allow"
    if exe in _ALLOWED_COMMANDS:
        return "allow"
    if exe in _SIMULATED_COMMANDS:
        return "simulate"
    return "block"


def _block(argv: list[str], reason: str) -> None:
    _SIMULATED.blocked_commands.append(" ".join(str(a) for a in argv))
    raise SystemActionBlockedError(
        f"Blocked unsafe system command in test mode ({reason}): {argv!r}"
    )


def _validate_argv(argv: list[str]) -> None:
    """Reject argument-level nested execution for allowlisted executables.

    Allowing an executable by name must never permit unsafe arguments or nested
    execution. This is the argument-validation half of defence in depth.
    """
    if not argv:
        return
    exe = os.path.basename(str(argv[0])).lower()
    rest = [str(a) for a in argv[1:]]
    for a in rest:
        for tok in _SHELL_META:
            if tok in a:
                _block(argv, f"shell metacharacter {tok!r} in arguments")
    if exe.startswith("python"):
        for i, a in enumerate(rest):
            if a in ("-c", "--command"):
                code = rest[i + 1] if i + 1 < len(rest) else ""
                low = code.lower()
                for tok in _PY_DANGEROUS:
                    if tok in low:
                        _block(argv, f"python -c payload contains {tok!r}")


# ── Simulated command responses ──────────────────────────────────────────────


def _osascript_response(script: str, env: dict[str, str] | None = None) -> tuple[int, str, str]:
    s = script.lower()
    if s.startswith('application id "') and s.endswith('" is running'):
        bundle_id = script.split('"')[1]
        return 0, ("true\n" if bundle_id in _SIMULATED.launched_apps else "false\n"), ""
    params = (env or {}).get("FRIDAY_PARAMS", "").split("\x1f")
    if "every application process whose bundle identifier is" in s and "processmatches" in s:
        bundle_id = params[0] if params else ""
        return 0, ("true\n" if bundle_id in _SIMULATED.launched_apps else "false\n"), ""
    if (
        "every application process whose name is (my appname)" in s
        or "every process whose name is appname" in s
    ):
        app_name = params[0] if params else ""
        simulated_names = {
            "com.apple.finder": "Finder",
            "com.apple.terminal": "Terminal",
            "com.apple.calculator": "Calculator",
            "com.apple.safari": "Safari",
            "com.microsoft.vscode": "Visual Studio Code",
        }
        running_name = next(
            (
                simulated_names.get(target.casefold(), target.rsplit(".", 1)[-1])
                for target in _SIMULATED.launched_apps
                if target.casefold() == app_name.casefold()
                or simulated_names.get(target.casefold(), target.rsplit(".", 1)[-1]).casefold()
                == app_name.casefold()
            ),
            None,
        )
        if running_name is None:
            return 0, "false\n", ""
        bundle_id = next(
            (
                target
                for target in _SIMULATED.launched_apps
                if simulated_names.get(target.casefold(), target.rsplit(".", 1)[-1]).casefold()
                == app_name.casefold()
            ),
            "",
        )
        return 0, f"true\x1f4321\x1f{bundle_id}\x1ftrue\x1ffalse\n", ""
    if "output muted" in s and ("output volume of (get volume settings)" in s or "output volume of audiosettings" in s):
        return 0, f"{_SIMULATED.volume},{'true' if _SIMULATED.muted else 'false'}\n", ""
    if "output volume of (get volume settings)" in s:
        return 0, f"{_SIMULATED.volume}\n", ""
    if "set volume output volume" in s:
        try:
            _SIMULATED.volume = max(0, min(100, int(s.split("volume")[-1].strip())))
        except ValueError:
            pass
        return 0, "", ""
    if "set volume output muted" in s:
        _SIMULATED.muted = "true" in s.split("muted")[-1]
        return 0, "", ""
    if "get dark mode" in s:
        return 0, ("true" if _SIMULATED.appearance_dark else "false") + "\n", ""
    if "set dark mode to" in s:
        _SIMULATED.appearance_dark = "true" in s.split("to")[-1]
        return 0, "", ""
    if "display notification" in s:
        _SIMULATED.notifications.append({"script": script.strip()})
        return 0, "", ""
    if "playpause" in s or "to play" in s or "to pause" in s:
        _SIMULATED.media_events.append(script.strip())
        return 0, "", ""
    if "current track" in s:
        return 0, "Friday Test Track by Test Artist\n", ""
    if "get name of every process whose visible is true" in s:
        return 0, ", ".join(_SIMULATED.running_apps) + "\n", ""
    if "frontmost is true" in s and "get name" in s:
        return 0, _SIMULATED.frontmost_app + "\n", ""
    if "get id of" in s:
        return 0, "", ""
    if "to activate" in s:
        _SIMULATED.frontmost_app = "Activated"
        return 0, "", ""
    if "to quit" in s:
        _SIMULATED.quit_apps.append(script.strip())
        return 0, "", ""
    if "set visible" in s and "false" in s:
        _SIMULATED.window_events.append("hide:" + script.strip())
        return 0, "", ""
    if "miniaturized" in s or "axminimized" in s:
        _SIMULATED.window_events.append("minimize:" + script.strip())
        return 0, "", ""
    if "key code" in s:
        _SIMULATED.keystrokes.append(script.strip())
        return 0, "", ""
    if "to sleep" in s:
        _SIMULATED.power_events.append("sleep")
        return 0, "", ""
    if "to restart" in s:
        _SIMULATED.power_events.append("restart")
        return 0, "", ""
    if "to shut down" in s:
        _SIMULATED.power_events.append("shutdown")
        return 0, "", ""
    # Any other AppleScript is simulated as a benign success (never executed).
    return 0, "", ""


def _generic_response(argv: list[str]) -> tuple[int, str, str]:
    exe = os.path.basename(str(argv[0]))
    rest = " ".join(argv[1:])
    low = rest.lower()
    if exe == "pmset":
        if "batt" in low:
            return 0, "Now drawing from 'AC Power'\n -InternalBattery-0 (id=123) 100%; charging;\n", ""
        if "therm" in low:
            return 0, "Note: No thermal warning level has been recorded\n", ""
        return 0, "", ""
    if exe == "brightness":
        if argv[1:] == ["-l"]:
            return 0, f"display 0: main, built-in\ndisplay 0: brightness {_SIMULATED.brightness / 100}\n", ""
        if len(argv) == 4 and argv[1:3] == ["-d", "0"]:
            _SIMULATED.brightness = round(float(argv[3]) * 100)
            return 0, "", ""
        return 1, "", "Unsupported simulated display"
    if exe == "networksetup":
        if "getairportpower" in low:
            return 0, "Wi-Fi Power: On\n", ""
        if "getairportnetwork" in low:
            return 0, "Current Wi-Fi Network: FridayNet\n", ""
        _SIMULATED.network_events.append(rest)
        return 0, "", ""
    if exe == "blueutil":
        return 0, "1\n", ""
    if exe == "sysctl":
        return 0, "Apple M1\n", ""
    if exe == "system_profiler":
        return 0, "", ""
    if exe == "defaults":
        if argv[1:] == ["read", "-g", "AppleInterfaceStyleSwitchesAutomatically"]:
            return 0, ("true\n" if _SIMULATED.appearance_automatic else "false\n"), ""
        if (
            len(argv) == 6
            and argv[1:5] == ["write", "-g", "AppleInterfaceStyleSwitchesAutomatically", "-bool"]
            and argv[5].casefold() in {"true", "false"}
        ):
            _SIMULATED.appearance_automatic = argv[5].casefold() == "true"
            return 0, "", ""
        return 1, "", "Unsupported simulated defaults request."
    if exe == "shortcuts":
        if "list" in low:
            return 0, "Charger Sound\nOpen Workspace\n", ""
        _SIMULATED.shortcut_events.append(rest)
        return 0, "", ""
    if exe in ("open", "code", "subl", "atom"):
        target = argv[-1] if len(argv) > 1 else ""
        _SIMULATED.launched_apps.append(target)
        return 0, "", ""
    if exe == "screencapture":
        _SIMULATED.screenshot_events.append(rest)
        return 0, "", ""
    if exe in ("say", "afplay"):
        _SIMULATED.speaker_events.append(exe + ":" + rest)
        return 0, "", ""
    if exe in ("kill", "killall", "pkill"):
        _SIMULATED.power_events.append(exe + ":" + rest)
        return 0, "", ""
    if exe == "pgrep":
        return 1, "", ""
    # Simulated command with no specific model: benign success, never executed.
    return 0, "", ""


def _simulate(argv: list[str], env: dict[str, str] | None = None) -> tuple[int, str, str]:
    _SIMULATED.record(argv)
    exe = os.path.basename(str(argv[0]))
    if exe == "osascript":
        script = argv[argv.index("-e") + 1] if "-e" in argv else " ".join(argv[1:])
        if script == "on run argv\nreturn item 1 of argv\nend run" and argv[-2] == "--":
            return 0, argv[-1] + "\n", ""
        return _osascript_response(script, env)
    return _generic_response(argv)


# ── Fake process objects ─────────────────────────────────────────────────────


class _FakePopen:
    """Minimal Popen stand-in for simulated commands."""

    def __init__(self, argv: list[str], returncode: int, stdout: str, stderr: str):
        self.args = list(argv)
        self.returncode = returncode
        self._stdout = stdout
        self._stderr = stderr
        self.pid = -1

    @property
    def stdout(self):  # pragma: no cover - trivial
        return self._stdout

    @property
    def stderr(self):  # pragma: no cover - trivial
        return self._stderr

    def communicate(self, input=None, timeout=None):  # noqa: A002 - match stdlib
        return self._stdout, self._stderr

    def wait(self, timeout=None):
        return self.returncode

    def poll(self):
        return self.returncode

    def kill(self):  # pragma: no cover - trivial
        pass

    def terminate(self):  # pragma: no cover - trivial
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class _FakeAsyncProc:
    """Minimal asyncio subprocess stand-in for simulated commands."""

    def __init__(self, argv: list[str], returncode: int = 0):
        self.args = list(argv)
        self.returncode = returncode
        self.pid = -1

    async def communicate(self, input=None):  # noqa: A002 - match stdlib
        return b"", b""

    async def wait(self):
        return self.returncode

    def terminate(self):  # pragma: no cover - trivial
        pass

    def kill(self):  # pragma: no cover - trivial
        pass


def _completed(argv: list[str], rc: int, out: str, err: str) -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess(list(argv), rc, out, err)


# Capture the real Popen before any patching so the guard class can subclass it
# (third-party libraries such as yt_dlp subclass subprocess.Popen at import).
_REAL_POPEN = subprocess.Popen


class _GuardPopen(_REAL_POPEN):  # type: ignore[misc,valid-type]
    """Subclassable Popen proxy that guards the OS execution boundary.

    * Direct instantiation (``type(self) is _GuardPopen``) is classified and,
      for simulated commands, returns a :class:`_FakePopen` without spawning a
      real process. Allowlisted commands run for real only after argument
      validation. Unclassified commands fail closed.
    * Subclasses (e.g. ``yt_dlp.utils._utils.Popen``) fall through to the real
      Popen so third-party subclassing keeps working; such libraries only ever
      launch their own trusted binaries.
    """

    def __new__(cls, argv, *args, **kwargs):
        if cls is _GuardPopen:
            argv_list = list(argv) if isinstance(argv, (list, tuple)) else [str(argv)]
            kind = _classify(argv_list)
            if kind == "simulate":
                rc, out, err = _simulate(argv_list)
                return _FakePopen(argv_list, rc, out, err)
            if kind == "block":
                _SIMULATED.blocked_commands.append(" ".join(argv_list))
                raise SystemActionBlockedError(
                    f"Blocked unclassified system command in test mode: {argv_list!r}"
                )
        return super().__new__(cls)

    def __init__(self, argv, *args, **kwargs):
        if type(self) is _GuardPopen:
            argv_list = list(argv) if isinstance(argv, (list, tuple)) else [str(argv)]
            kind = _classify(argv_list)
            if kind == "allow":
                _validate_argv(argv_list)
                # A caller may deliberately strip the parent environment. Reapply
                # isolation only, never credentials, parent DB paths or state roots.
                if kwargs.get("env"):
                    from friday import _storage
                    _storage.check_mode()
                    if _storage.MODE != "production":
                        kwargs["env"] = dict(kwargs["env"], FRIDAY_TEST_MODE="1",
                                             FRIDAY_DISPOSABLE_MODE=_storage.MODE,
                                             PYTHON_DOTENV_DISABLED="1")
                super().__init__(argv, *args, **kwargs)
                return
            # simulate/block were fully handled in __new__ (FakePopen returned or
            # exception raised), so __init__ is not reached for those.
            return
        # Subclass instance: delegate to the real Popen initializer.
        _REAL_POPEN.__init__(self, argv, *args, **kwargs)


# ── Guard installation ───────────────────────────────────────────────────────


def _guard_run(argv, *args, **kwargs):
    argv_list = list(argv) if isinstance(argv, (list, tuple)) else [str(argv)]
    kind = _classify(argv_list)
    if kind == "allow":
        _validate_argv(argv_list)
        return _ORIGINALS["run"](argv, *args, **kwargs)
    if kind == "simulate":
        rc, out, err = _simulate(argv_list, kwargs.get("env"))
        return _completed(argv_list, rc, out, err)
    _SIMULATED.blocked_commands.append(" ".join(argv_list))
    raise SystemActionBlockedError(
        f"Blocked unclassified system command in test mode: {argv_list!r}"
    )


def _guard_check_output(argv, *args, **kwargs):
    argv_list = list(argv) if isinstance(argv, (list, tuple)) else [str(argv)]
    kind = _classify(argv_list)
    if kind == "allow":
        _validate_argv(argv_list)
        return _ORIGINALS["check_output"](argv, *args, **kwargs)
    if kind == "simulate":
        rc, out, err = _simulate(argv_list)
        if rc != 0:
            raise subprocess.CalledProcessError(rc, argv_list, out, err)
        return out
    _SIMULATED.blocked_commands.append(" ".join(argv_list))
    raise SystemActionBlockedError(
        f"Blocked unclassified system command in test mode: {argv_list!r}"
    )


def _guard_check_call(argv, *args, **kwargs):
    argv_list = list(argv) if isinstance(argv, (list, tuple)) else [str(argv)]
    kind = _classify(argv_list)
    if kind == "allow":
        _validate_argv(argv_list)
        return _ORIGINALS["check_call"](argv, *args, **kwargs)
    if kind == "simulate":
        rc, _out, _err = _simulate(argv_list)
        if rc != 0:
            raise subprocess.CalledProcessError(rc, argv_list)
        return 0
    _SIMULATED.blocked_commands.append(" ".join(argv_list))
    raise SystemActionBlockedError(
        f"Blocked unclassified system command in test mode: {argv_list!r}"
    )


def _guard_call(argv, *args, **kwargs):
    argv_list = list(argv) if isinstance(argv, (list, tuple)) else [str(argv)]
    kind = _classify(argv_list)
    if kind == "allow":
        _validate_argv(argv_list)
        return _ORIGINALS["call"](argv, *args, **kwargs)
    if kind == "simulate":
        rc, _out, _err = _simulate(argv_list)
        return rc
    _SIMULATED.blocked_commands.append(" ".join(argv_list))
    raise SystemActionBlockedError(
        f"Blocked unclassified system command in test mode: {argv_list!r}"
    )


def _guard_system(command: str):
    try:
        argv_list = shlex.split(command)
    except ValueError:
        argv_list = [command]
    kind = _classify(argv_list)
    if kind == "allow":
        _validate_argv(argv_list)
        return _ORIGINALS["system"](command)
    if kind == "simulate":
        rc, _out, _err = _simulate(argv_list)
        return rc
    _SIMULATED.blocked_commands.append(command)
    raise SystemActionBlockedError(
        f"Blocked unclassified system command in test mode: {command!r}"
    )


def _guard_getoutput(command: str):
    try:
        argv_list = shlex.split(command)
    except ValueError:
        argv_list = [command]
    kind = _classify(argv_list)
    if kind == "allow":
        _validate_argv(argv_list)
        return _ORIGINALS["getoutput"](command)
    if kind == "simulate":
        _rc, out, _err = _simulate(argv_list)
        return out
    _SIMULATED.blocked_commands.append(command)
    raise SystemActionBlockedError(
        f"Blocked unclassified system command in test mode: {command!r}"
    )


# ── exec / spawn / posix_spawn guards ────────────────────────────────────────

_EXEC_FUNCS = (
    "execv", "execve", "execvp", "execvpe",
    "execl", "execle", "execlp", "execlpe",
)
_SPAWN_FUNCS = (
    "spawnl", "spawnle", "spawnlp", "spawnlpe",
    "spawnv", "spawnve", "spawnvp", "spawnvpe",
)


def _exec_argv(orig_name: str, args: tuple) -> list[str]:
    path = str(args[0]) if args else ""
    if orig_name in ("execv", "execve", "execvp", "execvpe") and len(args) >= 2 \
            and isinstance(args[1], (list, tuple)):
        return [path] + [str(x) for x in args[1]]
    if orig_name in ("execl", "execle", "execlp", "execlpe"):
        return [path] + [str(x) for x in args[1:]]
    return [path]


def _spawn_argv(orig_name: str, args: tuple) -> list[str]:
    # os.spawn*(mode, path, args[, env])
    path = str(args[1]) if len(args) >= 2 else ""
    if len(args) >= 3 and isinstance(args[2], (list, tuple)):
        return [path] + [str(x) for x in args[2]]
    return [path]


def _make_exec_guard(orig_name: str):
    def g(*args, **kwargs):
        argv_list = _exec_argv(orig_name, args)
        kind = _classify(argv_list)
        if kind == "allow":
            _validate_argv(argv_list)
            return _ORIGINALS[orig_name](*args, **kwargs)
        # exec replaces the process and cannot be simulated: fail closed.
        _SIMULATED.exec_events.append(" ".join(argv_list))
        _SIMULATED.blocked_commands.append(" ".join(argv_list))
        raise SystemActionBlockedError(
            f"Blocked exec-family system command in test mode: {argv_list!r}"
        )
    g.__name__ = f"_guard_{orig_name}"
    return g


def _make_spawn_guard(orig_name: str):
    def g(*args, **kwargs):
        argv_list = _spawn_argv(orig_name, args)
        kind = _classify(argv_list)
        if kind == "allow":
            _validate_argv(argv_list)
            return _ORIGINALS[orig_name](*args, **kwargs)
        if kind == "simulate":
            _SIMULATED.record(argv_list)
            return 0
        _SIMULATED.blocked_commands.append(" ".join(argv_list))
        raise SystemActionBlockedError(
            f"Blocked spawn-family system command in test mode: {argv_list!r}"
        )
    g.__name__ = f"_guard_{orig_name}"
    return g


def _guard_posix_spawn(path, argv, env=None, **kwargs):
    argv_list = [str(path)] + [str(x) for x in (argv or [])]
    kind = _classify(argv_list)
    if kind == "allow":
        _validate_argv(argv_list)
        return _ORIGINALS["posix_spawn"](path, argv, env=env, **kwargs) \
            if env is not None else _ORIGINALS["posix_spawn"](path, argv, **kwargs)
    if kind == "simulate":
        _SIMULATED.record(argv_list)
        return 0
    _SIMULATED.blocked_commands.append(" ".join(argv_list))
    raise SystemActionBlockedError(
        f"Blocked posix_spawn system command in test mode: {argv_list!r}"
    )


def _guard_posix_spawnp(path, argv, env=None, **kwargs):
    argv_list = [str(path)] + [str(x) for x in (argv or [])]
    kind = _classify(argv_list)
    if kind == "allow":
        _validate_argv(argv_list)
        return _ORIGINALS["posix_spawnp"](path, argv, env=env, **kwargs) \
            if env is not None else _ORIGINALS["posix_spawnp"](path, argv, **kwargs)
    if kind == "simulate":
        _SIMULATED.record(argv_list)
        return 0
    _SIMULATED.blocked_commands.append(" ".join(argv_list))
    raise SystemActionBlockedError(
        f"Blocked posix_spawnp system command in test mode: {argv_list!r}"
    )


# ── asyncio subprocess guards ────────────────────────────────────────────────


def _make_asyncio_exec_guard(orig):
    async def g(program, *args, **kwargs):
        argv_list = [str(program)] + [str(x) for x in args]
        kind = _classify(argv_list)
        if kind == "allow":
            _validate_argv(argv_list)
            return await orig(program, *args, **kwargs)
        if kind == "simulate":
            rc, _out, _err = _simulate(argv_list)
            _SIMULATED.async_events.append(" ".join(argv_list))
            return _FakeAsyncProc(argv_list, rc)
        _SIMULATED.blocked_commands.append(" ".join(argv_list))
        raise SystemActionBlockedError(
            f"Blocked asyncio subprocess in test mode: {argv_list!r}"
        )
    return g


def _make_asyncio_shell_guard(orig):
    async def g(command, *args, **kwargs):
        try:
            argv_list = shlex.split(command)
        except ValueError:
            argv_list = [command]
        kind = _classify(argv_list)
        if kind == "allow":
            _validate_argv(argv_list)
            return await orig(command, *args, **kwargs)
        if kind == "simulate":
            rc, _out, _err = _simulate(argv_list)
            _SIMULATED.async_events.append(command)
            return _FakeAsyncProc(argv_list, rc)
        _SIMULATED.blocked_commands.append(command)
        raise SystemActionBlockedError(
            f"Blocked asyncio shell subprocess in test mode: {command!r}"
        )
    return g


# ── Native module import guard ───────────────────────────────────────────────


class _NativeBlockFinder:
    """Meta-path finder that blocks native macOS control module imports."""

    def find_spec(self, fullname, path=None, target=None):  # noqa: D401
        top = fullname.split(".")[0]
        if top in _NATIVE_BLOCKED:
            _SIMULATED.native_import_events.append(fullname)
            raise SystemActionBlockedError(
                f"Blocked native macOS module import in test mode: {fullname}"
            )
        return None


# ── Guard installation ───────────────────────────────────────────────────────


def install() -> bool:
    """Install the isolation guard if test mode is active. Idempotent."""
    global _INSTALLED, _NATIVE_FINDER
    if not is_test_mode():
        return False
    with _STATE_LOCK:
        if _INSTALLED:
            return True
        _ORIGINALS["run"] = subprocess.run
        _ORIGINALS["Popen"] = subprocess.Popen
        _ORIGINALS["call"] = subprocess.call
        _ORIGINALS["check_call"] = subprocess.check_call
        _ORIGINALS["check_output"] = subprocess.check_output
        _ORIGINALS["system"] = os.system
        _ORIGINALS["getoutput"] = subprocess.getoutput
        for _name in _EXEC_FUNCS:
            _ORIGINALS[_name] = getattr(os, _name)
        for _name in _SPAWN_FUNCS:
            _ORIGINALS[_name] = getattr(os, _name)
        _ORIGINALS["posix_spawn"] = os.posix_spawn
        _ORIGINALS["posix_spawnp"] = os.posix_spawnp
        _ORIGINALS["asyncio_exec"] = asyncio.create_subprocess_exec
        _ORIGINALS["asyncio_shell"] = asyncio.create_subprocess_shell

        subprocess.run = _guard_run  # type: ignore[assignment]
        subprocess.Popen = _GuardPopen  # type: ignore[assignment]
        subprocess.call = _guard_call  # type: ignore[assignment]
        subprocess.check_call = _guard_check_call  # type: ignore[assignment]
        subprocess.check_output = _guard_check_output  # type: ignore[assignment]
        subprocess.getoutput = _guard_getoutput  # type: ignore[assignment]
        os.system = _guard_system  # type: ignore[assignment]
        for _name in _EXEC_FUNCS:
            setattr(os, _name, _make_exec_guard(_name))
        for _name in _SPAWN_FUNCS:
            setattr(os, _name, _make_spawn_guard(_name))
        os.posix_spawn = _guard_posix_spawn  # type: ignore[assignment]
        os.posix_spawnp = _guard_posix_spawnp  # type: ignore[assignment]
        asyncio.create_subprocess_exec = _make_asyncio_exec_guard(
            _ORIGINALS["asyncio_exec"])  # type: ignore[assignment]
        asyncio.create_subprocess_shell = _make_asyncio_shell_guard(
            _ORIGINALS["asyncio_shell"])  # type: ignore[assignment]

        _NATIVE_FINDER = _NativeBlockFinder()
        sys.meta_path.insert(0, _NATIVE_FINDER)

        _INSTALLED = True
        # Ensure child processes inherit isolation.
        os.environ.setdefault("FRIDAY_TEST_MODE", "1")
        return True


def uninstall() -> None:
    """Restore the original execution functions (used by tests/teardown)."""
    global _INSTALLED, _NATIVE_FINDER
    with _STATE_LOCK:
        if not _INSTALLED:
            return
        for name in ("run", "Popen", "call", "check_call", "check_output", "getoutput"):
            setattr(subprocess, name, _ORIGINALS[name])
        os.system = _ORIGINALS["system"]  # type: ignore[assignment]
        for _name in _EXEC_FUNCS:
            setattr(os, _name, _ORIGINALS[_name])
        for _name in _SPAWN_FUNCS:
            setattr(os, _name, _ORIGINALS[_name])
        os.posix_spawn = _ORIGINALS["posix_spawn"]  # type: ignore[assignment]
        os.posix_spawnp = _ORIGINALS["posix_spawnp"]  # type: ignore[assignment]
        asyncio.create_subprocess_exec = _ORIGINALS["asyncio_exec"]  # type: ignore[assignment]
        asyncio.create_subprocess_shell = _ORIGINALS["asyncio_shell"]  # type: ignore[assignment]
        if _NATIVE_FINDER is not None:
            try:
                sys.meta_path.remove(_NATIVE_FINDER)
            except ValueError:
                pass
            _NATIVE_FINDER = None
        _INSTALLED = False


def enable() -> bool:
    """Force test mode on and install the guard (safe entrypoint for scripts).

    Standalone benchmark / dry-run scripts call this **before** importing
    ``friday`` so the production path they exercise is isolated and cannot touch
    the real machine.
    """
    os.environ["FRIDAY_TEST_MODE"] = "1"
    return install()


# Install at import time so any process that imports friday under test mode is
# protected (including CLI subprocess tests and spawned workers).
install()
