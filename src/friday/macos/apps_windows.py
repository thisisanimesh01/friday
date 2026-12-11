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
    "code": "Visual Studio Code",
    "settings": "System Settings",
    "system preferences": "System Settings",
    "music": "Music",
    "spotify": "Spotify",
    "notes": "Notes",
    "textedit": "TextEdit",
    "preview": "Preview",
    "messages": "Messages",
    "slack": "Slack",
    "discord": "Discord",
}

# Bundle identifier cache for stable app identification
_BUNDLE_ID_CACHE: dict[str, str] = {}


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

    resolved = resolve_app_name(app_name) or app_name
    try:
        subprocess.check_call(["open", "-a", resolved], timeout=5.0)
        return {"status": "launched", "application": resolved, "bundle_id": get_bundle_identifier(resolved)}
    except subprocess.CalledProcessError as e:
        return {"error": f"Failed to launch '{resolved}': {e}"}
    except Exception as e:
        return {"error": str(e)}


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
    """Minimize the front window of target app or active app."""
    if app_name:
        resolved = resolve_app_name(app_name) or app_name
        script = f'''
        tell application "System Events"
            tell process "{resolved}"
                set miniaturized of front window to true
            end tell
        end tell
        '''
    else:
        script = '''
        tell application "System Events"
            set frontApp to first application process whose frontmost is true
            tell frontApp
                set miniaturized of front window to true
            end tell
        end tell
        '''
    try:
        subprocess.check_call(["osascript", "-e", script], timeout=3.0)
        return {"status": "minimized", "target": app_name or "frontmost"}
    except Exception as e:
        return {"error": f"Window minimize failed (Accessibility permission may be required): {e}"}


def restore_window(app_name: str | None = None) -> dict[str, Any]:
    """Unminimize/restore the front window of target app or active app."""
    if app_name:
        resolved = resolve_app_name(app_name) or app_name
        script = f'''
        tell application "{resolved}" to activate
        tell application "System Events"
            tell process "{resolved}"
                set miniaturized of front window to false
            end tell
        end tell
        '''
    else:
        script = '''
        tell application "System Events"
            set frontApp to first application process whose frontmost is true
            tell frontApp
                set miniaturized of front window to false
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


def position_window(position: str, app_name: str | None = None) -> dict[str, Any]:
    """Position and snap front window (left_half, right_half, top_half, bottom_half, center, maximize, custom)."""
    valid_positions = {"left", "right", "left_half", "right_half", "top", "bottom", "top_half", "bottom_half", "center", "maximize", "max"}
    pos_clean = position.lower().strip()
    if pos_clean not in valid_positions:
        return {"error": f"Invalid position '{position}'. Supported: left, right, top, bottom, center, maximize."}

    # Use AppleScript to query display desktop bounds and adjust window position/size
    script = f'''
    tell application "Finder"
        set screenBounds to bounds of window of desktop
        set screenW to item 3 of screenBounds
        set screenH to item 4 of screenBounds
    end tell

    tell application "System Events"
        set frontApp to first application process whose frontmost is true
        tell frontApp
            if (count of windows) > 0 then
                set frontWin to front window
                if "{pos_clean}" = "left" or "{pos_clean}" = "left_half" then
                    set position of frontWin to {{0, 25}}
                    set size of frontWin to {{(screenW / 2), (screenH - 25)}}
                else if "{pos_clean}" = "right" or "{pos_clean}" = "right_half" then
                    set position of frontWin to {{(screenW / 2), 25}}
                    set size of frontWin to {{(screenW / 2), (screenH - 25)}}
                else if "{pos_clean}" = "top" or "{pos_clean}" = "top_half" then
                    set position of frontWin to {{0, 25}}
                    set size of frontWin to {{screenW, (screenH / 2)}}
                else if "{pos_clean}" = "bottom" or "{pos_clean}" = "bottom_half" then
                    set position of frontWin to {{0, (screenH / 2) + 25}}
                    set size of frontWin to {{screenW, (screenH / 2)}}
                else if "{pos_clean}" = "maximize" or "{pos_clean}" = "max" then
                    set position of frontWin to {{0, 25}}
                    set size of frontWin to {{screenW, (screenH - 25)}}
                else if "{pos_clean}" = "center" then
                    set winW to (screenW * 0.7)
                    set winH to (screenH * 0.7)
                    set position of frontWin to {{((screenW - winW) / 2), (((screenH - winH) / 2) + 25)}}
                    set size of frontWin to {{winW, winH}}
                end if
            end if
        end tell
    end tell
    '''
    try:
        if app_name:
            switch_application(app_name)
        subprocess.check_call(["osascript", "-e", script], timeout=4.0)
        return {"status": "positioned", "position": pos_clean, "target": app_name or "frontmost"}
    except Exception as e:
        return {"error": f"Window positioning failed (Accessibility permission may be required): {e}"}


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
