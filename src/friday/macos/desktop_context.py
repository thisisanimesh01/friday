"""Scoped, read-only desktop context and the separate 7.1 capture preflight."""

from __future__ import annotations

import datetime
import json
import os
import re
import secrets
import select
import subprocess
import tempfile
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from friday.security.privacy_guard import (
    PROTECTED_FOLDER_NAME,
    references_protected_location,
)

# SENSITIVE / PROTECTED TITLE KEYWORDS TO CENSOR
SENSITIVE_TITLE_PATTERNS = [
    re.compile(re.escape(PROTECTED_FOLDER_NAME), re.IGNORECASE),
    re.compile(r"(?i)\b(?:keychain|passwords?|credentials?|id_rsa|\.aws|\.gnupg)\b"),
    re.compile(r"(?i)\b(?:messages?|whatsapp|signal|telegram|photos\s+library|instagram|messenger|discord|slack|mail|outlook|gmail)\b"),
    re.compile(r"(?i)\b(?:chat|inbox|direct|conversation|dm)\b"),
    re.compile(r"https?://[^\s]+"),
]


@dataclass
class WindowMetadata:
    """Represents metadata for a single visible window."""
    window_id: int
    owner_name: str
    owner_pid: int
    title: str
    x: float
    y: float
    width: float
    height: float
    layer: int
    is_on_screen: bool
    display_index: int
    is_protected_or_sensitive: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ScreenMetadata:
    """Represents display dimensions and layout parameters."""
    index: int
    is_primary: bool
    width: float
    height: float
    visible_x: float
    visible_y: float
    visible_width: float
    visible_height: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class DesktopContextResult:
    """Complete desktop context snapshot."""
    status: str  # 'success', 'dry_run', 'failed'
    frontmost_app_name: str
    frontmost_bundle_id: str
    frontmost_pid: int
    active_window_title: str
    active_window_bounds: dict[str, float]
    active_window_display: int | None
    is_fullscreen: bool | None
    is_minimized: bool | None
    screens: list[ScreenMetadata]
    visible_windows: list[WindowMetadata]
    timestamp_utc: str
    latency_seconds: float
    contains_sensitive_content: bool
    error: str | None = None
    frontmost_bundle_path: str = ""
    capture_displays: list[dict[str, Any]] | None = None

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["screens"] = [s.to_dict() if isinstance(s, ScreenMetadata) else s for s in self.screens]
        d["visible_windows"] = [w.to_dict() if isinstance(w, WindowMetadata) else w for w in self.visible_windows]
        return d


def filter_sensitive_title(title: str) -> tuple[str, bool]:
    """Censor protected folder names or sensitive credentials in window titles."""
    if not title:
        return "", False
    if references_protected_location(title) or any(pattern.search(title) for pattern in SENSITIVE_TITLE_PATTERNS):
        return "[PROTECTED_OR_SENSITIVE]", True
    return title, False


def get_desktop_context_helper_path() -> Path:
    """Return path to compiled native Swift desktop context helper."""
    bin_dir = Path(__file__).resolve().parent / "bin"
    bin_path = bin_dir / "friday_desktop_observer"
    swift_src = bin_dir / "friday_desktop_context.swift"

    if not swift_src.is_file():
        return bin_path
    if (bin_path.is_file() and os.access(bin_path, os.X_OK)
            and bin_path.stat().st_mtime_ns >= swift_src.stat().st_mtime_ns):
        return bin_path

    # Build next to the destination and publish only a complete executable.
    with tempfile.TemporaryDirectory(dir=bin_dir) as build:
        executable = Path(build) / bin_path.name
        subprocess.run(
            ["/usr/bin/swiftc", "-O", str(swift_src), "-o", str(executable)],
            check=True, capture_output=True, timeout=60,
        )
        executable.chmod(0o755)
        executable.replace(bin_path)
    return bin_path


_CONTEXT_SCOPES = frozenset({"app", "window", "displays", "associated", "context"})
_CONTEXT_LABELS = {
    "com.apple.calculator": "Calculator",
    "com.apple.TextEdit": "TextEdit",
    "com.apple.Terminal": "Terminal",
}
CONTEXT_ERRORS = {
    "no_eligible_window": "I couldn’t find an eligible focused window.",
    "protected_application": "The current app is restricted for desktop observation.",
    "unsupported_metadata": "This desktop information is unavailable or outside the supported scope.",
    "missing_permission": "macOS Accessibility permission is unavailable for focused-window metadata.",
    "stale_context": "The desktop context changed during verification. Try a fresh request.",
    "ambiguous_context": "I couldn’t verify a unique window or display association.",
    "provider_failure": "I couldn’t verify desktop context from the local provider.",
    "missing_reference": "Which app or window do you mean? Ask about the foreground app or focused window first.",
    "expired_reference": "The desktop reference expired. Ask about the foreground app or focused window again.",
    "changed_reference": "The foreground app or focused window changed. Start with a fresh desktop request.",
    "ambiguous_reference": "Which desktop detail do you mean? Ask for the window size, state, or display.",
}
_MAX_GEOMETRY = 131_072
_CONTEXT_DEADLINE = 5


def _checked_geometry(value: dict[str, Any]) -> dict[str, float]:
    bounds = {key: value[key] for key in ("x", "y", "width", "height")}
    if any(type(number) not in (int, float) or not -_MAX_GEOMETRY <= number <= _MAX_GEOMETRY
           for number in bounds.values()) or min(bounds["width"], bounds["height"]) <= 0:
        raise ValueError("Invalid desktop geometry.")
    return bounds


def _display_association(window: dict, displays: list[dict]) -> int | None:
    def overlap(display: dict) -> float:
        width = min(window["x"] + window["width"], display["x"] + display["width"]) - max(window["x"], display["x"])
        height = min(window["y"] + window["height"], display["y"] + display["height"]) - max(window["y"], display["y"])
        return max(0, width) * max(0, height)

    areas = [(overlap(display), display["number"]) for display in displays]
    largest = max(area for area, _ in areas)
    matches = [number for area, number in areas if abs(area - largest) < 0.01]
    return matches[0] if largest > 0 and len(matches) == 1 else None


def _context_status(status: str) -> dict[str, Any]:
    return {"status": status, "error": CONTEXT_ERRORS[status]}


def _decode_observation(raw: Any, scope: str, nonce: str) -> dict[str, Any]:
    protocol = {"version", "nonce", "scope", "status"}
    if not isinstance(raw, dict) or type(raw.get("version")) is not int or raw["version"] != 1:
        return _context_status("provider_failure")
    if raw.get("nonce") != nonce or raw.get("scope") != scope:
        return _context_status("stale_context")
    status = raw.get("status")
    if isinstance(status, str) and status in CONTEXT_ERRORS and raw.keys() == protocol:
        return _context_status(status)
    has_app = scope != "displays"
    has_window = scope in {"window", "associated", "context"}
    has_displays = scope in {"displays", "associated", "context"}
    expected = protocol | ({"bundle", "pid"} if has_app else set())
    expected |= {"window"} if has_window else set()
    expected |= {"displays"} if has_displays else set()
    if status != "success" or raw.keys() != expected:
        return _context_status("provider_failure")

    result: dict[str, Any] = {"status": "success", "scope": scope}
    if has_app:
        bundle, pid = raw["bundle"], raw["pid"]
        if not isinstance(bundle, str) or bundle not in _CONTEXT_LABELS:
            return _context_status("protected_application")
        if type(pid) is not int or not 0 < pid < 2**31:
            return _context_status("provider_failure")
        if scope != "associated":
            result["app"] = _CONTEXT_LABELS[bundle]
    if has_window:
        window = raw["window"]
        allowed = {"owner_pid", "x", "y", "width", "height"}
        if scope != "associated":
            allowed |= {"fullscreen", "minimized"}
        if not isinstance(window, dict) or window.keys() - allowed:
            return _context_status("provider_failure")
        if type(window.get("owner_pid")) is not int or window["owner_pid"] != pid:
            return _context_status("ambiguous_context")
        bounds = _checked_geometry(window)
        if scope != "associated":
            result["window"] = bounds
            for field in ("fullscreen", "minimized"):
                if field in window:
                    if type(window[field]) is not bool:
                        return _context_status("provider_failure")
                    result["window"][field] = window[field]
            if window.get("fullscreen") is True and window.get("minimized") is True:
                return _context_status("ambiguous_context")

    if has_displays:
        found = raw["displays"]
        if not isinstance(found, list) or not 1 <= len(found) < 32:
            return _context_status("unsupported_metadata")
        displays = []
        identities = set()
        for display in found:
            base_fields = {
                "id", "x", "y", "width", "height", "pixel_width", "pixel_height", "primary",
            }
            visible_fields = {"visible_x", "visible_y", "visible_width", "visible_height"}
            if not isinstance(display, dict):
                return _context_status("provider_failure")
            fields = frozenset(display)
            if fields not in {
                frozenset(base_fields),
                frozenset(base_fields | visible_fields),
            }:
                return _context_status("provider_failure")
            identity = display["id"]
            if type(identity) is not int or not 0 < identity < 2**32 or identity in identities:
                return _context_status("ambiguous_context")
            if type(display["primary"]) is not bool or any(
                type(display[key]) is not int or not 0 < display[key] <= _MAX_GEOMETRY
                for key in ("pixel_width", "pixel_height")
            ):
                return _context_status("provider_failure")
            identities.add(identity)
            decoded = {
                **_checked_geometry(display), "primary": display["primary"],
                "pixel_width": display["pixel_width"], "pixel_height": display["pixel_height"],
            }
            if visible_fields.issubset(display):
                visible = _checked_geometry({
                    "x": display["visible_x"],
                    "y": display["visible_y"],
                    "width": display["visible_width"],
                    "height": display["visible_height"],
                })
                full = _checked_geometry(display)
                if (
                    visible["x"] < full["x"]
                    or visible["y"] < full["y"]
                    or visible["x"] + visible["width"] > full["x"] + full["width"]
                    or visible["y"] + visible["height"] > full["y"] + full["height"]
                ):
                    return _context_status("provider_failure")
                decoded["visible_frame"] = visible
            displays.append(decoded)
        if sum(display["primary"] for display in displays) != 1:
            return _context_status("ambiguous_context")
        displays.sort(key=lambda display: not display["primary"])
        for number, display in enumerate(displays, 1):
            display["number"] = number
        if scope != "associated":
            result["displays"] = displays
        if has_window:
            number = _display_association(bounds, displays)
            if number is None:
                return _context_status("ambiguous_context")
            result["display"] = next(display for display in displays if display["number"] == number)
    return result


def observe_desktop_context(scope: str) -> dict[str, Any]:
    """Read one scoped observation. Return only validated, permitted fields."""
    if scope not in _CONTEXT_SCOPES:
        return _context_status("unsupported_metadata")
    try:
        binary = get_desktop_context_helper_path()
        if not binary.is_file() or not os.access(binary, os.X_OK):
            return _context_status("provider_failure")
        nonce = secrets.token_hex(16)
        started = time.monotonic()
        process = subprocess.run(
            [str(binary), "--observe", scope, nonce], capture_output=True,
            text=True, timeout=_CONTEXT_DEADLINE,
        )
        if time.monotonic() - started >= _CONTEXT_DEADLINE:
            return _context_status("stale_context")
        if process.returncode or len(process.stdout) > 16_384:
            return _context_status("provider_failure")
        return _decode_observation(json.loads(process.stdout), scope, nonce)
    except subprocess.TimeoutExpired:
        return _context_status("stale_context")
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        return _context_status("provider_failure")



class DesktopSession:
    """Session-owned observer channel. The native helper alone retains identity."""

    def __init__(self) -> None:
        self._process: subprocess.Popen | None = None
        self._expires = 0.0

    def close(self) -> None:
        process, self._process = self._process, None
        self._expires = 0.0
        if process is not None:
            process.stdin.close()
            try:
                process.wait(timeout=0.2)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
            finally:
                process.stdout.close()

    def observe(self, scope: str, *, follow: bool) -> dict[str, Any]:
        if scope not in _CONTEXT_SCOPES or scope == "displays":
            return _context_status("unsupported_metadata")
        if follow and self._process is None:
            return _context_status("missing_reference")
        if self._process is not None and (
            time.monotonic() >= self._expires or self._process.poll() is not None
        ):
            self.close()
            if follow:
                return _context_status("expired_reference")

        try:
            if self._process is None:
                binary = get_desktop_context_helper_path()
                if not binary.is_file() or not os.access(binary, os.X_OK):
                    return _context_status("provider_failure")
                self._process = subprocess.Popen(
                    [str(binary), "--observe-session"], stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0,
                )
            nonce = secrets.token_hex(16)
            mode = "follow" if follow else "anchor"
            started = time.monotonic()
            deadline = started + _CONTEXT_DEADLINE
            request = f"{mode} {scope} {nonce}\n".encode("ascii")
            if self._process.stdin.write(request) != len(request):
                self.close()
                return _context_status("provider_failure")
            response = bytearray()
            fd = self._process.stdout.fileno()
            while len(response) <= 16_384:
                remaining = deadline - time.monotonic()
                if remaining <= 0 or not select.select([fd], [], [], remaining)[0]:
                    self.close()
                    return _context_status("stale_context")
                chunk = os.read(fd, 4_096)
                if not chunk:
                    break
                response.extend(chunk)
                if b"\n" in chunk:
                    if len(response) <= 16_384 and response.endswith(b"\n") and response.count(b"\n") == 1:
                        result = _decode_observation(json.loads(response), scope, nonce)
                        if result["status"] == "success":
                            self._expires = started + 60
                        else:
                            self.close()
                        return result
                    break
        except (OSError, ValueError, TypeError, KeyError, RecursionError):
            pass
        self.close()
        return _context_status("provider_failure")


def format_desktop_observation(data: dict[str, Any]) -> str:
    if data["status"] != "success":
        return data["error"]
    field = data.get("requested_field")
    if field == "size":
        window = data["window"]
        return f"The focused window is {window['width']:g} × {window['height']:g} points."
    if field in {"fullscreen", "minimized"}:
        value = data["window"].get(field)
        state = "unavailable" if value is None else "yes" if value else "no"
        return f"{field.capitalize()} state is {state}."
    lines = []
    if app := data.get("app"):
        lines.append(f"The foreground app is {app}.")
    if window := data.get("window"):
        lines.append(
            f"The focused window is {window['width']:g} × {window['height']:g} points "
            f"at ({window['x']:g}, {window['y']:g})."
        )
        for field, label in (("fullscreen", "Fullscreen"), ("minimized", "Minimized")):
            value = window.get(field)
            state = "unavailable" if value is None else "yes" if value else "no"
            lines.append(f"{label} state is {state}.")
    if displays := data.get("displays"):
        lines.append(f"Active displays: {len(displays)}.")
        for display in displays:
            primary = " (primary)" if display["primary"] else ""
            lines.append(f"Display {display['number']}{primary} is {display['pixel_width']} × {display['pixel_height']} pixels.")
    if display := data.get("display"):
        lines.append(
            f"The focused window is on display {display['number']} "
            f"({display['pixel_width']} × {display['pixel_height']} pixels)."
        )
    return "\n".join(lines)


def get_desktop_context(
    filter_privacy: bool = True,
    dry_run: bool = False,
    is_private_session: bool = False,
    *, native_only: bool = False,
) -> DesktopContextResult:
    """Retrieve structured active window, frontmost application, and desktop layout context.

    Guarantees:
    - Metadata-only: strictly ZERO pixel capture or screen recording invoked.
    - PrivacyGuard censorship: protected targets or sensitive repositories masked.
    - Ephemeral: no persistence or tracking across sessions.
    """
    start_time = time.perf_counter()

    if dry_run:
        return DesktopContextResult(
            status="dry_run",
            frontmost_app_name="[DRY_RUN] Frontmost App",
            frontmost_bundle_id="com.friday.dryrun",
            frontmost_pid=1234,
            active_window_title="[DRY_RUN] Active Window Title",
            active_window_bounds={"x": 100.0, "y": 100.0, "width": 1200.0, "height": 800.0},
            active_window_display=0,
            is_fullscreen=False,
            is_minimized=False,
            screens=[
                ScreenMetadata(
                    index=0,
                    is_primary=True,
                    width=1680.0,
                    height=1050.0,
                    visible_x=0.0,
                    visible_y=0.0,
                    visible_width=1680.0,
                    visible_height=1050.0,
                )
            ],
            visible_windows=[
                WindowMetadata(
                    window_id=1,
                    owner_name="[DRY_RUN] App",
                    owner_pid=1234,
                    title="[DRY_RUN] Window",
                    x=100.0,
                    y=100.0,
                    width=1200.0,
                    height=800.0,
                    layer=0,
                    is_on_screen=True,
                    display_index=0,
                )
            ],
            timestamp_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
            latency_seconds=time.perf_counter() - start_time,
            contains_sensitive_content=False,
        )

    if not native_only:
        snapshot = observe_desktop_context("context")
        bounds = snapshot.get("window", {})
        return DesktopContextResult(
            status=snapshot["status"],
            frontmost_app_name=snapshot.get("app", ""),
            frontmost_bundle_id="",
            frontmost_pid=0,
            active_window_title="",
            active_window_bounds={key: bounds[key] for key in ("x", "y", "width", "height") if key in bounds},
            active_window_display=snapshot.get("display", {}).get("number"),
            is_fullscreen=bounds.get("fullscreen"),
            is_minimized=bounds.get("minimized"),
            screens=[
                ScreenMetadata(
                    index=display["number"], is_primary=display["primary"],
                    width=display["pixel_width"], height=display["pixel_height"],
                    visible_x=display["x"], visible_y=display["y"],
                    visible_width=display["width"], visible_height=display["height"],
                )
                for display in snapshot.get("displays", [])
            ],
            visible_windows=[],
            timestamp_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
            latency_seconds=time.perf_counter() - start_time,
            contains_sensitive_content=snapshot["status"] == "protected_application",
            error=snapshot.get("error"),
        )

    bin_path = Path(__file__).resolve().parent / "bin" / "friday_capture_context"
    raw_data: dict[str, Any] = {"status": "helper_missing"}
    if bin_path.exists() and os.access(bin_path, os.X_OK):
        raw_data = {}
        try:
            nonce = secrets.token_hex(16)
            proc = subprocess.run(
                [str(bin_path), "--capture-inspection", nonce],
                capture_output=True,
                text=True,
                timeout=10,
            )
            if proc.returncode == 0:
                parsed = json.loads(proc.stdout)
                if isinstance(parsed, dict):
                    raw_data = parsed
                    if parsed.get("status") == "success":
                        if parsed.get("capture_inspection_version") != 3:
                            raw_data = {"status": "helper_outdated"}
                        elif parsed.get("capture_inspection_nonce") != nonce:
                            raw_data = {"status": "stale_metadata"}
        except (OSError, subprocess.SubprocessError, ValueError):
            pass

    # Process and sanitize output
    screens: list[ScreenMetadata] = []
    for sc in raw_data.get("screens", []):
        screens.append(
            ScreenMetadata(
                index=sc.get("index", 0),
                is_primary=sc.get("is_primary", False),
                width=float(sc.get("width", 0.0)),
                height=float(sc.get("height", 0.0)),
                visible_x=float(sc.get("visible_x", 0.0)),
                visible_y=float(sc.get("visible_y", 0.0)),
                visible_width=float(sc.get("visible_width", 0.0)),
                visible_height=float(sc.get("visible_height", 0.0)),
            )
        )

    has_sensitive = False
    raw_active_title = raw_data.get("active_window_title", "")
    active_title, active_is_sens = filter_sensitive_title(raw_active_title) if filter_privacy else (raw_active_title, False)
    if active_is_sens:
        has_sensitive = True

    windows: list[WindowMetadata] = []
    for w in raw_data.get("visible_windows", []):
        raw_w_title = w.get("title", "")
        clean_title, w_sens = filter_sensitive_title(raw_w_title) if filter_privacy else (raw_w_title, False)
        if w_sens:
            has_sensitive = True

        windows.append(
            WindowMetadata(
                window_id=w.get("window_id", 0),
                owner_name=w.get("owner_name", ""),
                owner_pid=w.get("owner_pid", 0),
                title=clean_title,
                x=float(w.get("x", 0.0)),
                y=float(w.get("y", 0.0)),
                width=float(w.get("width", 0.0)),
                height=float(w.get("height", 0.0)),
                layer=w.get("layer", 0),
                is_on_screen=w.get("is_on_screen", not native_only),
                display_index=w.get("display_index", 0),
                is_protected_or_sensitive=w_sens,
            )
        )

    dur = time.perf_counter() - start_time

    return DesktopContextResult(
        status=raw_data.get("status", "failed") if native_only else "success",
        frontmost_app_name=raw_data.get("frontmost_app_name", "Unknown"),
        frontmost_bundle_id=raw_data.get("frontmost_bundle_id", "Unknown"),
        frontmost_pid=raw_data.get("frontmost_pid", 0),
        frontmost_bundle_path=raw_data.get("frontmost_bundle_path", "") if native_only else "",
        capture_displays=raw_data.get("capture_displays") if native_only else None,
        active_window_title=active_title,
        active_window_bounds=raw_data.get("active_window_bounds", {"x": 0.0, "y": 0.0, "width": 0.0, "height": 0.0}),
        active_window_display=raw_data.get("active_window_display", 0),
        is_fullscreen=raw_data.get("is_fullscreen", False),
        is_minimized=raw_data.get("is_minimized", False),
        screens=screens,
        visible_windows=windows,
        timestamp_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
        latency_seconds=dur,
        contains_sensitive_content=has_sensitive,
    )


def classify_desktop_intent(query: str) -> tuple[str, bool]:
    """Distinguish metadata-only context queries from visual/OCR screen interpretation requests.

    Returns:
        (intent_type: 'metadata' | 'visual' | 'none', requires_single_use_auth: bool)
    """
    if not query:
        return "none", False

    q = query.lower().strip()

    # Visual inspection queries requiring pixels / OCR
    visual_patterns = [
        r"(?i)\b(?:explain|read|check|analyze|what\s+is\s+the|find)\s+(?:the\s+)?error\b",
        r"(?i)\b(?:what\s+is\s+written|read\s+text|ocr|extract\s+text)\s+(?:on|in|from)\s+(?:the\s+)?(?:screen|window)\b",
        r"(?i)\b(?:kya\s+likha\s+hai|error\s+samjhao|error\s+kya\s+hai)\b",
    ]

    for pat in visual_patterns:
        if re.search(pat, q):
            return "visual", True

    # Metadata queries (frontmost app, window title, monitor, layout)
    metadata_patterns = [
        r"(?i)\b(?:which|what)\s+app(?:lication)?(?:\s+am\s+i\s+using)?\b",
        r"(?i)\b(?:what\s+window|active\s+window|current\s+window)\b",
        r"(?i)\b(?:which\s+monitor|which\s+display|screen\s+resolution)\b",
        r"(?i)\b(?:how\s+are\s+my\s+windows\s+arranged|window\s+layout|window\s+size|desktop\s+context)\b",
        r"(?i)\b(?:what\s+am\s+i\s+working\s+on)\b",
        r"(?i)\b(?:screen\s+par\s+kya\s+khula\s+hai|kaunsa\s+app\s+hai|current\s+window\s+ka\s+size)\b",
    ]

    for pat in metadata_patterns:
        if re.search(pat, q):
            return "metadata", False

    return "none", False
