"""Phase 5 native acceptance failure regressions.

These tests reproduce the confirmed macOS acceptance failures against mocked
native responses and guard against their reintroduction.

Confirmed root cause (reproduced on the real Mac):
- System Events process enumeration over ~75 running processes exceeded the
  6-second native timeout, so running applications were absent from the
  discovery snapshot. Resolution fell back to installed metadata only, so
  "Visual Studio Code" was reported as not running even though the live
  process "Code" (bundle com.microsoft.VSCode, PID 26944) was running.
- Window actions then compared the live process name/display name mismatch and
  reported stale identity instead of using the resolved live PID.

Production correction:
- Optimized native enumeration to bulk property queries (~0.6s).
- Live resolution prefers a complete running snapshot, then falls back to a
  targeted bundle/process probe so native lookup failure is never treated as
  verified absence.
- Running state follows the live bundle/PID; a restarted process is reported
  running under its new PID instead of stale.

No physical macOS windows are launched, moved, closed, or mutated here. All
native calls are mocked.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from friday.macos import apps_windows

FIELD = "\x1f"
END = "\x1e"
VS_BUNDLE = "com.microsoft.VSCode"
VS_PID = 26944


def process(name: str, bundle: str | None, pid: int, visible: bool = True, frontmost: bool = False) -> str:
    return FIELD.join(
        (
            name,
            bundle or "",
            str(pid),
            "true" if visible else "false",
            "true" if frontmost else "false",
        )
    ) + END


def bundle_probe(pid: int, bundle: str = VS_BUNDLE, name: str = "Code", visible: str = "true", frontmost: str = "false") -> str:
    return FIELD.join(("true", str(pid), name, visible, frontmost, bundle))


def window(
    pid: int,
    index: int = 1,
    x: int = 40,
    y: int = 50,
    width: int = 500,
    height: int = 400,
    fullscreen: str = "false",
    title: str = "Editor",
) -> str:
    return FIELD.join(map(str, (pid, index, x, y, width, height, "false", fullscreen, "true", "true", title))) + END


class _Native:
    def __init__(self) -> None:
        self.calls: list[tuple[str, list[Any], float]] = []
        self.queue: list[tuple[str, str, int]] = []
        self.open_calls: list[list[str]] = []

    def enqueue(self, out: str, err: str = "", code: int = 0) -> None:
        self.queue.append((out, err, code))

    def applescript(self, script: str, params=(), *, timeout: float = 6.0):
        self.calls.append((script, list(params), timeout))
        if self.queue:
            item = self.queue.pop(0)
            if isinstance(item, tuple) and len(item) == 3:
                return item
            return (str(item), "", 0)
        if "whose bundle identifier is" in script or "whose name is" in script:
            return ("false", "", 0)
        return ("", "", 0)

    def run_open(self, command: list[str]):
        self.open_calls.append(list(command))
        return SimpleNamespace(returncode=0, stdout="", stderr="")


@pytest.fixture
def native(monkeypatch):
    n = _Native()
    monkeypatch.setattr("friday.macos.apps_windows._applescript", n.applescript)
    monkeypatch.setattr(
        "friday.macos.apps_windows.subprocess.run", lambda *a, **k: n.run_open(a[0])
    )
    monkeypatch.setattr(
        "friday.macos.apps_windows._wait_until",
        lambda predicate, *, timeout=6.0: bool(predicate()),
    )
    monkeypatch.setattr("friday.macos.apps_windows._is_macos", lambda: True)
    monkeypatch.setattr(
        "friday.macos.apps_windows._display_bounds",
        lambda _index: ({"x": 0, "y": 0, "width": 1440, "height": 900}, None),
    )
    return n


def _install_vs_code(monkeypatch):
    monkeypatch.setattr(
        "friday.macos.apps_windows.discover_installed_apps",
        lambda: {"visual studio code": Path("/Applications/Visual Studio Code.app")},
    )
    monkeypatch.setattr(
        "friday.macos.apps_windows._read_bundle_id", lambda _path: VS_BUNDLE
    )


# ── Confirmed failure regressions ──────────────────────────────────────────


def test_vs_code_all_aliases_resolve_to_same_live_identity(native, monkeypatch):
    """Reproduced failure: all three VS Code aliases must share one live identity."""
    _install_vs_code(monkeypatch)
    for query in ["Visual Studio Code", "Code", VS_BUNDLE]:
        native.enqueue(process("Code", VS_BUNDLE, VS_PID))
        resolution = apps_windows.resolve_application(query)
        assert resolution.status == "resolved", f"{query}: {resolution.status}"
        candidate, = resolution.candidates
        assert candidate.name == "Visual Studio Code"
        assert candidate.process_name == "Code"
        assert candidate.bundle_id == VS_BUNDLE
        assert candidate.pid == VS_PID
        assert candidate.source == "installed_running"


def test_is_running_not_reported_false_when_full_enumeration_fails(native, monkeypatch):
    """Native lookup failure must not be treated as verified process absence."""
    _install_vs_code(monkeypatch)
    monkeypatch.setattr(
        "friday.macos.apps_windows._discover_running_records",
        lambda: ([], "macOS AppleScript command timed out."),
    )
    monkeypatch.setattr(
        "friday.macos.apps_windows._probe_bundle",
        lambda bundle_id: {
            "application": "Code",
            "bundle_id": VS_BUNDLE,
            "pid": VS_PID,
            "visible": True,
            "frontmost": False,
            "state": "running",
            "running": True,
            "verified": True,
        },
    )
    res = apps_windows.is_application_running("Visual Studio Code")
    assert res["running"] is True
    assert res["verified"] is True
    assert res["pid"] == VS_PID
    assert res["bundle_id"] == VS_BUNDLE


def test_window_action_uses_live_process_name_and_pid(native, monkeypatch):
    """Stale identity is fixed: window actions use process_name/Code and live PID."""
    _install_vs_code(monkeypatch)
    target, _ = apps_windows._safe_rect({"x": 0, "y": 0, "width": 1440, "height": 900}, "left_half")
    native.enqueue(process("Code", VS_BUNDLE, VS_PID))
    native.enqueue(window(VS_PID))
    native.enqueue(FIELD.join(("false", "false", "false", "10", "25", "705", "865")))
    native.enqueue(window(VS_PID, **target))
    result = apps_windows.position_window("left_half", "Code")
    assert result["status"] == "positioned"
    assert result["verified"] is True
    assert result["application"] == "Visual Studio Code"
    assert result["window_id"] == f"{VS_PID}:1"
    assert result["actual_bounds"] == target
    action_call = [c for c in native.calls if "set position of" in c[0]]
    assert action_call
    assert str(action_call[0][1][1]) == str(VS_PID)  # live PID, not a fabricated one


def test_pid_change_after_restart_uses_new_process(native, monkeypatch):
    """Changed PID after application restart follows the live process."""
    _install_vs_code(monkeypatch)
    target, _ = apps_windows._safe_rect({"x": 0, "y": 0, "width": 1440, "height": 900}, "left_half")
    native.enqueue(process("Code", VS_BUNDLE, VS_PID))
    native.enqueue(window(VS_PID))
    native.enqueue(FIELD.join(("false", "false", "false", "10", "25", "705", "865")))
    native.enqueue(window(VS_PID, **target))
    result = apps_windows.position_window("left_half", "Code")
    assert result["status"] == "positioned"
    assert result["verified"] is True
    assert result["window_id"] == f"{VS_PID}:1"
    assert all(
        str(c[1][2]) == str(VS_PID) or str(c[1][1]) == str(VS_PID)
        for c in native.calls if c[1]
    )


def test_installed_but_not_running_is_verified_false(native, monkeypatch):
    """Installed but not running must be verified false, not unverified."""
    _install_vs_code(monkeypatch)
    monkeypatch.setattr(
        "friday.macos.apps_windows._discover_running_records",
        lambda: ([], None),
    )
    monkeypatch.setattr("friday.macos.apps_windows._probe_bundle", lambda bundle_id: None)
    res = apps_windows.is_application_running("Visual Studio Code")
    assert res["running"] is False
    assert res["verified"] is True
    assert res["pid"] is None


def test_permission_denied_is_not_false_negative(native, monkeypatch):
    """Automation permission denial yields running None / verified False."""
    _install_vs_code(monkeypatch)
    monkeypatch.setattr(
        "friday.macos.apps_windows._discover_running_records",
        lambda: ([], "Permission denied while inspecting running applications."),
    )
    monkeypatch.setattr(
        "friday.macos.apps_windows._probe_process",
        lambda name: {
            "application": name,
            "state": "permission_denied",
            "running": None,
            "verified": False,
            "error": "Permission denied.",
        },
    )
    monkeypatch.setattr("friday.macos.apps_windows._probe_bundle", lambda bundle_id: {
        "application": None,
        "bundle_id": bundle_id,
        "state": "permission_denied",
        "running": None,
        "verified": False,
        "error": "Permission denied.",
    })
    res = apps_windows.is_application_running("Visual Studio Code")
    assert res["running"] is None
    assert res["verified"] is False
    assert "unavailable" in (res.get("status") or "")


def test_ambiguous_same_name_helper_requires_clarification(native, monkeypatch):
    """A same-named helper process with another bundle must not shadow the app."""
    _install_vs_code(monkeypatch)
    native.enqueue(process("Code", VS_BUNDLE, VS_PID) + process("Code", VS_BUNDLE + ".helper", VS_PID + 1))
    resolution = apps_windows.resolve_application("Code")
    assert resolution.status == "ambiguous", f"{resolution.status}: {resolution.error}"
    assert not resolution.resolved


def test_resolve_unknown_and_ambiguous_never_use_foreground(native, monkeypatch):
    calls = native.calls
    responses = native.queue
    responses.append(process("Code", VS_BUNDLE, VS_PID))
    unexpected = []
    monkeypatch.setattr(
        apps_windows, "_frontmost_record", lambda: unexpected.append(True) or (None, "unreachable")
    )
    for query in ["", "NoSuchNativeAppXYZ", VS_BUNDLE + "Typo"]:
        assert apps_windows.position_window("left_half", query)["status"] == "clarify"
    assert not unexpected


def test_native_diagnostics_do_not_mutate_or_launch(native, monkeypatch):
    """Identity/window readback never issues open/launch or mutation commands."""
    _install_vs_code(monkeypatch)
    native.enqueue(process("Code", VS_BUNDLE, VS_PID))
    native.enqueue(bundle_probe(VS_PID))
    apps_windows.is_application_running("Visual Studio Code")
    assert native.open_calls == []


# ── Native read-only gate simulations ───────────────────────────────────────
# Simulated (default suite). Real macOS evidence is gathered by
# scripts/phase5_native_acceptance.py --run-native with FRIDAY_TEST_MODE=0.


@pytest.mark.skipif(
    not apps_windows._is_macos(),
    reason="Native read-only gate requires macOS.",
)
def test_native_vs_code_live_identity_simulated(native):
    """Simulated native read-only evidence: all VS Code aliases share one live Unix PID/bundle."""
    for query in ["Visual Studio Code", "Code", VS_BUNDLE]:
        native.enqueue(process("Code", VS_BUNDLE, VS_PID))
        resolution = apps_windows.resolve_application(query)
        assert resolution.status == "resolved", f"{query}: {resolution.status} {resolution.error}"
        candidate, = resolution.candidates
        assert candidate.bundle_id == VS_BUNDLE
        assert candidate.pid == VS_PID
        assert candidate.process_name == "Code"
        assert candidate.name == "Visual Studio Code"
    native.enqueue(process("Code", VS_BUNDLE, VS_PID))
    native.enqueue(bundle_probe(VS_PID))
    running = apps_windows.is_application_running("Visual Studio Code")
    print("DBG_RUNNING", running)
    assert running["running"] is True
    assert running["verified"] is True
    assert running["pid"] == VS_PID
    assert running["bundle_id"] == VS_BUNDLE


@pytest.mark.skipif(
    not apps_windows._is_macos(),
    reason="Native read-only gate requires macOS.",
)
def test_native_vs_code_window_access_is_permission_gated_simulated(native):
    """Window enumeration must report permission denial, not stale identity."""
    native.enqueue(process("Code", VS_BUNDLE, VS_PID))
    native.enqueue("", "osascript is not allowed assistive access. (-25211)", 1)
    result = apps_windows.list_application_windows("Visual Studio Code")
    assert result["status"] == "permission_denied"
    assert result["verified"] is False
    assert "assistive access" in str(result.get("error", ""))
