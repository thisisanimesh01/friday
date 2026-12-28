"""Explicit one-time window capture and legacy camera isolation.

Native screenshots use passive permission preflight, a reviewed Calculator
window identity and exclusive publication in the workspace screenshots folder.
Simulation never publishes a screenshot.
"""

from __future__ import annotations

import ctypes
import datetime
import math
import os
import re
import secrets
import stat
import struct
import subprocess
import sys
import tempfile
import threading
import time
import uuid
import zlib
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import Any

from friday.logger import get_logger
from friday.security.privacy_guard import (
    is_path_permanently_protected,
    references_protected_location,
    validate_workspace_path,
)

logger = get_logger("MacOSMediaCapture")

CAMERA_SUBDIR = "camera"
SCREENSHOTS_SUBDIR = "screenshots"
@dataclass(frozen=True)
class CalculatorCapture:
    path: Path
    digest: bytes
    file_identity: tuple[int, ...]
    session: str


_latest_calculator_capture: CalculatorCapture | None = None


def latest_calculator_capture(session: str | None = None) -> CalculatorCapture | None:
    """Return provenance only to the session that authorized capture."""
    with _CAPTURE_AUTH_LOCK:
        capture = _latest_calculator_capture
        if session and isinstance(capture, CalculatorCapture) and capture.session == session:
            return capture
        return None


def clear_calculator_capture(session: str) -> None:
    global _latest_calculator_capture
    with _CAPTURE_AUTH_LOCK:
        if isinstance(_latest_calculator_capture, CalculatorCapture) and _latest_calculator_capture.session == session:
            _latest_calculator_capture = None


# ── Single-Use Authorization Token ───────────────────────────────────────────


@dataclass
class SingleUseCaptureAuthorization:
    nonce: str  # 32-byte cryptographically secure hex token
    mode: str  # 'fullscreen', 'window', 'region'
    target: str | None
    geometry: tuple[float, float, float, float] | None  # reviewed window bounds in points
    issued_at: float
    timeout_s: float = 30.0
    consumed: bool = False
    claimed: bool = False
    display_index: int = 1
    window_identity: tuple | None = None
    output_filename: str | None = None
    session: str | None = None

    def is_valid(
        self,
        mode: str,
        target: str | None = None,
        geometry: tuple[int, int, int, int] | None = None,
        display_index: int = 1,
        session: str | None = None,
        window_identity: tuple | None = None,
    ) -> tuple[bool, str]:
        if self.consumed:
            return False, "Capture authorization token has already been consumed."
        age = time.monotonic() - self.issued_at
        if not math.isfinite(self.timeout_s) or not 0 <= age < self.timeout_s:
            return False, f"Capture authorization expired after {self.timeout_s}s."
        if self.mode != mode:
            return False, f"Authorization token mode mismatch (expected '{self.mode}', requested '{mode}')."
        if self.target != target:
            return False, f"Authorization token target mismatch (expected '{self.target}', requested '{target}')."
        if geometry is None or self.geometry != geometry:
            return False, f"Authorization token geometry mismatch (expected '{self.geometry}', requested '{geometry}')."
        if self.display_index != display_index:
            return False, "Authorization token display mismatch."
        if not self.session or not session or session != self.session:
            return False, "Capture authorization session mismatch."
        if mode != "window" or not _valid_capture_identity(window_identity) or self.window_identity != window_identity:
            return False, "Capture authorization window identity mismatch."
        return True, "Valid"

    def consume(self) -> None:
        """Atomically mark token as consumed to prevent replay."""
        self.consumed = True


_ACTIVE_CAPTURE_AUTH: SingleUseCaptureAuthorization | None = None
_CAPTURE_AUTH_LOCK = threading.Lock()

# Capture session binding: every issued capture authorization is bound to a
# session id so that replayed tokens cannot be used under a different session.
_CAPTURE_SESSION: str | None = None


def get_or_create_capture_session() -> str:
    """Return the current capture session id, creating one on first use."""
    global _CAPTURE_SESSION
    if _CAPTURE_SESSION is None:
        _CAPTURE_SESSION = secrets.token_hex(8)
    return _CAPTURE_SESSION


def set_capture_session(session: str | None) -> None:
    """Explicitly set (or clear) the capture session id."""
    global _CAPTURE_SESSION
    _CAPTURE_SESSION = session


def get_capture_session() -> str | None:
    """Return the current capture session id, if set."""
    return _CAPTURE_SESSION


def issue_single_use_capture_authorization(
    mode: str,
    target: str | None = None,
    geometry: tuple[int, int, int, int] | None = None,
    timeout_s: float = 30.0,
    *,
    display_index: int = 1,
    window_identity: tuple | None = None,
    output_filename: str | None = None,
    session: str | None = None,
) -> SingleUseCaptureAuthorization:
    """Issue a fresh, cryptographically bound single-use capture authorization token."""
    global _ACTIVE_CAPTURE_AUTH
    token = SingleUseCaptureAuthorization(
        nonce=secrets.token_hex(16),  # 32-character crypto-random hex
        mode=mode.lower().strip(),
        target=target,
        geometry=geometry,
        issued_at=time.monotonic(),
        timeout_s=timeout_s,
        display_index=display_index,
        window_identity=window_identity,
        output_filename=output_filename,
        session=session,
    )
    with _CAPTURE_AUTH_LOCK:
        _ACTIVE_CAPTURE_AUTH = token
    return token


def revoke_capture_authorization(session: str | None = None) -> None:
    """Revoke any active capture authorization immediately."""
    global _ACTIVE_CAPTURE_AUTH
    with _CAPTURE_AUTH_LOCK:
        if session is None or (_ACTIVE_CAPTURE_AUTH and _ACTIVE_CAPTURE_AUTH.session == session):
            _ACTIVE_CAPTURE_AUTH = None


def get_active_capture_authorization() -> SingleUseCaptureAuthorization | None:
    global _ACTIVE_CAPTURE_AUTH
    with _CAPTURE_AUTH_LOCK:
        return _ACTIVE_CAPTURE_AUTH


# ── Screen Recording Permission Framework ───────────────────────────────────

def check_screen_recording_permission() -> dict[str, Any]:
    """Check Screen Recording passively without requesting access or reading pixels."""
    if sys.platform != "darwin" or os.getenv("FRIDAY_TEST_MODE") == "1":
        return {"granted": False, "status": "unavailable", "error": "Screen Recording is unavailable in this session."}
    try:
        framework = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
        preflight = framework.CGPreflightScreenCaptureAccess
        preflight.argtypes = []
        preflight.restype = ctypes.c_bool
        if preflight():
            return {"granted": True, "status": "authorized", "message": "Screen Recording permission is available."}
        return {"granted": False, "status": "denied", "error": "Screen Recording permission is not granted.",
                "guidance": "Review Screen & System Audio Recording in macOS Privacy & Security settings."}
    except (OSError, AttributeError):
        return {"granted": False, "status": "unavailable", "error": "Screen Recording permission could not be checked."}


# ── Display Discovery & Inspection ───────────────────────────────────────────

@dataclass
class DisplayInfo:
    id: int
    name: str
    width: int
    height: int
    is_main: bool
    scale_factor: float = 2.0


def discover_displays() -> list[dict[str, Any]]:
    """Report only displays returned by the validated metadata observer."""
    from friday.macos.desktop_context import observe_desktop_context

    observation = observe_desktop_context("displays")
    if observation.get("status") != "success":
        return []
    return [
        {
            "index": item["number"], "name": f"Display {item['number']}",
            "resolution": f"{item['pixel_width']}x{item['pixel_height']}",
            "width": item["pixel_width"], "height": item["pixel_height"],
            "is_main": item["primary"], "safe_bounds": item.get("visible_frame"),
        }
        for item in observation["displays"]
    ]


def get_display_info(display_index: int = 1) -> dict[str, Any] | None:
    """Report verified display dimensions and safe bounds, when both are available."""
    return next((item for item in discover_displays() if item["index"] == display_index), None)


def get_display_safe_bounds(display_index: int = 1) -> dict[str, Any] | None:
    """Report the safe bounds of one display (menu bar and margins excluded)."""
    info = get_display_info(display_index)
    return None if info is None else info["safe_bounds"]


def get_active_window_geometry() -> dict[str, Any] | None:
    """Report the current frontmost window geometry (fail-closed when unavailable)."""
    return get_frontmost_window_bounds()


def get_screen_recording_permission_status() -> dict[str, Any]:
    """Report Screen Recording permission availability without requesting access."""
    return check_screen_recording_permission()


def get_screen_observation() -> dict[str, Any]:
    """Combined read-only screen observation: displays, safe bounds, foreground app, window geometry and permission."""
    displays = discover_displays()
    active_window = get_frontmost_window_bounds()
    display_info = get_display_info(1) if displays else None
    return {
        "displays": displays,
        "display_info": display_info,
        "safe_bounds": None if display_info is None else display_info["safe_bounds"],
        "frontmost_app": None if active_window is None else active_window.get("app_name"),
        "active_window": active_window,
        "screen_recording_permission": check_screen_recording_permission(),
    }


# ── Pure Python PNG Metadata Stripping & Validation ──────────────────────────

def validate_and_strip_png(png_path: Path) -> tuple[bool, str]:
    """Validates PNG signature and strips metadata chunks (tEXt, zTXt, iTXt, pHYs).

    Returns:
        (success: bool, message: str)
    """
    if not png_path.exists():
        return False, f"File '{png_path}' does not exist."

    if png_path.stat().st_size > 1024 * 1024:
        return False, "PNG file is too large."
    data = png_path.read_bytes()
    png_sig = b"\x89PNG\r\n\x1a\n"
    if not data.startswith(png_sig):
        return False, "Invalid PNG file signature."

    # Parse and retain only critical image rendering chunks: IHDR, IDAT, PLTE, IEND
    allowed_chunks = {b"IHDR", b"IDAT", b"PLTE", b"IEND"}
    clean = bytearray(png_sig)
    idx = 8
    has_ihdr = False
    has_iend = False
    compressed = bytearray()
    idat_closed = False
    row_size = height = 0

    try:
        while idx < len(data):
            if idx + 8 > len(data):
                break
            length = struct.unpack(">I", data[idx:idx + 4])[0]
            ctype = data[idx + 4:idx + 8]
            chunk_total = 12 + length
            if idx + chunk_total > len(data):
                break

            chunk_bytes = data[idx:idx + chunk_total]
            end = idx + chunk_total
            checksum = int.from_bytes(data[end - 4:end], "big")
            if zlib.crc32(data[idx + 4:end - 4]) != checksum:
                return False, "PNG contains an invalid chunk checksum."
            if ctype == b"IHDR":
                if has_ihdr or idx != len(png_sig) or length != 13:
                    return False, "PNG header is invalid."
                width, height, depth, color, compression, filtering, interlace = struct.unpack(
                    ">IIBBBBB", data[idx + 8:end - 4],
                )
                if not (0 < width <= 8192 and 0 < height <= 8192 and width * height <= 8_000_000):
                    return False, "PNG dimensions are unsupported."
                if depth != 8 or color not in {2, 6} or any((compression, filtering, interlace)):
                    return False, "PNG pixel encoding is unsupported."
                row_size = 1 + width * (3 if color == 2 else 4)
                has_ihdr = True
            elif ctype == b"IDAT":
                if idat_closed or not has_ihdr:
                    return False, "PNG image chunks are out of order."
                compressed.extend(data[idx + 8:end - 4])
            elif ctype == b"IEND":
                if length != 0 or end != len(data):
                    return False, "PNG ending is invalid."
                has_iend = True

            elif not ctype[0] & 32 and ctype != b"PLTE":
                return False, "PNG contains an unknown critical chunk."
            if ctype != b"IDAT" and compressed:
                idat_closed = True
            if ctype in allowed_chunks:
                clean.extend(chunk_bytes)

            idx += chunk_total

        if not has_ihdr or not compressed or not has_iend:
            return False, "PNG is missing required image chunks."
        decoder = zlib.decompressobj()
        expected_size = height * row_size
        pixels = decoder.decompress(compressed, expected_size + 1)
        if (
            len(pixels) != expected_size or not decoder.eof or decoder.unused_data
            or any(value > 4 for value in pixels[::row_size])
        ):
            return False, "PNG pixel data is invalid."

        # Atomically overwrite clean metadata-stripped PNG
        temp_clean = png_path.with_suffix(".tmp")
        try:
            temp_clean.write_bytes(bytes(clean))
            temp_clean.replace(png_path)
        except BaseException:
            try:
                temp_clean.unlink()
            except OSError:
                pass
            raise
        return True, "PNG valid and metadata stripped."
    except (OSError, ValueError, struct.error, zlib.error):
        return False, "PNG validation or metadata stripping failed."


def create_synthetic_test_png(
    target_path: Path,
    width: int = 100,
    height: int = 100,
    color: tuple[int, int, int] = (64, 128, 255),
) -> None:
    """Creates a valid, lightweight synthetic PNG image without external imaging libraries."""
    png_sig = b"\x89PNG\r\n\x1a\n"
    ihdr_data = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    ihdr_crc = zlib.crc32(b"IHDR" + ihdr_data)
    ihdr = struct.pack(">I", len(ihdr_data)) + b"IHDR" + ihdr_data + struct.pack(">I", ihdr_crc)

    raw = bytearray()
    r, g, b = color
    for _ in range(height):
        raw.append(0)  # Filter type: None
        for _ in range(width):
            raw.extend([r, g, b])

    compressed = zlib.compress(bytes(raw))
    idat_crc = zlib.crc32(b"IDAT" + compressed)
    idat = struct.pack(">I", len(compressed)) + b"IDAT" + compressed + struct.pack(">I", idat_crc)

    iend_crc = zlib.crc32(b"IEND")
    iend = struct.pack(">I", 0) + b"IEND" + struct.pack(">I", iend_crc)

    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_bytes(png_sig + ihdr + idat + iend)


# ── Active Window Geometry Discovery ─────────────────────────────────────────

def get_frontmost_window_bounds() -> dict[str, Any] | None:
    """Queries frontmost application and window bounding geometry via System Events."""
    script = '''
    set delimiter to character id 31
    set appName to ""
    set frontApp to missing value
    set windowList to {}
    set currentWindow to missing value
    set positionPair to {}
    set sizePair to {}
    set titleText to ""
    set xText to ""
    set yText to ""
    set widthText to ""
    set heightText to ""
    tell application "System Events"
        set my frontApp to first application process whose frontmost is true
        set my appName to (name of (my frontApp)) as text
        set my windowList to windows of (my frontApp)
        if (count of (my windowList)) is 0 then return "NO_WINDOW"
        set my currentWindow to item 1 of (my windowList)
        try
            set my titleText to (get name of (my currentWindow)) as text
        on error
            set my titleText to ""
        end try
        try
            set my positionPair to position of (my currentWindow)
            if (count of (my positionPair)) is 2 then
                set my xText to (item 1 of (my positionPair)) as text
                set my yText to (item 2 of (my positionPair)) as text
            end if
        on error
            set my xText to ""
            set my yText to ""
        end try
        try
            set my sizePair to size of (my currentWindow)
            if (count of (my sizePair)) is 2 then
                set my widthText to (item 1 of (my sizePair)) as text
                set my heightText to (item 2 of (my sizePair)) as text
            end if
        on error
            set my widthText to ""
            set my heightText to ""
        end try
        return (my appName) & (my delimiter) & (my titleText) & (my delimiter) & (my xText) & (my delimiter) & (my yText) & (my delimiter) & (my widthText) & (my delimiter) & (my heightText)
    end tell
    '''
    try:
        proc = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=3.0)
        if proc.returncode != 0:
            return None
        output = proc.stdout.strip()
        if output == "NO_WINDOW":
            return None
        parts = output.split("\x1f")
        if len(parts) != 6 or not parts[0] or not all(parts[index] for index in range(2, 6)):
            return None
        values = [float(parts[index]) for index in range(2, 6)]
        if any(not math.isfinite(value) or not value.is_integer() for value in values):
            return None
        x, y, width, height = (int(value) for value in values)
        if width <= 0 or height <= 0:
            return None
        return {
            "app_name": parts[0],
            "window_title": parts[1],
            "x": x,
            "y": y,
            "width": width,
            "height": height,
        }
    except Exception as e:
        logger.debug(f"Frontmost window query error: {e}")
    return None


# ── PrivacyGuard Pre-Flight Window Scan ──────────────────────────────────────

def is_protected_content_visible_on_screen() -> bool:
    """Inspects running visible application window titles for protected folder references.

    Fails closed if any window title mentions 'me and she' or blocked locations.
    """
    try:
        script = '''
        set winTitles to {}
        set processList to {}
        set processCount to 0
        set processOrdinal to 0
        set windowList to {}
        set windowCount to 0
        set windowOrdinal to 0
        set currentProcess to missing value
        set currentWindow to missing value
        set titleText to ""
        set scanIncomplete to false
        tell application "System Events"
            set my processList to (every application process whose visible is true)
            set my processCount to count of (my processList)
            repeat (my processCount) times
                set my processOrdinal to (my processOrdinal) + 1
                set my currentProcess to item (my processOrdinal) of (my processList)
                try
                    set my windowList to windows of (my currentProcess)
                    set my windowCount to count of (my windowList)
                on error
                    set my scanIncomplete to true
                    set my windowCount to 0
                end try
                set my windowOrdinal to 0
                repeat (my windowCount) times
                    set my windowOrdinal to (my windowOrdinal) + 1
                    set my currentWindow to item (my windowOrdinal) of (my windowList)
                    set my titleText to ""
                    try
                        set my titleText to (get name of (my currentWindow)) as text
                    on error
                        set my scanIncomplete to true
                    end try
                    if (my titleText) is not "" then set end of (my winTitles) to (my titleText)
                end repeat
            end repeat
            if (my scanIncomplete) then return "SCAN_INCOMPLETE" & (character id 31) & (my winTitles as text)
            return my winTitles as text
        end tell
        '''
        proc = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=3.0)
        if proc.returncode != 0:
            logger.warning("Window title visibility scan failed; blocking capture.")
            return True
        out = proc.stdout.strip().lower()
        if not out or "scan_incomplete" in out:
            logger.warning("Window title visibility scan was incomplete; blocking capture.")
            return True
        if "me and she" in out or "me_and_she" in out:
            logger.warning("Protected folder title detected on display; blocking capture.")
            return True
        for term in ("photos library", "login.keychain", "messages"):
            if term in out:
                logger.warning(f"Sensitive location '{term}' detected in window title; blocking capture.")
                return True
    except Exception as e:
        logger.debug(f"Window title visibility scan failed: {e}")
        return True
    return False


def _generate_timestamp_filename(prefix: str, ext: str) -> str:
    ts = datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    nonce = str(uuid.uuid4())[:6]
    return f"{prefix}_{ts}_{nonce}.{ext.lstrip('.')}"


# ── Comprehensive Screen Capture Handler (Milestone 7.1) ─────────────────────

def _capture_filename(name: str | None) -> str | None:
    if name is None:
        return _generate_timestamp_filename("screenshot", "png")
    if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}\.png", name) and not references_protected_location(name):
        return name
    return None


_CAPTURE_REFUSALS = {
    "isolation_enabled": "Live capture is unavailable in this isolated session.",
    "helper_missing": "Build the Calculator metadata helper before requesting another screenshot.",
    "helper_outdated": "Rebuild the Calculator metadata helper, then request a fresh screenshot.",
    "helper_permission_unavailable": "The Calculator metadata helper could not verify Screen Recording permission.",
    "metadata_unavailable": "macOS did not provide usable Calculator window metadata.",
    "stale_metadata": "The Calculator metadata response did not match the current check.",
    "foreground_changed": "The foreground application changed during the window check.",
    "privacy_blocked": "The privacy check refused this capture.",
    "calculator_not_frontmost": "Calculator is not the foreground application.",
    "calculator_identity_unverified": "The foreground Calculator process could not be verified.",
    "calculator_window_missing": "No visible standard Calculator window was found.",
    "multiple_calculator_windows": "More than one standard Calculator window is visible.",
    "calculator_window_not_topmost": "The Calculator window is not the topmost standard window.",
    "window_title_unavailable": "macOS did not provide a verifiable Calculator window title.",
    "unsupported_window_title": "The Calculator window is not a supported standard window.",
    "invalid_window_metadata": "The Calculator window identity or bounds could not be verified.",
    "window_identity_changed": "The reviewed Calculator window changed.",
}


_CAPTURE_PRIVACY_REASONS = {
    "protected_foreground_application": "The foreground app is restricted.",
    "sensitive_active_title": "The active window did not pass the privacy check.",
    "sensitive_visible_title": "A visible window did not pass the privacy check.",
    "sensitive_target_window": "The requested window did not pass the privacy check.",
}


def _capture_refusal(reason: str, stage: str) -> dict[str, str]:
    if reason in _CAPTURE_PRIVACY_REASONS:
        return {
            "status": "privacy_blocked", "reason": reason,
            "error": f"[{stage}: privacy_blocked] {_CAPTURE_PRIVACY_REASONS[reason]}",
            "guidance": "Return to a cleared Calculator window and request a fresh review.",
        }
    message = _CAPTURE_REFUSALS[reason]
    guidance = (
        "Bring the cleared Calculator window to the front and request a fresh screenshot."
        if reason in {"foreground_changed", "calculator_not_frontmost", "calculator_window_not_topmost",
                      "calculator_window_missing", "multiple_calculator_windows", "window_identity_changed"}
        else "No screenshot was saved."
    )
    return {"status": reason, "error": f"[{stage}: {reason}] {message}", "guidance": guidance}


def _capture_display_identity(displays, bounds):
    """Require a unique display containing the whole window in Quartz coordinates."""
    if not isinstance(displays, list) or not displays:
        return None
    topology = []
    matches = []
    x, y, width, height = bounds
    keys = ("id", "index", "x", "y", "width", "height", "scale")
    for index, display in enumerate(displays, 1):
        if not isinstance(display, dict) or not all(key in display for key in keys):
            return None
        identity = tuple(display[key] for key in keys)
        did, ordinal, dx, dy, dw, dh, scale = identity
        if (
            type(did) is not int or not 0 < did < 2**32 or type(ordinal) is not int or ordinal != index
            or not all(type(value) in {int, float} and math.isfinite(value) for value in identity[2:])
            or not 0 < dw <= 32768 or not 0 < dh <= 32768 or not 1 <= scale <= 4
        ):
            return None
        topology.append(identity)
        if x >= dx and y >= dy and x + width <= dx + dw and y + height <= dy + dh:
            matches.append(identity)
    if len(matches) != 1 or len({entry[0] for entry in topology}) != len(topology):
        return None
    return (matches[0], tuple(topology))


def _capture_observation():
    from friday.macos.desktop_context import get_desktop_context

    return None if os.getenv("FRIDAY_TEST_MODE") == "1" else get_desktop_context(native_only=True)


def _inspect_capture_window() -> tuple[str, tuple | None]:
    """Return only a fixed decision code and the internal approved identity."""
    try:
        snapshot = _capture_observation()
        if snapshot is None:
            return "isolation_enabled", None
        if snapshot.status in {"helper_missing", "helper_outdated", "helper_permission_unavailable",
                                "stale_metadata", "foreground_changed"}:
            return snapshot.status, None
        if snapshot.status == "protected_application":
            return "protected_foreground_application", None
        if snapshot.status != "success":
            return "metadata_unavailable", None
        if snapshot.contains_sensitive_content:
            if snapshot.active_window_title == "[PROTECTED_OR_SENSITIVE]":
                return "sensitive_active_title", None
            if any(window.is_protected_or_sensitive for window in snapshot.visible_windows):
                return "sensitive_visible_title", None
            return "privacy_blocked", None
        if snapshot.frontmost_bundle_id != "com.apple.calculator":
            return "calculator_not_frontmost", None
        if snapshot.frontmost_bundle_path != "/System/Applications/Calculator.app" or snapshot.frontmost_pid <= 0:
            return "calculator_identity_unverified", None
        windows = snapshot.visible_windows
        candidates = [window for window in windows if window.owner_pid == snapshot.frontmost_pid]
        if snapshot.is_minimized or not candidates:
            return "calculator_window_missing", None
        if len(candidates) != 1:
            return "multiple_calculator_windows", None
        if windows[0] is not candidates[0]:
            return "calculator_window_not_topmost", None
        window = candidates[0]
        if window.is_protected_or_sensitive:
            return "sensitive_target_window", None
        if not window.title or not snapshot.active_window_title:
            return "window_title_unavailable", None
        if (
            window.title not in {"Calculator", snapshot.frontmost_app_name}
            or window.title != snapshot.active_window_title
        ):
            return "unsupported_window_title", None
        bounds = (window.x, window.y, window.width, window.height)
        if (
            window.window_id <= 0 or window.layer != 0 or not window.is_on_screen
            or not all(math.isfinite(value) for value in bounds)
            or not 10 < window.width <= 4096 or not 10 < window.height <= 4096
        ):
            return "invalid_window_metadata", None
        display = _capture_display_identity(snapshot.capture_displays, bounds)
        if display is None:
            return "metadata_unavailable", None
        return "eligible", (snapshot.frontmost_bundle_id, window.owner_pid, window.window_id, window.title, bounds, display)
    except (ValueError, TypeError, OSError, AttributeError):
        return "metadata_unavailable", None


def _capture_permission_failure() -> dict | None:
    permission = check_screen_recording_permission()
    if permission["granted"]:
        return None
    status = "permission_" + permission["status"]
    return {"status": status, "error": f"[{status}] {permission['error']}",
            "guidance": permission.get("guidance")}


def diagnose_screen_capture() -> str:
    """Inspect the capture gate without reading pixels or emitting window metadata."""
    failure = _capture_permission_failure()
    return failure["status"] if failure else _inspect_capture_window()[0]


def _recheck_capture_window(approved: tuple | None, stage: str) -> dict | None:
    if approved is None:
        return _capture_refusal("window_identity_changed", stage)
    reason, current = _inspect_capture_window()
    if current != approved:
        return _capture_refusal(reason if current is None else "window_identity_changed", stage)
    return None


def _parse_png_dimensions(data: bytes) -> tuple[int, int] | None:
    """Parse (width, height) from a PNG IHDR without decoding pixels."""
    if len(data) < 24 or not data.startswith(b"\x89PNG\r\n\x1a\n"):
        return None
    width, height = struct.unpack(">II", data[16:24])
    if width <= 0 or height <= 0:
        return None
    return (width, int(height))


def _read_published_capture(directory: int, filename: str) -> tuple[bytes, tuple[int, ...]] | None:
    """Read the published file relative to the already verified directory."""
    from friday.sandbox.workspace_io import _file, _identity

    try:
        with _file(directory, filename) as (stream, info):
            if info.st_size > 1024 * 1024:
                return None
            return stream.read(1024 * 1024 + 1), _identity(info)
    except OSError:
        return None


def _valid_capture_identity(identity: tuple | None) -> bool:
    if not isinstance(identity, tuple) or len(identity) != 6:
        return False
    bundle, pid, window_id, title, bounds = identity[:5]
    return (
        bundle == "com.apple.calculator" and type(pid) is int and pid > 0
        and type(window_id) is int and 0 < window_id < 2**32 and title == "Calculator"
        and isinstance(bounds, tuple) and len(bounds) == 4
        and all(type(value) in {float, int} and math.isfinite(value) for value in bounds)
        and all(10 < value <= 4096 for value in bounds[2:])
        and _valid_display_binding(identity[5], bounds)
    )


def _valid_display_binding(binding, bounds) -> bool:
    if not isinstance(binding, tuple) or len(binding) != 2 or not isinstance(binding[1], tuple):
        return False
    keys = ("id", "index", "x", "y", "width", "height", "scale")
    if any(not isinstance(entry, tuple) or len(entry) != len(keys) for entry in binding[1]):
        return False
    displays = [dict(zip(keys, entry, strict=True)) for entry in binding[1]]
    return _capture_display_identity(displays, bounds) == binding


def _window_capture_request(mode, display_index, region, target_window):
    if target_window is not None and references_protected_location(target_window):
        return {"error": "Capture blocked for a protected privacy location.", "privacy_guard": "FAIL_CLOSED"}
    if mode == "region" and region is not None:
        if not isinstance(region, (tuple, list)) or len(region) != 4:
            return {"error": "Region capture requires valid coordinates (x,y,width,height)."}
        if any(type(value) is not int for value in region) or min(region[:2]) < 0 or min(region[2:]) <= 0:
            return {"error": "Invalid region dimensions."}
    if mode != "window" or type(display_index) is not int or display_index != 1 or region is not None:
        return {"status": "unsupported", "error": "Only the reviewed active Calculator window can be captured."}
    if target_window is not None:
        return {"error": "Named-window capture is unavailable. Use the active reviewed window."}
    return None


def prepare_screen_capture(
    mode: str = "window", display_index: int = 1, region=None, target_window=None, output_filename=None,
    *, capture_session: str | None = None,
) -> dict:
    """Bind a preview to the observed capture target before confirmation."""
    clean_mode = mode.lower().strip()
    if failure := _window_capture_request(clean_mode, display_index, region, target_window):
        return failure
    if not isinstance(capture_session, str) or not capture_session.strip():
        return {"status": "authorization_required", "error": "A capture session is required."}
    revoke_capture_authorization(capture_session)
    if _capture_filename(output_filename) is None:
        return {"error": "Use a simple PNG filename inside the screenshots folder."}
    if failure := _capture_permission_failure():
        return failure
    reason, identity = _inspect_capture_window()
    if not _valid_capture_identity(identity):
        return _capture_refusal(reason if identity is None else "invalid_window_metadata", "review")
    grant = issue_single_use_capture_authorization(
        clean_mode, target=None, geometry=identity[4], window_identity=identity, output_filename=output_filename,
        session=capture_session,
    )
    return {"status": "confirmation_required", "auth_token": grant.nonce}


def capture_screen(
    mode: str = "window",
    display_index: int = 1,
    region: tuple[int, int, int, int] | None = None,
    target_window: str | None = None,
    output_filename: str | None = None,
    dry_run: bool = False,
    auth_token: str | None = None,
    simulated: bool = False,
    capture_session: str | None = None,
) -> dict[str, Any]:
    """Acquire at most one reviewed target and publish verified PNG bytes exclusively."""
    clean_mode = mode.lower().strip()
    if failure := _window_capture_request(clean_mode, display_index, region, target_window):
        return failure
    filename = _capture_filename(output_filename)
    if filename is None:
        return {"error": "Use a simple PNG filename inside the screenshots folder."}
    if dry_run or simulated:
        return {"status": "dry_run", "message": "Capture simulation only. No pixels acquired and no file written."}

    global _ACTIVE_CAPTURE_AUTH
    with _CAPTURE_AUTH_LOCK:
        grant = _ACTIVE_CAPTURE_AUTH
        if (
            grant is None or not capture_session or grant.session != capture_session
            or not isinstance(auth_token, str) or not auth_token or not secrets.compare_digest(grant.nonce, auth_token)
            or grant.output_filename != output_filename or grant.consumed or grant.claimed
            or time.monotonic() - grant.issued_at >= grant.timeout_s
        ):
            return {"status": "authorization_required", "error": "A matching single-use capture grant is required."}
        grant.claimed = True
    try:
        if failure := _capture_permission_failure():
            return failure
        reason, identity = _inspect_capture_window()
        if not _valid_capture_identity(identity):
            return _capture_refusal(reason if identity is None else "invalid_window_metadata", "confirmation")
        with _CAPTURE_AUTH_LOCK:
            if _ACTIVE_CAPTURE_AUTH is not grant:
                return {"status": "authorization_required", "error": "Capture authorization was cancelled."}
            valid, message = grant.is_valid(clean_mode, target_window, identity[4], display_index,
                                            session=capture_session, window_identity=identity)
            if not valid:
                if grant.window_identity != identity:
                    return _capture_refusal("window_identity_changed", "confirmation")
                return {"status": "authorization_required", "error": message}
            grant.consume()
        return _publish_window_capture(grant, identity, filename)
    finally:
        with _CAPTURE_AUTH_LOCK:
            if _ACTIVE_CAPTURE_AUTH is grant:
                _ACTIVE_CAPTURE_AUTH = None


def _publish_window_capture(grant, identity, filename):
    from friday.sandbox.workspace_io import _directory, _publish
    from friday.security import privacy_guard

    root = privacy_guard.WORKSPACE_ROOT
    try:
        with _directory(root, (SCREENSHOTS_SUBDIR,)) as output:
            # Refuse collisions before acquiring pixels; exclusive publication
            # below also covers a competing writer after this check.
            try:
                os.stat(filename, dir_fd=output, follow_symlinks=False)
            except FileNotFoundError:
                pass
            else:
                return {"error": "A screenshot with that name already exists."}
            with tempfile.TemporaryDirectory(prefix="friday-capture-") as scratch:
                image_path = Path(scratch) / "capture.png"
                if failure := _recheck_capture_window(identity, "before_capture"):
                    return failure
                command = ["/usr/sbin/screencapture", "-x", "-o", "-a", "-t", "png",
                           "-l", str(identity[2]), str(image_path)]
                with _CAPTURE_AUTH_LOCK:
                    if _ACTIVE_CAPTURE_AUTH is not grant or time.monotonic() - grant.issued_at >= grant.timeout_s:
                        return {"status": "authorization_required", "error": "Capture authorization expired or was cancelled."}
                result = subprocess.run(command, capture_output=True, timeout=10, check=False)
                if result.returncode != 0:
                    return {"error": "macOS could not capture the approved target."}
                if failure := _capture_permission_failure():
                    return failure
                if failure := _recheck_capture_window(identity, "after_capture"):
                    return failure
                image_stat = image_path.lstat()
                if not stat.S_ISREG(image_stat.st_mode) or image_stat.st_nlink != 1:
                    return {"error": "The captured image was invalid."}
                if not 0 < image_stat.st_size <= 1024 * 1024:
                    return {"error": "The image was empty or exceeded the screenshot size limit."}
                valid_png, _ = validate_and_strip_png(image_path)
                if not valid_png:
                    return {"error": "The captured image was invalid."}
                data = image_path.read_bytes()
                image_size = _parse_png_dimensions(data)
                if image_size is None:
                    return {"error": "The captured image dimensions could not be verified."}
                scale = identity[5][0][-1]
                if any(abs(value - expected * scale) > 1 for value, expected in zip(image_size, identity[4][2:], strict=True)):
                    return {"error": "The captured image dimensions did not match the reviewed window and display scale."}
                with _directory(root, (SCREENSHOTS_SUBDIR,)) as current:
                    a, b = os.fstat(output), os.fstat(current)
                    if (a.st_dev, a.st_ino) != (b.st_dev, b.st_ino):
                        return {"error": "The screenshots folder changed during capture."}
                    with _CAPTURE_AUTH_LOCK:
                        if _ACTIVE_CAPTURE_AUTH is not grant:
                            return {"status": "authorization_required", "error": "Capture authorization was cancelled."}
                        _publish(current, filename, data)
                        # Commit registration only after exact, descriptor-relative readback.
                        published = _read_published_capture(current, filename)
                        if published is None or published[0] != data:
                            os.unlink(filename, dir_fd=current)
                            return {"error": "The published screenshot could not be read back for verification."}
                        global _latest_calculator_capture
                        _latest_calculator_capture = CalculatorCapture(
                            root / SCREENSHOTS_SUBDIR / filename, sha256(data).digest(),
                            published[1], grant.session,
                        )
    except FileExistsError:
        return {"error": "A screenshot with that name already exists."}
    except subprocess.TimeoutExpired:
        return {"error": "The capture timed out. No screenshot was saved."}
    except (OSError, ValueError):
        return {"error": "I couldn’t save the screenshot in the authorized workspace screenshots folder."}
    return {
        "status": "success", "media_type": "screenshot", "mode": "window",
        "file_path": str(root / SCREENSHOTS_SUBDIR / filename), "filename": filename,
        "file_size_bytes": len(data), "metadata_stripped": True, "simulated": False,
        "image_width": image_size[0], "image_height": image_size[1],
    }


# Backwards compatibility wrappers
def capture_screenshot(
    mode: str = "window",
    filename: str | None = None,
    target_window: str | None = None,
) -> dict[str, Any]:
    """Compatibility wrapper for Milestone 6.2 call signatures."""
    return capture_screen(mode=mode, output_filename=filename, target_window=target_window, simulated=True)


def capture_camera_photo(filename: str | None = None) -> dict[str, Any]:
    """Single-use on-demand camera capture saved to workspace/camera/."""
    fname = filename or _generate_timestamp_filename("photo", "jpg")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}\.(png|jpg|jpeg)", fname):
        return {"error": "Camera capture filename is unsafe."}
    try:
        target_path = validate_workspace_path(f"camera/{fname}")
    except Exception as e:
        return {"error": f"Camera capture blocked: {e}"}

    if is_path_permanently_protected(target_path):
        return {"error": "Camera capture blocked: target path is protected"}

    return {
        "status": "unavailable",
        "media_type": "camera_photo",
        "error": "Camera hardware capture is unavailable. No photo was written.",
    }
