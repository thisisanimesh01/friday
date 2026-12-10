"""Fixed AppleScript templates. User values are passed only as data."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any

from friday.macos.system_settings import get_audio_volume
from friday.security.privacy_guard import references_protected_location

_ECHO_SCRIPT = "on run argv\nreturn item 1 of argv\nend run"


@dataclass(frozen=True)
class AppleScriptTemplate:
    name: str
    description: str
    parameters: tuple[str, ...] = ()
    enabled: bool = True


APPLESCRIPT_TEMPLATES = MappingProxyType({
    item.name: item
    for item in (
        AppleScriptTemplate("echo_text", "Return synthetic text without invoking another application.", ("text",)),
        AppleScriptTemplate("get_output_volume", "Read and validate current output volume and mute state."),
        AppleScriptTemplate("display_notification", "Unavailable in the generic automation runner.", enabled=False),
        AppleScriptTemplate("create_note", "Unavailable because Notes can sync outside the workspace.", enabled=False),
        AppleScriptTemplate("music_play_pause", "Unavailable in the generic automation runner.", enabled=False),
        AppleScriptTemplate("get_current_track", "Unavailable in the generic automation runner.", enabled=False),
        AppleScriptTemplate("set_volume", "Use the existing verified set_volume action.", enabled=False),
        AppleScriptTemplate("empty_trash", "Permanently unavailable.", enabled=False),
    )
})


def run_compiled_applescript(script_source: str, timeout_s: float = 5.0) -> tuple[bool, str, str]:
    """Fail closed for callers of the retired raw AppleScript entrypoint."""
    return False, "", "Raw AppleScript is unavailable. Use a registered template."


def execute_template(
    template_name: str,
    params: dict[str, Any] | None = None,
    dry_run: bool = False,
    confirmed: bool = False,
) -> dict[str, Any]:
    """Validate the fixed template and verify its typed result."""
    template = APPLESCRIPT_TEMPLATES.get(template_name)
    if template is None:
        return {"error": "AppleScript template is not allowlisted."}
    if not template.enabled:
        return {"status": "unsupported", "error": template.description}

    arguments = {} if params is None else params
    if not isinstance(arguments, dict) or set(arguments) != set(template.parameters):
        return {"error": "Supply exactly the named template parameters."}

    if template_name == "echo_text":
        value = arguments["text"]
        if type(value) is not str or not 1 <= len(value) <= 128 or not value.isprintable():
            return {"error": "Supply 1 to 128 printable characters as synthetic text."}
        if references_protected_location(value):
            return {"error": "PrivacyGuard rejected a protected location reference."}
    if dry_run:
        return {"status": "dry_run", "template": template_name, "message": "Validated preview. No script was started."}

    if template_name == "get_output_volume":
        reading = get_audio_volume()
        if "error" in reading:
            return {"error": reading["error"], "status": "unverified"}
        return {"status": "success", "template": template_name, "verified": True, **reading}

    try:
        result = subprocess.run(
            ["/usr/bin/osascript", "-l", "AppleScript", "-e", _ECHO_SCRIPT, "--", value],
            capture_output=True, text=True, timeout=3, check=False,
        )
    except subprocess.TimeoutExpired:
        return {"status": "unverified", "error": "AppleScript launcher timed out. No retry was attempted."}
    except (OSError, UnicodeError):
        return {"status": "unverified", "error": "AppleScript launcher or its result is unavailable."}

    if result.returncode:
        denied = "-1743" in result.stderr or "-1719" in result.stderr
        return {
            "status": "unverified",
            "error": "macOS denied automation permission." if denied else "AppleScript launcher reported failure.",
        }

    output = result.stdout.removesuffix("\n")
    if output != value:
        return {"status": "unverified", "error": "AppleScript output did not match the expected result."}
    return {"status": "success", "template": template_name, "verified": True, "output": output}
