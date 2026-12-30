"""macOS Intent Router for Milestone 6.1.

Maps natural-language user queries to strongly typed, allowlisted macOS actions
prior to or without running arbitrary LLM shell commands.
"""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from typing import Any

from friday.macos.registry import ActionResult, default_registry
from friday.runtime_mode import (
    ActionState,
    new_turn_id,
    record_receipt,
    reserve_action,
)
from friday.sandbox.workspace_nlu import parse_workspace_command


def _tracked_execute(
    turn_id: str,
    action_seq: list[int],
    action_name: str,
    exec_fn,
    *args,
    dry_run: bool = False,
    **kwargs,
):
    """Execute a macOS action with turn-scoped tracking, reservation, and
    verified receipt. Returns the ActionResult from exec_fn.

    Atomic reservation prevents duplicate execution. Receipt recording is the
    verification step — without a receipt, the outcome is uncertain and must
    not be blindly retried.
    """
    seq = action_seq[0] + 1
    action_seq[0] = seq
    action_id = reserve_action(turn_id, seq, action_name, dry_run=dry_run)
    if action_id is None:
        return ActionResult(
            success=False,
            action_name="idempotent_skip",
            error="This action was already executed in this turn and will not be replayed.",
            dry_run=dry_run,
        )
    result = exec_fn(*args, **kwargs)
    outcome = ActionState.EXECUTED if (result is not None and getattr(result, "success", False)) else ActionState.FAILED
    record_receipt(action_id, outcome, {"result": result.data, "error": result.error, "dry_run": result.dry_run})
    return result


def _normalize_spoken_workspace_path(raw: str) -> str:
    """Normalize spoken slash/dot notation (e.g. 'test slash note dot txt') into a workspace path."""
    cleaned = raw.strip().rstrip(".!?।,:")
    cleaned = re.sub(r"(?i)\s+slash\s+", "/", cleaned)
    cleaned = re.sub(r"(?i)\s+dot\s+", ".", cleaned)
    cleaned = re.sub(r"\s*/\s*", "/", cleaned)
    cleaned = re.sub(r"\s*\.\s*", ".", cleaned)
    return cleaned.strip()


ROUTING_PATTERNS = [
    # Battery checks
    (
        re.compile(r"(?i)^(?:(?:check|show|get|what is)\s+(?:(?:the|my|current)\s+)*battery(?:\s+(?:level|status|percentage|life))?|battery(?:\s+(?:level|status|percentage|life))?|is\s+(?:my\s+)?(?:mac|battery)\s+charging)[?!.]*$"),
        "get_battery",
        lambda m, text: {},
    ),
    # Running applications
    (
        re.compile(r"(?i)\b(?:list\s+apps|running\s+apps|open\s+applications|what\s+apps\s+are\s+running|which\s+applications?\s+are\s+running|list\s+running\s+applications)\b"),
        "list_apps",
        lambda m, text: {},
    ),
    # System appearance read query
    (
        re.compile(r"(?i)\b(?:is\s+(?:macos\s+in\s+)?dark\s+mode|is\s+it\s+dark\s+mode|what\s+is\s+(?:the\s+)?appearance|current\s+appearance|system\s+appearance)\b"),
        "get_appearance",
        lambda m, text: {},
    ),
    # Storage check
    (
        re.compile(r"(?i)\b(?:disk\s+space|storage\s+space|free\s+disk|storage\s+status|how\s+much\s+storage)\b"),
        "get_storage",
        lambda m, text: {},
    ),
    # ── Milestone 6.2 Application Patterns (English, Hindi, Hinglish) ─────────
    # Controlled browser actions (prioritized over generic app launch/quit)
    (
        re.compile(r"(?i)\b(?:open|launch|start|chalu\s+karo|kholo)\s+browser\b"),
        "browser_launch",
        lambda m, text: {},
    ),
    (
        re.compile(r"(?i)\b(?:close|quit|exit|band\s+karo)\s+browser\b"),
        "browser_close",
        lambda m, text: {},
    ),
    (
        re.compile(r"(?i)\bbrowser\s+(?:kholo|chalu\s+karo)\b"),
        "browser_launch",
        lambda m, text: {},
    ),
    (
        re.compile(r"(?i)\bbrowser\s+(?:band\s+karo|close\s+karo)\b"),
        "browser_close",
        lambda m, text: {},
    ),
    # YouTube - open in browser (web app, not native macOS app)
    (
        re.compile(r"(?i)\b(?:open|launch|start|chalu\s+karo|kholo|ओपन)\s+(यूट्यूब|यूट्यूब\.कॉम|youtube\.com|youtube)\b"),
        "browser_navigate",
        lambda m, text: {"url": "https://www.youtube.com"},
    ),
    (
        re.compile(r"(?i)\b(यूट्यूब|यूट्यूब\.कॉम|youtube\.com|youtube)\s+(?:kholo|chalu\s+karo|open\s+karo|खोलो|चालू\s+करो)\b"),
        "browser_navigate",
        lambda m, text: {"url": "https://www.youtube.com"},
    ),
    # Launch application (e.g., "open calculator", "launch terminal", "calculator kholo", "start brave")
    (
        re.compile(r"(?i)\b(?:open|launch|start|chalu\s+karo|kholo)\s+(?!developer\s+mode|study\s+mode|night\s+mode|focus\s+mode|system\s+health|python\s+project|workspace\s+organization|morning\s+routine|workflow)([a-zA-Z0-9_.\s-]+?)(?:\s+(?:please|kindly))?(?:\s+app|\s+application|\s+kholo|\s+chalu\s+karo)?\s*[?!.]*$"),
        "launch_app",
        lambda m, text: {"app_name": re.sub(r"^(?:the|a|an)\s+", "", m.group(1).strip(), flags=re.I)},
    ),
    (
        re.compile(r"(?i)\b(?!developer|study|night|focus|mode|system|health|python|project|workspace|organization|morning|routine)([a-zA-Z0-9_]+)\s+(?:kholo|chalu\s+karo|open\s+karo)\b"),
        "launch_app",
        lambda m, text: {"app_name": m.group(1).strip()},
    ),
    # Fullscreen window (enter, exit or toggle)
    (
        re.compile(r"(?i)^(?:(?:please\s+|kindly\s+)?(?:enter|go\s+to|switch\s+to)\s+full[\s-]?screen)\b(?:[?!.]*)$"),
        "fullscreen_window",
        lambda m, text: {"enabled": True},
    ),
    (
        re.compile(r"(?i)^(?:(?:please\s+|kindly\s+)?(?:exit|leave)\s+full[\s-]?screen)\b(?:[?!.]*)$"),
        "fullscreen_window",
        lambda m, text: {"enabled": False},
    ),
    (
        re.compile(r"(?i)^(?:(?:please\s+|kindly\s+)?(?:fullscreen|full\s+screen|toggle\s+fullscreen)\b|(?:badi\s+screen)\b)(?:[?!.]*)$"),
        "fullscreen_window",
        lambda m, text: {},
    ),
    # Move specific app or active window ("Put Safari on the left", "Move Calculator to the center", "Maximize the current window")
    (
        re.compile(r"(?i)^(?:please\s+|kindly\s+)?maximize\s+(?:the\s+)?(?:current|active|this)\s+window$"),
        "position_window",
        lambda m, text: {"position": "maximize"},
    ),
    (
        re.compile(r"(?i)^(?:please\s+|kindly\s+)?(?:move|put|snap)\s+([a-zA-Z0-9_.\s-]+?)\s+(?:on|to)\s+(?:the\s+)?(left|right|top|bottom|center)(?:\s+half|\s+side)?(?:\s+of\s+(?:the\s+)?(?:my\s+)?screen)?(?:\s+on\s+display\s+(\d+))?[?!.]*$"),
        "position_window",
        lambda m, text: {
            "position": "center" if m.group(2).lower() == "center" else f"{m.group(2).lower()}_half",
            **({} if m.group(1).strip().lower() in {"window", "the window", "active window", "the active window", "current window", "this window"} else {"app_name": m.group(1).strip()}),
            **({"display_index": int(m.group(3))} if m.group(3) else {}),
        },
    ),
    # Move active window ("Move the active window to the left", "Move window to right", etc.)
    (
        re.compile(r"(?i)^(?:please\s+|kindly\s+)?move\s+(?:the\s+)?(?:active\s+|current\s+)?window\s+to\s+(?:the\s+)?(left|right|top|bottom|center)(?:\s+half|\s+side)?(?:\s+of\s+(?:the\s+)?screen)?[?!.]*$"),
        "position_window",
        lambda m, text: {"position": "center" if m.group(1).lower() == "center" else f"{m.group(1).lower()}_half"},
    ),
    # Position window (e.g., "snap left", "left half karo", "maximize window", "center window")
    (
        re.compile(r"(?i)^(?:(?:please\s+|kindly\s+)?(?:snap\s+left|left\s+half|left\s+side)\b|(?:left\s+(?:half\s+)?karo)\b)(?:[?!.]*)$"),
        "position_window",
        lambda m, text: {"position": "left_half"},
    ),
    (
        re.compile(r"(?i)^(?:(?:please\s+|kindly\s+)?(?:snap\s+right|right\s+half|right\s+side)\b|(?:right\s+(?:half\s+)?karo)\b)(?:[?!.]*)$"),
        "position_window",
        lambda m, text: {"position": "right_half"},
    ),
    (
        re.compile(r"(?i)^(?:(?:please\s+|kindly\s+)?(?:snap\s+top|top\s+half|top\s+side)\b|(?:upar\s+karo)\b)(?:[?!.]*)$"),
        "position_window",
        lambda m, text: {"position": "top_half"},
    ),
    (
        re.compile(r"(?i)^(?:(?:please\s+|kindly\s+)?(?:snap\s+bottom|bottom\s+half|bottom\s+side)\b|(?:neeche\s+karo)\b)(?:[?!.]*)$"),
        "position_window",
        lambda m, text: {"position": "bottom_half"},
    ),
    (
        re.compile(r"(?i)^(?:(?:please\s+|kindly\s+)?(?:maximize\s+window|maximize)\b|(?:pura\s+bada\s+karo|maximize\s+karo)\b)(?:[?!.]*)$"),
        "position_window",
        lambda m, text: {"position": "maximize"},
    ),
    (
        re.compile(r"(?i)^(?:(?:please\s+|kindly\s+)?(?:center\s+window|center)\b|(?:center\s+karo)\b)(?:[?!.]*)$"),
        "position_window",
        lambda m, text: {"position": "center"},
    ),
    # Zoom window (macOS native green traffic light behavior)
    (
        re.compile(r"(?i)\b(?:zoom\s+window|zoom\s+karo|green\s+button|native\s+maximize)\b"),
        "zoom_window",
        lambda m, text: {},
    ),
    # List windows
    (
        re.compile(r"(?i)\b(?:list\s+windows|show\s+windows|what\s+windows|windows\s+list|kaunse\s+windows)\b"),
        "list_windows",
        lambda m, text: {},
    ),
    # Focus specific window
    (
        re.compile(r"(?i)\b(?:focus\s+window|window\s+focus)\s+(.+)$"),
        "focus_window",
        lambda m, text: {"window_title": m.group(1).strip()},
    ),
    (
        re.compile(r"(?i)\b(?:focus\s+window)\s+(.+?)\s+(?:in|of)\s+([a-zA-Z0-9_\s]+)$"),
        "focus_window",
        lambda m, text: {"window_title": m.group(1).strip(), "app_name": m.group(2).strip()},
    ),
    # Unhide application
    (
        re.compile(r"(?i)\b(?:unhide|dikhay)\s+([a-zA-Z0-9_\s]+?)(?:\s+app|\s+application)?$"),
        "unhide_app",
        lambda m, text: {"app_name": m.group(1).strip()},
    ),
    (
        re.compile(r"(?i)\b(?:show)\s+([a-zA-Z0-9_\s]+?)\s+(?:app|application)$"),
        "unhide_app",
        lambda m, text: {"app_name": m.group(1).strip()},
    ),
    (
        re.compile(r"(?i)\b(?:unhide\s+all|show\s+all\s+hidden|dikhay\s+sab)\b"),
        "unhide_app",
        lambda m, text: {},
    ),
    # Follow-up deictic forms are resolved only with valid session context in
    # route_macos_intent; they are listed here so accidental generic routing
    # cannot claim them first.
    (
        re.compile(r"(?i)^(?:please\s+|kindly\s+)?(?:open|launch|start)\s+(?:that|the)\s+app(?:lication)?[?!.]*$"),
        "launch_app",
        lambda m, text: {},
    ),
    (
        re.compile(r"(?i)^(?:please\s+|kindly\s+)?(?:close|quit|exit)\s+(?:that|the)\s+app(?:lication)?[?!.]*$"),
        "quit_app_graceful",
        lambda m, text: {"force": False},
    ),
    (
        re.compile(r"(?i)^(?:please\s+|kindly\s+)?hide\s+(?:that|the)\s+app(?:lication)?[?!.]*$"),
        "hide_app",
        lambda m, text: {},
    ),
    (
        re.compile(r"(?i)^(?:please\s+|kindly\s+)?(?:restore|maximize|minimize)\s+(?:that|the)\s+window[?!.]*$"),
        "restore_window",
        lambda m, text: {},
    ),
    # Quit application (e.g., "quit calculator", "close safari", "terminal band karo", "force quit chrome")
    (
        re.compile(r"(?i)\b(?:force\s+quit|kill)\s+([a-zA-Z0-9_\s]+?)(?:\s+app|\s+application)?$"),
        "quit_app",
        lambda m, text: {"app_name": m.group(1).strip(), "force": True},
    ),
    (
        re.compile(r"(?i)\b(?:quit|close|exit|band\s+karo)\s+([a-zA-Z0-9_\s]+?)(?:\s+app|\s+application|\s+band\s+karo)?$"),
        "quit_app_graceful",
        lambda m, text: {"app_name": m.group(1).strip(), "force": False},
    ),
    (
        re.compile(r"(?i)\b([a-zA-Z0-9_]+)\s+(?:band\s+karo|close\s+karo)\b"),
        "quit_app_graceful",
        lambda m, text: {"app_name": m.group(1).strip(), "force": False},
    ),
    # Check if application is running ("Is Calculator running?")
    (
        re.compile(r"(?i)^(?:is\s+([a-zA-Z0-9_.\s-]+?)\s+(?:currently\s+)?running)$"),
        "is_app_running",
        lambda m, text: {"app_name": m.group(1).strip()},
    ),
    # Current active application ("What application am I currently using?")
    (
        re.compile(r"(?i)^(?:what\s+(?:application|app)\s+am\s+i\s+(?:currently\s+)?using|which\s+(?:the\s+)?(?:application|app)\s+is\s+(?:active|open|in\s+front)|current\s+(?:active\s+)?(?:application|app))$"),
        "get_active_app",
        lambda m, text: {},
    ),
    # Active window metadata
    (
        re.compile(r"(?i)^(?:what\s+window\s+is\s+(?:active|focused)|current\s+window\s+(?:info|metadata)|active\s+window)$"),
        "get_active_window",
        lambda m, text: {},
    ),
    # Bring application to front ("Bring VS Code to the front")
    (
        re.compile(r"(?i)^(?:bring\s+([a-zA-Z0-9_.\s-]+?)\s+to\s+(?:the\s+)?front)$"),
        "switch_app",
        lambda m, text: {"app_name": m.group(1).strip()},
    ),
    # Minimize current/this application or window
    # Restore previous/last/current window
    # Switch application (e.g., "switch to terminal", "focus notes", "terminal pe switch karo")
    (
        re.compile(r"(?i)\b(?:switch\s+to|focus|bring\s+up)\s+(?!dark\s+mode|light\s+mode|focus\s+mode|mode|window\s+)([a-zA-Z0-9_.\s-]+?)(?:\s+app|\s+application)?$"),
        "switch_app",
        lambda m, text: {"app_name": m.group(1).strip()},
    ),
    (
        re.compile(r"(?i)\b([a-zA-Z0-9_]+)\s+pe\s+switch\s+karo\b"),
        "switch_app",
        lambda m, text: {"app_name": m.group(1).strip()},
    ),
    # Hide application (e.g., "hide calculator", "hide window", "chupao")
    (
        re.compile(r"(?i)\b(?:hide)\s+([a-zA-Z0-9_\s]+?)(?:\s+app|\s+application)?$"),
        "hide_app",
        lambda m, text: {"app_name": m.group(1).strip()},
    ),
    (
        re.compile(r"(?i)\b(?:hide\s+this|hide\s+window|chupao)\b"),
        "hide_app",
        lambda m, text: {},
    ),
    # ── Milestone 6.2 Window Patterns ─────────────────────────────────────────
    # Minimize current/this application or window (must precede generic minimize_window)
    (
        re.compile(r"(?i)^(?:please\s+|kindly\s+)?minimize\s+(?:this|the\s+current|the\s+active)\s+(?:application|app|window)[?!.]*$"),
        "minimize_window",
        lambda m, text: {},
    ),
    # Minimize window (e.g., "minimize window", "window minimize karo", "minimize calculator")
    (
        re.compile(r"(?i)^(?:(?:please\s+|kindly\s+)?(?:minimize\s+window|minimize)\b(?:\s+([a-zA-Z0-9_\s]+?)(?:\s+window)?)?|(?:minimize\s+karo)\b)(?:[?!.]*)$"),
        "minimize_window",
        lambda m, text: {"app_name": m.group(1).strip()} if m.group(1) and m.group(1).lower() != "karo" else {},
    ),
    (
        re.compile(r"(?i)\b(?:window\s+(?:chhoti|minimize)\s+karo)\b"),
        "minimize_window",
        lambda m, text: {},
    ),
    (
        re.compile(r"(?i)^(?:(?:please\s+|kindly\s+)?(?:chhoti\s+karo)\b)(?:[?!.]*)$"),
        "minimize_window",
        lambda m, text: {},
    ),
    # Restore previous/last/current window (must precede generic restore_window)
    (
        re.compile(r"(?i)^(?:please\s+|kindly\s+)?restore\s+(?:the\s+)?(?:previous|last|current)\s+window[?!.]*$"),
        "restore_window",
        lambda m, text: {},
    ),
    # Restore window (e.g., "restore window", "unminimize", "window wapas lao")
    (
        re.compile(r"(?i)^(?:(?:please\s+|kindly\s+)?(?:restore\s+window|restore|unminimize)\b(?:\s+([a-zA-Z0-9_\s]+?)(?:\s+window)?)?|(?:restore\s+karo)\b)(?:[?!.]*)$"),
        "restore_window",
        lambda m, text: {"app_name": m.group(1).strip()} if m.group(1) and m.group(1).lower() != "karo" else {},
    ),
    (
        re.compile(r"(?i)\b(?:window\s+wapas\s+lao)\b"),
        "restore_window",
        lambda m, text: {},
    ),
    # ── Milestone 6.2 Media Capture Patterns ──────────────────────────────────
    # Camera capture (e.g., "take a photo", "capture photo", "camera se photo lo", "photo khicho")
    (
        re.compile(r"(?i)\b(?:take\s+(?:a\s+)?photo|capture\s+photo|camera\s+capture|photo\s+khicho|tasveer\s+lo)\b"),
        "capture_photo",
        lambda m, text: {},
    ),
    # Milestone 7.1 Cancel capture
    (
        re.compile(r"(?i)\b(?:stop\s+(?:the\s+)?capture|cancel\s+capture|capture\s+roko)\b"),
        "cancel_capture",
        lambda m, text: {},
    ),
    # Milestone 7.1 Permission check & display queries
    (
        re.compile(r"(?i)\b(?:screen\s+recording\s+permission|check\s+screen\s+permission)\b"),
        "check_screen_recording_permission",
        lambda m, text: {},
    ),
    (
        re.compile(r"(?i)\b(?:discover\s+displays|list\s+displays|my\s+screens|screen\s+info)\b"),
        "discover_displays",
        lambda m, text: {},
    ),
    # ── Milestone 6.4 System Settings, Hardware & Monitoring Patterns ──────────
    # Audio Devices
    (
        re.compile(r"(?i)\b(?:list\s+audio\s+devices|audio\s+devices|speakers\s+and\s+mics)\b"),
        "get_audio_devices",
        lambda m, text: {},
    ),
    # Focus Mode / Do Not Disturb
    (
        re.compile(r"(?i)\b(?:is\s+focus\s+mode|focus\s+mode\s+status|do\s+not\s+disturb\s+status|dnd\s+status)\b"),
        "get_focus_mode",
        lambda m, text: {},
    ),
    (
        re.compile(r"(?i)\b(?:toggle\s+focus\s+mode|toggle\s+dnd|dnd\s+on|dnd\s+off)\b"),
        "toggle_focus_mode",
        lambda m, text: {},
    ),
    # System Monitoring: CPU, RAM, Hardware metrics
    (
        re.compile(r"(?i)^(?:(?:what is|show|get|check)\s+(?:(?:my|the|current|mac(?:'s)?)\s+)*)?(?:cpu\s+usage|ram\s+usage|memory\s+usage|system\s+(?:metrics|information|usage|uses|stats|status)|hardware\s+metrics|system\s+ram|ram\s+kitna\s+hai)[?!.]*$"),
        "get_hardware_metrics",
        lambda m, text: {},
    ),
    (
        re.compile(r"(?i)^(?:how much (?:ram|memory) (?:is )?available|(?:show|check) available ram|available ram)[?!.]*$"),
        "get_hardware_metrics",
        lambda m, text: {},
    ),
    (
        re.compile(r"(?i)^(?:what processor (?:does my mac have|do i have)|what is my processor|(?:show|check) processor information)[?!.]*$"),
        "get_hardware_metrics",
        lambda m, text: {},
    ),
    # Thermal status
    (
        re.compile(r"(?i)\b(?:thermal\s+status|mac\s+temperature|cpu\s+temperature|is\s+mac\s+hot|throttling)\b"),
        "get_thermal",
        lambda m, text: {},
    ),
    # Wi-Fi & Bluetooth status
    (
        re.compile(r"(?i)\b(?:wifi\s+status|check\s+wifi|is\s+wifi\s+on|wifi\s+connected)\b"),
        "get_wifi",
        lambda m, text: {},
    ),
    (
        re.compile(r"(?i)\b(?:bluetooth\s+status|check\s+bluetooth|is\s+bluetooth\s+on)\b"),
        "get_bluetooth",
        lambda m, text: {},
    ),
    # Wi-Fi control (e.g. "turn on wifi", "disable wifi", "wifi band karo")
    (
        re.compile(r"(?i)\b(?:turn\s+on\s+wifi|enable\s+wifi|wifi\s+chalu\s+karo)\b"),
        "set_wifi_power",
        lambda m, text: {"enabled": True},
    ),
    (
        re.compile(r"(?i)\b(?:turn\s+off\s+wifi|disable\s+wifi|wifi\s+band\s+karo)\b"),
        "set_wifi_power",
        lambda m, text: {"enabled": False},
    ),
    # Bluetooth control (e.g. "turn on bluetooth", "turn off bluetooth")
    (
        re.compile(r"(?i)\b(?:turn\s+on\s+bluetooth|enable\s+bluetooth|bluetooth\s+chalu\s+karo)\b"),
        "set_bluetooth_power",
        lambda m, text: {"enabled": True},
    ),
    (
        re.compile(r"(?i)\b(?:turn\s+off\s+bluetooth|disable\s+bluetooth|bluetooth\s+band\s+karo)\b"),
        "set_bluetooth_power",
        lambda m, text: {"enabled": False},
    ),
    # Screen Lock, Sleep, Restart, Shutdown
    (
        re.compile(r"(?i)\b(?:lock\s+screen|lock\s+display|screen\s+lock\s+karo)\b"),
        "lock_screen",
        lambda m, text: {},
    ),
    (
        re.compile(r"(?i)^(?:friday[, ]+)?(?:sleep(?:\s+(?:system|mac))?|put\s+(?:(?:my|the)\s+mac\s+)?to\s+sleep|so\s+jao)[?!.]*$"),
        "system_sleep",
        lambda m, text: {},
    ),
    (
        re.compile(r"(?i)\b(?:restart\s+system|reboot\s+mac|restart\s+mac|restart\s+karo)\b"),
        "system_restart",
        lambda m, text: {},
    ),
    (
        re.compile(r"(?i)\b(?:shut\s+down|power\s+off|turn\s+off\s+mac|system\s+band\s+karo)\b"),
        "system_shutdown",
        lambda m, text: {},
    ),
    # System Health Report
    (
        re.compile(r"(?i)\b(?:system\s+health\s+report|generate\s+report|health\s+report|system\s+summary\s+report)\b"),
        "generate_health_report",
        lambda m, text: {},
    ),
    (
        re.compile(r"(?i)^(?:friday[, ]+)?(?:show|check|tell me|give me)\s+(?:the\s+)?(?:current\s+)?system\s+health(?:\s+status)?[?!.]*$"),
        "get_system_health",
        lambda m, text: {},
    ),
    # ── Milestone 6.5 Desktop Workflows Patterns (English, Hindi, Hinglish) ───
    # Stop active workflow
    (
        re.compile(r"(?i)\b(?:stop\s+(?:the\s+)?workflow|workflow\s+roko|cancel\s+workflow|stop\s+current\s+workflow)\b"),
        "stop_workflow",
        lambda m, text: {},
    ),
    # List workflows
    (
        re.compile(r"(?i)\b(?:list\s+workflows|what\s+workflows|available\s+workflows|show\s+workflows)\b"),
        "list_workflows",
        lambda m, text: {},
    ),
    # Built-in direct triggers
    (
        re.compile(r"(?i)\b(?:start|run|launch|activate|chalu\s+karo)?\s*(?:developer\s+mode|dev\s+mode)(?:\s+chalu\s+karo|\s+start)?\b"),
        "run_workflow",
        lambda m, text: {"workflow_name": "developer_mode"},
    ),
    (
        re.compile(r"(?i)\b(?:start|run|launch|activate|chalu\s+karo)?\s*(?:study\s+mode)(?:\s+chalu\s+karo|\s+start)?\b"),
        "run_workflow",
        lambda m, text: {"workflow_name": "study_mode"},
    ),
    (
        re.compile(r"(?i)\b(?:start|run|launch|activate|chalu\s+karo)?\s*(?:system\s+health\s+check)(?:\s+chalu\s+karo|\s+start)?\b"),
        "run_workflow",
        lambda m, text: {"workflow_name": "system_health_check"},
    ),
    (
        re.compile(r"(?i)\b(?:start|run|launch|activate|setup|chalu\s+karo)?\s*(?:python\s+project\s+setup|setup\s+python\s+project)(?:\s+chalu\s+karo|\s+start)?\b"),
        "run_workflow",
        lambda m, text: {"workflow_name": "python_project_setup"},
    ),
    (
        re.compile(r"(?i)\b(?:start|run|launch|activate|chalu\s+karo)?\s*(?:morning\s+routine)(?:\s+chalu\s+karo|\s+start)?\b"),
        "run_workflow",
        lambda m, text: {"workflow_name": "morning_routine"},
    ),
    (
        re.compile(r"(?i)\b(?:start|run|launch|activate|chalu\s+karo)?\s*(?:night\s+mode)(?:\s+chalu\s+karo|\s+start)?\b"),
        "run_workflow",
        lambda m, text: {"workflow_name": "night_mode"},
    ),
    (
        re.compile(r"(?i)\b(?:start|run|launch|activate|chalu\s+karo)?\s*(?:focus\s+mode)(?:\s+chalu\s+karo|\s+start)?\b"),
        "run_workflow",
        lambda m, text: {"workflow_name": "focus_mode"},
    ),
    (
        re.compile(r"(?i)\b(?:start|run|launch|activate|organize|chalu\s+karo)?\s*(?:workspace\s+organization|organize\s+workspace)(?:\s+chalu\s+karo|\s+start)?\b"),
        "run_workflow",
        lambda m, text: {"workflow_name": "workspace_organization"},
    ),
    # Generic run workflow: "run workflow <name>" or "execute workflow <name>"
    (
        re.compile(r"(?i)\b(?:run\s+workflow|execute\s+workflow|start\s+workflow)\s+([a-zA-Z0-9_\-]+)\b"),
        "run_workflow",
        lambda m, text: {"workflow_name": m.group(1).strip().lower()},
    ),
    # ── Milestone 7.2: Local OCR & Text Extraction Intents ───────────────────
    (
        re.compile(r"(?i)\b(?:inspect\s+ocr\s+languages|check\s+ocr\s+languages|list\s+ocr\s+languages|ocr\s+languages)\b"),
        "inspect_ocr_languages",
        lambda m, text: {},
    ),
    (
        re.compile(r"(?i)\b(?:check\s+ocr\s+status|ocr\s+status|get\s+ocr\s+status)\b"),
        "get_ocr_engine_status",
        lambda m, text: {},
    ),
    # ── Milestone 7.5: Vision Privacy & Redaction Intents ────────────────────
    (
        re.compile(r"(?i)\b(?:redact\s+text|mask\s+sensitive\s+data|sanitize\s+text)\s+([^\s].*)\b"),
        "redact_text",
        lambda m, text: {"text": m.group(1).strip()},
    ),
    # ── Milestone 8.1: Network Foundation & Online Permission Intents ────────
    (
        re.compile(r"(?i)\b(?:enable\s+online\s+mode|go\s+online|online\s+mode\s+on|internet\s+chalu\s+karo)\b"),
        "set_network_mode",
        lambda m, text: {"mode": "online"},
    ),
    (
        re.compile(r"(?i)\b(?:go\s+offline|enable\s+offline\s+mode|offline\s+mode\s+on|internet\s+band\s+karo)\b"),
        "set_network_mode",
        lambda m, text: {"mode": "offline"},
    ),
    (
        re.compile(r"(?i)\b(?:check\s+internet\s+connectivity|check\s+connectivity|internet\s+check\s+karo|is\s+internet\s+connected)\b"),
        "check_internet_connectivity",
        lambda m, text: {},
    ),
    (
        re.compile(r"(?i)\b(?:show\s+network\s+permissions|inspect\s+network\s+permissions|network\s+permissions)\b"),
        "inspect_network_permissions",
        lambda m, text: {},
    ),
    (
        re.compile(r"(?i)\b(?:network\s+status|show\s+network\s+status|operating\s+mode)\b"),
        "get_network_status",
        lambda m, text: {},
    ),
    (
        re.compile(r"(?i)\b(?:cancel\s+(?:the\s+)?network\s+request)\s*([a-zA-Z0-9_-]*)\b"),
        "cancel_network_request",
        lambda m, text: {"request_id": m.group(1).strip() or "active"},
    ),
    # ── Milestone 8.2: Web Search & Website Understanding Intents ────────────
    (
        re.compile(r"(?i)\b(?:search\s+for|search\s+web\s+for|web\s+search|internet\s+par\s+search\s+karo)\s+([^\s].*)\b"),
        "web_search",
        lambda m, text: {"query": m.group(1).strip()},
    ),
    (
        re.compile(r"(?i)\b(?:summarize\s+website|summarize\s+url|website\s+summarize\s+karo)\s+(https?://[^\s]+)\b"),
        "summarize_url",
        lambda m, text: {"url": m.group(1).strip()},
    ),
    (
        re.compile(r"(?i)\b(?:read\s+website|read\s+url|fetch\s+website|inspect\s+url)\s+(https?://[^\s]+)\b"),
        "read_url",
        lambda m, text: {"url": m.group(1).strip()},
    ),
    (
        re.compile(r"(?i)\b(?:export\s+website|save\s+website)\s+(https?://[^\s]+)\b"),
        "export_website",
        lambda m, text: {"url": m.group(1).strip()},
    ),
    # ── Milestone 8.3: Intelligent Research & Real-Time Info Intents ─────────
    (
        re.compile(r"(?i)\b(?:research|deep\s+research|research\s+on|topic\s+research|research\s+karo)\s+([^\s].*)\b"),
        "research_topic",
        lambda m, text: {"topic": m.group(1).strip()},
    ),
    (
        re.compile(r"(?i)\b(?:current\s+weather\s+in|weather\s+in|weather\s+of|temperature\s+in|mausam\s+kaisa\s+hai\s+in)\s+([a-zA-Z\s]+)\b"),
        "get_weather",
        lambda m, text: {"city": m.group(1).strip()},
    ),
    (
        re.compile(r"(?i)\b(?:latest\s+news\s+on|news\s+about|khabrein\s+kya\s+hain\s+about)\s+([^\s].*)\b"),
        "get_news",
        lambda m, text: {"topic": m.group(1).strip()},
    ),
    (
        re.compile(r"(?i)\b(?:find\s+papers\s+on|find\s+research\s+papers\s+for|search\s+papers\s+for|papers\s+on)\s+([^\s].*)\b"),
        "find_papers",
        lambda m, text: {"query": m.group(1).strip()},
    ),
    (
        re.compile(r"(?i)\b(?:exchange\s+rate\s+for|convert\s+currency|rate\s+of)\s+([a-zA-Z]{3})\s+(?:to|into)\s+([a-zA-Z]{3})\b"),
        "get_exchange_rate",
        lambda m, text: {"base": m.group(1).upper().strip(), "target": m.group(2).upper().strip()},
    ),
    (
        re.compile(r"(?i)\b(?:fact\s+check|verify\s+claim|sach\s+hai\s+kya)\s+([^\s].*)\b"),
        "fact_check",
        lambda m, text: {"claim": m.group(1).strip()},
    ),
    # ── Milestone 8.4: Controlled Browser Automation Intents ─────────────────
    (
        re.compile(r"(?i)\b(?:open\s+browser|launch\s+browser|start\s+browser|browser\s+kholo|browser\s+chalu\s+karo)\b"),
        "browser_launch",
        lambda m, text: {},
    ),
    (
        re.compile(r"(?i)\b(?:close\s+browser|quit\s+browser|exit\s+browser|browser\s+band\s+karo)\b"),
        "browser_close",
        lambda m, text: {},
    ),
    (
        re.compile(r"(?i)\b(?:browser\s+navigate|go\s+to\s+url|open\s+url|browser\s+me\s+kholo)\s+(https?://[^\s]+)\b"),
        "browser_navigate",
        lambda m, text: {"url": m.group(1).strip()},
    ),
    (
        re.compile(r"(?i)\b(?:read\s+this\s+webpage|read\s+current\s+page|what\s+is\s+on\s+the\s+screen|page\s+padho)\b"),
        "browser_read_page",
        lambda m, text: {},
    ),
    (
        re.compile(r"(?i)\b(?:click\s+(?:the\s+)?button|click\s+on|tap\s+on|click\s+karo)\s+([^\s].*)\b"),
        "browser_click",
        lambda m, text: {"target": m.group(1).strip()},
    ),
    (
        re.compile(r"(?i)\b(?:scroll\s+down|neeche\s+scroll\s+karo)\b"),
        "browser_scroll",
        lambda m, text: {"direction": "down"},
    ),
    (
        re.compile(r"(?i)\b(?:scroll\s+up|upar\s+scroll\s+karo)\b"),
        "browser_scroll",
        lambda m, text: {"direction": "up"},
    ),
    (
        re.compile(r"(?i)\b(?:open\s+a\s+new\s+tab|new\s+tab|naya\s+tab\s+kholo)\b"),
        "browser_tabs",
        lambda m, text: {"action": "new"},
    ),
    (
        re.compile(r"(?i)\b(?:list\s+tabs|show\s+tabs|tabs\s+dikhao)\b"),
        "browser_tabs",
        lambda m, text: {"action": "list"},
    ),
    # ── Phase 5 M1: app/window phrasing coverage (app-targeted + polite forms) ──
    # Maximize/zoom a specific app.
    (
        re.compile(r"(?i)^(?:please\s+|kindly\s+)?(?:maximize|maximise)\s+([a-zA-Z0-9_.\s-]+?)(?:\s+window)?\s*(?:please|kindly)?\s*[?!.]*$"),
        "position_window",
        lambda m, text: {"app_name": re.sub(r"^(?:the|a|an)\s+", "", m.group(1).strip(), flags=re.I), "position": "maximize"},
    ),
    (
        re.compile(r"(?i)^(?:please\s+|kindly\s+)?zoom\s+([a-zA-Z0-9_\s]+?)(?:\s+window)?\s*(?:please|kindly)?\s*[?!.]*$"),
        "zoom_window",
        lambda m, text: {"app_name": re.sub(r"^(?:the|a|an)\s+", "", m.group(1).strip(), flags=re.I)},
    ),
# Fullscreen for a specific app (enter / exit / toggle / set to fullscreen).
    (
        re.compile(r"(?i)^(?:please\s+|kindly\s+)?(?:enter|go\s+to|turn\s+on)\s+full\s*-?\s*screen\s+for\s+([a-zA-Z0-9_\s]+?)\s*(?:please|kindly)?\s*[?!.]*$"),
        "fullscreen_window",
        lambda m, text: {"app_name": re.sub(r"^(?:the|a|an)\s+", "", m.group(1).strip(), flags=re.I), "enabled": True},
    ),
    (
        re.compile(r"(?i)^(?:please\s+|kindly\s+)?(?:exit|leave|turn\s+off)\s+full\s*-?\s*screen\s+for\s+([a-zA-Z0-9_\s]+?)\s*(?:please|kindly)?\s*[?!.]*$"),
        "fullscreen_window",
        lambda m, text: {"app_name": re.sub(r"^(?:the|a|an)\s+", "", m.group(1).strip(), flags=re.I), "enabled": False},
    ),
    (
        re.compile(r"(?i)^(?:please\s+|kindly\s+)?toggle\s+full\s*-?\s*screen\s+for\s+([a-zA-Z0-9_\s]+?)\s*(?:please|kindly)?\s*[?!.]*$"),
        "fullscreen_window",
        lambda m, text: {"app_name": re.sub(r"^(?:the|a|an)\s+", "", m.group(1).strip(), flags=re.I), "enabled": None},
    ),
    (
        re.compile(r"(?i)^(?:please\s+|kindly\s+)?set\s+([a-zA-Z0-9_\s]+?)\s+to\s+full\s*-?\s*screen\s*(?:please|kindly)?\s*[?!.]*$"),
        "fullscreen_window",
        lambda m, text: {"app_name": re.sub(r"^(?:the|a|an)\s+", "", m.group(1).strip(), flags=re.I), "enabled": True},
    ),
    # Bring a specific app forward (incl. "forward").
    (
        re.compile(r"(?i)^(?:please\s+|kindly\s+)?bring\s+([a-zA-Z0-9_.\s-]+?)\s+(?:to\s+)?(?:the\s+)?(?:front|forward)\s*(?:please|kindly)?\s*[?!.]*$"),
        "switch_app",
        lambda m, text: {"app_name": re.sub(r"^(?:the|a|an)\s+", "", m.group(1).strip(), flags=re.I)},
    ),
    # List all running applications / show the current window / focus frontmost.
    (
        re.compile(r"(?i)\b(?:list|show)\s+(?:all\s+)?(?:running\s+)?applications\b"),
        "list_apps",
        lambda m, text: {},
    ),
    (
        re.compile(r"(?i)^(?:please\s+|kindly\s+)?show\s+(?:the\s+)?(?:current|active)\s+window\s*[?!.]*$"),
        "get_active_window",
        lambda m, text: {},
    ),
    (
        re.compile(r"(?i)^(?:please\s+|kindly\s+)?focus\s+(?:the\s+)?(?:frontmost|current|active)\s+window\s*[?!.]*$"),
        "focus_window",
        lambda m, text: {},
    ),
]


_LEVEL_WORDS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "teen": 3,
    "four": 4, "chaar": 4, "five": 5, "paanch": 5, "pach": 5,
    "ten": 10, "das": 10, "twenty": 20, "bees": 20,
    "thirty": 30, "tees": 30, "forty": 40, "chalis": 40,
    "fifty": 50, "pachas": 50, "pachaas": 50, "पचास": 50,
    "sixty": 60, "sattar": 70, "seventy": 70, "eighty": 80,
    "ninety": 90, "hundred": 100, "one hundred": 100, "sau": 100,
}


def strip_friday_address(text: str) -> str:
    text = unicodedata.normalize("NFC", text).strip()
    return re.sub(r"(?i)^(?:friday|फ्राइडे|फ्राइडी|फ़्राइडे)(?:[,،:]\s*|\s+)", "", text).strip()


_DESKTOP_READS = {
    "get_volume": (
        r"(?:get|check|show(?: me)?|what is) (?:my |the )?(?:current )?(?:output )?volume(?: level)?",
        r"(?:volume|वॉल्यूम|आवाज़) (?:kitna hai|kitni hai|कितना है|कितनी है)",
    ),
    "get_brightness": (
        r"(?:get|check|show(?: me)?|what is) (?:my |the )?(?:current )?(?:(?:screen|display) )?brightness",
        r"(?:(?:screen|स्क्रीन|display) )?(?:brightness|ब्राइटनेस) (?:kitni hai|कितनी है)",
        r"(?:मुझे )?(?:screen|स्क्रीन|display) (?:का|की) (?:brightness|ब्राइटनेस) बताओ",
    ),
    "get_battery": (
        r"(?:(?:check|show(?: me)?|get|what is) (?:the |my )?(?:current )?)?battery(?: (?:level|status|percentage|life))?",
        r"(?:battery|बैटरी) (?:kitni hai|कितनी है|percentage batao|प्रतिशत बताओ)",
    ),
    "get_hardware_metrics": (
        r"how much (?:ram|memory) (?:am i using|is in use|is being used)",
        r"(?:ram|memory) usage(?: batao)?",
        r"(?:रैम|ram) (?:का इस्तेमाल बताओ|कितनी इस्तेमाल हो रही है)",
        r"(?:show|get|check|what is) (?:my |the )?(?:mac'?s? )?(?:current )?(?:system|hardware|resource) (?:usage|metrics|stats|status)",
    ),
    "get_thermal": (
        r"is (?:my )?mac overheating",
        r"(?:what is (?:the )?|check )?thermal (?:status|state)",
    ),
}

DESKTOP_READ_SPEECH = {
    "get_volume": "output volume",
    "get_brightness": "display brightness",
    "get_battery": "battery level",
    "get_hardware_metrics": "memory usage",
}


def desktop_read_action(text: str) -> str | None:
    """An exact, standalone grammar for reads, including mixed-script requests."""
    cleaned = " ".join(strip_friday_address(text).casefold().rstrip(".?!।").split())
    for action, patterns in _DESKTOP_READS.items():
        if any(re.fullmatch(pattern, cleaned) for pattern in patterns):
            return action
    return None


def _settings_intent(text: str) -> tuple[str, dict] | None:
    text = re.sub(r"^friday[, ]+\s*", "", text.casefold()).strip().rstrip(".?!।").strip()
    text = re.sub(r"^(?:please|kindly)\s+", "", text)
    reads = {
        "get_volume": r"(?:(?:what is the(?: current)?|current|get) volume|volume level|mute status|is (?:the mac|it) muted)",
        "get_appearance": r"(?:is (?:macos in |it )?dark mode|what is (?:the )?appearance|current appearance|system appearance)",
        "get_brightness": r"(?:(?:get|current) brightness|brightness (?:check|kitni hai)|मुझे स्क्रीन की ब्राइटनेस बताओ)",
        "get_battery": r"battery kitni hai",
        "get_hardware_metrics": r"(?:ram usage batao|system uptime|macos version)",
        "restore_volume": r"restore (?:previous )?volume",
        "restore_mute": r"restore (?:previous )?mute(?: state)?",
        "restore_appearance": r"restore (?:previous )?appearance",
        "automatic_appearance": (
            r"(?:turn on|enable|set|switch to) automatic(?: appearance| mode)?|"
            r"(?:set|switch) appearance to automatic"
        ),
        "toggle_appearance": r"(?:toggle (?:appearance|dark mode)|theme badlo)",
    }
    for action, pattern in reads.items():
        if re.fullmatch(pattern, text):
            return action, {}
    mute = re.fullmatch(r"(?:(mac )?(unmute|mute)(?: (?:the )?(?:mac|sound)| kar do)?|awaaz (band|chalu) karo|shant ho jao)", text)
    if mute:
        return "set_mute", {"mute": mute[2] != "unmute" and mute[3] != "chalu"}
    appearance = re.fullmatch(r"(?:(?:switch to|enable|turn on) (dark|light) (?:mode|appearance)|(dark|light) (?:mode|appearance) (?:on(?: karo)?|karo))", text)
    if appearance:
        return "set_appearance", {"dark_mode": (appearance[1] or appearance[2]) == "dark"}
    restore_volume = re.fullmatch(r"restore (?:\w+ )?(?:previous )?volume(?: state)?", text)
    if restore_volume:
        return "restore_volume", {}
    restore_mute = re.fullmatch(r"restore (?:\w+ )?(?:previous )?mute(?: state)?", text)
    if restore_mute:
        return "restore_mute", {}
    restore_appearance = re.fullmatch(r"restore (?:\w+ )?(?:previous )?appearance", text)
    if restore_appearance:
        return "restore_appearance", {}
    relative = re.fullmatch(r"(increase|decrease|raise|lower) (?:the )?(volume|brightness)(?: by (.+?)(?: percent(?:age points)?|%| points)?)?", text)
    hinglish = re.fullmatch(r"(volume|brightness) (?:(.+?) )?(badha|kam) (?:kar )?do", text)
    if relative or hinglish:
        if relative:
            direction, setting, amount = relative.groups()
        else:
            setting, amount, direction = hinglish.groups()
        level = _settings_level(amount) if amount not in {None, "thodi", "thoda"} else 10
        if level is None:
            return f"adjust_{setting}", {"delta": 0}
        return f"adjust_{setting}", {"delta": level * (-1 if direction in {"decrease", "lower", "kam"} else 1)}
    absolute = re.fullmatch(
        r"(?:set (?:the )?)?(volume|awaaz|brightness) (?:to )?(.+?)(?: percent| pratishat|%)?(?: kar do| set karo| banao)?",
        text,
    )
    if absolute:
        setting, amount = absolute.groups()
        level = _settings_level(amount)
        if level is not None:
            return f"set_{'volume' if setting == 'awaaz' else setting}", {"level": level}
    return None


def _settings_level(value: str) -> int | None:
    if re.fullmatch(r"\d{1,3}", value):
        return int(value)
    return _LEVEL_WORDS.get(value)


def _workspace_intent(text: str) -> tuple[str, dict] | None:
    command = re.sub(r"(?i)^friday[, ]+\s*", "", text).strip().rstrip(".?!।")
    if re.fullmatch(
        r"(?:list (?:my )?workspace files|mujhe workspace ki files dikhao|मुझे वर्कस्पेस की फाइलें दिखाओ)",
        command, re.IGNORECASE,
    ):
        return "list", {}
    folder = re.fullmatch(
        r"(?:create a folder called (.+?) in (?:my |the )?(?:friday )?workspace|workspace mein ek (.+) folder bana do"
        r"|वर्कस्पेस में (.+) फ़ोल्डर बनाओ)",
        command, re.IGNORECASE,
    )
    if folder:
        return "mkdir", {"path": next(name for name in folder.groups() if name is not None)}
    py_find = re.fullmatch(
        r"find (?:the )?(python|py|markdown|md|pdf|csv|txt|json) files in (?:my |this |the )?(?:approved )?(?:project|workspace|folder)",
        command, re.IGNORECASE,
    )
    if py_find:
        ext_map = {"python": ".py", "py": ".py", "markdown": ".md", "md": ".md", "pdf": ".pdf", "csv": ".csv", "txt": ".txt", "json": ".json"}
        return "find", {"query": ext_map[py_find[1].lower()]}
    dup = re.fullmatch(
        r"find duplicate files in (?:this |my |the )?(?:approved |authorized )?(?:folder|workspace|directory)(?: (.+))?",
        command, re.IGNORECASE,
    )
    if dup:
        return "duplicates", {"path": dup[1].strip()} if dup[1] else {}
    recent = re.fullmatch(
        r"(?:which (?:approved )?files were modified recently|show recently modified files|recent workspace files)",
        command, re.IGNORECASE,
    )
    if recent:
        return "recent", {}
    organize = re.fullmatch(
        r"organize (?:(?:these|selected|my)\s+)*files(?: in (.+?))? by extension",
        command, re.IGNORECASE,
    )
    if organize:
        return "organize", {"path": organize[1].strip()} if organize[1] else {}
    read = re.fullmatch(r"(read|inspect) (?:workspace )?file (.+)", command, re.IGNORECASE)
    if read:
        return ("read" if read[1].lower() == "read" else "metadata"), {"path": read[2]}
    search = re.fullmatch(r"search workspace text for (.+)", command, re.IGNORECASE)
    if search:
        return "search", {"query": search[1]}
    find = re.fullmatch(r"find all ([a-z0-9]+) files in my workspace", command, re.IGNORECASE)
    if find:
        return "find", {"query": "." + find[1]}
    transfer = re.fullmatch(r"(copy|move) (.+?) into the (.+?) folder", command, re.IGNORECASE)
    if transfer:
        operation, source, folder = transfer.groups()
        return operation.lower(), {"path": source, "destination": folder + "/" + source.rsplit("/", 1)[-1]}
    rename = re.fullmatch(r"(.+?) ka naam (.+?) kar do|rename (.+?) to (.+)", command, re.IGNORECASE)
    if rename:
        source, destination = (rename[1], rename[2]) if rename[1] else (rename[3], rename[4])
        prefix, separator, _ = source.rpartition("/")
        if "/" not in destination:
            return "move", {"path": source, "destination": prefix + separator + destination}
    apply = re.fullmatch(r"workspace apply ([0-9a-f]{24})", command, re.IGNORECASE)
    if apply:
        return "apply", {"token": apply[1]}
    return None


_AUTOMATION_PATTERNS = (
    # Notification template (e.g., "show notification Hello", "notification dikhao World")
    (
        re.compile(r"(?i)^(?:show\s+notification|display\s+notification|notification\s+bhejo|notification\s+dikhao)\s+(.+)$"),
        "run_script_template",
        lambda m, text: {"template_name": "display_notification", "params": {"title": "FRIDAY", "message": m.group(1).strip()}},
    ),
    # Note creation template (e.g., "create note Buy groceries", "note banao Meeting notes")
    (
        re.compile(r"(?i)^(?:create\s+note|make\s+note|new\s+note|note\s+banao|note\s+likho)\s+(.+)$"),
        "run_script_template",
        lambda m, text: {"template_name": "create_note", "params": {"title": m.group(1).strip(), "body": "Created by FRIDAY"}},
    ),
    # Music play/pause template (e.g., "play music", "pause music", "music chalao", "gaana bajao", "gaana roko")
    (
        re.compile(r"(?i)^(?:play\s+music|pause\s+music|toggle\s+music|music\s+chalao|music\s+roko|gaana\s+bajao|gaana\s+roko)$"),
        "run_script_template",
        lambda m, text: {"template_name": "music_play_pause", "params": {}},
    ),
    # Current music track query (e.g., "what is playing", "current track", "kaunsa gaana chal raha hai")
    (
        re.compile(r"(?i)^(?:what\s+(?:is\s+)?playing|current\s+song|current\s+track|which\s+song|kaunsa\s+gaana\s+chal\s+raha\s+hai)$"),
        "run_script_template",
        lambda m, text: {"template_name": "get_current_track", "params": {}},
    ),
    # Empty trash template (Destructive, e.g., "empty trash", "kachra saaf karo", "trash khali karo")
    (
        re.compile(r"(?i)^(?:empty\s+trash|clear\s+trash|trash\s+khali\s+karo|kachra\s+saaf\s+karo)$"),
        "run_script_template",
        lambda m, text: {"template_name": "empty_trash", "params": {}},
    ),
    # List AppleScript templates (e.g., "list scripts", "list automation templates", "scripts dikhao")
    (
        re.compile(r"(?i)^(?:list\s+scripts|available\s+scripts|automation\s+templates|scripts\s+dikhao)$"),
        "list_script_templates",
        lambda m, text: {},
    ),
    (
        re.compile(r"(?i)^(?:list (?:my )?approved shortcuts|approved shortcuts dikhao|स्वीकृत शॉर्टकट दिखाओ)$"),
        "list_shortcuts",
        lambda m, text: {"approved_only": True},
    ),
    (
        re.compile(r"(?i)^(?:list shortcuts|available shortcuts|my shortcuts|shortcuts dikhao)$"),
        "list_shortcuts",
        lambda m, text: {},
    ),
    (
        re.compile(r"(?i)^(?:(?:run|execute) shortcut (.+)|run my (.+?) shortcut|mera (.+?) shortcut chala do|मेरा (.+?) शॉर्टकट चलाओ)$"),
        "run_shortcut",
        lambda m, text: {"shortcut_name": next(label for label in m.groups() if label is not None)},
    ),
    # Set explicit window bounds (e.g., "set Visual Studio Code window bounds to 800x600 at 100,100")
    (
        re.compile(r"(?i)^(?:please\s+|kindly\s+)?set\s+([a-zA-Z0-9_.\s-]+?)\s+(?:the\s+)?(?:window\s+)?bounds\s+to\s+(\d+)\s*x\s*(\d+)\s*(?:at|from)\s+(\d+)\s*,\s*(\d+)\s*(?:[?!.]*)$"),
        "set_window_bounds",
        lambda m, text: {"app_name": m.group(1).strip(), "width": int(m.group(2)), "height": int(m.group(3)), "x": int(m.group(4)), "y": int(m.group(5))},
    ),
    # Resize a window (e.g., "resize Visual Studio Code to 800x600")
    (
        re.compile(r"(?i)^(?:please\s+|kindly\s+)?resize\s+([a-zA-Z0-9_.\s-]+?)\s+to\s+(\d+)\s*x\s*(\d+)\s*(?:[?!.]*)$"),
        "set_window_bounds",
        lambda m, text: {"app_name": m.group(1).strip(), "width": int(m.group(2)), "height": int(m.group(3)), "x": 0, "y": 0, "keep_position": True},
    ),
)


_SET_BOUNDS = re.compile(
    r"(?i)^(?:please\s+|kindly\s+)?set\s+([a-zA-Z0-9_.\s-]+?)\s+(?:the\s+)?(?:window\s+)?bounds\s+to\s+(\d+)\s*x\s*(\d+)\s*(?:at|from)\s+(\d+)\s*,\s*(\d+)\s*(?:[?!.]*)$",
)

_SET_BOUNDS_INCOMPLETE = re.compile(
    r"(?i)^(?:please\s+|kindly\s+)?set\s+([a-zA-Z0-9_.\s-]+?)\s+(?:the\s+)?(?:window\s+)?bounds(?:\s+to\s+(\d+)(?:\s*x\s*(\d+))?)?(?:\s+(?:at|from)\s+(\d+)\s*,\s*(\d+))?(?:[?!.]*)$",
)


def route_workflow_intent(text: str, *, dry_run: bool = False, replace_token: str | None = None) -> tuple[bool, ActionResult | None]:
    """Recognize explicit supported clauses without dispatching incomplete plans."""
    from friday.authorization_guard import blocks_dispatch

    objective = re.sub(r"(?i)^friday[, ]+\s*", "", text.strip()).rstrip(".?!।")
    lower_obj = objective.casefold().strip()

    # Stop / cancel / status workflow controls
    if re.fullmatch(
        r"(?:(?:stop|abort) (?:(?:the|this|that) )?(?:(?:current|active) )?workflow"
        r"|cancel (?:(?:the|this|that) )?(?:(?:current|active|pending) )?(?:task|workflow))",
        lower_obj,
    ):
        return True, default_registry.execute("stop_workflow", dry_run=dry_run)
    if re.fullmatch(r"(?:show me what you are doing|what tasks have been completed|workflow status|task status)", lower_obj):
        return True, default_registry.execute("workflow_status", dry_run=dry_run)

    # Named practical workflows (Phase 10.4)
    if re.fullmatch(r"start (?:my )?coding (?:session|environment|workspace)", lower_obj):
        steps = [
            {"id": "s1", "action": "set_appearance", "args": {"dark_mode": True}, "depends_on": []},
            {"id": "s2", "action": "launch_app", "args": {"bundle_id": "com.microsoft.VSCode"}, "depends_on": ["s1"]},
            {"id": "s3", "action": "launch_app", "args": {"bundle_id": "com.apple.Terminal"}, "depends_on": ["s2"]},
            {"id": "s4", "action": "position_window", "args": {"position": "left_half", "app_name": "Visual Studio Code"}, "depends_on": ["s3"]},
        ]
        return True, default_registry.execute(
            "workflow_preview", objective=objective, steps=steps, dry_run=dry_run,
            **({"replace_token": replace_token} if replace_token is not None else {}),
        )
    if re.fullmatch(r"prepare (?:my )?(?:coding|developer) (?:environment|workspace)", lower_obj):
        steps = [
            {"id": "s1", "action": "set_appearance", "args": {"dark_mode": True}, "depends_on": []},
            {"id": "s2", "action": "launch_app", "args": {"bundle_id": "com.microsoft.VSCode"}, "depends_on": ["s1"]},
            {"id": "s3", "action": "position_window", "args": {"position": "left_half", "app_name": "Visual Studio Code"}, "depends_on": ["s2"]},
            {"id": "s4", "action": "set_volume", "args": {"level": 20}, "depends_on": ["s3"]},
        ]
        return True, default_registry.execute(
            "workflow_preview", objective=objective, steps=steps, dry_run=dry_run,
            **({"replace_token": replace_token} if replace_token is not None else {}),
        )
    if re.fullmatch(r"prepare (?:my )?study (?:environment|workspace)", lower_obj):
        steps = [
            {"id": "s1", "action": "workspace_mkdir", "args": {"path": "Study", "exist_ok": True}, "depends_on": []},
            {"id": "s2", "action": "launch_app", "args": {"bundle_id": "com.apple.Safari"}, "depends_on": ["s1"]},
            {"id": "s3", "action": "set_volume", "args": {"level": 25}, "depends_on": ["s2"]},
        ]
        return True, default_registry.execute(
            "workflow_preview", objective=objective, steps=steps, dry_run=dry_run,
            **({"replace_token": replace_token} if replace_token is not None else {}),
        )
    if re.fullmatch(r"(?:organize|secure)(?: my)? (?:workspace|desktop)|organize (?:my )?workspace", lower_obj):
        steps = [
            {"id": "s1", "action": "workspace_organize_preview", "args": {}, "depends_on": []},
        ]
        return True, default_registry.execute(
            "workflow_preview", objective=objective, steps=steps, dry_run=dry_run,
            **({"replace_token": replace_token} if replace_token is not None else {}),
        )
    if re.fullmatch(r"(?:generate|create|show)(?: a)? (?:system )?health (?:report|summary)", lower_obj):
        steps = [
            {"id": "s1", "action": "generate_health_report", "args": {"output_filename": "system_health_report.md"}, "depends_on": []},
        ]
        return True, default_registry.execute(
            "workflow_preview", objective=objective, steps=steps, dry_run=dry_run,
            **({"replace_token": replace_token} if replace_token is not None else {}),
        )
    m_app_move = re.fullmatch(
        r"(?:open|launch)\s+(.+?)\s+and\s+"
        r"(?:move|put)\s+(?:it|(?:the )?(?:app|application|window))\s+"
        r"(?:to|on)\s+(?:the\s+)?(left|right|top|bottom|center)",
        lower_obj,
    )
    if m_app_move:
        known_app_map = {
            "calculator": ("com.apple.calculator", "Calculator"),
            "safari": ("com.apple.Safari", "Safari"),
            "textedit": ("com.apple.TextEdit", "TextEdit"),
            "text edit": ("com.apple.TextEdit", "TextEdit"),
            "terminal": ("com.apple.Terminal", "Terminal"),
            "vs code": ("com.microsoft.VSCode", "Visual Studio Code"),
            "visual studio code": ("com.microsoft.VSCode", "Visual Studio Code"),
        }
        known = known_app_map.get(m_app_move[1].strip())
        if known:
            bundle, app_name = known
        else:
            from friday.macos.apps_windows import resolve_application
            resolution = resolve_application(m_app_move[1].strip())
            if resolution.status != "resolved" or not resolution.resolved or not resolution.candidates:
                return True, ActionResult(
                    success=False,
                    action_name="application_clarification",
                    error=resolution.error or "Specify an installed, unambiguous application.",
                )
            candidate = resolution.candidates[0]
            bundle = candidate.bundle_id
            app_name = candidate.name
            if not bundle:
                return True, ActionResult(
                    success=False,
                    action_name="application_clarification",
                    error="The application identity could not be verified safely.",
                )
        position = "center" if m_app_move[2] == "center" else f"{m_app_move[2]}_half"
        steps = [
            {"id": "s1", "action": "launch_app", "args": {"bundle_id": bundle}, "depends_on": []},
            {"id": "s2", "action": "position_window", "args": {"app_name": app_name, "position": position}, "depends_on": ["s1"]},
        ]
        return True, default_registry.execute(
            "workflow_preview", objective=objective, steps=steps, dry_run=dry_run,
            **({"replace_token": replace_token} if replace_token is not None else {}),
        )
    m_open_arrange = re.fullmatch(
        r"(?:open|launch)\s+(vs code|visual studio code|safari)\s+and\s+(vs code|visual studio code|safari)\s*,?\s*(?:then\s+)?arrange\s+them\s+side\s+by\s+side",
        lower_obj,
    )
    if m_open_arrange:
        bundle_map = {
            "safari": ("com.apple.Safari", "Safari"),
            "vs code": ("com.microsoft.VSCode", "Visual Studio Code"),
            "visual studio code": ("com.microsoft.VSCode", "Visual Studio Code"),
            "terminal": ("com.apple.Terminal", "Terminal"),
        }
        b1, n1 = bundle_map[m_open_arrange[1]]
        b2, n2 = bundle_map[m_open_arrange[2]]
        steps = [
            {"id": "s1", "action": "launch_app", "args": {"bundle_id": b1}, "depends_on": []},
            {"id": "s2", "action": "launch_app", "args": {"bundle_id": b2}, "depends_on": ["s1"]},
            {"id": "s3", "action": "position_window", "args": {"position": "left_half", "app_name": n1}, "depends_on": ["s2"]},
            {"id": "s4", "action": "position_window", "args": {"position": "right_half", "app_name": n2}, "depends_on": ["s3"]},
        ]
        return True, default_registry.execute(
            "workflow_preview", objective=objective, steps=steps, dry_run=dry_run,
            **({"replace_token": replace_token} if replace_token is not None else {}),
        )

    # A coordinate comma within one window command does not separate workflow steps.
    if _SET_BOUNDS.fullmatch(objective) or _SET_BOUNDS_INCOMPLETE.fullmatch(objective):
        return False, None

    clauses = re.split(r"(?i)\s*,\s*(?:then\s+|phir\s+|and\s+|फिर\s+)?|\s+(?:and then|and|then|aur|phir|और|फिर)\s+", objective)
    if len(clauses) < 2 or not any(
        re.search(r"(?i)^(?:open|launch|switch|focus|bring|set|create|set karo|volume|workspace|pehle|पहले|खोलो|वॉल्यूम)\b"
                  r"|(?:kholo|bana do|kar do|खोलो|बनाओ|करो)$", clause.strip())
        for clause in clauses
    ):
        return False, None

    guarded = " and ".join(
        "show battery" if re.fullmatch(
            r"(?i)(?:battery percentage batao|बैटरी प्रतिशत बताओ)", clause.strip(),
        ) else clause for clause in clauses
    )
    if blocks_dispatch(guarded):
        return False, None

    steps = []
    for clause in clauses:
        clause = re.sub(r"(?i)^(?:first|pehle|पहले)\s+", "", clause.strip())
        app = re.fullmatch(r"(?i)(?:open|launch) (.+)|(.+) (?:kholo|खोलो)", clause)
        action = None
        args = {}
        if app:
            label = (app[1] or app[2]).casefold()
            bundle = {
                "safari": "com.apple.Safari",
                "vs code": "com.microsoft.VSCode",
                "visual studio code": "com.microsoft.VSCode",
                "calculator": "com.apple.calculator",
                "terminal": "com.apple.Terminal",
                "textedit": "com.apple.TextEdit",
                "text edit": "com.apple.TextEdit",
            }.get(label)
            if bundle:
                action, args = "launch_app", {"bundle_id": bundle}
        elif re.fullmatch(r"(?i)(?:switch\s+to|focus|bring)\s+(.+?)(?:\s+to\s+the\s+front)?", clause):
            sw_match = re.fullmatch(r"(?i)(?:switch\s+to|focus|bring)\s+(.+?)(?:\s+to\s+the\s+front)?", clause)
            sw_label = sw_match.group(1).strip().casefold() if sw_match else ""
            sw_target = {
                "safari": "Safari",
                "vs code": "Visual Studio Code",
                "visual studio code": "Visual Studio Code",
                "calculator": "Calculator",
                "textedit": "TextEdit",
                "text edit": "TextEdit",
            }.get(sw_label)
            if sw_target:
                action, args = "switch_app", {"app_name": sw_target}
        elif re.fullmatch(
            r"(?i)(?:show(?: me)? (?:my |the )?battery(?: status| percentage)?|battery percentage batao|बैटरी प्रतिशत बताओ)",
            clause,
        ):
            action = "get_battery"
        else:
            settings = _settings_intent(clause)
            folder = _workspace_intent(clause)
            hindi_volume = re.fullmatch(r"वॉल्यूम (.+?) (?:प्रतिशत )?करो", clause)
            if settings and settings[0] in {"set_volume", "get_volume", "get_battery"}:
                action, args = settings
            elif folder and folder[0] == "mkdir":
                action, args = "workspace_mkdir", folder[1]
            elif hindi_volume:
                level = _settings_level(hindi_volume[1])
                if level is not None:
                    action, args = "set_volume", {"level": level}
            else:
                simple_folder = re.fullmatch(
                    r"(?i)(?:create (?:a )?(.+?) folder in my workspace|workspace mein (.+?) folder bana do)",
                    clause,
                )
                if simple_folder:
                    action, args = "workspace_mkdir", {"path": simple_folder[1] or simple_folder[2]}
        if action is None:
            message = (
                "Shortcut execution is unavailable. No workflow actions ran."
                if re.search(r"(?i)\bshortcut\b|शॉर्टकट", clause)
                else "Specify each action and its exact target. No workflow actions ran."
            )
            return True, ActionResult(
                success=False, action_name="workflow_preview",
                error=message,
            )
        steps.append({
            "id": f"s{len(steps) + 1}", "action": action, "args": args,
            "depends_on": [steps[-1]["id"]] if steps else [],
        })
    return True, default_registry.execute(
        "workflow_preview", objective=objective, steps=steps, dry_run=dry_run,
        **({"replace_token": replace_token} if replace_token is not None else {}),
    )


_SCREENSHOT_APPROVAL = re.compile(
    r"(?:yes(?:(?:\s*,\s*|\s+)proceed)?|(?:haan|हाँ|हां)\s*,?\s+(?:kar\s+do|कर\s+दो))"
    r"(?:(?:\s*,\s*|\s+)(.+))?"
)
_SPOKEN_DIGITS = dict(zip("zero one two three four five six seven eight nine".split(), "0123456789"))
_DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")


def screenshot_approval_suffix(text: str) -> str | None:
    """Match the exact approval phrase and return its optional code text."""
    cleaned = unicodedata.normalize("NFC", text).casefold().strip().rstrip(".!?।").strip()
    match = _SCREENSHOT_APPROVAL.fullmatch(cleaned)
    return (match[1] or "") if match else None


def is_screenshot_confirmation_attempt(text: str) -> bool:
    suffix = screenshot_approval_suffix(text)
    if not suffix:
        return False
    parts = suffix.translate(_DEVANAGARI_DIGITS).split()
    return any(re.search(r"[0-9]", part) or part in _SPOKEN_DIGITS for part in parts)


def normalize_screenshot_code(text: str) -> str:
    """Accept digit groups or individual digit words, preserving leading zeroes."""
    chunks = []
    for part in text.translate(_DEVANAGARI_DIGITS).split():
        if re.fullmatch(r"[0-9]{1,8}", part):
            chunks.append(part)
        elif part in _SPOKEN_DIGITS:
            chunks.append(_SPOKEN_DIGITS[part])
        else:
            return ""
    code = "".join(chunks)
    return code if len(code) == 8 else ""


# Visual aliases are only applied after listening has already started.
_VISUAL_ADDRESS = re.compile(r"^(?:fridai|fryday|fridey|फ्रेडे|राडे|फ्राईडे|फ्राइडे जी)(?:[,،:]\s*|\s+)")


def _visual_phrase(text: str) -> str:
    normalized = unicodedata.normalize("NFC", text).casefold().replace("’", "'")
    normalized = _VISUAL_ADDRESS.sub("", normalized)
    return " ".join(strip_friday_address(normalized).rstrip(".!?।").split())


_SCREENSHOT_NOUN = re.compile(
    r"(?<!\S)(?:screen(?:[ ‐‑–-]+)?shot(?P<plural>s)?|(?:स्?क्र|सकर)[ीि]न[ ‐‑–-]*श[ॉोाू]ट(?P<hindi_plural>्स|स|ों)?)(?!\S)"
)
_SCREENSHOT_POLITE = re.compile(r"^(?:(?:please|kindly) |(?:can|could|would) you ){1,2}| (?:please|कृपया)$")
_SCREENSHOT_TRANSCRIBED_PREFIX = re.compile(
    r"^(?:(?:प्ली[ज़ज]+|प्ल[ीि]ज) )?"
    r"(?P<verb>टेक|कैप्चर|केप्चर|स्नैप|ग्रैब|सेव|गेट)"
    r"(?: (?P<count>अ|ए|वन|एक|टू|थ्री))?(?= screenshots?(?: |$))"
)
_SCREENSHOT_VERBS = {
    "टेक": "take", "कैप्चर": "capture", "केप्चर": "capture", "स्नैप": "snap",
    "ग्रैब": "grab", "सेव": "save", "गेट": "get",
}
_SCREENSHOT_COUNTS = {"अ": "a", "ए": "a", "वन": "one", "एक": "one", "टू": "two", "थ्री": "three"}

_SCREENSHOT_ENGLISH = re.compile(
    r"(?:take|capture|get|snap|grab|save) (?:(?P<count>a|one|an|[0-9]+|two|three|some|several|multiple) )?"
    r"(?P<noun>screenshots?)(?: (?:of|ऑफ) (?P<target>[^;!?]+))?"
)
_SCREENSHOT_HINDI = re.compile(
    r"(?:(?P<target>[^;!?]+?) (?:का|की|ka|ki) )?"
    r"(?:(?P<count>एक|ek|दो|do|कई|kai|[0-9०-९]+) )?(?P<noun>screenshots?) "
    r"(?:लो|lo|लीजिए|लेना|खींचिए|lijiye|(?:ले|le) ?(?:लो|lo|दो|do|लीजिए|lijiye)|"
    r"(?:खींच|ख[ीि]च|kheench|khich) ?(?:लो|lo|दो|do|लीजिए|lijiye)?|"
    r"(?:capture|कैप्चर|save|सेव) ?(?:करो|karo|कर दो|kar do|कीजिए))"
)
_SCREENSHOT_WINDOW = re.compile(
    r"capture (?:(?:the|this) )?(?P<target>(?:[\w-]+ )?window|(?:entire |full )?screen|desktop|region)"
    r"|(?P<hinglish>active window|current window) capture karo"
)
_SUPPORTED_SCREENSHOT_TARGETS = {
    "active window", "current window", "focused window", "calculator", "calculator window",
    "कैलकुलेटर", "कैल्कुलेटर", "कैलकुलेटर विंडो", "कैल्कुलेटर विंडो", "कैलकुलेटर window", "calculator विंडो",
}
_SCREENSHOT_MESSAGES = {
    "clarify": "Do you want one screenshot of the active Calculator window? Ask for one screenshot.",
    "unsupported": "I can only review one screenshot of the active Calculator window. Full-screen, region, and other app captures are unavailable.",
}


def classify_screenshot_intent(text: str) -> str | None:
    """Classify a standalone request without granting capture authorization."""
    from friday.authorization_guard import blocks_dispatch

    if not text or len(text) > 240 or blocks_dispatch(text):
        return None
    phrase = " ".join(re.sub(r"[,،]", " ", _visual_phrase(text)).split())
    phrase = _SCREENSHOT_POLITE.sub("", phrase).removeprefix("कृपया ")
    phrase = _SCREENSHOT_NOUN.sub(
        lambda match: "screenshots" if match["plural"] or match["hindi_plural"] else "screenshot",
        phrase,
    )
    if prefix := _SCREENSHOT_TRANSCRIBED_PREFIX.match(phrase):
        count = _SCREENSHOT_COUNTS.get(prefix["count"], "")
        phrase = " ".join(part for part in (
            _SCREENSHOT_VERBS[prefix["verb"]], count, phrase[prefix.end():].strip()
        ) if part)
        if blocks_dispatch(phrase):
            return None
    english = _SCREENSHOT_ENGLISH.fullmatch(phrase)
    match = english or _SCREENSHOT_HINDI.fullmatch(phrase)
    if match:
        parts = match.groupdict()
        target = re.sub(r"^(?:the|this) ", "", parts.get("target") or "")
        if target and target not in _SUPPORTED_SCREENSHOT_TARGETS:
            # Preserve the established generic Hindi request without treating
            # a named or broad target as the Calculator window.
            if english or target not in {"स्क्रीन", "screen"}:
                return "unsupported"
        if parts["noun"] == "screenshots" or parts.get("count") not in {None, "a", "an", "one", "1", "१", "एक", "ek"}:
            return "clarify"
        return "review"
    if window := _SCREENSHOT_WINDOW.fullmatch(phrase):
        target = window["target"] or window["hinglish"]
        return "review" if target in {"window", "active window", "current window", "calculator window"} else "unsupported"
    if re.fullmatch(
        r"(?:(?:i need |i want )?(?:a )?|(?:take|capture|get|save|grab|snap) )"
        r"screenshots?(?: le| ले)?|(?:screenshots? (?:bana do|बना दो|काढो|nikal do))|कैप्चर करो",
        phrase,
    ):
        return "clarify"
    return None


def review_screenshot_intent(intent: str, *, dry_run: bool, session_key: str | None = None) -> ActionResult:
    if intent == "review":
        return default_registry.execute("capture_screen", mode="window", dry_run=dry_run, **({"capture_session": session_key} if session_key else {}))
    return ActionResult(success=False, action_name="capture_screen", error=_SCREENSHOT_MESSAGES[intent])


_OCR_ENGLISH = re.compile(
    r"(?:extract (?:the )?text from|read (?:the )?text from|read|ocr (?:image|file)) +(.+)",
    re.IGNORECASE,
)
_OCR_IMAGE_QUESTION = re.compile(r"what does this image say(?: (.+))?", re.IGNORECASE)
_OCR_MULTILINGUAL = re.compile(
    r"(?:is|iss) image me(?:in)? kya likha hai(?: (.+))?"
    r"|(?:this |is |iss )?(?:screen ?shot|image) (?:ka|ki) (?:text|likha hua) (?:padho|padh lo)(?: (.+))?"
    r"|(?:इस |यह )?(?:स्क्रीन ?शॉट|इमेज|तस्वीर) (?:का |में )?(?:टेक्स्ट|पाठ) (?:पढ़ो|पढो|पढ़िए)(?: (.+))?",
    re.IGNORECASE,
)


def classify_ocr_intent(text: str, *, allow_legacy: bool = True) -> str | None:
    """Return an explicit selection, or an empty clarification request."""
    from friday.authorization_guard import blocks_dispatch
    from friday.macos.ocr import CALCULATOR_CAPTURE

    if not text or len(text) > 512:
        return None
    phrase = strip_friday_address(text).rstrip(".?!।").strip()
    guard_text = re.sub(r" +([\"'])([^\"'\r\n]+\.png)\1$", " image", phrase, flags=re.IGNORECASE)
    if blocks_dispatch(guard_text):
        return None
    phrase = re.sub(r"^(?:please|कृपया)\s+", "", phrase, flags=re.IGNORECASE)
    normalized = phrase.casefold()
    if normalized in {"read the calculator display", "read calculator display"}:
        return CALCULATOR_CAPTURE
    controls = {
        "check ocr status": "@status", "show supported production ocr languages": "@languages",
        "what text did you find": "@recall", "cancel text extraction": "@cancel",
        "cancel visual analysis": "@cancel",
        "export the extracted text": "@txt", "export the extracted text as txt": "@txt",
        "export the extracted text as json": "@json",
        "explain this authorized workspace image": "",
    }
    if normalized in controls:
        return controls[normalized]
    recognition = re.fullmatch(r"(?i)(?:read|extract) (?:the )?(code|numbers) from (.+)", phrase)
    if recognition:
        phrase = "read text from " + recognition[2]
    if image_request := re.fullmatch(r"explain (?:the )?workspace image (.+)", phrase, re.IGNORECASE):
        phrase = "read text from " + image_request[1]
    if match := _OCR_ENGLISH.fullmatch(phrase):
        target = match[1].strip()
        if target.casefold() in {"calculator screenshot", "the calculator screenshot"}:
            return CALCULATOR_CAPTURE
        if target.casefold() in {
            "this screenshot", "the screenshot", "this image", "the image", "an image", "image", "screenshot",
        }:
            return ""
    elif (match := _OCR_IMAGE_QUESTION.fullmatch(phrase)) or (
        allow_legacy and (match := _OCR_MULTILINGUAL.fullmatch(phrase))
    ):
        target = next((part for part in match.groups() if part), "").strip()
        if not target:
            return ""
    else:
        return None
    # A path can be quoted or contain spaces. Keep its case and spelling.
    while True:
        cleaned = re.sub(r"^(?:the|this|an|a)\s+(?:image|screenshot)\s+", "", target, flags=re.IGNORECASE)
        if cleaned == target:
            break
        target = cleaned
    if target[:1] in {"'", '"'} and target[-1:] == target[:1]:
        target = target[1:-1]
    if target.casefold().endswith(".png") and not any(c in target for c in ('"', "'", "\n", "\r")):
        return f"@{recognition[1].lower()}:{target}" if recognition else target
    # Keep explicit OCR requests local even when their file type is ineligible.
    if phrase.casefold().startswith(("extract text", "extract the text", "read text", "read the text from", "ocr ")):
        return ""
    return None


def dispatch_ocr_intent(selection: str, *, dry_run: bool, session_key: str = "",
                        is_private: bool = False, cancellation=None) -> ActionResult:
    if selection == "@status":
        return default_registry.execute("get_ocr_engine_status", dry_run=dry_run)
    if selection == "@languages":
        return ActionResult(success=True, action_name="get_ocr_engine_status",
                            data={"production_languages": ["en-US"]})
    if selection in {"@recall", "@txt", "@json", "@cancel"}:
        return ActionResult(success=False, action_name="extract_text",
                            error="This OCR request needs the current conversation session.")
    if not selection:
        return ActionResult(
            success=False, action_name="extract_text",
            error='Which workspace PNG should I read? Give its exact path, such as images/sample.png.',
        )
    options = {"capture_session": session_key} if session_key else {}
    if selection.startswith(("@numbers:", "@code:")):
        mode, selection = selection[1:].split(":", 1)
        options["recognition_mode"] = mode
    if is_private:
        options["is_private_session"] = True
    if cancellation is not None:
        options["cancellation"] = cancellation
    return default_registry.execute("extract_text", image_path=selection, dry_run=dry_run, **options)


_CONTEXT_QUERIES = (
    ("get_active_window_context", "follow_fullscreen", (
        r"(?:is it|has it gone) full ?screen",
        r"(?:(?:what is|what's) )?its fullscreen state",
        r"(?:ye|yeh|यह|ये) (?:full ?screen|फुल ?स्क्रीन) (?:hai|है)",
        r"(?:क्या )?(?:यह|ये) फुल ?स्क्रीन है",
    )),
    ("get_active_window_context", "follow_minimized", (
        r"(?:is it|has it been) minimi[sz]ed",
        r"(?:(?:what is|what's) )?its minimi[sz]ed state",
        r"(?:ye|yeh) minimi[sz]ed hai",
        r"(?:क्या )?(?:यह|ये) मिनिमाइ[ज़ज] है",
    )),
    ("get_active_window_context", "follow_size", (
        r"(?:(?:what is|what are|what's) )?its (?:size|dimensions)",
        r"how (?:big|large) is it",
        r"(?:iska|iss ka) (?:size|आकार) kya hai",
        r"(?:इसका|इस का) (?:size|साइज़|आकार) (?:क्या है|बताओ)",
        r"(?:इसका आकार|इसका साइज़) क्या है",
    )),
    ("get_active_window_context", "size", (
        r"how (?:big|large) is (?:this|the (?:focused|active|current)) window",
        r"(?:what is|what's) (?:this window's size|the size of (?:this|the focused) window)",
        r"is window ka size kya hai",
        r"इस विंडो का आकार क्या है",
    )),
    ("get_display_layout", "follow_associated", (
        r"(?:which|what) (?:display|monitor|screen) is it on",
        r"(?:(?:what is|what's) )?its (?:display|monitor)",
        r"(?:which|what) (?:display|monitor|screen) (?:hosts|contains) it",
        r"(?:ye|yeh|यह|ये) (?:kis|किस) (?:display|monitor|screen|डिस्प्ले|मॉनिटर) (?:par|पर) (?:hai|है)",
        r"(?:यह|ये) किस (?:डिस्प्ले|मॉनिटर|स्क्रीन) पर है",
    )),
    ("get_active_window_context", "ambiguous_reference", (
        r"(?:(?:what about|tell me about|describe) )?it",
        r"what is its state",
        r"(?:and |so )?what about (?:that|this|it) then",
        r"(?:and |so )(?:what about )?(?:it|that one)",
        r"what about (?:that|this|that one)",
        r"(?:aur )?(?:uska kya|iske baare mein kya|iska kya)",
        r"(?:और )?(?:उसका क्या|इसका क्या|इसके बारे में क्या)",
        r"is it full ?screen or minimi[sz]ed",
    )),
    ("get_active_window_context", "app", (
        r"(?:which|what) (?:app|application) (?:am i (?:using|in)|is (?:this|(?:currently )?(?:active|in focus|open))|has focus)",
        r"(?:this|current|active|foreground|frontmost) (?:app|application)",
        r"(?:abhi )?(?:kaunsa|kaunsi|kaun si) (?:app|application) (?:abhi )?(?:open|active|khuli|chal rahi) hai",
        r"(?:abhi )?kaun ?sa (?:app|application) (?:(?:chal raha|chal rahi|khula) )?hai",
        r"(?:अभी )?कौन[ -]?सा (?:ऐप|एप|app) (?:चल रहा|खुला) है",
        r"(?:abhi|अभी) (?:kaun ?s[ai]|कौन[ -]?स[ाी]) (?:app|ऐप|application) (?:active|open|चालू|खुली) (?:hai|है)",
        r"(?:tell me|show me|check) (?:the )?(?:foreground|focused|active|current) (?:app|application)",
        r"(?:मैं )?(?:अभी )?कौन[- ]?सी ऐप (?:मैं )?(?:इस्तेमाल कर रह[ाी] हूँ|खुली है|चल रही है)",
    )),
    ("get_active_window_context", "window", (
        r"show (?:(?:the|my) )?active window geometry",
        r"(?:tell me about|describe|show me) (?:this|the (?:current|active|focused)) window",
        r"(?:what|which) window (?:is (?:currently )?(?:active|focused|in focus)|am i using)",
        r"(?:this|current|active|focused) window(?: (?:size|position|bounds|state))?",
        r"(?:is )?(?:this|the (?:current|active|focused)) window (?:full ?screen|minimi[sz]ed)",
        r"(?:current|active|is) window (?:ka )?(?:size|position|state) (?:batao|dikhao)",
        r"(?:इस|सक्रिय) विंडो (?:के बारे में|का आकार|की स्थिति) बताओ",
    )),
    ("get_display_layout", "associated", (
        r"which (?:display|monitor|screen)(?: am i using| (?:is (?:this|the (?:current|active|focused)) window on))?",
        r"(?:this|active|current) window (?:kaunse|kis) (?:display|monitor) par hai",
        r"यह विंडो किस (?:डिस्प्ले|मॉनिटर) पर है",
    )),
    ("get_display_layout", "displays", (
        r"show (?:(?:the|my) )?(?:screen|display) information",
        r"(?:what is (?:my|the) )?(?:display|screen|monitor) resolution",
        r"how many (?:active )?(?:displays|monitors|screens) (?:are (?:active|connected)|do i have)",
        r"(?:display|screen|monitor) layout",
        r"(?:show me |tell me )?(?:the )?current display (?:information|info|layout)",
        r"(?:display|screen) (?:ka )?resolution (?:batao|kya hai)",
        r"(?:display|screen) layout (?:dikhao|batao)",
        r"(?:मुझे )?(?:डिस्प्ले|स्क्रीन) (?:की जानकारी|का लेआउट) (?:दिखाओ|बताओ)",
        r"(?:स्क्रीन|डिस्प्ले) का (?:रिज़ॉल्यूशन|रेजोल्यूशन) (?:क्या है|बताओ)",
    )),
    ("get_desktop_context", "app", (r"screen par kya khula hai",)),
    ("get_desktop_context", "context", (r"desktop context",)),
    ("get_desktop_context", "unsupported", (
        r"how are my windows arranged|window layout|what am i working on|check screen|screen awareness",
        r"(?:what is|what's) (?:visible )?on (?:my|this|the) screen",
        r"(?:can you )?(?:read|describe) (?:everything on )?(?:my|the|this) screen",
        r"(?:what is written|read text) (?:on|in|from) (?:my|the|this) (?:screen|window)",
        r"(?:what is|explain) the error on (?:my|the|this) (?:screen|window)",
    )),
)


_COMPILED_CONTEXT_QUERIES = tuple(
    (action, scope, tuple(re.compile(pattern) for pattern in patterns))
    for action, scope, patterns in _CONTEXT_QUERIES
)


def classify_context_query(text: str) -> tuple[str, str] | None:
    """Match only standalone scoped requests, preserving safe lexical variants."""
    from friday.authorization_guard import blocks_dispatch

    if not text or len(text) > 240:
        return None
    phrase = _visual_phrase(unicodedata.normalize("NFKC", text))
    phrase = re.sub(r"^(?:please|kindly|कृपया) ", "", phrase)
    phrase = re.sub(r" (?:please|kindly)$", "", phrase)
    if phrase == "show my current application context":
        return "get_desktop_context", "context"
    for action, scope, patterns in _COMPILED_CONTEXT_QUERIES:
        if any(pattern.fullmatch(phrase) for pattern in patterns):
            return action, scope
    # Narrow local fallback for unrecognized current-desktop questions.
    # Educational, hypothetical, quoted, and negated requests never observe.
    if not blocks_dispatch(phrase) and re.fullmatch(
        r"(?:which|what|where|how|is|does|can you check) [^?]*\b"
        r"(?:this (?:app|application|window|display|screen)|"
        r"(?:current|active|foreground|focused) (?:app|application|window|display)|"
        r"it (?:full ?screen|minimi[sz]ed|on (?:a|the) (?:display|monitor)))\b[^?]*",
        phrase,
    ):
        return "get_desktop_context", "unsupported"
    return None


def dispatch_context_query(
    query: tuple[str, str], *, dry_run: bool, desktop_session=None,
) -> ActionResult:
    from friday.macos.desktop_context import _context_status

    action, requested = query
    follow = requested.startswith("follow_")
    detail = requested.removeprefix("follow_")
    scope = "window" if detail in {"size", "fullscreen", "minimized"} else detail
    if requested == "ambiguous_reference" or (follow and desktop_session is None and not dry_run):
        status = requested if requested == "ambiguous_reference" else "missing_reference"
        data = _context_status(status)
        return ActionResult(success=False, action_name=action, data=data, error=data["error"])
    options = {}
    if desktop_session is not None and scope in {"app", "window", "associated", "context"}:
        options = {"desktop_session": desktop_session, "follow": follow}
    elif desktop_session is not None and scope != "displays" and not dry_run:
        desktop_session.close()
    result = default_registry.execute(action, scope=scope, dry_run=dry_run, **options)
    if detail != scope and result.success and isinstance(result.data, dict):
        result.data["requested_field"] = detail
    return result


def _context_app_name(last_action: Any) -> str | None:
    """Return the application from a successful prior action, if still valid."""

    if not isinstance(last_action, dict):
        return None
    name = last_action.get("name")
    args = last_action.get("args") if isinstance(last_action.get("args"), dict) else {}
    if name not in {
        "launch_app",
        "switch_app",
        "quit_app_graceful",
        "quit_app",
        "minimize_window",
        "restore_window",
        "position_window",
        "hide_app",
        "unhide_app",
        "focus_window",
        "fullscreen_window",
        "zoom_window",
    }:
        return None
    app_name = args.get("app_name")
    if isinstance(app_name, str) and app_name.strip():
        return app_name.strip()
    return None


def _clarify_context(action_name: str) -> ActionResult:
    return ActionResult(
        success=False,
        action_name="clarify",
        error=(
            "I don’t have a valid application context for that reference. "
            "Please name the application or window."
        ),
        data={"suggested_action": action_name},
    )


_APP_ACTION_NAMES = {"launch_app", "quit_app", "quit_app_graceful", "switch_app", "is_app_running"}


def _is_known_app(name: str) -> bool:
    """True when ``name`` is an alias or an installed/running application.

    Unknown/nonexistent names must not be auto-launched or claimed as a macOS
    action; they fall through to the model so the response is not fabricated.
    """

    from friday.macos.apps_windows import APP_ALIASES, resolve_app_name

    key = str(name).strip().casefold()
    if key in APP_ALIASES:
        return True
    try:
        return resolve_app_name(name) is not None
    except Exception:
        return False


_VISUAL_OBSERVATION_PATTERNS: tuple[tuple[re.Pattern, str, dict], ...] = (
    (re.compile(r"(?i)^which displays are connected\s*[?!.]*$"), "discover_displays", {}),
    (re.compile(r"(?i)^(?:show|tell me about|what is|what's)\s+(?:(?:my|the)\s+)?(?:screen|display) information\s*[?!.]*$"), "get_screen_observation", {}),
    (re.compile(r"(?i)^(?:show|tell me about|what are|what's)\s+(?:(?:the|my)\s+)?active window (?:dimensions?|geometry)\s*[?!.]*$"), "get_active_window_geometry", {}),
    (re.compile(r"(?i)^capture my active window\s*[?!.]*$"), "capture_screen", {"mode": "window"}),
    (re.compile(r"(?i)^capture my second display\s*[?!.]*$"), "capture_screen", {"mode": "display", "display_index": 2}),
    (re.compile(r"(?i)^capture my screen\s*[?!.]*$"), "capture_screen", {"mode": "fullscreen"}),
    (re.compile(r"(?i)^take a screenshot\s*[?!.]*$"), "capture_screen", {"mode": "window"}),
    (re.compile(r"(?i)^cancel(?: the)?(?: screenshot| capture)?\s*[?!.]*$"), "cancel_capture", {}),
)


def classify_visual_observation(text: str) -> tuple[str, dict] | None:
    """Classify explicit Phase 6 visual observation commands.

    Negated, hypothetical and ambiguous phrasings never match: only explicit
    observation requests dispatch.
    """
    cleaned = text.strip()
    for pattern, action, kwargs in _VISUAL_OBSERVATION_PATTERNS:
        if pattern.fullmatch(cleaned):
            return action, kwargs
    return None


_DOCUMENT_PATH = r"""(?:"[^"\r\n]+"|'[^'\r\n]+'|[^"';\r\n]+?)"""
_DOCUMENT_SUFFIX = re.compile(r"\.(?:pdf|txt|md|csv|tsv|docx|png)$", re.IGNORECASE)
_DOCUMENT_INTENTS = (
    (
        re.compile(rf"calculate\s+(?:the\s+)?total\s+from\s+({_DOCUMENT_PATH})\s+column\s+(.{{1,120}})", re.I),
        "calculate_document_table_total",
        ("file_path", "column"),
    ),
    (
        re.compile(rf"(?:total|sum)(?:\s+of)?\s+(?:the\s+)?column\s+(.{{1,120}})\s+in\s+({_DOCUMENT_PATH})", re.I),
        "calculate_document_table_total",
        ("column", "file_path"),
    ),
    (
        re.compile(rf"summarize\s+(?:(?:the\s+)?(?:file|document|doc|pdf)\s+)?({_DOCUMENT_PATH})", re.I),
        "summarize_document",
        ("file_path",),
    ),
    (
        re.compile(rf"(?:(?:inspect|read)\s+(?:the\s+)?(?:document|doc|pdf)|extract\s+document\s+text(?:\s+from)?)\s+({_DOCUMENT_PATH})", re.I),
        "inspect_document",
        ("file_path",),
    ),
    (
        re.compile(rf"compare\s+(?:documents\s+)?({_DOCUMENT_PATH})\s+(?:and|with)\s+({_DOCUMENT_PATH})", re.I),
        "compare_documents",
        ("file_path_a", "file_path_b"),
    ),
    (
        re.compile(rf"ask\s+(?:a\s+question\s+about\s+)?(?:document\s+)?({_DOCUMENT_PATH})\s*:\s*(.{{1,500}})", re.I),
        "ask_document",
        ("file_path", "question"),
    ),
    (
        re.compile(rf"extract\s+(?:the\s+)?tables?\s+from\s+(?:document\s+)?({_DOCUMENT_PATH})", re.I),
        "extract_document_tables",
        ("file_path",),
    ),
)


def classify_sensitive_region_preview(text: str) -> str | None:
    if not text or len(text) > 512:
        return None
    preview = re.fullmatch(
        rf"preview sensitive regions in ({_DOCUMENT_PATH})",
        strip_friday_address(text).rstrip(".!?").strip(), flags=re.IGNORECASE,
    )
    return preview[1].strip("\"'") if preview else None


def _classify_document_request(text: str) -> tuple[str, dict[str, str]] | None:
    if len(text) > 1024:
        return None
    phrase = strip_friday_address(text).rstrip(".!।").strip()
    phrase = re.sub(r"^(?:please|kindly)\s+", "", phrase, flags=re.IGNORECASE)
    for pattern, action, names in _DOCUMENT_INTENTS:
        match = pattern.fullmatch(phrase)
        if match is None:
            continue
        args = dict(zip(names, match.groups()))
        for name, value in args.items():
            if name.startswith("file_path"):
                selected = value.strip().strip("\"'")
                args[name] = selected if _DOCUMENT_SUFFIX.search(selected) else _normalize_spoken_workspace_path(selected)
        if all(_DOCUMENT_SUFFIX.search(value) for name, value in args.items() if name.startswith("file_path")):
            return action, args
    if re.fullmatch(
        r"(?:summarize|inspect|read|extract\s+(?:the\s+)?tables?\s+from)\s+"
        r"(?:this|that|the)\s+(?:authorized\s+)?(?:document|pdf)"
        r"|calculate\s+(?:the\s+)?total\s+from\s+(?:this|the)\s+table"
        r"|compare\s+these\s+two\s+documents"
        r"|ask\s+a\s+question\s+about\s+this\s+document",
        phrase.rstrip("?"), re.IGNORECASE,
    ):
        return "clarify", {}
    return None


def route_macos_intent(
    user_input: str,
    dry_run: bool = False,
    confirmed: bool = False,
    session_key: str | None = None,
    last_action: Any = None,
) -> tuple[bool, ActionResult | None]:
    """Detect if user_input maps to an allowlisted macOS action.

    Returns:
        (matched: bool, result: ActionResult or None)
    """
    import os
    if not user_input or not isinstance(user_input, str):
        return False, None

    # Check environment variable for dry_run (legacy entry points like brain.py)
    dry_run = dry_run or os.getenv("FRIDAY_DRY_RUN", "").strip().lower() in {"1", "true", "yes", "on"}

    cleaned = user_input.strip()

    # fix_issue_01 Stage 01-C: turn-scoped action execution tracking — never
    # replay an executed action. Each call gets a unique turn_id; each action
    # within the turn gets a stable action_id. Reservation is atomic; receipt
    # recording is the verification step. Never blindly retries uncertain
    # outcomes.
    _turn_id = new_turn_id()
    _action_seq = [0]

    def _exec(action_name: str, exec_fn, *args, dry_run: bool = False, **kwargs):
        """Execute with turn-scoped reservation and verified receipt."""
        _action_seq[0] += 1
        action_id = reserve_action(_turn_id, _action_seq[0], action_name, dry_run=dry_run)
        if action_id is None:
            return ActionResult(
                success=False,
                action_name="idempotent_skip",
                error="This action was already executed in this turn and will not be replayed.",
                dry_run=dry_run,
            )
        kwargs["dry_run"] = dry_run
        result = exec_fn(*args, **kwargs)
        outcome = ActionState.EXECUTED if (result is not None and getattr(result, "success", False)) else ActionState.FAILED
        record_receipt(action_id, outcome, {"result": result.data, "error": result.error, "dry_run": result.dry_run})
        return result

    # H.1/H.3 authorization guard (defense in depth at the dispatch boundary):
    # a non-executable phrasing that merely mentions an action in *any* category
    # (app/window control, settings, files, terminal, browser/network, plugins,
    # media, reminders, memory, camera/screenshot) must not dispatch, including
    # legacy fallback paths that pass raw user text.
    from friday.authorization_guard import blocks_dispatch

    if context_query := classify_context_query(cleaned):
        return True, _exec("context_query", dispatch_context_query, context_query, dry_run=dry_run)

    if visual_observation := classify_visual_observation(cleaned):
        visual_action, visual_kwargs = visual_observation
        return True, _exec(
            f"visual_observation:{visual_action}",
            default_registry.execute,
            visual_action,
            dry_run=dry_run,
            **visual_kwargs,
            **({"capture_session": session_key} if session_key and visual_action in {"capture_screen", "cancel_capture"} else {}),
        )

    ocr_selection = classify_ocr_intent(cleaned, allow_legacy=False)
    if ocr_selection is not None:
        return True, _exec("ocr_intent", dispatch_ocr_intent, ocr_selection, dry_run=dry_run, session_key=session_key or "")
    if screenshot_intent := classify_screenshot_intent(cleaned):
        return True, _exec("screenshot_intent", review_screenshot_intent, screenshot_intent, dry_run=dry_run, session_key=session_key)

    read_action = desktop_read_action(cleaned)
    if read_action:
        return True, _exec(read_action, default_registry.execute, read_action, dry_run=dry_run)

    if not blocks_dispatch(cleaned):
        stripped_cmd = re.sub(r"(?i)^friday[, ]+\s*", "", cleaned).strip().rstrip(".?!。").strip()
        # Multi-application open ("Open Safari and Visual Studio Code")
        m_multi_open = re.fullmatch(
            r"(?i)(?:please\s+|kindly\s+)?(?:open|launch|start)\s+([a-zA-Z0-9_.\s]+?)\s+and\s+([a-zA-Z0-9_.\s]+?)",
            stripped_cmd,
        )
        if m_multi_open:
            from friday.macos.apps_windows import APP_ALIASES

            apps = [m_multi_open.group(1).strip(), m_multi_open.group(2).strip()]
            if all(a.lower() in APP_ALIASES for a in apps):
                results = [_exec(f"launch_app:{a}", default_registry.execute, "launch_app", dry_run=dry_run, confirmed=confirmed, app_name=a) for a in apps]
                all_ok = all(r.success for r in results)
                errors = [r.error for r in results if not r.success and r.error]
                return True, ActionResult(
                    success=all_ok,
                    data={"applications": apps, "results": [r.data for r in results], "verified": all_ok},
                    error="; ".join(errors) if errors else None,
                    action_name="multi_launch_app",
                    dry_run=dry_run,
                )

        # Side-by-side split arrangement ("Put Safari on the left and VS Code on the right")
        m_split = re.fullmatch(
            r"(?i)(?:please\s+|kindly\s+)?(?:put|move|place|snap)\s+([a-zA-Z0-9_\s]+?)\s+(?:on|to)\s+(?:the\s+)?(left|right|top|bottom)(?:\s+half|\s+side)?\s+and\s+([a-zA-Z0-9_\s]+?)\s+(?:on|to)\s+(?:the\s+)?(left|right|top|bottom)(?:\s+half|\s+side)?",
            stripped_cmd,
        )
        if m_split:
            app1, pos1, app2, pos2 = m_split.group(1).strip(), f"{m_split.group(2).lower()}_half", m_split.group(3).strip(), f"{m_split.group(4).lower()}_half"
            r1 = _exec("position_window:app1", default_registry.execute, "position_window", dry_run=dry_run, confirmed=confirmed, position=pos1, app_name=app1)
            r2 = _exec("position_window:app2", default_registry.execute, "position_window", dry_run=dry_run, confirmed=confirmed, position=pos2, app_name=app2)
            all_ok = r1.success and r2.success
            errors = [r.error for r in (r1, r2) if not r.success and r.error]
            return True, ActionResult(
                success=all_ok,
                data={"arrangements": [{"app": app1, "position": pos1}, {"app": app2, "position": pos2}], "verified": all_ok},
                error="; ".join(errors) if errors else None,
                action_name="split_windows",
                dry_run=dry_run,
            )

    # Explicit window-bounds/resize intents must win over workflow matching.
    m_set_bounds = _SET_BOUNDS.fullmatch(cleaned)
    if m_set_bounds:
        return True, _exec(
            "set_window_bounds",
            default_registry.execute,
            "set_window_bounds",
            dry_run=dry_run,
            confirmed=confirmed,
            app_name=m_set_bounds.group(1).strip(),
            width=int(m_set_bounds.group(2)),
            height=int(m_set_bounds.group(3)),
            x=int(m_set_bounds.group(4)),
            y=int(m_set_bounds.group(5)),
        )
    m_resize = re.fullmatch(
        r"(?i)^(?:please\s+|kindly\s+)?resize\s+([a-zA-Z0-9_.\s-]+?)\s+to\s+(\d+)\s*x\s*(\d+)\s*(?:[?!.]*)$",
        cleaned,
    )
    if m_resize:
        return True, _exec(
            "set_window_bounds",
            default_registry.execute,
            "set_window_bounds",
            dry_run=dry_run,
            confirmed=confirmed,
            app_name=m_resize.group(1).strip(),
            width=int(m_resize.group(2)),
            height=int(m_resize.group(3)),
            x=0,
            y=0,
            keep_position=True,
        )

    # Incomplete window positioning intents must clarify rather than silently drop.
    m_move_no_position = re.fullmatch(
        r"(?i)^(?:please\s+|kindly\s+)?move\s+([a-zA-Z0-9_.\s-]+?)\s*(?:to\s+(?:the\s+)?(?:window|screen|display)\s*)?(?:[?!.]*)$",
        cleaned,
    )
    if m_move_no_position and not re.search(
        r"(?i)\b(?:left|right|top|bottom|center|maximi[sz]e|half|side)\b", cleaned
    ):
        return True, ActionResult(
            success=False,
            action_name="clarify",
            error=f"Which position should {m_move_no_position.group(1).strip()} be moved to? Choose left, right, top, bottom, center, or maximize.",
        )
    m_set_bounds_incomplete = _SET_BOUNDS_INCOMPLETE.fullmatch(cleaned)
    if m_set_bounds_incomplete and not re.search(r"\d+\s*x\s*\d+", cleaned):
        return True, ActionResult(
            success=False,
            action_name="clarify",
            error=f"Please specify the size and position for {m_set_bounds_incomplete.group(1).strip()}, e.g. 800x600 at 100,100.",
        )

    matched_workflow, workflow_result = route_workflow_intent(cleaned, dry_run=dry_run)
    if matched_workflow:
        return True, workflow_result
    if blocks_dispatch(cleaned):
        return False, None

    if (image_path := classify_sensitive_region_preview(cleaned)) is not None:
        if Path(image_path).suffix.casefold() != ".png":
            return True, ActionResult(
                success=False, action_name="clarify", error="Specify the exact authorized workspace PNG.",
            )
        return True, default_registry.execute(
            "preview_sensitive_image_regions", image_path=image_path, dry_run=dry_run,
        )

    document = _classify_document_request(cleaned)
    if document is not None:
        action, arguments = document
        if action == "clarify":
            return True, ActionResult(
                success=False, action_name="clarify",
                error="Please specify the exact authorized workspace file and any column to total.",
            )
        return True, default_registry.execute(action, dry_run=dry_run, **arguments)

    # Informational/how-to questions must never become desktop actions.
    if re.match(
        r"(?i)^(?:how\s+(?:do|can|should|does)|what(?:'s| is)\s+the\s+(?:best\s+)?way\s+to|what\s+are\s+the\s+steps\s+to|explain|describe|translate|what\s+does)\b",
        cleaned.strip(),
    ) and re.search(
        r"(?i)\b(?:calculator|vscode|visual\s+studio\s+code|finder|safari|terminal|window|app(?:lication)?|screen|display)\b",
        cleaned,
    ):
        return False, None

    match_text = cleaned.strip().rstrip(".?!।").strip()
    context_app = _context_app_name(last_action)
    deictic_patterns = [
        (r"(?:open|launch|start)\s+(?:that|the)\s+app(?:lication)?", "launch_app", {}),
        (r"(?:close|quit|exit)\s+(?:that|the)\s+app(?:lication)?", "quit_app_graceful", {"force": False}),
        (r"hide\s+(?:that|the)\s+app(?:lication)?", "hide_app", {}),
        (r"restore\s+(?:its|the\s+last|previous|this)\s+window", "restore_window", {}),
        (r"maximize\s+(?:that|the)\s+window", "position_window", {"position": "maximize"}),
        (r"minimize\s+(?:that|the)\s+window", "minimize_window", {}),
        (r"switch\s+to\s+(?:that|the)\s+app(?:lication)?", "switch_app", {}),
        (
            r"move\s+(?:it|the\s+window)\s+to\s+(?:the\s+)?(left|right|top|bottom|center)(?:\s+half|\s+side)?",
            "position_window",
            {},
        ),
    ]
    for pattern, action_name, extra in deictic_patterns:
        if re.fullmatch(pattern, match_text, re.IGNORECASE):
            if not context_app:
                return True, _clarify_context(action_name)
            kwargs: dict[str, Any] = {"app_name": context_app}
            kwargs.update(extra)
            if action_name == "position_window" and "position" not in kwargs:
                match = re.search(r"(left|right|top|bottom|center)(?:\s+half|\s+side)?", match_text, re.IGNORECASE)
                if match:
                    direction = match.group(1).lower()
                    kwargs["position"] = "center" if direction == "center" else f"{direction}_half"
            return True, default_registry.execute(
                name=action_name,
                dry_run=dry_run,
                confirmed=confirmed,
                **kwargs,
            )

    bare_ambiguous = re.sub(r"(?i)^friday[, ]+\s*", "", cleaned).strip().rstrip(".?!।").strip().casefold()
    if bare_ambiguous in {
        "open", "launch", "start", "close", "quit", "exit", "force quit",
        "switch to", "move window", "move the active window", "set volume", "set the volume",
        "set brightness", "resize window", "rename this document", "summarize this authorized pdf",
        "summarize this pdf", "show me the git status of this project",
    }:
        return True, ActionResult(
            success=False,
            action_name="clarify",
            error="Please specify the exact target application, window direction, setting value, or authorized path before I proceed.",
        )

    automation_request = re.sub(r"(?i)^friday[, ]+\s*", "", cleaned).rstrip(".?!।").strip()
    nlu_workspace = parse_workspace_command(cleaned)
    if nlu_workspace is not None:
        operation, arguments = nlu_workspace
        return True, _exec(
            f"workspace_{operation}", default_registry.execute, f"workspace_{operation}",
            dry_run=dry_run, confirmed=confirmed, **arguments,
        )
    for pattern, action, arguments in _AUTOMATION_PATTERNS:
        match = pattern.fullmatch(automation_request)
        if match:
            return True, _exec(
                action, default_registry.execute, action,
                dry_run=dry_run, confirmed=confirmed, **arguments(match, automation_request),
            )

    workspace = _workspace_intent(cleaned)
    if workspace:
        operation, arguments = workspace
        return True, _exec(
            f"workspace_{operation}", default_registry.execute, f"workspace_{operation}",
            dry_run=dry_run, confirmed=confirmed, **arguments,
        )

    settings = _settings_intent(cleaned)
    if settings:
        action, arguments = settings
        return True, _exec(
            action, default_registry.execute, action,
            dry_run=dry_run, confirmed=confirmed, **arguments,
        )

    # Milestone 8.5: Plugin framework intents (high precedence before generic app launch/quit)
    m_list_plugin = re.search(r"(?i)\b(?:list\s+plugins|show\s+(?:all\s+)?plugins|plugins\s+list|plugins\s+dikhao|kaun\s+se\s+plugins\s+hain)\b", cleaned)
    if m_list_plugin:
        _result = default_registry.execute(
            name="list_plugins",
            dry_run=dry_run,
            confirmed=confirmed,
        )
        if _result is not None and getattr(_result, "success", False):
            return True, _result


    m_enable_plugin = re.search(r"(?i)\b(?:enable\s+plugin|turn\s+on\s+plugin|activate\s+plugin)\s+([a-zA-Z0-9_\-]+)\b", cleaned) or \
                      re.search(r"(?i)\bplugin\s+([a-zA-Z0-9_\-]+)\s+(?:enable\s+karo|chalu\s+karo|activate\s+karo)\b", cleaned)
    if m_enable_plugin:
        _result = default_registry.execute(
            name="enable_plugin",
            dry_run=dry_run,
            confirmed=confirmed,
            plugin_id=m_enable_plugin.group(1).lower(),
        )
        if _result is not None and getattr(_result, "success", False):
            return True, _result


    m_disable_plugin = re.search(r"(?i)\b(?:disable\s+plugin|turn\s+off\s+plugin|deactivate\s+plugin)\s+([a-zA-Z0-9_\-]+)\b", cleaned) or \
                       re.search(r"(?i)\bplugin\s+([a-zA-Z0-9_\-]+)\s+(?:disable\s+karo|band\s+karo|deactivate\s+karo)\b", cleaned)
    if m_disable_plugin:
        _result = default_registry.execute(
            name="disable_plugin",
            dry_run=dry_run,
            confirmed=confirmed,
            plugin_id=m_disable_plugin.group(1).lower(),
        )
        if _result is not None and getattr(_result, "success", False):
            return True, _result


    m_plugin_info = re.search(r"(?i)\b(?:plugin\s+info|describe\s+plugin|inspect\s+plugin)\s+([a-zA-Z0-9_\-]+)\b", cleaned) or \
                    re.search(r"(?i)\bplugin\s+([a-zA-Z0-9_\-]+)\s+(?:info|details|kya\s+hai)\b", cleaned)
    if m_plugin_info:
        _result = default_registry.execute(
            name="plugin_info",
            dry_run=dry_run,
            confirmed=confirmed,
            plugin_id=m_plugin_info.group(1).lower(),
        )
        if _result is not None and getattr(_result, "success", False):
            return True, _result


    m_plugin_health = re.search(r"(?i)\b(?:plugin\s+health|check\s+plugin\s+health)\s+([a-zA-Z0-9_\-]+)\b", cleaned) or \
                      re.search(r"(?i)\bplugin\s+([a-zA-Z0-9_\-]+)\s+(?:health|status)\b", cleaned)
    if m_plugin_health:
        _result = default_registry.execute(
            name="plugin_health",
            dry_run=dry_run,
            confirmed=confirmed,
            plugin_id=m_plugin_health.group(1).lower(),
        )
        if _result is not None and getattr(_result, "success", False):
            return True, _result


    # Milestone 8.6: Hybrid Mode, Routing, Cache, and Provider Intents
    if re.search(r"(?i)\b(?:work\s+offline|switch\s+to\s+offline|go\s+offline|enable\s+offline\s+mode|internet\s+band\s+karo|offline\s+mode)\b", cleaned):
        _result = default_registry.execute(
            name="set_network_mode",
            dry_run=dry_run,
            confirmed=confirmed,
            mode="offline",
        )
        if _result is not None and getattr(_result, "success", False):
            return True, _result

    if re.search(r"(?i)\b(?:work\s+online|switch\s+to\s+online|go\s+online|enable\s+online\s+mode|internet\s+chalu\s+karo|online\s+mode)\b", cleaned):
        _result = default_registry.execute(
            name="set_network_mode",
            dry_run=dry_run,
            confirmed=confirmed,
            mode="online",
        )
        if _result is not None and getattr(_result, "success", False):
            return True, _result

    if re.search(r"(?i)\b(?:switch\s+to\s+hybrid|work\s+in\s+hybrid|hybrid\s+mode|return\s+to\s+automatic\s+hybrid\s+mode|automatic\s+hybrid\s+mode|switch\s+to\s+automatic\s+hybrid)\b", cleaned):
        _result = default_registry.execute(
            name="set_network_mode",
            dry_run=dry_run,
            confirmed=confirmed,
            mode="hybrid",
        )
        if _result is not None and getattr(_result, "success", False):
            return True, _result

    if re.search(r"(?i)\b(?:start\s+a\s+private\s+session|go\s+private|private\s+mode|incognito\s+mode|enter\s+private\s+mode)\b", cleaned):
        _result = default_registry.execute(
            name="set_network_mode",
            dry_run=dry_run,
            confirmed=confirmed,
            mode="private",
        )
        if _result is not None and getattr(_result, "success", False):
            return True, _result


    m_inspect_route = re.search(r"(?i)\b(?:why\s+did\s+you\s+choose\s+this|inspect\s+route|route\s+info|explain\s+route)\s+(.+)$", cleaned)
    if m_inspect_route:
        _result = default_registry.execute(
            name="inspect_route",
            dry_run=dry_run,
            confirmed=confirmed,
            query=m_inspect_route.group(1).strip(),
        )
        if _result is not None and getattr(_result, "success", False):
            return True, _result


    if re.search(r"(?i)\b(?:provider\s+availability|check\s+providers|circuit\s+status|network\s+providers)\b", cleaned):
        _result = default_registry.execute(
            name="provider_availability",
            dry_run=dry_run,
            confirmed=confirmed,
        )
        if _result is not None and getattr(_result, "success", False):
            return True, _result


    m_repair = re.fullmatch(
        r"(?i)(?:please\s+|kindly\s+)?repair\s+(?:my\s+)?(study|coding|dev|work)\s*(?:workspace|work\s*space|environment)[?!.]*",
        cleaned,
    )
    if m_repair:
        kind = m_repair.group(1).lower()
        suggestion = "prepare my coding environment" if kind in {"coding", "dev"} else "prepare my study workspace"
        return True, ActionResult(
            success=False,
            action_name="clarify",
            data={"suggested_command": suggestion},
            error=f"Did you mean '{suggestion}', or what specific repair did you want?",
        )

    if re.search(r"(?i)\b(?:inspect\s+cache|cache\s+status|show\s+cache|cache\s+dikhao)\b", cleaned):
        _result = default_registry.execute(
            name="inspect_cache",
            dry_run=dry_run,
            confirmed=confirmed,
        )
        if _result is not None and getattr(_result, "success", False):
            return True, _result


    if re.search(r"(?i)\b(?:clear\s+cache|empty\s+cache|flush\s+cache|cache\s+saaf\s+karo)\b", cleaned):
        _result = default_registry.execute(
            name="clear_cache",
            dry_run=dry_run,
            confirmed=confirmed,
        )
        if _result is not None and getattr(_result, "success", False):
            return True, _result


    unknown_app_seen = False
    unknown_app_name = None
    for pat, action_name, arg_extractor in ROUTING_PATTERNS:
        match = pat.search(match_text)
        if match:
            kwargs = arg_extractor(match, match_text)
            if "app_name" in kwargs and not _is_known_app(kwargs["app_name"]):
                unknown_app_seen = True
                unknown_app_name = kwargs["app_name"]
                continue
            result = default_registry.execute(
                name=action_name,
                dry_run=dry_run,
                confirmed=confirmed,
                **kwargs,
            )
            return True, result

    # Match known macOS app/window/system commands with trailing STT punctuation
    # without capturing unknown/nonexistent app names.
    stripped = cleaned.rstrip(".?!।").strip()
    if stripped != cleaned:
        from friday.macos.apps_windows import APP_ALIASES

        for pat, action_name, arg_extractor in ROUTING_PATTERNS:
            if action_name in {"launch_app", "quit_app", "switch_app", "is_app_running", "quit_app_graceful"}:
                match = pat.search(stripped)
                if match:
                    kwargs = arg_extractor(match, stripped)
                    if "app_name" in kwargs and not _is_known_app(kwargs["app_name"]):
                        unknown_app_seen = True
                        unknown_app_name = kwargs["app_name"]
                        continue
                    result = default_registry.execute(
                        name=action_name,
                        dry_run=dry_run,
                        confirmed=confirmed,
                        **kwargs,
                    )
                    return True, result

            elif action_name in {"position_window", "minimize_window", "restore_window", "get_active_app", "get_active_window"}:
                match = pat.search(stripped)
                if match:
                    kwargs = arg_extractor(match, stripped)
                    if "app_name" in kwargs and not _is_known_app(kwargs["app_name"]):
                        unknown_app_seen = True
                        unknown_app_name = kwargs["app_name"]
                        continue
                    result = default_registry.execute(
                        name=action_name,
                        dry_run=dry_run,
                        confirmed=confirmed,
                        **kwargs,
                    )
                    return True, result


    if unknown_app_seen:
        app_name = unknown_app_name or "that application"
        return True, ActionResult(
            success=False,
            action_name="clarify",
            error=f"I couldn't find an app named '{app_name}'. Which app did you mean?",
        )

    if re.search(r"\b(list|show)\s+(authorized\s+)?workspaces?\b", cleaned):
        _result = default_registry.execute(name="list_workspaces", dry_run=dry_run, confirmed=confirmed)
        if _result is not None and getattr(_result, "success", False):
            return True, _result


    m_auth_ws = re.match(r"^(?:authorize|allow)\s+(?:workspace|project)\s+(.+)$", cleaned, re.IGNORECASE)
    if m_auth_ws:
        ws_path = m_auth_ws.group(1).strip().strip("\"'")
        _result = default_registry.execute(
            name="authorize_workspace", dry_run=dry_run, confirmed=confirmed, path=ws_path
        )
        if _result is not None and getattr(_result, "success", False):
            return True, _result


    m_analyze_ws = re.match(r"^(?:analyze|inspect|summarize)\s+(?:workspace|project)\s+(.+)$", cleaned, re.IGNORECASE)
    if m_analyze_ws:
        ws_path = m_analyze_ws.group(1).strip().strip("\"'")
        _result = default_registry.execute(
            name="analyze_workspace", dry_run=dry_run, confirmed=confirmed, path=ws_path
        )
        if _result is not None and getattr(_result, "success", False):
            return True, _result


    return False, None


WORKFLOW_RESULT_ACTIONS = frozenset({"workflow_preview", "workflow_followup", "workflow_execute", "run_workflow"})


def workflow_language(text: str) -> str:
    if re.search(r"[\u0900-\u097f]", text):
        return "hi"
    return "hg" if re.search(r"(?i)\b(?:aur|pehle|phir|kholo|kar do|bana do)\b", text) else "en"


def format_workflow_result(action_result: ActionResult, *, language: str = "en", public: bool = False) -> str:
    """Explain reviewed steps without rendering executable data structures."""
    from friday.macos.apps_windows import WORKFLOW_APP_BUNDLES

    data = action_result.data if isinstance(action_result.data, dict) else {}
    labels = {
        "en": ("open {}", "set the output volume to {}", "create {} in your workspace",
               "read the output volume", "check the battery level"),
        "hi": ("{} खोलना", "आउटपुट वॉल्यूम {} पर सेट करना", "वर्कस्पेस में {} बनाना",
               "आउटपुट वॉल्यूम देखना", "बैटरी का स्तर देखना"),
        "hg": ("{} kholna", "output volume {} par set karna", "workspace mein {} banana",
               "output volume dekhna", "battery level check karna"),
    }[language]

    def describe(step):
        args = step["args"]
        action = step["action"]
        if action == "launch_app":
            return labels[0].format(WORKFLOW_APP_BUNDLES.get(args.get("bundle_id"), "the selected app"))
        if action == "switch_app":
            target_app = args.get("app_name", "the selected app")
            if language == "hi":
                return f"{target_app} पर स्विच करना"
            if language == "hg":
                return f"{target_app} par switch karna"
            return f"switch to {target_app}"
        if action == "set_volume":
            level = args.get("level")
            reference = {"en": "the earlier reading", "hi": "पहले मिली रीडिंग", "hg": "pehle wali reading"}[language]
            percent = {"en": "%", "hi": " प्रतिशत", "hg": " percent"}[language]
            return labels[1].format(f"{level}{percent}" if type(level) is int else reference)
        if action == "workspace_mkdir":
            generic = {"en": "a new folder", "hi": "एक नया फ़ोल्डर", "hg": "ek naya folder"}[language]
            return labels[2].format(generic if public else str(args.get("path", generic)))
        if action == "position_window":
            target_app = args.get("app_name", "the active window")
            pos = str(args.get("position", "position")).replace("_", " ")
            return f"position {target_app} to {pos}"
        if action == "set_appearance":
            return f"switch to {'dark' if args.get('dark_mode') else 'light'} appearance"
        if action == "get_hardware_metrics":
            return "check system usage"
        if action == "workspace_organize_preview":
            return "preview workspace organization"
        if action == "generate_health_report":
            return "generate a system health report"
        if action == "get_volume":
            return labels[3]
        if action == "get_battery":
            return labels[4]
        return "run the requested step"

    if data.get("status") == "PENDING":
        joiner = {"en": ", then ", "hi": ", फिर ", "hg": ", phir "}[language]
        steps = joiner.join(describe(step) for step in data["steps"])
        if language == "hi":
            return ("सिमुलेशन: " if data["simulated"] else "") + f"योजना है {steps}। क्या मैं आगे बढ़ूँ?"
        if language == "hg":
            return ("Simulation mein " if data["simulated"] else "") + f"Plan hai {steps}. Kya main aage badhun?"
        return ("Simulation only. " if data["simulated"] else "") + f"I’ll {steps}. Shall I proceed?"
    if "step_results" in data:
        results = data["step_results"]
        descriptions = {step["id"]: describe(step) for step in data.get("steps", [])}
        status_labels = {
            "en": {"verified": "Verified", "simulated": "Simulated", "failed": "Failed",
                   "unverified": "Couldn’t verify", "skipped": "Skipped", "cancelled": "Cancelled"},
            "hi": {"verified": "सत्यापित", "simulated": "सिमुलेशन", "failed": "असफल",
                   "unverified": "सत्यापित नहीं हुआ", "skipped": "छोड़ा", "cancelled": "रद्द"},
            "hg": {"verified": "Verify hua", "simulated": "Simulated", "failed": "Asafal",
                   "unverified": "Verify nahi hua", "skipped": "Chhod diya", "cancelled": "Cancel hua"},
        }[language]
        lines = []
        for name, result in results.items():
            line = f"{status_labels.get(result['status'], result['status'])}: {descriptions.get(name, 'workflow step')}"
            if not public and type(result.get("value")) is int:
                line += f" ({result['value']}%)"
            lines.append(line + ".")
        intro = {
            "en": "The simulation is complete. " if data.get("simulated") else "",
            "hi": "सिमुलेशन पूरा हुआ। " if data.get("simulated") else "",
            "hg": "Simulation poora hua. " if data.get("simulated") else "",
        }[language] if data["status"] == "COMPLETED" else ""
        return intro + " ".join(lines)
    if data.get("status") == "CANCELLED":
        return {"en": "I’ve cancelled the plan. No actions were performed.",
                "hi": "मैंने योजना रद्द कर दी। कोई कार्रवाई नहीं हुई।",
                "hg": "Plan cancel kar diya. Koi action nahi hua."}[language]
    error = action_result.error or "I couldn’t verify this plan."
    if public:
        return {"en": "I couldn’t run the workflow.", "hi": "मैं योजना चला नहीं सकी।",
                "hg": "Main workflow nahi chala saki."}[language]
    if "expired" in error:
        return "That review has expired or already been used. Please review a fresh plan."
    return error


def format_action_result(action_result: ActionResult) -> str:
    """Format an ActionResult for conversational display."""
    if action_result.success and not action_result.dry_run and action_result.action_name in {
        "capture_screen", "capture_screenshot", "extract_text", "ocr_image", "launch_app",
    }:
        from friday.cognition.verification import OperationState, operation_receipt

        receipt = operation_receipt(action_result)
        details = action_result.data if isinstance(action_result.data, dict) else {}
        if receipt.operation == OperationState.ATTEMPTED:
            return "I requested the app launch but can’t confirm it opened."
        if action_result.action_name == "launch_app" and receipt.operation != OperationState.VERIFIED:
            application = details.get("application") or "the application"
            status = details.get("status")
            if status == "permission_denied":
                return f"I couldn’t verify whether {application} opened because native automation permission was denied."
            if status == "enumeration_failed":
                return f"I couldn’t verify whether {application} opened because native process inspection failed."
            return f"I requested {application} to open, but couldn’t confirm that it was running."
        if receipt.operation == OperationState.PLANNED:
            if not (action_result.action_name in ("capture_screen", "capture_screenshot")
                    and (details.get("simulated") or details.get("status") == "dry_run")):
                return "Preview only. I can’t confirm completion."
        elif receipt.operation != OperationState.VERIFIED:
            if details.get("status") == "no_text" and action_result.action_name in ("extract_text", "ocr_image"):
                return "I couldn’t find any text in the image."
            return "I couldn’t verify that operation."
    if action_result.action_name in WORKFLOW_RESULT_ACTIONS:
        return format_workflow_result(action_result)

    from friday.macos.registry import LOCAL_CONTEXT_ACTIONS

    if action_result.action_name in LOCAL_CONTEXT_ACTIONS:
        from friday.macos.desktop_context import CONTEXT_ERRORS, format_desktop_observation

        if isinstance(action_result.data, dict):
            status = action_result.data.get("status")
            if isinstance(status, str) and status in CONTEXT_ERRORS:
                return CONTEXT_ERRORS[status]
            if action_result.success and status == "success":
                return format_desktop_observation(action_result.data)
        if not action_result.success:
            return CONTEXT_ERRORS["provider_failure"]

    if action_result.action_name == "get_ocr_engine_status" and isinstance(action_result.data, dict):
        if "primary_engine" not in action_result.data:
            return "Production OCR language: English (en-US)."
        engine = action_result.data["primary_engine"]
        return f"Local English OCR is ready via {engine}." if engine != "none" else "Local English OCR is unavailable."

    if action_result.action_name in {"extract_text", "ocr_image"} and not action_result.success:
        return action_result.error or "The local OCR request could not be completed."

    if action_result.action_name == "capture_screen" and not action_result.success:
        if action_result.requires_confirmation:
            return action_result.confirmation_prompt
        details = action_result.data if isinstance(action_result.data, dict) else {}
        return " ".join(part for part in (action_result.error, details.get("guidance")) if part)

    if not action_result.success:
        if action_result.action_name == "clarify":
            return action_result.error or "Could you clarify which target you mean?"
        if action_result.action_name in {"summarize_document", "inspect_document", "ask_document", "extract_document_tables", "compare_documents"}:
            return action_result.error or "I couldn’t process that authorized workspace document."
        if action_result.action_name in DESKTOP_READ_SPEECH:
            return action_result.error or "That system reading is unavailable."
        if (action_result.action_name.startswith("workspace_") and action_result.action_name != "workspace_apply"
                and not action_result.requires_confirmation):
            return action_result.error or "I couldn’t verify that workspace operation."
        if action_result.requires_confirmation:
            return f"⚠️ {action_result.confirmation_prompt} Re-run or confirm with 'yes'."
        if action_result.action_name == "workspace_apply" and isinstance(action_result.data, dict):
            completed = action_result.data.get("completed", [])
            return f"{action_result.error} Verified copies completed: {len(completed)}."
        return f"Error executing macOS action '{action_result.action_name}': {action_result.error}"

    if action_result.dry_run:
        return f"{action_result.data}"

    act = action_result.action_name
    data = action_result.data

    if act.startswith("workspace_") and isinstance(data, dict):
        if "content" in data:
            return data["content"]
        if "entries" in data:
            listing = "\n".join(entry["path"] for entry in data["entries"]) or "No matching entries."
            return listing + ("\nResults limited." if data["limited"] else "")
        if act == "workspace_mkdir":
            return f"I created the folder {data['target']} in your workspace."
        if act == "workspace_write":
            return f"I created {data['target']} in your workspace."
        if act == "workspace_append":
            return f"I appended content to {data['target']}."
        if act == "workspace_update":
            return f"I updated {data['target']}."
        if act in {"workspace_copy", "workspace_move"}:
            verb = "copied" if act == "workspace_copy" else "moved"
            return f"I {verb} {data['target']} to {data['destination']}."
        if act == "workspace_metadata":
            return f"{data['target']} is {data['size_bytes']} bytes."
        if act == "workspace_plan":
            return "Copy plan: " + "; ".join(f"{source} to {target}" for source, target in data["preview"]) + "."
        if act == "workspace_apply":
            return f"I verified {len(data.get('completed', []))} completed copies."
        if act == "workspace_duplicates":
            groups = data.get("duplicate_groups", [])
            return f"Found {len(groups)} duplicate file group(s)." if groups else "No duplicate files found in the workspace."
        if act == "workspace_recent":
            entries = data.get("entries", [])
            return "\n".join(f"{e['path']} ({e['modified_iso']})" for e in entries) or "No recently modified files found."
        if act in {"workspace_organize_preview", "workspace_organize"}:
            if "plan" in data:
                return f"Organization preview: {len(data['plan'])} file(s) would be grouped by extension."
            return f"Organized {data.get('count', 0)} file(s) by extension."
        return "The workspace operation completed."

    if act == "is_app_running" and isinstance(data, dict):
        if data.get("verified") is not True:
            if data.get("status") in {"permission_denied"}:
                return f"Running state for {data.get('application', 'the application')} is unavailable because native inspection permission was denied."
            return f"Running state for {data.get('application', 'the application')} is unavailable; no verified not-running result was obtained."
        state = "currently running" if data.get("running") is True else "not running"
        return f"{data.get('application', 'The application')} is {state}."

    if act == "get_active_app" and isinstance(data, dict):
        return f"You are currently using {data.get('active_application', 'an unknown application')}."

    if act == "get_active_window" and isinstance(data, dict):
        title = data.get("window_title") or "untitled window"
        return f"Active window: {data.get('application', 'Unknown')} — {title}."

    if act == "multi_launch_app" and isinstance(data, dict):
        return f"Opened {', '.join(data.get('applications', []))}."

    if act == "split_windows" and isinstance(data, dict):
        parts = [f"{a['app']} ({a['position'].replace('_', ' ')})" for a in data.get("arrangements", [])]
        return "Arranged " + " and ".join(parts) + "."

    if act == "get_battery" and isinstance(data, dict):
        pct = data.get("percentage")
        if type(pct) is not int or not 0 <= pct <= 100:
            return "The Mac’s battery level is unavailable."
        chg = "Charging" if data.get("is_charging") else "Discharging"
        return f"Battery status: {pct}% ({chg})."

    if act == "get_volume" and isinstance(data, dict):
        vol = data.get("volume")
        if type(vol) is not int or not 0 <= vol <= 100:
            return "The Mac’s output volume is unavailable."
        if "muted" not in data:
            return f"Current output volume is {vol}%."
        return f"Current output volume is {vol}% (muted: {data.get('muted')})."

    if act in ("set_volume", "adjust_volume", "restore_volume") and isinstance(data, dict):
        vol = data.get("volume")
        return f"Volume set to {vol}%."

    if act == "list_apps" and isinstance(data, list):
        return f"Running visible applications: {', '.join(data)}."

    if act == "get_appearance" and isinstance(data, dict):
        configured = data.get("configured_appearance", data.get("appearance", "Unavailable"))
        effective = data.get("effective_appearance")
        effective = effective if effective in {"Light", "Dark"} else "unavailable"
        return f"macOS appearance is configured as {configured}; the current effective theme is {effective}."

    if act == "get_system_health" and isinstance(data, dict):
        from friday.macos.system_settings import format_system_health_summary

        return data.get("summary") or format_system_health_summary(data)

    if act == "automatic_appearance" and isinstance(data, dict):
        if data.get("status") != "success":
            return f"Automatic appearance could not be verified: {data.get('error', 'state unavailable')}."
        effective = data.get("effective_appearance", "unavailable")
        return f"Automatic appearance is enabled; the current effective theme is {effective}."

    if act == "get_storage" and isinstance(data, dict):
        free = data.get("free_gb")
        total = data.get("total_gb")
        pct = data.get("used_percent")
        return f"Disk storage: {free} GB free of {total} GB ({pct}% used)."

    if act == "launch_app" and isinstance(data, dict):
        if data.get("error"):
            return f"Failed to launch: {data['error']}"
        if data.get("verified") is not True:
            return f"Launch requested for '{data.get('application', 'the application')}', but the running state could not be verified."
        return f"Application '{data.get('application')}' launched successfully."

    if act == "browser_navigate" and isinstance(data, dict):
        if data.get("error"):
            return f"Failed to navigate: {data['error']}"
        title = data.get("title", "the page")
        url = data.get("url", "")
        return f"Opened {title} ({url})."

    if act == "quit_app_graceful" and isinstance(data, dict):
        if data.get("error"):
            return f"Failed to quit: {data['error']}"
        application = data.get("application", "The application")
        if data.get("verified") is not True:
            return f"I couldn’t verify that {application} closed."
        if data.get("status") == "quit":
            return f"{application} closed successfully."
        if data.get("status") == "not_running":
            return f"{application} was already closed."
        return f"I couldn’t verify that {application} closed."

    if act == "quit_app" and isinstance(data, dict):
        if data.get("error"):
            return f"Failed to quit: {data['error']}"
        if data.get("verified") is not True:
            return f"I couldn’t verify that {data.get('application', 'the application')} closed."
        status = "Force-quit" if data.get("status") == "force_quit" else "Closed"
        return f"{status} application '{data.get('application')}'."

    if act == "switch_app" and isinstance(data, dict):
        if "error" in data:
            return f"Failed to switch: {data['error']}"
        if data.get("verified") is not True:
            return f"Switch requested, but foreground state for '{data.get('application', 'the application')}' could not be verified."
        return f"Switched to '{data.get('application')}'."

    if act == "hide_app" and isinstance(data, dict):
        if "error" in data:
            return f"Failed to hide: {data['error']}"
        if data.get("verified") is not True:
            return f"Hide requested, but hidden state for '{data.get('application', 'the application')}' could not be verified."
        return f"Application '{data.get('application')}' hidden."

    if act == "get_active_app" and isinstance(data, dict):
        if "error" in data:
            return f"Active application check: {data['error']}"
        return f"Active application is '{data.get('active_application')}'."

    if act in ("minimize_window", "restore_window", "fullscreen_window") and isinstance(data, dict):
        if "error" in data:
            return f"Window action error: {data['error']}"
        if data.get("verified") is not True:
            return f"Window action '{data.get('status', 'requested')}' could not be verified."
        return f"Window operation '{data.get('status')}' applied to {data.get('target', 'active app')}."

    if act == "position_window" and isinstance(data, dict):
        if "error" in data:
            return f"Window position error: {data['error']}"
        position = data.get("position")
        if position is None:
            status = data.get("status")
            if status in {"no_windows", "not_running"}:
                return f"No windows available for {data.get('application', 'the application')}."
            if status == "clarify":
                return f"Multiple windows available for {data.get('application', 'the application')}; specify a window id."
            if status == "not_found":
                return f"Window not found for {data.get('application', 'the application')}."
            if status == "unsupported":
                return f"Window positioning is unsupported for {data.get('application', 'the application')}."
            if status == "measurement_unavailable":
                return f"Window position could not be verified for {data.get('application', 'the application')}."
            return f"Window positioning for {data.get('application', 'the application')} returned status '{status}' without a position."
        return f"Window positioned to '{position}'."

    if act == "set_window_bounds" and isinstance(data, dict):
        if "error" in data:
            return f"Window bounds error: {data['error']}"
        bounds = data.get("bounds") or {}
        if not bounds:
            status = data.get("status")
            if status in {"no_windows", "not_running"}:
                return f"No windows available for {data.get('application', 'the application')}."
            if status == "clarify":
                return f"Multiple windows available for {data.get('application', 'the application')}; specify a window id."
            if status == "not_found":
                return f"Window not found for {data.get('application', 'the application')}."
            if status == "unsupported":
                return f"Window bounds are unsupported for {data.get('application', 'the application')}."
            if status == "measurement_unavailable":
                return f"Window bounds could not be verified for {data.get('application', 'the application')}."
            return f"Window bounds for {data.get('application', 'the application')} returned status '{status}' without bounds."
        return f"Window positioned to custom bounds: {bounds.get('width')}x{bounds.get('height')} at ({bounds.get('x')}, {bounds.get('y')})."

    if act == "zoom_window" and isinstance(data, dict):
        if "error" in data:
            return f"Window zoom error: {data['error']}"
        return f"Window zoomed (native maximize) on {data.get('target', 'active app')}."

    if act == "list_windows" and isinstance(data, dict):
        if "error" in data:
            return f"Window listing error: {data['error']}"
        windows = data.get("windows", [])
        if not windows:
            return f"No windows found for {data.get('application', 'active app')}."
        lines = [f"  • {w['title']} [{w['size']['width']}x{w['size']['height']} at ({w['position']['x']},{w['position']['y']})]{' (minimized)' if w.get('minimized') else ''}" for w in windows]
        return f"Windows for {data.get('application', 'active app')} ({len(windows)}):\n" + "\n".join(lines)

    if act == "focus_window" and isinstance(data, dict):
        if "error" in data:
            return f"Window focus error: {data['error']}"
        return f"Focused window '{data.get('window')}' in {data.get('application', 'active app')}."

    if act == "unhide_app" and isinstance(data, dict):
        if "error" in data:
            return f"Unhide error: {data['error']}"
        app = data.get("application", "all hidden applications")
        return f"Application '{app}' unhidden."

    if act == "capture_photo" and isinstance(data, dict):
        if "error" in data:
            return f"Camera capture error: {data['error']}"
        return f"Photo captured successfully: {data.get('file_path')} (Saved in friday_workspace/camera/)."

    if act in ("capture_screenshot", "capture_screen") and isinstance(data, dict):
        if "error" in data:
            return f"Screenshot error: {data['error']}"
        if data.get("status") == "dry_run":
            return f"{data.get('message', '[DRY-RUN] Preview completed.')}"
        if data.get("simulated"):
            return f"Synthetic screenshot fixture saved to {data.get('file_path')}. No screen was captured."
        return f"I saved one screenshot to your workspace screenshots folder: {data.get('filename')}."

    if act == "check_screen_recording_permission" and isinstance(data, dict):
        if data.get("granted"):
            return f"Screen Recording Permission: Active ({data.get('message')})"
        return " ".join(part for part in (data.get("error"), data.get("guidance")) if part)

    if act == "discover_displays" and isinstance(data, list):
        lines = [f"• Display {d['index']}: {d['name']} ({d['resolution']}){' [Main]' if d.get('is_main') else ''}" for d in data]
        return f"Connected Displays ({len(data)}):\n" + "\n".join(lines)

    if act == "cancel_capture" and isinstance(data, dict):
        return f"Capture Cancel: {data.get('message')}"

    if act == "get_window_geometry" and isinstance(data, dict):
        return f"Frontmost Window: {data.get('app_name')} - '{data.get('window_title')}' [{data.get('width')}x{data.get('height')} at ({data.get('x')}, {data.get('y')})]"

    if act == "run_script_template" and isinstance(data, dict):
        if data.get("template") == "get_output_volume":
            return f"Current output volume is {data['volume']}% (muted: {data['muted']})."
        return str(data["output"])

    if act == "list_script_templates" and isinstance(data, list):
        return "AppleScript templates:\n" + "\n".join(
            f"• {item['name']} {'(available)' if item['enabled'] else '(unavailable)'}"
            for item in data
        )

    if act == "list_shortcuts" and isinstance(data, list):
        if not data:
            return "No shortcuts are available in this list."
        return "Installed shortcuts (execution unavailable):\n" + "\n".join(item["name"] for item in data)

    # ── Milestone 6.4 Formatters ─────────────────────────────────────────────
    if act in ("set_mute", "toggle_mute", "restore_mute") and isinstance(data, dict):
        if "error" in data:
            return f"Audio mute error: {data['error']}"
        state = "Muted" if data.get("muted") else "Unmuted"
        return f"Audio output is now {state}."

    if act == "get_audio_devices" and isinstance(data, dict):
        devs = data.get("devices", [])
        lines = [f"• {d['name']} ({d['type']}){' [Default]' if d.get('default_output') or d.get('default_input') else ''}" for d in devs]
        return f"Audio Devices ({len(devs)} found):\n" + "\n".join(lines)

    if act == "set_audio_device" and isinstance(data, dict):
        if "error" in data:
            return f"Audio device error: {data['error']}"
        if data.get("status") == "unsupported":
            return data.get("message", "Switching device unsupported.")
        return f"Switched audio {data.get('type')} to '{data.get('device')}'."

    if act in ("get_brightness", "set_brightness", "adjust_brightness") and isinstance(data, dict):
        if "error" in data:
            return f"Brightness error: {data['error']}"
        if data.get("status") == "unsupported":
            return f"Brightness notice: {data.get('message')}"
        if act == "get_brightness":
            level = data.get("brightness")
            return f"Display brightness is {level}%." if type(level) is int and 0 <= level <= 100 else "Display brightness is unavailable."
        return f"Display brightness is set to {data.get('brightness')}%."

    if act in ("set_appearance", "toggle_appearance", "restore_appearance") and isinstance(data, dict):
        if "error" in data:
            return f"Appearance error: {data['error']}"
        return f"macOS system appearance set to {data.get('appearance')} Mode."

    if act in ("get_focus_mode", "toggle_focus_mode") and isinstance(data, dict):
        return f"Focus mode: {data.get('message', data.get('focus_mode', 'Normal'))}."

    if act == "get_thermal" and isinstance(data, dict):
        throttled = " (Throttling active)" if data.get("throttling") else ""
        return f"Thermal state: {data.get('thermal_state')}{throttled}. {data.get('details')}"

    if act == "get_hardware_metrics" and isinstance(data, dict):
        lines = []
        if data.get("macos_version"):
            lines.append(f"macOS {data['macos_version']}")
        if data.get("uptime_seconds") is not None:
            lines.append(f"Uptime: {data['uptime_seconds']} seconds")
        if data.get("processor"):
            lines.append(f"Processor: {data['processor']}.")
        elif data.get("architecture"):
            lines.append(f"Processor model unavailable. Host architecture: {data['architecture']}.")
        if data.get("cpu_percent") is not None:
            lines.append(f"CPU usage: {data['cpu_percent']}%.")
        if data.get("ram_available_gb") is not None:
            lines.append(f"Available RAM: {data.get('ram_available_gb')} GB of {data.get('ram_total_gb')} GB.")
        if data.get("disk_free_gb") is not None:
            lines.append(f"Disk: {data['disk_free_gb']} GB free ({data.get('disk_percent')}% used).")
        return "\n".join(lines) or "Hardware metrics are unavailable."

    if act == "get_hardware_metrics" and isinstance(data, dict) and data.get("resource"):
        res = data["resource"]
        if res == "available_ram" and data.get("ram_available_gb") is not None:
            return f"Available RAM: {data['ram_available_gb']} GB of {data.get('ram_total_gb')} GB."
        if res == "ram_total" and data.get("ram_total_gb") is not None:
            return f"Total installed RAM: {data['ram_total_gb']} GB."
        if res == "memory_usage" and data.get("ram_available_gb") is not None:
            used = round((data.get("ram_total_gb", 0) - data["ram_available_gb"]), 2)
            return (f"Current memory usage: {used} GB used of {data.get('ram_total_gb')} GB "
                    f"({data['ram_available_gb']} GB available).")
        if res == "processor":
            return f"Processor: {data.get('processor') or data.get('architecture', 'unknown')}."
        if res == "cpu" and data.get("cpu_percent") is not None:
            return f"CPU usage: {data['cpu_percent']}%."
        if res == "disk" and data.get("disk_free_gb") is not None:
            return f"Disk: {data['disk_free_gb']} GB free ({data.get('disk_percent')}% used)."

    if act == "get_wifi" and isinstance(data, dict):
        return f"Wi-Fi is {data.get('power')} (Connected SSID: {data.get('ssid', 'N/A')})."

    if act == "get_bluetooth" and isinstance(data, dict):
        return f"Bluetooth power is {data.get('power')}."

    if act in ("set_wifi_power", "set_bluetooth_power") and isinstance(data, dict):
        if "error" in data:
            return f"Connectivity error: {data['error']}"
        status_prefix = "[Simulated] " if data.get("status") == "simulated" else ""
        pwr = data.get("wifi_power") or data.get("bluetooth_power")
        target = "Wi-Fi" if "wifi_power" in data else "Bluetooth"
        return f"{status_prefix}{target} power set to {pwr}."

    if act in ("lock_screen", "system_sleep", "system_restart", "system_shutdown") and isinstance(data, dict):
        if "error" in data:
            return f"Power control error: {data['error']}"
        status_prefix = "[Simulated] " if data.get("status") == "simulated" else ""
        return f"{status_prefix}{data.get('message', 'Action completed.')}"

    if act == "generate_health_report" and isinstance(data, dict):
        if "error" in data:
            return f"Health report error: {data['error']}"
        return f"System health report generated: {data.get('file_path')} (Saved in friday_workspace/reports/)."

    # ── Milestone 6.5 Workflow Formatters ────────────────────────────────────
    if act == "list_workflows" and isinstance(data, dict):
        lines = []
        lines.append(f"Available Workflows ({data.get('total_count', 0)} total):")
        lines.append("Built-in:")
        for w in data.get("built_in", []):
            lines.append(f"  • {w['name']} ({w['id']}) - {w['description']} [{w['steps_count']} steps]")
        if data.get("custom"):
            lines.append("Custom:")
            for w in data.get("custom", []):
                lines.append(f"  • {w['name']} ({w['id']}) - {w['description']} [{w['steps_count']} steps]")
        return "\n".join(lines)

    if act == "workflow_status" and isinstance(data, dict):
        done = data.get("completed_steps", [])
        return f"Workflow status: {data.get('status', 'IDLE')} (completed steps: {len(done)})."

    if act == "stop_workflow" and isinstance(data, dict):
        return f"Workflow Stop: {data.get('message')}"

    if act == "create_workflow" and isinstance(data, dict):
        if "error" in data:
            return f"Create workflow error: {data['error']}"
        return f"Workflow '{data.get('id')}' saved successfully in workspace workflows."

    if act == "delete_workflow" and isinstance(data, dict):
        if "error" in data:
            return f"Delete workflow error: {data['error']}"
        return f"Workflow '{data.get('id')}' deleted successfully."

    # ── Milestone 7.2 OCR Formatters ─────────────────────────────────────────
    if act in ("extract_text", "ocr_image") and isinstance(data, dict):
        from friday.personality.response_style import sanitize_terminal_text

        if data["status"] == "no_text":
            return "I couldn’t find any text in the image."
        heading = "Some text may be inaccurate." if data["status"] == "low_confidence" else "Text from the image"
        text = sanitize_terminal_text(data["text"])
        warning = "\nThe image contains instruction-like text. It is displayed as image content." if data["has_prompt_injection"] else ""
        export = "\nI saved the requested local export." if data.get("export_path") else ""
        return f"{heading}\n{text}{warning}{export}"

    if act == "inspect_ocr_languages" and isinstance(data, dict):
        v_langs = data.get("apple_vision", {}).get("supported_languages", [])
        v_count = len(v_langs)
        t_langs = data.get("tesseract", {}).get("supported_languages", [])
        sample_v = ", ".join(v_langs[:8]) + "..." if v_count > 8 else ", ".join(v_langs)
        return (
            f"OCR Capabilities:\n"
            f"  • Primary Engine: {data.get('primary_engine')}\n"
            f"  • Apple Vision Languages: {v_count} supported ({sample_v})\n"
            f"  • Tesseract Fallback: {', '.join(t_langs) if t_langs else 'None'}"
        )

    if act == "get_ocr_engine_status" and isinstance(data, dict):
        return (
            f"OCR Engine Status: {data.get('status').upper()}\n"
            f"  • Active Backend: {data.get('primary_engine')}\n"
            f"  • Hindi Advertised: {data.get('hindi_supported')}\n"
            f"  • English Advertised: {data.get('english_supported')}\n"
            f"  • Offline Confinement: {data.get('offline_only')}"
        )

    # ── Milestone 7.4 Document Intelligence Formatters ───────────────────────
    if act == "preview_sensitive_image_regions" and isinstance(data, dict):
        regions = data["regions"]
        if not regions:
            return "OCR found no candidate sensitive regions. Sensitive content may still be present."
        coordinates = "\n".join(
            f"{index}. x={box['x']:.3f}, y={box['y']:.3f}, width={box['width']:.3f}, height={box['height']:.3f}"
            for index, box in enumerate(regions, 1)
        )
        warning = " OCR confidence or geometry is incomplete." if data["uncertain"] else ""
        return f"Proposed OCR regions (normalized, bottom-left origin).{warning} Review every region.\n{coordinates}"

    if act == "redact_text" and isinstance(data, dict):
        from friday.personality.response_style import sanitize_terminal_text

        return sanitize_terminal_text(data.get("redacted_text", ""))

    if act == "inspect_document" and isinstance(data, dict):
        if data.get("error"):
            return f"Document error: {data['error']}"
        tbl_cnt = len(data.get("tables") or [])
        inj_str = "\n⚠️ Prompt Injection Alert: Neutralized suspicious instructions in document text." if data.get("has_prompt_injection") else ""
        return (
            f"Document Analysis: **{data.get('file_name')}** ({data.get('file_type')})\n"
            f"  • Pages: {data.get('page_count')} page(s)\n"
            f"  • Tables Detected: {tbl_cnt}\n"
            f"  • Extracted Text Sample:\n\"{data.get('full_text', '')[:300].strip()}...\"{inj_str}"
        )

    if act == "summarize_document" and isinstance(data, dict):
        return f"Summary for {data.get('file_path')}:\n{data.get('summary')}"

    if act == "ask_document" and isinstance(data, dict):
        return f"Q: {data.get('question')}\nA: {data.get('answer')}"

    if act == "extract_document_tables" and isinstance(data, dict):
        from friday.personality.response_style import sanitize_terminal_text

        excerpts = []
        for page in (data.get("pages") or [])[:5]:
            if rows := page.get("tables"):
                excerpts.append(f"[Page {page['page_number']}]")
                excerpts.extend(" | ".join(cell[:120] for cell in row[:12]) for row in rows[:20])
        return sanitize_terminal_text("\n".join(excerpts)) if excerpts else "No table structure was extracted."

    if act == "calculate_document_table_total" and isinstance(data, dict):
        source = data["source"]
        unit = f" {data['currency']}" if data["currency"] else ""
        return (
            f"Total {data['total']}{unit} [Page {source['page']}, rows "
            f"{source['first_row']}–{source['last_row']}, column {source['column']}]."
        )

    if act == "compare_documents" and isinstance(data, dict):
        return (
            f"Matching lines {data['shared_lines']}. "
            f"Lines only in the first document {data['only_in_a']}. "
            f"Lines only in the second document {data['only_in_b']}."
            + (
                f" Changed cells {data['changed_cell_count']}."
                if data.get("cell_alignment_verified")
                else ""
            )
        )

    # ── Milestone 8.6 Hybrid Intelligence Formatters ─────────────────────────
    if act == "get_weather" and isinstance(data, dict):
        return (
            f"{data.get('city')}: {data.get('temperature_celsius')}°C, "
            f"{data.get('condition')}, wind {data.get('windspeed_kmh')} km/h."
        )

    if act == "get_exchange_rate" and isinstance(data, dict):
        return (
            f"1 {data.get('base_currency')} = {data.get('rate')} "
            f"{data.get('target_currency')} ({data.get('date')})."
        )

    if act in {"web_search", "get_news", "find_papers"} and isinstance(data, dict):
        entries = data.get("results") or data.get("articles") or data.get("papers") or []
        return "\n".join(
            f"- {entry.get('title', 'Untitled')}: {entry.get('url') or entry.get('doi_or_url') or ''}"
            for entry in entries
        ) or "No results were returned."

    if act == "set_network_mode" and isinstance(data, dict):
        mode = data.get("mode", "").upper()
        net = "Allowed" if data.get("external_network_allowed") else "Blocked"
        return f"Friday operating mode switched to **{mode}** (External Network: {net})."

    if act == "inspect_route" and isinstance(data, dict):
        return (
            f"Routing Analysis for: *'{data.get('query')}'*\n"
            f"  • Intent: {data.get('intent')}\n"
            f"  • Primary Capability: {data.get('primary_capability')}\n"
            f"  • Target Handler: {data.get('target_handler')}\n"
            f"  • Operating Mode: {data.get('mode')}\n"
            f"  • Requires Network: {data.get('requires_network')}\n"
            f"  • Authorized: {data.get('authorized')} ({data.get('authorization_reason')})\n"
            f"  • Decision Latency: {data.get('latency_ms')} ms\n"
            f"  • Plan Steps: {len(data.get('plan_steps', []))}"
        )

    if act == "preview_capability" and isinstance(data, dict):
        return (
            f"Capability Preview for: *'{data.get('query')}'*\n"
            f"  • Capability: {data.get('primary_capability')}\n"
            f"  • Mode: {data.get('mode')}\n"
            f"  • Authorized: {data.get('authorized')} ({data.get('authorization_reason')})\n"
            f"  • Fallback Available: {data.get('fallback_available')}"
        )

    if act == "provider_availability" and isinstance(data, dict):
        circuits = data.get("circuits", {})
        c_lines = [f"  • {name}: state={info['state']}, failures={info['consecutive_failures']}" for name, info in circuits.items()]
        c_str = "\n".join(c_lines) if c_lines else "  • No circuits tripped"
        return (
            f"Provider & Network Availability:\n"
            f"  • Connectivity Status: {data.get('connectivity_status').upper()}\n"
            f"  • Diagnostics: {data.get('connectivity_message')}\n"
            f"Circuit Breakers:\n{c_str}"
        )

    if act == "inspect_cache" and isinstance(data, dict):
        cnt = data.get("entry_count", 0)
        return f"Public Information Cache: {cnt} active non-sensitive entries."

    if act == "clear_cache" and isinstance(data, dict):
        return f"Public Information Cache cleared ({data.get('cleared_count', 0)} entries removed)."

    return str(data)


def format_resource_result(data: dict, resource: str) -> str:
    """Format verified hardware data for a specific requested resource.

    Unlike :func:`format_action_result` (which always leads with the processor),
    this returns only the requested resource so "How much RAM is available?"
    answers with RAM, not the processor. ``data`` is verified psutil telemetry.
    """

    if not isinstance(data, dict):
        return "System information is unavailable."
    if resource == "available_ram" and data.get("ram_available_gb") is not None:
        return f"Available RAM: {data['ram_available_gb']} GB of {data.get('ram_total_gb')} GB."
    if resource == "ram_total" and data.get("ram_total_gb") is not None:
        return f"Total installed RAM: {data['ram_total_gb']} GB."
    if resource == "memory_usage" and data.get("ram_available_gb") is not None:
        used = round((data.get("ram_total_gb", 0) - data["ram_available_gb"]), 2)
        return (f"Current memory usage: {used} GB used of {data.get('ram_total_gb')} GB "
                f"({data['ram_available_gb']} GB available).")
    if resource == "os_version" and data.get("os_name") and data.get("os_version"):
        return f"{data['os_name']} {data['os_version']}."
    if resource == "architecture" and data.get("architecture"):
        return f"Host architecture: {data['architecture']}."
    if resource == "processor":
        if data.get("processor"):
            return f"Processor: {data['processor']}."
        if data.get("architecture"):
            return f"Processor model unavailable. Host architecture: {data['architecture']}."
        return "Processor model unavailable."
    if resource == "cpu" and data.get("cpu_percent") is not None:
        return f"CPU usage: {data['cpu_percent']}%."
    if resource == "disk" and data.get("disk_free_gb") is not None:
        return f"Disk: {data['disk_free_gb']} GB free ({data.get('disk_percent')}% used)."
    if resource == "battery" and data.get("percentage") is not None:
        return f"Battery: {data['percentage']}%."
    return "The requested system information is unavailable."
