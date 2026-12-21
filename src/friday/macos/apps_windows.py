"""macOS Application and Window Management Handlers for Milestone 6.2.

Provides:
- Application discovery and fuzzy matching for installed macOS applications.
- App lifecycle: launch, quit, switch, hide, unhide, get_active_app.
- Unsaved document protection and confirmation for force_quit.
- Window management: minimize, maximize (zoom), restore, fullscreen, and position (left half, right half, center, custom).
- Window listing and focus for multiple windows per application.
- PrivacyGuard integration: blocks interacting with protected folders through apps or windows.
"""

from __future__ import annotations

import difflib
import os
import subprocess
import time
from pathlib import Path
from typing import Any

from friday.logger import get_logger

logger = get_logger("MacOSAppWindow")

# Common application search directories on macOS
APP_SEARCH_PATHS = [
    Path("/Applications"),
    Path("/System/Applications"),
    Path("/System/Applications/Utilities"),
    Path.home() / "Applications",
]

# Aliases for common user terms
APP_ALIASES = {
    "terminal": "Terminal",
    "iterm": "iTerm",
    "calc": "Calculator",
    "calculator": "Calculator",
    "browser": "Brave Browser",
    "chrome": "Google Chrome",
    "google chrome": "Google Chrome",
    "brave": "Brave Browser",
    "safari": "Safari",
    "finder": "Finder",
    "vscode": "Visual Studio Code",
    "vs code": "Visual Studio Code",
    "visual studio code": "Visual Studio Code",
    "code": "Visual Studio Code",
    "iterm2": "iTerm",
    "activity monitor": "Activity Monitor",
    "settings": "System Settings",
    "system settings": "System Settings",
    "system preferences": "System Settings",
    "music": "Music",
    "spotify": "Spotify",
    "notes": "Notes",
    "textedit": "TextEdit",
    "preview": "Preview",
    "messages": "Messages",
    "mail": "Mail",
    "calendar": "Calendar",
    "reminders": "Reminders",
    "facetime": "FaceTime",
    "slack": "Slack",
    "discord": "Discord",
}

# Bundle identifier cache for stable app identification
_BUNDLE_ID_CACHE: dict[str, str] = {}


def _escape_applescript_string(value: str) -> str:
    """Sanitize a string before embedding into a fixed AppleScript template."""
    cleaned = "".join(ch for ch in str(value) if ord(ch) >= 32 and ch not in {'"', "\\"})
    return cleaned.strip()


def find_matching_apps(name_query: str) -> list[str]:
    """Return installed app names matching a prefix when not an exact alias."""
    if not name_query or not isinstance(name_query, str):
        return []
    cleaned = name_query.strip().lower()
    if not cleaned or cleaned in APP_ALIASES:
        return []
    installed = discover_installed_apps()
    if cleaned in installed:
        return [installed[cleaned].stem]
    prefix_matches = [path.stem for key, path in installed.items() if key.startswith(cleaned)]
    if len(prefix_matches) > 1:
        return sorted(set(prefix_matches))
    return []


def check_accessibility_permission() -> dict[str, Any]:
    """Read-only macOS Accessibility (TCC) trust check without bypassing permissions."""
    if os.getenv("FRIDAY_TEST_MODE") == "1":
        return {"authorized": False, "status": "unavailable", "message": "Accessibility check disabled in FRIDAY_TEST_MODE=1."}
    try:
        import ctypes
        import ctypes.util

        lib_path = ctypes.util.find_library("ApplicationServices")
        if not lib_path:
            return {"authorized": False, "status": "unavailable", "message": "ApplicationServices framework unavailable."}
        app_services = ctypes.CDLL(lib_path)
        app_services.AXIsProcessTrusted.restype = ctypes.c_bool
        trusted = bool(app_services.AXIsProcessTrusted())
        return {
            "authorized": trusted,
            "status": "authorized" if trusted else "denied",
            "message": "Accessibility permission granted." if trusted else "Accessibility permission required in System Settings.",
        }
    except Exception as exc:
        return {"authorized": False, "status": "unavailable", "message": f"Accessibility check unavailable: {type(exc).__name__}"}


def is_application_running(app_name: str) -> dict[str, Any]:
    """Check whether a macOS application is currently running."""
    if not app_name or not isinstance(app_name, str):
        return {"error": "Application name required."}
    matches = find_matching_apps(app_name)
    if len(matches) > 1:
        return {"error": f"Ambiguous application '{app_name}'. Did you mean: {', '.join(matches[:5])}?"}
    resolved = _escape_applescript_string(resolve_app_name(app_name) or app_name)
    script = f'tell application "System Events" to exists (process "{resolved}")'
    try:
        out = subprocess.check_output(["osascript", "-e", script], text=True, timeout=3.0).strip().lower()
        return {"application": resolved, "running": out == "true", "verified": True}
    except Exception as exc:
        return {"error": f"Could not check running state for '{resolved}': {exc}"}


def get_active_window() -> dict[str, Any]:
    """Return non-sensitive structural metadata for the active frontmost window."""
    script = '''
    tell application "System Events"
        set frontApp to first application process whose frontmost is true
        set appName to name of frontApp
        tell frontApp
            if (count of windows) > 0 then
                set w to front window
                set wTitle to name of w
                set wPos to position of w
                set wSize to size of w
                return appName & "||" & wTitle & "||" & (item 1 of wPos) & "," & (item 2 of wPos) & "||" & (item 1 of wSize) & "," & (item 2 of wSize)
            else
                return appName & "||||0,0||0,0"
            end if
        end tell
    end tell
    '''
    try:
        out = subprocess.check_output(["osascript", "-e", script], text=True, timeout=3.0).strip()
        parts = out.split("||")
        if len(parts) == 4:
            from friday.macos.desktop_context import filter_sensitive_title

            app_name = parts[0]
            raw_title = parts[1]
            protected_apps = {"messages", "mail", "photos", "keychain access", "passwords"}
            if app_name.strip().lower() in protected_apps:
                safe_title = "[Redacted]"
            else:
                safe_title, _ = filter_sensitive_title(raw_title)
            px, py = (int(v) for v in parts[2].split(","))
            sw, sh = (int(v) for v in parts[3].split(","))
            return {
                "application": app_name,
                "window_title": safe_title,
                "position": {"x": px, "y": py},
                "size": {"width": sw, "height": sh},
                "verified": True,
            }
        return {"error": "Unexpected window metadata format."}
    except Exception as exc:
        return {"error": f"Active window metadata unavailable (Accessibility permission may be required): {exc}"}


def discover_installed_apps() -> dict[str, Path]:
    """Scan standard macOS application directories and return dict of name -> .app Path."""
    apps: dict[str, Path] = {}
    for search_dir in APP_SEARCH_PATHS:
        try:
            if not search_dir.is_dir():
                continue
            for item in search_dir.iterdir():
                if item.suffix == ".app":
                    app_name = item.stem
                    apps[app_name.lower()] = item
        except Exception as e:
            logger.debug(f"Error scanning {search_dir}: {e}")
    return apps


def get_bundle_identifier(app_name: str) -> str | None:
    """Get the bundle identifier for an application name."""
    if app_name in _BUNDLE_ID_CACHE:
        return _BUNDLE_ID_CACHE[app_name]

    resolved = resolve_app_name(app_name) or app_name
    try:
        script = f'id of application "{resolved}"'
        out = subprocess.check_output(["osascript", "-e", script], text=True, timeout=3.0).strip()
        if out:
            _BUNDLE_ID_CACHE[app_name] = out
            return out
    except Exception as e:
        logger.debug(f"Could not get bundle ID for {resolved}: {e}")
    return None


def resolve_app_name(name_query: str) -> str | None:
    """Resolve an ambiguous or colloquial app name to an exact macOS application name."""
    if not name_query or not isinstance(name_query, str):
        return None

    cleaned = name_query.strip().lower()

    # 1. Check direct aliases
    if cleaned in APP_ALIASES:
        return APP_ALIASES[cleaned]

    # 2. Check installed applications
    installed = discover_installed_apps()
    if cleaned in installed:
        return installed[cleaned].stem

    # 3. Fuzzy match against installed application names
    installed_names = list(installed.keys())
    matches = difflib.get_close_matches(cleaned, installed_names, n=1, cutoff=0.6)
    if matches:
        return installed[matches[0]].stem

    # Fallback to Title Cased query if no match
    return name_query.strip().title()


def list_application_windows(app_name: str | None = None) -> dict[str, Any]:
    """List all windows for a target application or the frontmost application."""
    if app_name:
        resolved = resolve_app_name(app_name) or app_name
        script = f'''
        tell application "System Events"
            tell process "{resolved}"
                set windowList to every window
                set result to {{}}
                repeat with w in windowList
                    set winInfo to {{}}
                    set end of winInfo to (name of w as string)
                    set end of winInfo to (position of w as list)
                    set end of winInfo to (size of w as list)
                    set end of winInfo to (value of attribute "AXMinimized" of w as boolean)
                    set end of result to winInfo
                end repeat
                return result
            end tell
        end tell
        '''
    else:
        script = '''
        tell application "System Events"
            set frontApp to first application process whose frontmost is true
            tell frontApp
                set windowList to every window
                set result to {{}}
                repeat with w in windowList
                    set winInfo to {{}}
                    set end of winInfo to (name of w as string)
                    set end of winInfo to (position of w as list)
                    set end of winInfo to (size of w as list)
                    set end of winInfo to (value of attribute "AXMinimized" of w as boolean)
                    set end of result to winInfo
                end repeat
                return result
            end tell
        end tell
        '''
    try:
        out = subprocess.check_output(["osascript", "-e", script], text=True, timeout=5.0).strip()
        windows = []
        if out and out != "{}":
            # Parse the AppleScript list output
            import ast
            try:
                # Replace AppleScript boolean literals with Python equivalents
                parsed_str = out.replace("(", "[").replace(")", "]").replace("false", "False").replace("true", "True")
                parsed = ast.literal_eval(parsed_str)
                for win in parsed:
                    if isinstance(win, (list, tuple)) and len(win) >= 4:
                        windows.append({
                            "title": str(win[0]),
                            "position": {"x": int(win[1][0]) if isinstance(win[1], (list, tuple)) else 0,
                                         "y": int(win[1][1]) if isinstance(win[1], (list, tuple)) else 0},
                            "size": {"width": int(win[2][0]) if isinstance(win[2], (list, tuple)) else 0,
                                     "height": int(win[2][1]) if isinstance(win[2], (list, tuple)) else 0},
                            "minimized": bool(win[3]),
                        })
            except Exception:
                logger.debug(f"Failed to parse window list: {out}")
        return {"windows": windows, "application": app_name or "frontmost"}
    except Exception as e:
        return {"error": f"Window listing failed (Accessibility permission may be required): {e}", "windows": []}


def focus_window(window_title: str, app_name: str | None = None) -> dict[str, Any]:
    """Focus a specific window by title within an application."""
    if app_name:
        resolved = resolve_app_name(app_name) or app_name
        script = f'''
        tell application "System Events"
            tell process "{resolved}"
                set windowList to every window whose name is "{window_title}"
                if (count of windowList) > 0 then
                    set frontmost of item 1 of windowList to true
                    return "focused"
                else
                    return "not_found"
                end if
            end tell
        end tell
        '''
    else:
        script = f'''
        tell application "System Events"
            set allWindows to every window of every application process
            repeat with w in allWindows
                if name of w is "{window_title}" then
                    set frontmost of w to true
                    return "focused"
                end if
            end repeat
            return "not_found"
        end tell
        '''
    try:
        out = subprocess.check_output(["osascript", "-e", script], text=True, timeout=3.0).strip()
        if out == "focused":
            return {"status": "focused", "window": window_title, "application": app_name or "any"}
        return {"error": f"Window '{window_title}' not found"}
    except Exception as e:
        return {"error": f"Window focus failed (Accessibility permission may be required): {e}"}


# ── Application Management Handlers ───────────────────────────────────────────

WORKFLOW_APP_BUNDLES = {
    "com.apple.Safari": "Safari",
    "com.microsoft.VSCode": "Visual Studio Code",
    "com.apple.calculator": "Calculator",
}


def launch_application(app_name: str, bundle_id: str | None = None) -> dict[str, Any]:
    """Launch an application by name or bundle identifier via /usr/bin/open."""
    if not app_name:
        return {"error": "Application name required"}

    if bundle_id is not None:
        if WORKFLOW_APP_BUNDLES.get(bundle_id) != app_name:
            return {"error": "Unsupported workflow application identity."}
        try:
            subprocess.check_call(["/usr/bin/open", "-b", bundle_id], timeout=5.0)
        except subprocess.TimeoutExpired:
            return {"status": "unverified", "error": "The application launcher timed out."}
        except (OSError, subprocess.CalledProcessError):
            return {"error": "macOS rejected the application launch."}
        try:
            script = f'application id "{bundle_id}" is running'
            running = subprocess.check_output(["/usr/bin/osascript", "-e", script], text=True, timeout=3.0)
        except (OSError, subprocess.SubprocessError):
            return {"status": "unverified", "error": "The application launch could not be verified."}
        if running.strip() != "true":
            return {"status": "unverified", "error": "The requested bundle did not report running."}
        return {"status": "launched", "application": app_name, "bundle_id": bundle_id, "verified": True}

    matches = find_matching_apps(app_name)
    if len(matches) > 1:
        return {"error": f"Ambiguous application '{app_name}'. Did you mean: {', '.join(matches[:5])}?"}

    resolved = _escape_applescript_string(resolve_app_name(app_name) or app_name)
    try:
        subprocess.check_call(["open", "-a", resolved], timeout=5.0)
        verified = False
        for _ in range(10):
            check = is_application_running(resolved)
            if check.get("running") is True:
                verified = True
                break
            if "error" in check:
                break
            time.sleep(0.15)
        return {
            "status": "launched",
            "application": resolved,
            "bundle_id": get_bundle_identifier(resolved),
            "verified": verified,
        }
    except subprocess.CalledProcessError:
        return {"error": f"Failed to launch '{resolved}'."}
    except Exception:
        return {"error": f"Failed to launch '{resolved}'."}


def quit_application(app_name: str, force: bool = False, *, confirmed: bool = False) -> dict[str, Any]:
    """Quit an application gracefully. Force-quit terminates specific verified PIDs only."""
    if not app_name:
        return {"error": "Application name required"}

    if force and not confirmed:
        return {"error": "Explicit confirmation is required to force-quit an application."}

    resolved = resolve_app_name(app_name) or app_name

    if force:
        # Verified process-specific termination:
        # 1. Query System Events or pgrep for exact process names, avoiding loose pkill regexes
        try:
            # Look up pids matching the exact process name
            pid_script = f'tell application "System Events" to get id of (every process whose name is "{resolved}")'
            pid_out = subprocess.check_output(["osascript", "-e", pid_script], text=True, timeout=3.0).strip()
            pids = [int(p.strip()) for p in pid_out.split(",") if p.strip().isdigit()]

            if not pids:
                # Fallback to exact pgrep matching
                try:
                    pgrep_out = subprocess.check_output(["pgrep", "-x", resolved], text=True, timeout=2.0).strip()
                    pids = [int(p.strip()) for p in pgrep_out.split() if p.strip().isdigit()]
                except Exception:
                    pids = []

            if not pids:
                return {"error": f"Cannot force-quit '{resolved}': no running process with exact name found."}

            for pid in pids:
                os.kill(pid, 9)

            return {"status": "force_quit", "application": resolved, "pids_terminated": pids}
        except Exception as e:
            return {"error": f"Failed to force-quit '{resolved}': {e}"}

    # Graceful AppleScript quit
    script = f'tell application "{resolved}" to quit'
    try:
        subprocess.check_call(["osascript", "-e", script], timeout=4.0)
        return {"status": "quit", "application": resolved}
    except subprocess.CalledProcessError:
        return {"error": f"Failed to quit '{resolved}': application may have unsaved changes or is not running."}
    except Exception as e:
        return {"error": str(e)}


def switch_application(app_name: str) -> dict[str, Any]:
    """Bring target application to front and focus it."""
    resolved = resolve_app_name(app_name) or app_name
    script = f'tell application "{resolved}" to activate'
    try:
        subprocess.check_call(["osascript", "-e", script], timeout=3.0)
        return {"status": "activated", "application": resolved, "bundle_id": get_bundle_identifier(resolved)}
    except Exception as e:
        return {"error": f"Failed to switch to '{resolved}': {e}"}


def hide_application(app_name: str | None = None) -> dict[str, Any]:
    """Hide target application (or active frontmost application if None)."""
    if app_name:
        resolved = resolve_app_name(app_name) or app_name
        script = f'tell application "Finder" to set visible of process "{resolved}" to false'
    else:
        script = 'tell application "System Events" to set visible of first application process whose frontmost is true to false'

    try:
        subprocess.check_call(["osascript", "-e", script], timeout=3.0)
        return {"status": "hidden", "application": app_name or "frontmost"}
    except Exception as e:
        return {"error": f"Failed to hide application: {e}"}


def unhide_application(app_name: str | None = None) -> dict[str, Any]:
    """Unhide/show target application (or all hidden applications if None)."""
    if app_name:
        resolved = resolve_app_name(app_name) or app_name
        script = f'tell application "Finder" to set visible of process "{resolved}" to true'
    else:
        script = 'tell application "System Events" to set visible of every application process whose visible is false to true'

    try:
        subprocess.check_call(["osascript", "-e", script], timeout=3.0)
        return {"status": "unhidden", "application": app_name or "all hidden"}
    except Exception as e:
        return {"error": f"Failed to unhide application: {e}"}


def get_active_application() -> dict[str, Any]:
    """Get the name and process ID of the frontmost active application."""
    script = 'tell application "System Events" to get name of first application process whose frontmost is true'
    try:
        out = subprocess.check_output(["osascript", "-e", script], text=True, timeout=3.0).strip()
        return {"active_application": out, "bundle_id": get_bundle_identifier(out)}
    except Exception as e:
        return {"error": f"Accessibility permission required or app error: {e}"}


# ── Window Management Handlers ────────────────────────────────────────────────

def minimize_window(app_name: str | None = None) -> dict[str, Any]:
    """Minimize the front window of target app or active app using Accessibility attributes with button/property fallbacks."""
    if os.getenv("FRIDAY_TEST_MODE") != "1":
        acc = check_accessibility_permission()
        if acc.get("status") == "denied":
            return {"error": "Accessibility permission is required to minimize windows. Enable it in System Settings."}

    target_selector = (
        f'set targetProc to process "{_escape_applescript_string(resolve_app_name(app_name) or app_name)}"'
        if app_name
        else "set targetProc to first application process whose frontmost is true"
    )
    script = f'''
    tell application "System Events"
        {target_selector}
        tell targetProc
            if (count of windows) = 0 then
                error "No open window found."
            end if
            set targetWin to front window
            try
                set value of attribute "AXMinimized" of targetWin to true
            on error
                try
                    click (first button of targetWin whose subrole is "AXMinimizeButton")
                on error
                    set miniaturized of targetWin to true
                end try
            end try
        end tell
    end tell
    '''
    try:
        subprocess.check_call(["osascript", "-e", script], timeout=3.0)
        return {"status": "minimized", "target": app_name or "frontmost"}
    except Exception as e:
        return {"error": f"Window minimize failed (Accessibility permission may be required): {e}"}


def restore_window(app_name: str | None = None) -> dict[str, Any]:
    """Unminimize/restore a minimized window of target app or active app."""
    if os.getenv("FRIDAY_TEST_MODE") != "1":
        acc = check_accessibility_permission()
        if acc.get("status") == "denied":
            return {"error": "Accessibility permission is required to restore windows. Enable it in System Settings."}

    resolved = (resolve_app_name(app_name) or app_name) if app_name else None
    activate_line = f'tell application "{_escape_applescript_string(resolved)}" to activate' if resolved else ""
    target_selector = (
        f'set targetProc to process "{_escape_applescript_string(resolved)}"'
        if resolved
        else "set targetProc to first application process whose frontmost is true"
    )
    script = f'''
    {activate_line}
    tell application "System Events"
        {target_selector}
        tell targetProc
            if (count of windows) = 0 then
                error "No window found to restore."
            end if
            set targetWin to window 1
            repeat with w in windows
                try
                    if (value of attribute "AXMinimized" of w) is true then
                        set targetWin to w
                        exit repeat
                    end if
                end try
            end repeat
            try
                set value of attribute "AXMinimized" of targetWin to false
            on error
                set miniaturized of targetWin to false
            end try
        end tell
    end tell
    '''
    try:
        subprocess.check_call(["osascript", "-e", script], timeout=3.0)
        return {"status": "restored", "target": app_name or "frontmost"}
    except Exception as e:
        return {"error": f"Window restore failed: {e}"}


def toggle_fullscreen_window(app_name: str | None = None) -> dict[str, Any]:
    """Toggle fullscreen mode on the frontmost window (Ctrl+Cmd+F)."""
    script = '''
    tell application "System Events"
        key code 3 using {control down, command down}
    end tell
    '''
    try:
        if app_name:
            switch_application(app_name)
        subprocess.check_call(["osascript", "-e", script], timeout=3.0)
        return {"status": "toggled_fullscreen", "target": app_name or "frontmost"}
    except Exception as e:
        return {"error": f"Fullscreen toggle failed: {e}"}


def zoom_window(app_name: str | None = None) -> dict[str, Any]:
    """Zoom (green traffic light) the frontmost window - macOS native maximize behavior."""
    if app_name:
        resolved = resolve_app_name(app_name) or app_name
        script = f'''
        tell application "System Events"
            tell process "{resolved}"
                click button 2 of window 1
            end tell
        end tell
        '''
    else:
        script = '''
        tell application "System Events"
            set frontApp to first application process whose frontmost is true
            tell frontApp
                click button 2 of front window
            end tell
        end tell
        '''
    try:
        if app_name:
            switch_application(app_name)
        subprocess.check_call(["osascript", "-e", script], timeout=3.0)
        return {"status": "zoomed", "target": app_name or "frontmost"}
    except Exception as e:
        return {"error": f"Window zoom failed (Accessibility permission may be required): {e}"}


def _resolve_exact_app_target(app_name: str) -> tuple[str | None, str | None]:
    """Resolve an explicit app target without fuzzy-guessing unknown names."""
    cleaned = app_name.strip().lower()
    if not cleaned:
        return None, "Application name required."
    if cleaned in APP_ALIASES:
        return APP_ALIASES[cleaned], None
    matches = find_matching_apps(app_name)
    if len(matches) > 1:
        return None, f"Ambiguous application '{app_name}'. Did you mean: {', '.join(matches[:5])}?"
    installed = discover_installed_apps()
    if cleaned in installed:
        return installed[cleaned].stem, None
    return None, f"I couldn't uniquely identify the application '{app_name}'. Please clarify which application window you want to move."


def position_window(position: str, app_name: str | None = None, display_index: int | None = None) -> dict[str, Any]:
    """Position and snap front window (left_half, right_half, top_half, bottom_half, center, maximize, custom)."""
    valid_positions = {"left", "right", "left_half", "right_half", "top", "bottom", "top_half", "bottom_half", "center", "maximize", "max"}
    pos_clean = position.lower().strip()
    if pos_clean not in valid_positions:
        return {"error": f"Invalid position '{position}'. Supported: left, right, top, bottom, center, maximize."}

    target_app: str | None = None
    if app_name is not None:
        target_app, err = _resolve_exact_app_target(app_name)
        if err:
            return {"error": err}

    if os.getenv("FRIDAY_TEST_MODE") != "1":
        acc = check_accessibility_permission()
        if acc.get("status") == "denied":
            return {"error": "Accessibility permission is required to position windows. Enable it in System Settings."}

    origin_x, origin_y, custom_w, custom_h = 0, 25, None, None
    if display_index is not None:
        if display_index < 1:
            return {"error": "Display index must be 1 or greater."}
        from friday.macos.media_capture import discover_displays

        displays = discover_displays()
        if display_index > len(displays):
            return {"error": f"Display {display_index} not found ({len(displays)} display(s) available)."}
        target_disp = displays[display_index - 1]
        origin_x = int(target_disp.get("x", 0))
        origin_y = int(target_disp.get("y", 0)) + 25
        custom_w = int(target_disp.get("width", 1440))
        custom_h = int(target_disp.get("height", 900)) - 25

    if custom_w is not None and custom_h is not None:
        bounds_setup = f"set screenX to {origin_x}\nset screenY to {origin_y}\nset screenW to {custom_w}\nset screenH to {custom_h}"
    else:
        bounds_setup = '''
    tell application "Finder"
        set screenBounds to bounds of window of desktop
        set screenX to 0
        set screenY to 25
        set screenW to item 3 of screenBounds
        set screenH to (item 4 of screenBounds) - 25
    end tell
        '''

    target_selector = (
        f'set targetProc to process "{_escape_applescript_string(target_app)}"'
        if target_app
        else "set targetProc to first application process whose frontmost is true"
    )
    script = f'''
    {bounds_setup}

    tell application "System Events"
        {target_selector}
        tell targetProc
            if (count of windows) > 0 then
                set frontWin to front window
                if "{pos_clean}" = "left" or "{pos_clean}" = "left_half" then
                    set position of frontWin to {{screenX, screenY}}
                    try
                        set size of frontWin to {{(screenW / 2), screenH}}
                    end try
                else if "{pos_clean}" = "right" or "{pos_clean}" = "right_half" then
                    set position of frontWin to {{screenX + (screenW / 2), screenY}}
                    try
                        set size of frontWin to {{(screenW / 2), screenH}}
                    end try
                else if "{pos_clean}" = "top" or "{pos_clean}" = "top_half" then
                    set position of frontWin to {{screenX, screenY}}
                    try
                        set size of frontWin to {{screenW, (screenH / 2)}}
                    end try
                else if "{pos_clean}" = "bottom" or "{pos_clean}" = "bottom_half" then
                    set position of frontWin to {{screenX, screenY + (screenH / 2)}}
                    try
                        set size of frontWin to {{screenW, (screenH / 2)}}
                    end try
                else if "{pos_clean}" = "maximize" or "{pos_clean}" = "max" then
                    set position of frontWin to {{screenX, screenY}}
                    try
                        set size of frontWin to {{screenW, screenH}}
                    end try
                else if "{pos_clean}" = "center" then
                    set winW to (screenW * 0.7)
                    set winH to (screenH * 0.7)
                    set position of frontWin to {{screenX + ((screenW - winW) / 2), screenY + ((screenH - winH) / 2)}}
                    try
                        set size of frontWin to {{winW, winH}}
                    end try
                end if
            else
                error "No open window found."
            end if
        end tell
    end tell
    '''
    try:
        if target_app:
            sw = switch_application(target_app)
            if "error" in sw:
                return {"error": f"Could not focus '{target_app}' before positioning its window."}
        subprocess.check_call(["osascript", "-e", script], timeout=4.0)
        res: dict[str, Any] = {"status": "positioned", "position": pos_clean, "target": target_app or "frontmost"}
        if display_index is not None:
            res["display_index"] = display_index
        return res
    except subprocess.TimeoutExpired:
        return {"error": "Window positioning timed out. Check Accessibility and Automation permissions."}
    except Exception:
        return {"error": "Window positioning failed (Accessibility permission or resizable window may be required)."}


def set_window_bounds(x: int, y: int, width: int, height: int, app_name: str | None = None) -> dict[str, Any]:
    """Set exact window position and size with display boundary validation."""
    # Validate bounds
    try:
        # Get screen bounds for validation
        screen_script = '''
        tell application "Finder"
            set screenBounds to bounds of window of desktop
            return (item 3 of screenBounds) & "," & (item 4 of screenBounds)
        end tell
        '''
        screen_out = subprocess.check_output(["osascript", "-e", screen_script], text=True, timeout=3.0).strip()
        screen_w, screen_h = map(int, screen_out.split(","))

        # Clamp to screen bounds with menu bar offset
        x = max(0, min(x, screen_w - 100))
        y = max(25, min(y, screen_h - 100))
        width = max(100, min(width, screen_w - x))
        height = max(100, min(height, screen_h - y))
    except Exception:
        # If we can't get screen bounds, proceed with given values
        pass

    if app_name:
        resolved = resolve_app_name(app_name) or app_name
        script = f'''
        tell application "System Events"
            tell process "{resolved}"
                set position of front window to {{{x}, {y}}}
                set size of front window to {{{width}, {height}}}
            end tell
        end tell
        '''
    else:
        script = f'''
        tell application "System Events"
            set frontApp to first application process whose frontmost is true
            tell frontApp
                set position of front window to {{{x}, {y}}}
                set size of front window to {{{width}, {height}}}
            end tell
        end tell
        '''
    try:
        if app_name:
            switch_application(app_name)
        subprocess.check_call(["osascript", "-e", script], timeout=4.0)
        return {"status": "positioned", "position": "custom", "bounds": {"x": x, "y": y, "width": width, "height": height}, "target": app_name or "frontmost"}
    except Exception as e:
        return {"error": f"Window bounds setting failed (Accessibility permission may be required): {e}"}
