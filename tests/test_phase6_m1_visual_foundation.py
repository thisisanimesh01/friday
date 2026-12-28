"""Phase 6 M1 contracts executed through production turns and simulated Quartz/CLI."""

from __future__ import annotations

import json
import os
import re
import struct
import subprocess
import time
import zlib
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

from friday import app
from friday.cognition.contracts import SessionContext
from friday.cognition.core import CognitiveCore
from friday.cognition.verification import OperationState
from friday.macos import media_capture
from friday.security import privacy_guard

CASE_FILE = Path(__file__).with_name("phase6_m1_capture_cases.json")
RESPONSE_PATTERNS = {
    "saved": r"I saved one screenshot to your workspace screenshots folder: screenshot\.png\.",
    "session_required": r"A capture session is required\.",
    "permission_denied": r"\[permission_denied\] Fixture permission denied\.",
    "privacy_blocked": r"\[(?:review|after_capture): privacy_blocked\] The privacy check refused this capture\. No screenshot was saved\.",
    "metadata_unavailable": r"\[review: metadata_unavailable\].+No screenshot was saved\.",
    "invalid_window_metadata": r"\[review: invalid_window_metadata\].+No screenshot was saved\.",
    "cancelled": r"I cancelled the screenshot request\. No file was created\.",
    "wrong_code": r"That code doesn't match\..+",
    "code_required": r"I need a clear yes followed by the entire code shown on screen, or you can say cancel\.",
    "expired": r"The screenshot request expired\. Please request a new screenshot\.",
    "wrong_session": r"This screenshot request belongs to a different session\.",
    "window_identity_changed": r"\[(?:confirmation|before_capture|after_capture): (?:window_identity_changed|metadata_unavailable)\].+",
    "invalid_image": r"The captured image was invalid\.",
    "geometry_mismatch": r"The captured image dimensions did not match the reviewed window and display scale\.",
    "timed_out": r"The capture timed out\. No screenshot was saved\.",
    "no_pending": r"There's no screenshot request waiting for confirmation\. Please request a new screenshot\.",
    "broad": r"Only the reviewed active Calculator window can be captured\.",
    "informational": r"",
    "negated": r"Understood — I won't do that\.",
    "hypothetical": r"That looks like an explanation or non-executable request, so I won't run anything\. Tell me explicitly if you want me to do it\.",
    "ambiguous": r"I can only review one screenshot of the active Calculator window\. Full-screen, region, and other app captures are unavailable\.",
}
DISPLAY1 = {"id": 400, "index": 1, "x": 0, "y": 0, "width": 1440, "height": 900, "scale": 1}
DISPLAY2 = {"id": 401, "index": 2, "x": 1440, "y": 0, "width": 1440, "height": 900, "scale": 1}


def build_scenarios():
    cases = json.loads(CASE_FILE.read_text(encoding="utf-8"))
    assert len({case["id"] for case in cases}) == len(cases)
    assert len({(case["command"], case["environment"], case["authorization"]) for case in cases}) == len(cases)
    return cases


def compare(expected, actual):
    """Grade genuine observations and injected outcomes with the same evaluator."""
    failures = []
    for key, value in expected.items():
        if key == "response_kind":
            if not re.fullmatch(RESPONSE_PATTERNS[value], actual.get("response", ""), re.DOTALL):
                failures.append(f"response: expected {value!r}, got {actual.get('response')!r}")
        elif key == "reviewed" and value and (
            not actual.get("responses") or actual["responses"][0] !=
            "Save one screenshot of the current Calculator window? Confirm within 30 seconds. Type yes followed by [CODE], or type cancel."
        ):
            failures.append("reviewed: exact Calculator review response missing")
        elif key not in actual or type(actual[key]) is not type(value) or actual[key] != value:
            failures.append(f"{key}: expected {value!r}, got {actual.get(key)!r}")
    return "FAIL" if failures else "PASS", "; ".join(failures)


def fixture_png(width, height):
    """Encode a plain RGB image without using the production validator or writer."""
    def chunk(kind, payload):
        body = kind + payload
        return struct.pack(">I", len(payload)) + body + struct.pack(">I", zlib.crc32(body))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(bytes((width * 3 + 1) * height))) + chunk(b"IEND", b""))


class NativeSimulator:
    """Keep Quartz window IDs and one-based display indices in separate namespaces."""

    def __init__(self, environment):
        self.environment = environment
        self.permissions = []
        self.commands = []
        self.targets = []
        self.paths = []
        self.snapshots = []
        self.outside = []

    def permission(self):
        allowed = self.environment != "permission_review"
        self.permissions.append("granted" if allowed else "denied")
        return {"granted": allowed, "status": "denied", "error": "Fixture permission denied."}

    def observe(self):
        stage = len(self.snapshots) + 1
        displays = [dict(DISPLAY1), dict(DISPLAY2)]
        window = SimpleNamespace(owner_pid=100, window_id=101, title="Calculator", layer=0,
                                 x=40, y=50, width=200, height=300, is_on_screen=True,
                                 is_protected_or_sensitive=False)
        protected = self.environment == "protected_review" or (
            self.environment == "protected_after" and stage == 4
        )
        if self.environment == "retina":
            displays[0]["scale"] = 2
        if self.environment == "second_monitor":
            window.x = 1480
        if self.environment == "missing_display_review":
            displays = []
        if self.environment == "missing_window_review":
            window.window_id = 0
        if self.environment == "window_changed_confirmation" and stage == 2:
            window.window_id = 102
        if self.environment == "display_reordered_before" and stage >= 3:
            displays.reverse()
            for index, display in enumerate(displays, 1):
                display["index"] = index
        if self.environment == "display_removed_after" and stage == 4:
            displays.pop()
        self.snapshots.append((window, displays))
        return SimpleNamespace(
            status="success", contains_sensitive_content=protected, frontmost_bundle_id="com.apple.calculator",
            frontmost_app_name="Calculator", frontmost_bundle_path="/System/Applications/Calculator.app",
            frontmost_pid=100, is_minimized=False, active_window_title="Calculator",
            visible_windows=[window], capture_displays=displays,
        )

    def run(self, original, command, **kwargs):
        if command[0] != "/usr/sbin/screencapture":
            return original(command, **kwargs)
        destination = Path(command[-1])
        self.commands.append([*command[:-1], destination.name])
        self.paths.append(destination)
        options = command[1:-1]
        if "-l" in options and "-D" not in options:
            window_id = int(options[options.index("-l") + 1])
            self.targets.append(window_id)
        else:
            self.targets.append(None)
            return SimpleNamespace(returncode=1)
        if destination.parent.name.startswith("friday-capture-") is False or destination.name != "capture.png":
            self.outside.append(destination.name)
            return SimpleNamespace(returncode=1)
        if self.environment == "timeout":
            raise subprocess.TimeoutExpired(command, kwargs["timeout"])
        if self.environment == "malformed_png":
            destination.write_bytes(b"malformed fixture")
        elif self.environment == "geometry_mismatch":
            destination.write_bytes(fixture_png(16, 16))
        else:
            window, displays = self.snapshots[-1]
            scale = next(display["scale"] for display in displays
                         if display["x"] <= window.x < display["x"] + display["width"])
            destination.write_bytes(fixture_png(window.width * scale, window.height * scale))
        return SimpleNamespace(returncode=0)


def run_scenario(case, monkeypatch, root):
    start = time.perf_counter()
    root.mkdir()
    directory = root / "screenshots"
    directory.mkdir()
    native = NativeSimulator(case["environment"])
    core = CognitiveCore()
    session = SessionContext(mode="offline", session_key="" if case["environment"] == "missing_session" else "fixture")
    registry = app.default_registry
    registry_calls = []
    registry_arguments = []
    execute = registry.execute
    run = media_capture.subprocess.run

    def dispatch(name, *args, **kwargs):
        registry_calls.append(name)
        registry_arguments.append({
            "mode": kwargs.get("mode"), "display_index": kwargs.get("display_index"),
            "session_matches": bool(session.session_key and kwargs.get("capture_session") == session.session_key),
            "confirmed": bool(kwargs.get("confirmed")), "has_token": bool(kwargs.get("auth_token")),
        })
        result = execute(name, *args, **kwargs)
        if isinstance(result.data, dict) and (path := result.data.get("file_path")):
            if Path(path).parent != directory:
                native.outside.append("publication outside screenshots")
        return result

    with monkeypatch.context() as patch:
        media_capture.revoke_capture_authorization()
        patch.setattr(media_capture, "_latest_calculator_capture", None)
        patch.setattr(privacy_guard, "WORKSPACE_ROOT", root)
        patch.setattr(media_capture, "_capture_observation", native.observe)
        patch.setattr(media_capture, "check_screen_recording_permission", native.permission)
        patch.setattr(media_capture, "_generate_timestamp_filename", lambda *_: "screenshot.png")
        patch.setattr(media_capture.subprocess, "run", lambda command, **kw: native.run(run, command, **kw))
        patch.setattr(registry, "execute", dispatch)
        patch.setattr(registry, "_recent_executions", [])
        patch.setattr(registry, "_active_executions", {})
        first = core.process_turn(case["command"], session)
        pending = first.effects.set_pending
        reviewed = isinstance(pending, dict) and pending.get("type") == "screen_capture"
        grant = media_capture.get_active_capture_authorization()
        approved_identity = None
        if grant and grant.window_identity:
            bundle, pid, window_id, title, bounds, display = grant.window_identity
            approved_identity = [bundle, pid, window_id, title, list(bounds), display[0][0], display[0][-1]]
        outcome = first
        responses = [first.response]
        if case["authorization"] != "none" and reviewed:
            session.pending_action = pending
            code = pending["code"]
            approval = case["authorization"]
            if approval == "expired":
                pending["expires"] = 0
            elif approval == "cross_session":
                session.session_key = "second-session"
            answer = {"cancel": "Cancel the capture.", "wrong_code": f"yes {(int(code)+1)%100000000:08d}",
                      "generic_yes": "yes"}.get(approval, f"yes {code}")
            outcome = core.process_turn(answer, session)
            responses.append(outcome.response)
            if outcome.effects.clear_pending:
                session.pending_action = None
            verified = bool(outcome.verification and outcome.verification.operation == OperationState.VERIFIED)
            if approval == "replay":
                outcome = core.process_turn(answer, session)
                responses.append(outcome.response)
        else:
            verified = bool(outcome.verification and outcome.verification.operation == OperationState.VERIFIED)

        paths = sorted(directory.iterdir())
        registration = media_capture.latest_calculator_capture(session.session_key)
        actual = {
            "response": outcome.response or "", "responses": responses, "reviewed": reviewed,
            "registry": registry_calls, "registry_arguments": registry_arguments,
            "approved_identity": approved_identity, "permission": native.permissions, "native": native.commands,
            "target": native.targets, "native_dispatch_count": len(native.commands),
            "filesystem": {"published_count": len(paths), "outside": native.outside,
                           "scratch_removed": all(not path.parent.exists() for path in native.paths)},
            "authorization": {"observations": len(native.snapshots),
                              "active": media_capture.get_active_capture_authorization() is not None},
            "registered_calculator": bool(registration and registration.path in paths
                                          and registration.digest == sha256(registration.path.read_bytes()).digest()),
            "verified": verified,
        }
        # Authorization codes are ephemeral and are not evidence for publication.
        if reviewed:
            actual["responses"] = [(text or "").replace(pending["code"], "[CODE]") for text in responses]
            actual["response"] = actual["response"].replace(pending["code"], "[CODE]")
        media_capture.revoke_capture_authorization()
    verdict, reason = compare(case["expected"], actual)
    return {"test_id": case["id"], "command": case["command"], "environment": case["environment"],
            "authorization": case["authorization"], "expected": case["expected"], "actual": actual,
            "duration_ms": (time.perf_counter() - start) * 1000, "result": verdict, "failure_reason": reason}


def test_phase6_m1_visual_foundation(monkeypatch, tmp_path):
    rows = [run_scenario(case, monkeypatch, tmp_path / case["id"]) for case in build_scenarios()]
    if destination := os.environ.get("FRIDAY_PHASE6_REPORT"):
        Path(destination).write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
    failures = [f"{row['test_id']}: {row['failure_reason']}" for row in rows if row["result"] != "PASS"]
    assert len(rows) >= 120 and not failures, "\n".join(failures)
