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

Behaviour while isolation is active:

* A small allowlist of non-disruptive development commands (git, pytest, ruff,
  python, gh, ...) executes for real.
* Known macOS system-control commands are routed to a deterministic in-memory
  simulator (:class:`SimulatedMacOS`). The requested action is recorded and
  simulated state is mutated; the real machine is never touched.
* Anything unclassified fails closed by raising :class:`SystemActionBlockedError`.

Normal user-operated FRIDAY runtime is unaffected: the guard is a no-op unless
``FRIDAY_TEST_MODE`` is set. Physical integration testing must be performed
separately, under explicit user authorization and supervision.
"""

from __future__ import annotations

import os
import shlex
import subprocess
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
    "reset_simulated_state",
    "get_simulated",
    "simulated_action_count",
]

_TRUTHY = {"1", "true", "yes", "on"}

# Non-disruptive development / read-only commands that may run for real.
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
        "find",
        "sed",
        "awk",
        "true",
        "false",
        "test",
        "env",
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
        "open",
    }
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
    actions: list[list[str]] = field(default_factory=list)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def record(self, argv: list[str]) -> None:
        with self._lock:
            self.actions.append(list(argv))

    def reset(self) -> None:
        with self._lock:
            self.appearance_dark = False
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
                "actions",
            ):
                getattr(self, attr).clear()


_SIMULATED: SimulatedMacOS = SimulatedMacOS()
_STATE_LOCK = threading.Lock()
_ORIGINALS: dict[str, Any] = {}
_INSTALLED = False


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


# ── Simulated command responses ──────────────────────────────────────────────


def _osascript_response(script: str) -> tuple[int, str, str]:
    s = script.lower()
    if "output volume of (get volume settings)" in s and "output muted" in s:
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
    if "miniaturized" in s:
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
    if exe == "shortcuts":
        if "list" in low:
            return 0, "Charger Sound\nOpen Workspace\n", ""
        _SIMULATED.shortcut_events.append(rest)
        return 0, "", ""
    if exe in ("open", "code", "subl", "atom"):
        target = argv[-1] if len(argv) > 1 else ""
        if exe == "open":
            _SIMULATED.launched_apps.append(target)
        else:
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


def _simulate(argv: list[str]) -> tuple[int, str, str]:
    _SIMULATED.record(argv)
    exe = os.path.basename(str(argv[0]))
    if exe == "osascript":
        script = argv[argv.index("-e") + 1] if "-e" in argv else " ".join(argv[1:])
        return _osascript_response(script)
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


def _completed(argv: list[str], rc: int, out: str, err: str) -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess(list(argv), rc, out, err)


# Capture the real Popen before any patching so the guard class can subclass it
# (third-party libraries such as yt_dlp subclass subprocess.Popen at import).
_REAL_POPEN = subprocess.Popen


class _GuardPopen(_REAL_POPEN):  # type: ignore[misc,valid-type]
    """Subclassable Popen proxy that guards the OS execution boundary.

    * Direct instantiation (``type(self) is _GuardPopen``) is classified and,
      for simulated commands, returns a :class:`_FakePopen` without spawning a
      real process. Unclassified commands fail closed.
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
            kind = _classify(list(argv) if isinstance(argv, (list, tuple)) else [str(argv)])
            if kind == "allow":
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
        return _ORIGINALS["run"](argv, *args, **kwargs)
    if kind == "simulate":
        rc, out, err = _simulate(argv_list)
        return _completed(argv_list, rc, out, err)
    _SIMULATED.blocked_commands.append(" ".join(argv_list))
    raise SystemActionBlockedError(
        f"Blocked unclassified system command in test mode: {argv_list!r}"
    )


def _guard_check_output(argv, *args, **kwargs):
    argv_list = list(argv) if isinstance(argv, (list, tuple)) else [str(argv)]
    kind = _classify(argv_list)
    if kind == "allow":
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
        return _ORIGINALS["getoutput"](command)
    if kind == "simulate":
        _rc, out, _err = _simulate(argv_list)
        return out
    _SIMULATED.blocked_commands.append(command)
    raise SystemActionBlockedError(
        f"Blocked unclassified system command in test mode: {command!r}"
    )


def install() -> bool:
    """Install the isolation guard if test mode is active. Idempotent."""
    global _INSTALLED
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
        subprocess.run = _guard_run  # type: ignore[assignment]
        subprocess.Popen = _GuardPopen  # type: ignore[assignment]
        subprocess.call = _guard_call  # type: ignore[assignment]
        subprocess.check_call = _guard_check_call  # type: ignore[assignment]
        subprocess.check_output = _guard_check_output  # type: ignore[assignment]
        subprocess.getoutput = _guard_getoutput  # type: ignore[assignment]
        os.system = _guard_system  # type: ignore[assignment]
        _INSTALLED = True
        # Ensure child processes inherit isolation.
        os.environ.setdefault("FRIDAY_TEST_MODE", "1")
        return True


def uninstall() -> None:
    """Restore the original execution functions (used by tests/teardown)."""
    global _INSTALLED
    with _STATE_LOCK:
        if not _INSTALLED:
            return
        for name, attr in (
            ("run", "run"),
            ("Popen", "Popen"),
            ("call", "call"),
            ("check_call", "check_call"),
            ("check_output", "check_output"),
            ("getoutput", "getoutput"),
        ):
            setattr(subprocess, attr, _ORIGINALS[name])
        os.system = _ORIGINALS["system"]  # type: ignore[assignment]
        _INSTALLED = False


# Install at import time so any process that imports friday under test mode is
# protected (including CLI subprocess tests and spawned workers).
install()
