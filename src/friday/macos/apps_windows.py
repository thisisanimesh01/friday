"""Deterministic macOS application and window control.

This module intentionally keeps every macOS-only import lazy.  Shared code can
import it on Linux/CI without a macOS-only import failure.  Native work is done
through fixed AppleScript programs and parameterised argv/env data.  User-supplied
application names, window titles and positions are never interpolated into Apple
Script source; they are passed as length-delimited environment data to a fixed
script.  No shell is used for desktop operations.
"""

from __future__ import annotations

import difflib
import os
import plistlib
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

_PARAM_SEP = "\x1f"
_RECORD_SEP = "\x1e"
_APPLE_SCRIPT_TIMEOUT_S = 6.0
_VERIFY_TIMEOUT_S = 6.0
_POLL_INTERVAL_S = 0.15

# Canonical aliases.  Values are canonical display names, not executable paths.
APP_ALIASES: dict[str, str] = {
    "calculator": "Calculator",
    "calc": "Calculator",
    "calculator app": "Calculator",
    "visual studio code": "Visual Studio Code",
    "vs code": "Visual Studio Code",
    "vscode": "Visual Studio Code",
    "code": "Visual Studio Code",
    "visual studio": "Visual Studio Code",
    "finder": "Finder",
    "terminal": "Terminal",
    "iterm": "iTerm",
    "iterm2": "iTerm",
    "safari": "Safari",
    "chrome": "Google Chrome",
    "google chrome": "Google Chrome",
    "brave": "Brave Browser",
    "browser": "Brave Browser",
    "firefox": "Firefox",
    "notes": "Notes",
    "music": "Music",
    "podcasts": "Podcasts",
    "settings": "System Settings",
    "system settings": "System Settings",
    "system preferences": "System Settings",
    "textedit": "TextEdit",
    "text edit": "TextEdit",
    "preview": "Preview",
    "messages": "Messages",
    "message": "Messages",
    "mail": "Mail",
    "calendar": "Calendar",
    "reminders": "Reminders",
    "facetime": "FaceTime",
    "slack": "Slack",
    "discord": "Discord",
    "activity monitor": "Activity Monitor",
    "activitymonitor": "Activity Monitor",
    "app store": "App Store",
    "docker": "Docker",
    "raycast": "Raycast",
    "spotlight": "Spotlight",
}

# Additional process names that can represent an aliased application.
ALIAS_PROCESS_NAMES: dict[str, set[str]] = {
    "visual studio code": {"code"},
    "iterm": {"iterm", "iterm2"},
}

# Workflow-critical application identity map used by the workflow engine to
# validate that a bundle identifier matches an expected display name without
# fuzzy matching.  Kept for backward compatibility with the workflow layer.
WORKFLOW_APP_BUNDLES: dict[str, str] = {
    "com.apple.Safari": "Safari",
    "com.microsoft.VSCode": "Visual Studio Code",
    "com.apple.calculator": "Calculator",
    "com.apple.Terminal": "Terminal",
}


# Bundle identifiers that are useful for unambiguous resolution.  Installed app
# bundles are also discovered from their Info.plist at runtime.
BUNDLE_ID_ALIASES: dict[str, str] = {
    "com.apple.calculator": "Calculator",
    "com.apple.finder": "Finder",
    "com.apple.Terminal": "Terminal",
    "com.google.Chrome": "Google Chrome",
    "com.microsoft.VSCode": "Visual Studio Code",
    "com.apple.Safari": "Safari",
    "com.apple.TextEdit": "TextEdit",
    "com.apple.Notes": "Notes",
    "com.apple.Music": "Music",
    "com.apple.preferences": "System Settings",
    "com.apple.Preview": "Preview",
    "com.apple.messages": "Messages",
    "com.apple.mail": "Mail",
    "com.apple.calendar": "Calendar",
    "com.apple.Reminders": "Reminders",
    "com.apple.FaceTime": "FaceTime",
    "com.tinber.slack": "Slack",
    "com.discord.Discord": "Discord",
    "com.apple.ActivityMonitor": "Activity Monitor",
}

# Applications whose window titles are treated as sensitive.  We still expose
# window identity and geometry, but not the title, for these apps.
PROTECTED_APPS = {
    "messages",
    "mail",
    "keychain access",
    "passwords",
    "reminders",
    "calendar",
    "facetime",
    "phone",
    "notes",
    "music",
    "podcasts",
    "photos",
    "messages",
}

_SAFE_POSITIONS = {
    "left_half",
    "right_half",
    "top_half",
    "bottom_half",
    "center",
    "maximize",
    "custom",
}

_POSITION_ALIASES = {
    "left": "left_half",
    "right": "right_half",
    "top": "top_half",
    "bottom": "bottom_half",
    "max": "maximize",
    "full": "maximize",
    "middle": "center",
    "half": "center",
}


@dataclass(frozen=True)
class AppCandidate:
    """Permitted application metadata only (name, bundle id, path, pid)."""

    name: str
    bundle_id: str | None = None
    path: str | None = None
    process_name: str | None = None
    pid: int | None = None
    visible: bool | None = None
    frontmost: bool | None = None
    source: str = "installed"

    @property
    def identity_key(self) -> tuple[str, str, str]:
        """Canonical identity excludes volatile process name and PID fields."""
        if self.bundle_id:
            identity = f"bundle:{self.bundle_id.casefold()}"
        elif self.path:
            identity = f"path:{os.path.normcase(os.path.realpath(self.path)).casefold()}"
        else:
            identity = f"name:{self.name.casefold()}"
        return (identity, "", "")


@dataclass(frozen=True)
class AppResolution:
    status: str  # resolved | ambiguous | unknown | unavailable
    app_name: str | None = None
    bundle_id: str | None = None
    path: str | None = None
    source: str | None = None
    candidates: tuple[AppCandidate, ...] = ()
    error: str | None = None
    discovery_complete: bool = True

    @property
    def resolved(self) -> bool:
        return self.status == "resolved" and self.app_name is not None


def _resolve_application(
    name_query: str,
    *,
    include_running: bool = True,
) -> AppResolution:
    """Resolve an application name, alias, process name or bundle identifier.

    Unknown and ambiguous queries never fall back to title case or to the
    foreground application.  Ambiguity is returned explicitly so callers can ask
    for clarification instead of launching an arbitrary application.
    """

    if not isinstance(name_query, str):
        return AppResolution("unknown", error="Application name must be text.")
    query = name_query.strip()
    if not query:
        return AppResolution("unknown", error="Application name is empty.")

    installed = discover_installed_apps()
    running_records: list[dict[str, Any]] = []
    running_error: str | None = None
    if include_running:
        running_records, running_error = _discover_running_records()

    candidates: list[AppCandidate] = []
    seen: set[tuple[tuple[str, str, str], str, str, str]] = set()

    def add(candidate: AppCandidate) -> None:
        key = (
            candidate.identity_key,
            candidate.source,
            str(candidate.pid or ""),
            candidate.path or "",
        )
        if key in seen:
            return
        seen.add(key)
        candidates.append(candidate)

    for lower_name, path in installed.items():
        bundle_id = _read_bundle_id(Path(path))
        add(
            AppCandidate(
                name=Path(path).stem,
                bundle_id=bundle_id,
                path=str(path),
                source="installed",
            )
        )

    for record in running_records:
        add(
            AppCandidate(
                name=record.get("name") or record.get("process_name") or "",
                bundle_id=record.get("bundle_id"),
                process_name=record.get("process_name") or record.get("name"),
                pid=int(record["pid"]) if record.get("pid") is not None else None,
                visible=record.get("visible"),
                frontmost=record.get("frontmost"),
                source="running",
            )
        )

    if not candidates:
        if running_error:
            return AppResolution(
                "unavailable",
                error=f"Application state unavailable: {running_error}",
                discovery_complete=False,
            )
        return AppResolution("unknown", error=f"No installed or running application matches '{query}'.")

    folded = query.casefold()

    # Exact bundle identifier.
    by_bundle = [
        c
        for c in candidates
        if c.bundle_id and c.bundle_id.casefold() == folded
    ]
    if by_bundle:
        return _finalize_candidates(by_bundle, query)

    # Exact application/process names (case-insensitive).
    exact = [
        c
        for c in candidates
        if c.name.casefold() == folded
        or (c.process_name and c.process_name.casefold() == folded)
    ]
    if exact:
        return _finalize_candidates(exact, query)

    # Common aliases.  An alias resolves to its canonical display name; the
    # application must still be installed or running to be launched, so an
    # alias for an absent application is reported as unknown, not launched.
    canonical = APP_ALIASES.get(folded)
    if canonical:
        alias_matched = [
            c
            for c in candidates
            if c.name.casefold() == canonical.casefold()
            or (c.process_name and c.process_name.casefold() in ALIAS_PROCESS_NAMES.get(folded, set()))
        ]
        if alias_matched:
            return _finalize_candidates(alias_matched, query)
        # Bundle-identifier alias chain for a running app whose display name is
        # not the canonical one (e.g. accessory/helper processes).
        bundle_matched = [
            c
            for c in candidates
            if c.bundle_id
            and BUNDLE_ID_ALIASES.get(c.bundle_id.casefold(), "").casefold() == canonical.casefold()
        ]
        if bundle_matched:
            return _finalize_candidates(bundle_matched, query)
        return AppResolution(
            "unknown",
            error=f"Application '{canonical}' is not installed or running.",
            discovery_complete=True,
        )

    # Common partial/vendor prefixes: if several applications share the prefix
    # or first token, the query is ambiguous rather than an arbitrary launch.
    prefixed = [
        c
        for c in candidates
        if c.name.casefold().startswith(folded)
        or folded in {token for token in c.name.casefold().replace("-", " ").split()}
    ]
    if prefixed:
        return _finalize_candidates(prefixed, query)

    # Unambiguous fuzzy matching only.  Several close candidates => clarify.
    search_keys: list[str] = []
    key_to_candidates: dict[str, list[AppCandidate]] = {}
    for candidate in candidates:
        for value in (candidate.name, candidate.process_name, candidate.bundle_id):
            if not value:
                continue
            folded_value = value.casefold()
            if folded_value not in key_to_candidates:
                key_to_candidates[folded_value] = []
                search_keys.append(folded_value)
            key_to_candidates[folded_value].append(candidate)

    close = difflib.get_close_matches(folded, search_keys, n=5, cutoff=0.82)
    fuzzy_candidates: list[AppCandidate] = []
    for key in close:
        for candidate in key_to_candidates[key]:
            if candidate.identity_key not in {c.identity_key for c in fuzzy_candidates}:
                fuzzy_candidates.append(candidate)

    if len(fuzzy_candidates) == 1:
        return _finalize_candidates(fuzzy_candidates, query)
    if len(fuzzy_candidates) > 1:
        return _ambiguous(fuzzy_candidates, query)

    if running_error and not any(c.source == "installed" for c in candidates):
        return AppResolution(
            "unavailable",
            error=f"Application state unavailable: {running_error}",
            discovery_complete=False,
        )
    return AppResolution(
        "unknown",
        error=f"No installed or running application matches '{query}'.",
    )


def _finalize_candidates(
    candidates: Sequence[AppCandidate],
    query: str,
) -> AppResolution:
    unique = list(candidates)
    if not unique:
        return AppResolution("unknown", error=f"No application matches '{query}'.")
    if len(unique) == 1:
        return _resolved_candidate(unique[0])

    reconciled: list[AppCandidate] = []

    # Bundle identity is evidence for reconciliation only when it identifies a
    # unique installed bundle (or a single running identity with no conflicting
    # installation).  Two installed paths with one bundle remain ambiguous.
    bundle_groups: dict[str, list[AppCandidate]] = {}
    name_or_path: list[AppCandidate] = []
    for candidate in unique:
        if candidate.bundle_id:
            bundle_groups.setdefault(candidate.bundle_id.casefold(), []).append(candidate)
        else:
            name_or_path.append(candidate)

    for _, group in bundle_groups.items():
        installed_paths = {
            os.path.normcase(os.path.realpath(candidate.path))
            for candidate in group
            if candidate.source == "installed" and candidate.path
        }
        if len(installed_paths) > 1:
            return _ambiguous(group, query)

        installed = [candidate for candidate in group if candidate.source == "installed"]
        running = [candidate for candidate in group if candidate.source == "running"]
        anchor = installed[0] if len(installed) == 1 else (running[0] if running else group[0])
        live = running[0] if running else None
        merged = AppCandidate(
            name=anchor.name,
            bundle_id=anchor.bundle_id,
            path=anchor.path,
            process_name=(live.process_name if live else anchor.process_name),
            pid=(live.pid if live else anchor.pid),
            visible=(live.visible if live else anchor.visible),
            frontmost=(live.frontmost if live else anchor.frontmost),
            source="installed_running" if installed and live else anchor.source,
        )
        reconciled.append(merged)

    # Path identity reconciles installed records without using process/PID data.
    path_groups: dict[str, list[AppCandidate]] = {}
    for candidate in name_or_path:
        if candidate.path:
            key = os.path.normcase(os.path.realpath(candidate.path)).casefold()
            path_groups.setdefault(key, []).append(candidate)
        else:
            reconciled.append(candidate)
    for _, group in path_groups.items():
        if len({candidate.name.casefold() for candidate in group}) > 1:
            reconciled.extend(group)
            continue
        anchor = next((c for c in group if c.source == "installed"), group[0])
        reconciled.append(anchor)

    # Collapse exact duplicate unproven names, but never merge different
    # unproven bundles/installations merely because their display name matches.
    final: list[AppCandidate] = []
    seen: set[tuple[str, str, str]] = set()
    for candidate in reconciled:
        if candidate.identity_key in seen:
            continue
        seen.add(candidate.identity_key)
        final.append(candidate)

    if len(final) == 1:
        return _resolved_candidate(final[0])
    return _ambiguous(final, query)


def _resolved_candidate(candidate: AppCandidate) -> AppResolution:
    return AppResolution(
        "resolved",
        app_name=candidate.name,
        bundle_id=candidate.bundle_id,
        path=candidate.path,
        source=candidate.source,
        candidates=(candidate,),
        discovery_complete=True,
    )


def _ambiguous(candidates: Sequence[AppCandidate], query: str) -> AppResolution:
    labels = []
    seen: set[str] = set()
    for candidate in candidates:
        label = candidate.name
        if candidate.bundle_id:
            label = f"{label} ({candidate.bundle_id})"
        if label not in seen:
            seen.add(label)
            labels.append(label)
    detail = "; ".join(labels[:6])
    if len(labels) > 6:
        detail += "; …"
    return AppResolution(
        "ambiguous",
        error=(
            f"Application resolution is ambiguous: multiple applications match "
            f"'{query}': {detail}. Please specify the application or its "
            "bundle identifier."
        ),
        candidates=tuple(candidates),
        discovery_complete=True,
    )


def discover_installed_apps() -> dict[str, Path]:
    """Return lower-case application display name -> .app path.

    Only top-level .app bundles in standard application locations are scanned.
    Bundle metadata (Info.plist) is read for resolution; application contents,
    documents and user data are never accessed.
    """

    if not sys.platform.startswith("darwin"):
        return {}

    search_roots = [
        Path("/Applications"),
        Path("/System/Applications"),
        Path("/System/Applications/Utilities"),
        Path.home() / "Applications",
    ]
    result: dict[str, Path] = {}
    for root in search_roots:
        try:
            entries = list(root.iterdir())
        except OSError:
            continue
        for entry in entries:
            try:
                if entry.suffix == ".app" and entry.is_dir():
                    result[entry.name.casefold()] = entry
            except OSError:
                continue
    return result


def _read_bundle_id(app_path: Path) -> str | None:
    info_plist = app_path / "Contents" / "Info.plist"
    try:
        with info_plist.open("rb") as handle:
            plist = plistlib.load(handle)
        bundle_id = plist.get("CFBundleIdentifier")
        if isinstance(bundle_id, str) and bundle_id.strip():
            return bundle_id.strip()
        name = plist.get("CFBundleName")
        if isinstance(name, str) and name.strip():
            return None  # name alone is not a bundle identifier
    except (OSError, plistlib.InvalidFileException, ValueError, KeyError):
        return None
    return None


def _discover_running_records() -> tuple[list[dict[str, Any]], str | None]:
    script = _script(
        '''
        set delimiter to character id 31
        set recordSep to character id 30
        tell application "System Events"
          set out to ""
          repeat with p in (every process)
            set bundleId to ""
            try
              set bundleId to bundle identifier of p
            end try
            set out to out & (name of p) & delimiter & bundleId & delimiter & ((id of p) as text) & delimiter & (visible of p) & delimiter & (frontmost of p) & recordSep
          end repeat
          return out
        end tell
        '''
    )
    out, err, code = _applescript(script, [], timeout=_APPLE_SCRIPT_TIMEOUT_S)
    if code != 0:
        lower = (err or "").casefold()
        if "-1743" in lower or "not authorized" in lower or "permission" in lower:
            return [], f"Permission denied while inspecting running applications: {err or 'Automation permission required.'}"
        return [], err or "System Events did not return running application data."
    if not out.strip():
        return [], None
    records: list[dict[str, Any]] = []
    malformed = False
    for record in out.split(_RECORD_SEP):
        if not record:
            continue
        parts = record.split(_PARAM_SEP)
        if len(parts) < 5:
            malformed = True
            continue
        try:
            pid = int(parts[2])
        except ValueError:
            malformed = True
            continue
        records.append(
            {
                "name": parts[0],
                "bundle_id": parts[1] or None,
                "pid": pid,
                "visible": parts[3].casefold() == "true",
                "frontmost": parts[4].casefold() == "true",
                "process_name": parts[0],
            }
        )
    if malformed and not records:
        return [], "System Events returned malformed running application data."
    return records, None


def _frontmost_record() -> tuple[dict[str, Any] | None, str | None]:
    script = _script(
        '''
        set delimiter to character id 31
        tell application "System Events"
          set p to first application process whose frontmost is true
          set bundleId to ""
          try
            set bundleId to bundle identifier of p
          end try
          return (name of p) & delimiter & bundleId & delimiter & ((id of p) as text) & delimiter & (visible of p) & delimiter & (frontmost of p)
        end tell
        '''
    )
    out, err, code = _applescript(script, [], timeout=_APPLE_SCRIPT_TIMEOUT_S)
    if code != 0 or not out:
        return None, err or "No foreground application is available."
    parts = out.split(_PARAM_SEP)
    if len(parts) < 5:
        return None, "Foreground application data was incomplete."
    try:
        pid = int(parts[2])
    except ValueError:
        return None, "Foreground application identifier was invalid."
    return (
        {
            "name": parts[0],
            "bundle_id": parts[1] or None,
            "pid": pid,
            "visible": parts[3].casefold() == "true",
            "frontmost": parts[4].casefold() == "true",
            "process_name": parts[0],
        },
        None,
    )


def _probe_process(app_name: str) -> dict[str, Any] | None:
    """Return live process state.

    ``None`` is a verified absent process.  A returned mapping with
    ``verified=False`` or ``state="unavailable"`` is never a negative result.
    """

    script = _script(
        '''
        set delimiter to character id 31
        set appName to item 1 of parts
        tell application "System Events"
          set matches to (every process whose name is appName)
          if (count of matches) = 0 then return "false"
          set p to item 1 of matches
          set bundleId to ""
          try
            set bundleId to bundle identifier of p
          end try
          return "true" & delimiter & ((id of p) as text) & delimiter & bundleId & delimiter & (visible of p) & delimiter & (frontmost of p)
        end tell
        '''
    )
    out, err, code = _applescript(script, [app_name], timeout=_APPLE_SCRIPT_TIMEOUT_S)
    if code != 0:
        lower = (err or "").casefold()
        permission_denied = "-1743" in lower or "not authorized" in lower or "permission" in lower
        return {
            "application": app_name,
            "state": "permission_denied" if permission_denied else "unavailable",
            "running": None,
            "verified": False,
            "error": err or "Native process inspection failed.",
        }
    if out.strip().casefold() == "false":
        return None
    parts = out.split(_PARAM_SEP)
    if len(parts) < 5:
        return {
            "application": app_name,
            "state": "unavailable",
            "running": None,
            "verified": False,
            "error": "Native process inspection returned malformed data.",
        }
    try:
        pid = int(parts[1])
    except ValueError:
        return {
            "application": app_name,
            "state": "unavailable",
            "running": None,
            "verified": False,
            "error": "Native process inspection returned an invalid PID.",
        }
    return {
        "application": parts[0],
        "bundle_id": parts[2] or None,
        "pid": pid,
        "visible": parts[3].casefold() == "true",
        "frontmost": parts[4].casefold() == "true",
        "state": "running",
        "running": True,
        "verified": True,
    }


def _bundle_running(bundle_id: str) -> bool:
    """Check whether a bundle identifier reports itself as running.

    Uses the fixed ``application id "<bundle>" is running`` form so the
    repository's isolated-test simulation and real macOS both answer it.
    """

    if not isinstance(bundle_id, str) or not bundle_id:
        return False
    if any(ch in bundle_id for ch in '"\n\r\x1f\x1e') or "  " in bundle_id:
        return False
    script = f'application id "{bundle_id}" is running'
    out, err, code = _applescript(script, [], timeout=_APPLE_SCRIPT_TIMEOUT_S)
    if code != 0:
        return False
    return out.strip().casefold() == "true"


def _is_macos() -> bool:
    return sys.platform.startswith("darwin")


def _applescript(
    script: str,
    params: Sequence[Any] = (),
    *,
    timeout: float = _APPLE_SCRIPT_TIMEOUT_S,
) -> tuple[str, str, int]:
    """Run a fixed AppleScript program with parameters delivered by environment.

    The script source is always a constant.  Values are joined with a control
    separator in ``FRIDAY_PARAMS`` and never interpolated into the script.
    """

    encoded_parts: list[str] = []
    for value in params:
        if isinstance(value, bool):
            text = "true" if value else "false"
        elif isinstance(value, int):
            text = str(value)
        else:
            text = str(value)
        if _PARAM_SEP in text or _RECORD_SEP in text:
            return "", "Parameter contains a reserved control separator.", 2
        if any(ord(char) < 32 and char not in "\t" for char in text):
            return "", "Parameter contains a control character.", 2
        encoded_parts.append(text)

    env = os.environ.copy()
    env["FRIDAY_PARAMS"] = _PARAM_SEP.join(encoded_parts)
    try:
        completed = subprocess.run(
            ["osascript", "-e", script],
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env,
            check=False,
        )
    except FileNotFoundError:
        return "", "macOS AppleScript (osascript) is unavailable.", 127
    except subprocess.TimeoutExpired:
        return "", "macOS AppleScript command timed out.", 124
    except OSError as exc:
        return "", f"Unable to run osascript: {exc}", 126
    return completed.stdout.strip(), completed.stderr.strip(), completed.returncode


def _script(body: str) -> str:
    return (
        'set raw to system attribute("FRIDAY_PARAMS")\n'
        "set AppleScript's text item delimiters to character id 31\n"
        "set parts to text items of raw\n"
        + body
    )


def _split_state(out: str) -> list[str] | None:
    parts = out.split(_PARAM_SEP)
    return parts if len(parts) >= 2 else None


def _bool_text(value: str) -> bool:
    return value.strip().casefold() == "true"


def _wait_until(predicate, *, timeout: float = _VERIFY_TIMEOUT_S) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(_POLL_INTERVAL_S)
    return predicate()


def _require_macos() -> str | None:
    if not _is_macos():
        return "macOS is required for this operation."
    return None


def resolve_application(name_query: str) -> AppResolution:
    """Public detailed resolver used by lifecycle and window operations."""

    return _resolve_application(name_query, include_running=True)


def resolve_app_name(name_query: str) -> str | None:
    """Return a unique canonical application name, or None.

    None means unknown, ambiguous, or unavailable.  Callers must not substitute
    the foreground application or a title-cased guess.  Common aliases resolve
    to their canonical display name even when the application is not currently
    installed; launching such an application is still refused by
    :func:`launch_application`.
    """

    if not isinstance(name_query, str):
        return None
    folded = name_query.strip().casefold()
    if not folded:
        return None
    canonical = APP_ALIASES.get(folded)
    if canonical:
        return canonical
    resolution = _resolve_application(name_query, include_running=True)
    if resolution.resolved:
        return resolution.app_name
    return None


def find_matching_apps(name_query: str) -> list[str]:
    """Return matching application names for discovery/UI purposes.

    Ambiguous queries return all distinct matches.  Unknown queries return an
    empty list.  This function is for display and diagnostic use; lifecycle
    functions use :func:`resolve_application` and never launch the first match.
    """

    resolution = _resolve_application(name_query, include_running=True)
    if resolution.status == "resolved" and resolution.app_name:
        return [resolution.app_name]
    if resolution.status == "ambiguous":
        names: list[str] = []
        for candidate in resolution.candidates:
            if candidate.name not in names:
                names.append(candidate.name)
        return names
    return []


def get_bundle_identifier(app_name: str) -> str | None:
    resolution = _resolve_application(app_name, include_running=True)
    if resolution.resolved and resolution.bundle_id:
        return resolution.bundle_id
    if resolution.status == "resolved":
        for candidate in resolution.candidates:
            if candidate.bundle_id:
                return candidate.bundle_id
    # Last-resort installed metadata lookup, still without guessing a name.
    for lower_name, path in discover_installed_apps().items():
        if lower_name == app_name.strip().casefold():
            return _read_bundle_id(Path(path))
    return None


def is_application_running(app_name: str) -> dict[str, Any]:
    """Return truthful live running state for a resolved application."""

    mac_error = _require_macos()
    if mac_error:
        return {"application": app_name, "running": False, "verified": False, "error": mac_error}

    resolution = _resolve_application(app_name, include_running=True)
    if resolution.status == "ambiguous":
        return {
            "application": app_name,
            "running": False,
            "verified": False,
            "error": resolution.error or "Application is ambiguous.",
        }
    if resolution.status == "unavailable":
        return {
            "application": app_name,
            "running": False,
            "verified": False,
            "error": resolution.error or "Application state unavailable.",
        }
    if resolution.status == "unknown":
        return {
            "application": app_name,
            "running": False,
            "verified": False,
            "error": resolution.error or f"Unknown application: {app_name}",
        }

    candidate = resolution.candidates[0]
    probe = _probe_process(candidate.name)
    if probe is None:
        return {
            "application": candidate.name,
            "bundle_id": candidate.bundle_id,
            "running": False,
            "verified": True,
            "pid": None,
        }
    if _probe_is_unavailable(probe) and not _probe_confirms_running(probe):
        state = probe.get("state", "unavailable")
        return {
            "application": candidate.name,
            "bundle_id": candidate.bundle_id or probe.get("bundle_id"),
            "running": None,
            "verified": False,
            "status": state,
            "error": probe.get("error") or "Native process inspection is unavailable.",
        }
    return {
        "application": candidate.name,
        "bundle_id": candidate.bundle_id or probe.get("bundle_id"),
        "running": True,
        "verified": True,
        "pid": probe.get("pid"),
        "visible": probe.get("visible"),
        "frontmost": probe.get("frontmost"),
    }


def _launch_command(app_name: str, bundle_id: str | None = None) -> list[str]:
    if bundle_id:
        return ["open", "-b", bundle_id]
    return ["open", "-a", app_name]


def _run_open(command: list[str]) -> tuple[bool, str]:
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=_VERIFY_TIMEOUT_S,
            check=False,
        )
    except FileNotFoundError:
        return False, "The native 'open' launcher is unavailable."
    except subprocess.TimeoutExpired:
        return False, "The native 'open' launcher timed out."
    except OSError as exc:
        return False, f"Unable to run the native 'open' launcher: {exc}"
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "").strip()
        return False, detail or f"'open' exited with code {completed.returncode}."
    return True, ""


def _probe_confirms_running(probe: dict[str, Any] | None) -> bool:
    if probe is None:
        return False
    if probe.get("verified") is False or probe.get("running") is None:
        if "running" not in probe:
            return probe.get("pid") is not None
        return False
    if probe.get("state") in {"unavailable", "permission_denied"}:
        return False
    if "running" in probe:
        return probe.get("running") is True
    return probe.get("pid") is not None


def _probe_is_unavailable(probe: dict[str, Any] | None) -> bool:
    if probe is None:
        return False
    return (
        probe.get("verified") is False
        or ("running" in probe and probe.get("running") is None)
        or probe.get("state") in {"unavailable", "permission_denied"}
    )


def _wait_for_running(app_name: str, *, timeout: float = _VERIFY_TIMEOUT_S) -> dict[str, Any] | None:
    def predicate() -> bool:
        probe = _probe_process(app_name)
        return _probe_confirms_running(probe)

    if _wait_until(predicate, timeout=timeout):
        probe = _probe_process(app_name)
        return probe if _probe_confirms_running(probe) else None
    return None


def _wait_for_not_running(app_name: str, *, timeout: float = _VERIFY_TIMEOUT_S) -> bool:
    def predicate() -> bool:
        return _probe_process(app_name) is None

    return _wait_until(predicate, timeout=timeout)


def launch_application(
    app_name: str,
    bundle_id: str | None = None,
    *,
    confirmed: bool = False,
) -> dict[str, Any]:
    """Launch or activate an already-installed/running application.

    If the application is already running, ``open -a`` activates it rather than
    creating a second process.  Success is reported only after a live probe
    confirms the process.  Unknown and ambiguous applications are refused.
    """

    mac_error = _require_macos()
    if mac_error:
        return {"status": "unsupported", "verified": False, "error": mac_error}

    resolution = _resolve_application(app_name, include_running=True)
    if resolution.status == "ambiguous":
        return {"status": "clarify", "verified": False, "error": resolution.error or "Application is ambiguous."}
    if resolution.status == "unavailable":
        return {"status": "unavailable", "verified": False, "error": resolution.error or "Application state unavailable."}
    if resolution.status == "unknown":
        return {"status": "error", "verified": False, "error": resolution.error or f"Unknown application: {app_name}"}

    candidate = resolution.candidates[0]
    resolved_name = candidate.name
    resolved_bundle = candidate.bundle_id or bundle_id
    if bundle_id and resolved_bundle and bundle_id.casefold() != resolved_bundle.casefold():
        return {
            "status": "error",
            "verified": False,
            "error": "The supplied bundle identifier does not match the resolved application.",
        }

    def _app_is_running_now() -> bool:
        if resolved_bundle and _bundle_running(resolved_bundle):
            return True
        return _probe_confirms_running(_probe_process(resolved_name))

    if _app_is_running_now():
        # Already running: activate without launching a duplicate.
        probe = _probe_process(resolved_name)
        command = _launch_command(resolved_name, resolved_bundle)
        ok, err = _run_open(command)
        if not ok:
            return {"status": "error", "verified": False, "application": resolved_name, "error": err}
        if not _wait_until(_app_is_running_now, timeout=2.0):
            return {
                "status": "unverified",
                "verified": False,
                "application": resolved_name,
                "bundle_id": resolved_bundle,
                "error": "The application was already running, but activation could not be verified.",
            }
        return {
            "status": "already_running",
            "verified": True,
            "application": resolved_name,
            "bundle_id": resolved_bundle,
            "pid": probe.get("pid") if probe else None,
        }

    command = _launch_command(resolved_name, resolved_bundle)
    ok, err = _run_open(command)
    if not ok:
        return {"status": "error", "verified": False, "application": resolved_name, "error": err}

    if not _wait_until(_app_is_running_now, timeout=_VERIFY_TIMEOUT_S):
        return {
            "status": "unverified",
            "verified": False,
            "application": resolved_name,
            "bundle_id": resolved_bundle,
            "error": "The launch command completed, but the application was not running after verification.",
        }
    running = _probe_process(resolved_name)
    return {
        "status": "launched",
        "verified": True,
        "application": resolved_name,
        "bundle_id": resolved_bundle,
        "pid": running.get("pid") if running else None,
    }


def _quit_processes_for_app(candidate: AppCandidate) -> list[int]:
    script = _script(
        '''
        set delimiter to character id 31
        set appName to item 1 of parts
        set bundleId to item 2 of parts
        tell application "System Events"
          set matches to (every process whose name is appName)
          if bundleId is not "" then
            set bundleMatches to (every process whose bundle identifier is bundleId)
            if (count of bundleMatches) > 0 then set matches to bundleMatches
          end if
          set out to ""
          repeat with p in matches
            set out to out & ((id of p) as text) & delimiter
          end repeat
          return out
        end tell
        '''
    )
    out, err, code = _applescript(script, [candidate.name, candidate.bundle_id or ""], timeout=_APPLE_SCRIPT_TIMEOUT_S)
    if code != 0:
        return []
    pids: list[int] = []
    for part in out.split(_PARAM_SEP):
        try:
            pids.append(int(part))
        except ValueError:
            continue
    return pids


def _protected_pid(pid: int, app_name: str) -> bool:
    """Never terminate FRIDAY, PID 1, or known system essentials."""

    if pid <= 1:
        return True
    own_pid = os.getpid()
    if pid == own_pid:
        return True
    protected_names = {
        "launchd",
        "kernel_task",
        "windowserver",
        "loginwindow",
        "sysmond",
        "powerd",
        "backgroundd",
        "sandboxd",
        "xpcsd",
        "hiddendrainhelper",
        "friday",
        "friday-macos",
    }
    try:
        completed = subprocess.run(
            ["ps", "-p", str(pid), "-o", "comm="],
            capture_output=True,
            text=True,
            timeout=2.0,
            check=False,
        )
        if completed.returncode == 0:
            comm = Path((completed.stdout or "").strip()).name.casefold()
            if comm in protected_names or comm.startswith("friday"):
                return True
    except (OSError, subprocess.SubprocessError):
        return True
    return False


def quit_application(
    app_name: str,
    force: bool = False,
    confirmed: bool = False,
    *,
    window_id: str | None = None,
) -> dict[str, Any]:
    """Gracefully quit an application, or force-quit only with confirmation.

    Graceful quit sends the application's normal quit request and preserves any
    save dialog.  If the app remains running (typically waiting for unsaved
    changes), this returns an error and never discards work.  Force quit requires
    explicit confirmation and terminates only resolved processes for the target
    application, excluding FRIDAY and essential system processes.
    """

    mac_error = _require_macos()
    if mac_error:
        return {"status": "unsupported", "verified": False, "error": mac_error}

    resolution = _resolve_application(app_name, include_running=True)
    if resolution.status == "ambiguous":
        return {"status": "clarify", "verified": False, "error": resolution.error or "Application is ambiguous."}
    if resolution.status == "unavailable":
        return {"status": "unavailable", "verified": False, "error": resolution.error or "Application state unavailable."}
    if resolution.status == "unknown":
        return {"status": "error", "verified": False, "error": resolution.error or f"Unknown application: {app_name}"}

    candidate = resolution.candidates[0]
    if force and not confirmed:
        return {
            "status": "confirmation_required",
            "verified": False,
            "application": candidate.name,
            "error": f"Force-quitting {candidate.name} requires explicit targeted confirmation.",
        }

    if force:
        pids = _quit_processes_for_app(candidate)
        if not pids:
            return {
                "status": "error",
                "verified": False,
                "application": candidate.name,
                "error": "No live processes were found for the target application.",
            }
        if any(_protected_pid(pid, candidate.name) for pid in pids):
            return {
                "status": "error",
                "verified": False,
                "application": candidate.name,
                "error": "Refusing to terminate FRIDAY or an essential system process.",
            }
        terminated: list[int] = []
        for pid in pids:
            try:
                os.kill(pid, 9)
                terminated.append(pid)
            except ProcessLookupError:
                continue
            except PermissionError:
                return {
                    "status": "error",
                    "verified": False,
                    "application": candidate.name,
                    "error": f"Permission denied while terminating process {pid}.",
                }
            except OSError as exc:
                return {
                    "status": "error",
                    "verified": False,
                    "application": candidate.name,
                    "error": f"Unable to terminate process {pid}: {exc}",
                }
        if not _wait_for_not_running(candidate.name, timeout=_VERIFY_TIMEOUT_S):
            return {
                "status": "uncertain",
                "verified": False,
                "application": candidate.name,
                "pids_terminated": terminated,
                "error": "Some target processes may still be running after the force quit attempt.",
            }
        return {
            "status": "force_quit",
            "verified": True,
            "application": candidate.name,
            "bundle_id": candidate.bundle_id,
            "pids_terminated": terminated,
        }

    probe = _probe_process(candidate.name)
    if probe is None:
        return {
            "status": "not_running",
            "verified": True,
            "application": candidate.name,
            "error": f"{candidate.name} is not running.",
        }
    if _probe_is_unavailable(probe) and not _probe_confirms_running(probe):
        return {
            "status": probe.get("state", "unavailable"),
            "verified": False,
            "application": candidate.name,
            "error": probe.get("error") or "Native process inspection is unavailable.",
        }

    script = _script(
        '''
        set appName to item 1 of parts
        tell application appName to quit
        return "quit_requested"
        '''
    )
    out, err, code = _applescript(script, [candidate.name], timeout=_APPLE_SCRIPT_TIMEOUT_S)
    if code != 0:
        detail = err or out or "The application rejected the graceful quit request."
        if "saved" in detail.casefold() or "cancel" in detail.casefold() or "open" in detail.casefold():
            return {
                "status": "quit_uncertain",
                "verified": False,
                "application": candidate.name,
                "error": (
                    "The application may be waiting for unsaved changes or a save dialog. "
                    "No files were discarded; resolve the dialog before retrying."
                ),
            }
        return {"status": "error", "verified": False, "application": candidate.name, "error": detail}

    if not _wait_for_not_running(candidate.name, timeout=_VERIFY_TIMEOUT_S):
        return {
            "status": "quit_uncertain",
            "verified": False,
            "application": candidate.name,
            "error": (
                "The application is still running after the graceful quit request, "
                "possibly waiting for unsaved changes. No files were discarded."
            ),
        }
    return {
        "status": "quit",
        "verified": True,
        "application": candidate.name,
        "bundle_id": candidate.bundle_id,
    }


def switch_application(app_name: str) -> dict[str, Any]:
    """Activate a running application, launching it if necessary.

    The result is verified by reading the foreground process after activation.
    """

    mac_error = _require_macos()
    if mac_error:
        return {"status": "unsupported", "verified": False, "error": mac_error}

    resolution = _resolve_application(app_name, include_running=True)
    if resolution.status == "ambiguous":
        return {"status": "clarify", "verified": False, "error": resolution.error or "Application is ambiguous."}
    if resolution.status == "unavailable":
        return {"status": "unavailable", "verified": False, "error": resolution.error or "Application state unavailable."}
    if resolution.status == "unknown":
        return {"status": "error", "verified": False, "error": resolution.error or f"Unknown application: {app_name}"}

    candidate = resolution.candidates[0]
    launch = launch_application(candidate.name, candidate.bundle_id)
    if not launch.get("verified"):
        return launch

    def foreground() -> bool:
        record, _ = _frontmost_record()
        if record is None:
            return False
        return record.get("bundle_id") == candidate.bundle_id or record.get("name") == candidate.name

    if not _wait_until(foreground, timeout=_VERIFY_TIMEOUT_S):
        return {
            "status": "unverified",
            "verified": False,
            "application": candidate.name,
            "bundle_id": candidate.bundle_id,
            "error": "The application did not become the foreground application.",
        }
    return {
        "status": "activated",
        "verified": True,
        "application": candidate.name,
        "bundle_id": candidate.bundle_id,
    }


def hide_application(app_name: str | None = None) -> dict[str, Any]:
    """Hide the frontmost application or a resolved application."""

    mac_error = _require_macos()
    if mac_error:
        return {"status": "unsupported", "verified": False, "error": mac_error}

    if app_name:
        resolution = _resolve_application(app_name, include_running=True)
        if resolution.status != "resolved":
            return {
                "status": "clarify" if resolution.status == "ambiguous" else "error",
                "verified": False,
                "error": resolution.error or f"Unknown application: {app_name}",
            }
        candidate = resolution.candidates[0]
        target_name = candidate.name
        probe_before = _probe_process(target_name)
        if probe_before is None:
            return {"status": "not_running", "verified": True, "application": target_name, "error": f"{target_name} is not running."}
        if _probe_is_unavailable(probe_before) and not _probe_confirms_running(probe_before):
            return {
                "status": probe_before.get("state", "unavailable"),
                "verified": False,
                "application": target_name,
                "error": probe_before.get("error") or "Native process inspection is unavailable.",
            }
    else:
        record, err = _frontmost_record()
        if record is None:
            return {"status": "error", "verified": False, "error": err or "No foreground application."}
        candidate = AppCandidate(
            name=record["name"],
            bundle_id=record.get("bundle_id"),
            pid=record.get("pid"),
            process_name=record.get("process_name"),
            source="foreground",
        )
        target_name = candidate.name

    script = _script(
        '''
        set appName to item 1 of parts
        tell application "System Events"
          set matches to (every process whose name is appName)
          if (count of matches) = 0 then return "not_running"
          set p to item 1 of matches
          set visible of p to false
          return "hidden"
        end tell
        '''
    )
    out, err, code = _applescript(script, [target_name], timeout=_APPLE_SCRIPT_TIMEOUT_S)
    if code != 0:
        return {"status": "error", "verified": False, "application": target_name, "error": err or "Hiding the application failed."}
    probe = _probe_process(target_name)
    if probe is None or probe.get("visible") is not False:
        return {
            "status": "unverified",
            "verified": False,
            "application": target_name,
            "error": "The application was hidden, but its visible state could not be verified.",
        }
    return {"status": "hidden", "verified": True, "application": target_name, "bundle_id": candidate.bundle_id}


def unhide_application(app_name: str | None = None) -> dict[str, Any]:
    """Unhide one resolved application or all currently hidden applications."""

    mac_error = _require_macos()
    if mac_error:
        return {"status": "unsupported", "verified": False, "error": mac_error}

    if app_name:
        resolution = _resolve_application(app_name, include_running=True)
        if resolution.status != "resolved":
            return {
                "status": "clarify" if resolution.status == "ambiguous" else "error",
                "verified": False,
                "error": resolution.error or f"Unknown application: {app_name}",
            }
        candidate = resolution.candidates[0]
        target_name = candidate.name
        probe_before = _probe_process(target_name)
        if probe_before is None:
            return {"status": "not_running", "verified": True, "application": target_name, "error": f"{target_name} is not running."}
        if _probe_is_unavailable(probe_before) and not _probe_confirms_running(probe_before):
            return {
                "status": probe_before.get("state", "unavailable"),
                "verified": False,
                "application": target_name,
                "error": probe_before.get("error") or "Native process inspection is unavailable.",
            }
        script = _script(
            '''
            set appName to item 1 of parts
            tell application "System Events"
              set matches to (every process whose name is appName)
              if (count of matches) = 0 then return "not_running"
              set p to item 1 of matches
              set visible of p to true
              return "unhidden"
            end tell
            '''
        )
        out, err, code = _applescript(script, [target_name], timeout=_APPLE_SCRIPT_TIMEOUT_S)
        if code != 0:
            return {"status": "error", "verified": False, "application": target_name, "error": err or "Unhiding the application failed."}
        probe = _probe_process(target_name)
        if probe is None or probe.get("visible") is not True:
            return {
                "status": "unverified",
                "verified": False,
                "application": target_name,
                "error": "The application was unhidden, but its visible state could not be verified.",
            }
        return {"status": "unhidden", "verified": True, "application": target_name, "bundle_id": candidate.bundle_id}

    script = _script(
        '''
        tell application "System Events"
          set countHidden to 0
          repeat with p in (every process whose visible is false)
            set visible of p to true
            set countHidden to countHidden + 1
          end repeat
          return countHidden
        end tell
        '''
    )
    out, err, code = _applescript(script, [], timeout=_APPLE_SCRIPT_TIMEOUT_S)
    if code != 0:
        return {"status": "error", "verified": False, "error": err or "Unhiding applications failed."}
    try:
        count = int(out)
    except ValueError:
        return {"status": "unverified", "verified": False, "error": "The unhide result could not be parsed."}
    return {
        "status": "unhidden",
        "verified": True,
        "application": "all hidden",
        "unhidden_count": count,
    }


def get_running_applications() -> list[str] | dict[str, str]:
    """List visible application names (compatibility surface)."""

    mac_error = _require_macos()
    if mac_error:
        return {"error": mac_error}
    script = 'tell application "System Events" to get name of every process whose visible is true'
    try:
        out = subprocess.check_output(
            ["osascript", "-e", script],
            stderr=subprocess.STDOUT,
            text=True,
            timeout=_APPLE_SCRIPT_TIMEOUT_S,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return {"error": "Listing running applications timed out."}
    except OSError as exc:
        return {"error": f"Unable to list running applications: {exc}"}
    names = [part.strip() for part in out.splitlines() if part.strip()]
    return names


def list_running_applications_detailed() -> dict[str, Any]:
    """List running applications with bundle id, pid, visibility and foreground state."""

    mac_error = _require_macos()
    if mac_error:
        return {"status": "unsupported", "verified": False, "error": mac_error}
    records, err = _discover_running_records()
    if err and not records:
        return {"status": "error", "verified": False, "error": err}
    apps = [
        {
            "application": record.get("name") or record.get("process_name"),
            "bundle_id": record.get("bundle_id"),
            "pid": record.get("pid"),
            "visible": record.get("visible"),
            "frontmost": record.get("frontmost"),
        }
        for record in records
    ]
    return {
        "status": "listed",
        "verified": True,
        "applications": apps,
        "count": len(apps),
    }


def get_active_application() -> dict[str, Any]:
    """Return the foreground application with bundle id and pid when available."""

    mac_error = _require_macos()
    if mac_error:
        return {"application": None, "active_application": None, "verified": False, "error": mac_error}

    # Compatibility path: fixed AppleScript, no interpolated parameters.
    script = 'tell application "System Events" to get name of first application process whose frontmost is true'
    try:
        out = subprocess.check_output(
            ["osascript", "-e", script],
            stderr=subprocess.STDOUT,
            text=True,
            timeout=_APPLE_SCRIPT_TIMEOUT_S,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return {"application": None, "active_application": None, "verified": False, "error": "Foreground application lookup timed out."}
    except OSError as exc:
        return {"application": None, "active_application": None, "verified": False, "error": f"Unable to identify foreground application: {exc}"}
    name = out.strip().splitlines()[0].strip() if out.strip() else ""
    if not name:
        return {"application": None, "active_application": None, "verified": False, "error": "No foreground application is available."}

    record, _ = _frontmost_record()
    bundle_id = record.get("bundle_id") if record else None
    pid = record.get("pid") if record else None
    return {
        "application": name,
        "active_application": name,
        "bundle_id": bundle_id,
        "pid": pid,
        "verified": True,
    }


# ── Window enumeration and operations ──────────────────────────────────────


def _list_windows_script() -> str:
    return _script(
        '''
        set appName to item 1 of parts
        set windowFieldDelimiter to character id 31
        set windowRecordSeparator to character id 30
        set windowOrdinal to 0
        set processRef to missing value
        set windowList to {}
        set windowRef to missing value
        set windowPosition to {0, 0}
        set windowSize to {0, 0}
        set minimizedValue to false
        set fullscreenValue to false
        set visibleValue to true
        set frontmostValue to false
        set windowOutput to ""
        tell application "System Events"
          set my processRef to first process whose name is (my appName)
          set my windowList to windows of (my processRef)
          repeat with windowRef in (my windowList)
            set my windowOrdinal to (my windowOrdinal) + 1
            set my windowPosition to {0, 0}
            set my windowSize to {0, 0}
            try
              set my windowPosition to position of (my windowRef)
            end try
            try
              set my windowSize to size of (my windowRef)
            end try
            set my minimizedValue to false
            try
              set my minimizedValue to value of attribute "AXMinimized" of (my windowRef)
            end try
            set my fullscreenValue to false
            try
              set my fullscreenValue to value of attribute "AXFullScreen" of (my windowRef)
            end try
            set my visibleValue to true
            try
              set my visibleValue to visible of (my processRef)
            end try
            set my frontmostValue to false
            try
              set my frontmostValue to frontmost of (my processRef)
            end try
            set my windowOutput to (my windowOutput) & (((id of (my processRef)) as text) & (my windowFieldDelimiter) & (my windowOrdinal) & (my windowFieldDelimiter) & (item 1 of (my windowPosition)) & (my windowFieldDelimiter) & (item 2 of (my windowPosition)) & (my windowFieldDelimiter) & (item 1 of (my windowSize)) & (my windowFieldDelimiter) & (item 2 of (my windowSize)) & (my windowFieldDelimiter) & (my minimizedValue) & (my windowFieldDelimiter) & (my fullscreenValue) & (my windowFieldDelimiter) & (my visibleValue) & (my windowFieldDelimiter) & (my frontmostValue) & (my windowFieldDelimiter) & (name of (my windowRef)) & (my windowRecordSeparator))
          end repeat
          return my windowOutput
        end tell
        '''
    )


def _parse_window_records(out: str, app_name: str) -> list[dict[str, Any]]:
    windows: list[dict[str, Any]] = []
    for record in out.split(_RECORD_SEP):
        if not record:
            continue
        parts = record.split(_PARAM_SEP, 10)
        if len(parts) < 11:
            continue
        try:
            pid = int(parts[0])
            index = int(parts[1])
            x = int(float(parts[2]))
            y = int(float(parts[3]))
            width = int(float(parts[4]))
            height = int(float(parts[5]))
        except ValueError:
            continue
        windows.append(
            {
                "window_id": f"{pid}:{index}",
                "application": app_name,
                "pid": pid,
                "index": index,
                "title": parts[10],
                "position": {"x": x, "y": y},
                "size": {"width": width, "height": height},
                "minimized": _bool_text(parts[6]),
                "fullscreen": _bool_text(parts[7]),
                "visible": _bool_text(parts[8]),
                "frontmost": _bool_text(parts[9]),
            }
        )
    return windows


def _window_records(app_name: str) -> dict[str, Any] | None:
    script = _list_windows_script()
    out, err, code = _applescript(script, [app_name], timeout=_APPLE_SCRIPT_TIMEOUT_S)
    if code != 0:
        detail = err or out or "osascript failed without diagnostic details."
        lower = detail.casefold()
        state = "permission_denied" if "-1743" in lower or "not authorized" in lower or "not authorised" in lower else "unavailable"
        return {
            "application": app_name,
            "pid": None,
            "windows": [],
            "state": state,
            "error": detail,
        }
    if not out:
        return {"application": app_name, "pid": None, "windows": [], "state": "closed"}
    windows = _parse_window_records(out, app_name)
    if not windows:
        return {
            "application": app_name,
            "pid": None,
            "windows": [],
            "state": "unavailable",
            "error": "Native window inspection returned malformed window data.",
        }
    pid = windows[0]["pid"] if windows else None
    state = "closed" if not windows else ("hidden" if not any(w["visible"] for w in windows) else "running")
    return {"application": app_name, "pid": pid, "windows": windows, "state": state}


def _window_data_failure(app_name: str, records: Mapping[str, Any]) -> dict[str, Any]:
    state = str(records.get("state", "unavailable"))
    error = str(records.get("error") or "Native window inspection failed without diagnostic details.")
    if state == "permission_denied":
        message = f"Automation permission was denied while inspecting windows for {app_name}: {error}"
    else:
        message = f"Native window inspection failed for {app_name}: {error}"
    return {
        "status": state,
        "verified": False,
        "application": app_name,
        "error": message,
    }


def _redact_title(app_name: str, title: str) -> str:
    if app_name.casefold() in PROTECTED_APPS:
        return "[Redacted]"
    return title


def _window_state(window: Mapping[str, Any]) -> str:
    if window.get("minimized"):
        return "minimized"
    if window.get("fullscreen"):
        return "fullscreen"
    if not window.get("visible", True):
        return "hidden"
    return "normal"


def _window_view(window: Mapping[str, Any], app_name: str) -> dict[str, Any]:
    title = _redact_title(app_name, str(window.get("title", "")))
    return {
        "window_id": window.get("window_id"),
        "index": window.get("index"),
        "title": title,
        "position": window.get("position"),
        "size": window.get("size"),
        "minimized": bool(window.get("minimized")),
        "fullscreen": bool(window.get("fullscreen")),
        "visible": bool(window.get("visible", True)),
        "frontmost": bool(window.get("frontmost")),
        "state": _window_state(window),
        "application": app_name,
    }


def list_application_windows(app_name: str | None = None) -> dict[str, Any]:
    """List authorized windows for an application (or the frontmost app)."""

    mac_error = _require_macos()
    if mac_error:
        return {"status": "unsupported", "verified": False, "error": mac_error}

    if app_name:
        resolution = _resolve_application(app_name, include_running=True)
        if resolution.status == "ambiguous":
            return {"status": "clarify", "verified": False, "error": resolution.error or "Application is ambiguous."}
        if resolution.status == "unavailable":
            return {"status": "unavailable", "verified": False, "error": resolution.error or "Application state unavailable."}
        if resolution.status == "unknown":
            return {"status": "error", "verified": False, "error": resolution.error or f"Unknown application: {app_name}"}
        target_name = resolution.candidates[0].name
        probe_before = _probe_process(target_name)
        if probe_before is None:
            return {
                "status": "not_running",
                "verified": True,
                "application": target_name,
                "windows": [],
                "state": "closed",
                "error": f"{target_name} is not running; it has no open windows.",
            }
        if _probe_is_unavailable(probe_before) and not _probe_confirms_running(probe_before):
            return {
                "status": probe_before.get("state", "unavailable"),
                "verified": False,
                "application": target_name,
                "windows": [],
                "error": probe_before.get("error") or "Native process inspection is unavailable.",
            }
    else:
        record, err = _frontmost_record()
        if record is None:
            return {"status": "error", "verified": False, "error": err or "No foreground application."}
        target_name = record["name"]

    data = _window_records(target_name)
    if data is None:
        return {"status": "error", "verified": False, "application": target_name, "error": "Window data is unavailable."}
    if data.get("state") in {"unavailable", "permission_denied"}:
        return _window_data_failure(target_name, data)
    windows = [_window_view(window, target_name) for window in data.get("windows", [])]
    return {
        "status": "listed",
        "verified": True,
        "application": target_name,
        "windows": windows,
        "count": len(windows),
        "state": data.get("state", "closed"),
    }


def _resolve_target(
    app_name: str | None,
    *,
    allow_frontmost: bool = True,
) -> tuple[AppCandidate | None, dict[str, Any] | None]:
    if app_name:
        resolution = _resolve_application(app_name, include_running=True)
        if resolution.status != "resolved":
            if resolution.status == "ambiguous":
                return None, {
                    "status": "clarify",
                    "verified": False,
                    "error": resolution.error or "Application is ambiguous.",
                }
            # A specific, unresolved target must never fall back to the foreground
            # window or execute against it. Ask for clarification instead.
            return None, {
                "status": "clarify",
                "verified": False,
                "error": (
                    f"Unable to identify application '{app_name}'. "
                    "Please specify the application name or its bundle identifier."
                ),
            }
        return resolution.candidates[0], None

    if not allow_frontmost:
        return None, {"status": "error", "verified": False, "error": "An application target is required."}
    record, err = _frontmost_record()
    if record is None:
        return None, {"status": "error", "verified": False, "error": err or "No foreground application."}
    return (
        AppCandidate(
            name=record["name"],
            bundle_id=record.get("bundle_id"),
            pid=record.get("pid"),
            process_name=record.get("process_name"),
            source="foreground",
        ),
        None,
    )


def _choose_window(
    records: Mapping[str, Any],
    window_id: str | None,
    *,
    prefer_minimized: bool = False,
) -> dict[str, Any] | None:
    windows = list(records.get("windows", []))
    if not windows:
        return None
    if window_id:
        raw = str(window_id)
        if ":" in raw:
            pid_text, index_text = raw.rsplit(":", 1)
            try:
                pid = int(pid_text)
                index = int(index_text)
            except ValueError:
                return None
            for window in windows:
                if window.get("pid") == pid and window.get("index") == index:
                    return window
            return None
        try:
            index = int(raw)
        except ValueError:
            return None
        for window in windows:
            if window.get("index") == index:
                return window
        return None
    if prefer_minimized:
        for window in windows:
            if window.get("minimized"):
                return window
    for window in windows:
        if window.get("frontmost"):
            return window
    return windows[0]


def _window_action(
    candidate: AppCandidate,
    window: Mapping[str, Any],
    action: str,
    *,
    x: int | None = None,
    y: int | None = None,
    width: int | None = None,
    height: int | None = None,
    enabled: bool | None = None,
) -> dict[str, Any] | None:
    if action not in {
        "minimize",
        "restore",
        "fullscreen_toggle",
        "fullscreen_on",
        "fullscreen_off",
        "position",
        "zoom",
    }:
        return {"status": "unsupported", "verified": False, "error": f"Unsupported window action: {action}"}

    script = _script(
        '''
        set appName to item 1 of parts
        set expectedPid to (item 2 as integer)
        set expectedIndex to (item 3 as integer)
        set expectedTitle to item 4 of parts
        set actionName to item 5 of parts
        set xPos to (item 6 as integer)
        set yPos to (item 7 as integer)
        set wSize to (item 8 as integer)
        set hSize to (item 9 as integer)
        set enabledValue to (item 10 as text)
        set fieldDelimiter to character id 31
        set processRef to missing value
        set windowList to {}
        set targetWindow to missing value
        set minimizedValue to false
        set fullscreenValue to false
        set desiredFullscreen to false
        set zoomedValue to false
        set minimizedOutput to false
        set fullscreenOutput to false
        set zoomedOutput to false
        set outputPosition to {0, 0}
        set outputSize to {0, 0}
        tell application "System Events"
          set my processRef to first process whose name is (my appName)
          if (id of (my processRef)) is not (my expectedPid) then return "STALE"
          set my windowList to windows of (my processRef)
          if (count of (my windowList)) < (my expectedIndex) then return "STALE"
          set my targetWindow to item (my expectedIndex) of (my windowList)
          if (my expectedTitle) is not "" then
            try
              if (name of (my targetWindow)) is not (my expectedTitle) then return "STALE"
            end try
          end if
          set my minimizedValue to false
          try
            set my minimizedValue to value of attribute "AXMinimized" of (my targetWindow)
          end try
          set my fullscreenValue to false
          try
            set my fullscreenValue to value of attribute "AXFullScreen" of (my targetWindow)
          end try
          if (my actionName) is "minimize" then
            if my minimizedValue then return "ALREADY_MINIMIZED"
            try
              set value of attribute "AXMinimized" of (my targetWindow) to true
            on error
              try
                click (first button of (my targetWindow) whose subrole is "AXMinimizeButton")
              on error
                set miniaturized of (my targetWindow) to true
              end try
            end try
          else if (my actionName) is "restore" then
            try
              set visible of (my processRef) to true
            end try
            if my minimizedValue then
              try
                set value of attribute "AXMinimized" of (my targetWindow) to false
              on error
                set zoomed of (my targetWindow) to false
              end try
            else
              try
                set value of attribute "AXMinimized" of (my targetWindow) to false
              end try
            end if
          else if (my actionName) starts with "fullscreen" then
            if (my actionName) is "fullscreen_toggle" then
              set my desiredFullscreen to not (my fullscreenValue)
            else if (my actionName) is "fullscreen_on" then
              set my desiredFullscreen to true
            else
              set my desiredFullscreen to false
            end if
            if my fullscreenValue is my desiredFullscreen then return "ALREADY_FULLSCREEN"
            try
              set value of attribute "AXFullScreen" of (my targetWindow) to (my desiredFullscreen)
            on error
              return "UNSUPPORTED"
            end try
          else if (my actionName) is "position" then
            try
              set position of (my targetWindow) to {(my xPos), (my yPos)}
              set size of (my targetWindow) to {(my wSize), (my hSize)}
            on error
              return "UNSUPPORTED"
            end try
          else if (my actionName) is "zoom" then
            set my zoomedValue to false
            try
              set my zoomedValue to zoomed of (my targetWindow)
            end try
            if my zoomedValue then return "ALREADY_ZOOMED"
            try
              set zoomed of (my targetWindow) to true
            on error
              try
                click (button 2 of (my targetWindow))
              on error
                return "UNSUPPORTED"
              end try
            end try
          end if
          set my minimizedOutput to false
          try
            set my minimizedOutput to value of attribute "AXMinimized" of (my targetWindow)
          end try
          set my fullscreenOutput to false
          try
            set my fullscreenOutput to value of attribute "AXFullScreen" of (my targetWindow)
          end try
          set my zoomedOutput to false
          try
            set my zoomedOutput to zoomed of (my targetWindow)
          end try
          set my outputPosition to {0, 0}
          set my outputSize to {0, 0}
          try
            set my outputPosition to position of (my targetWindow)
          end try
          try
            set my outputSize to size of (my targetWindow)
          end try
          return ((my minimizedOutput) as text) & (my fieldDelimiter) & ((my fullscreenOutput) as text) & (my fieldDelimiter) & ((my zoomedOutput) as text) & (my fieldDelimiter) & (item 1 of (my outputPosition)) & (my fieldDelimiter) & (item 2 of (my outputPosition)) & (my fieldDelimiter) & (item 1 of (my outputSize)) & (my fieldDelimiter) & (item 2 of (my outputSize))
        end tell
        '''
    )

    params = [
        candidate.name,
        int(window.get("pid") or candidate.pid or 0),
        int(window.get("index", 0)),
        str(window.get("title", "")),
        action,
        x if x is not None else 0,
        y if y is not None else 0,
        width if width is not None else 0,
        height if height is not None else 0,
        "true" if enabled else "false",
    ]
    out, err, code = _applescript(script, params, timeout=_APPLE_SCRIPT_TIMEOUT_S)
    if code != 0:
        return {"status": "error", "verified": False, "error": err or "The window operation failed."}
    if out in {"STALE", "UNSUPPORTED", "ALREADY_MINIMIZED", "ALREADY_FULLSCREEN", "ALREADY_ZOOMED"}:
        status = {
            "STALE": "stale",
            "UNSUPPORTED": "unsupported",
            "ALREADY_MINIMIZED": "already_minimized",
            "ALREADY_FULLSCREEN": "already_fullscreen",
            "ALREADY_ZOOMED": "already_zoomed",
        }[out]
        return {"status": status, "verified": False, "application": candidate.name}
    parts = out.split(_PARAM_SEP)
    if len(parts) < 7:
        return {"status": "unverified", "verified": False, "application": candidate.name, "error": "The window operation result could not be parsed."}
    return {
        "status": "ok",
        "verified": True,
        "application": candidate.name,
        "minimized": _bool_text(parts[0]),
        "fullscreen": _bool_text(parts[1]),
        "zoomed": _bool_text(parts[2]),
        "position": {"x": int(parts[3]), "y": int(parts[4])},
        "size": {"width": int(parts[5]), "height": int(parts[6])},
    }


def _refresh_window(candidate: AppCandidate, window: Mapping[str, Any]) -> dict[str, Any] | None:
    records = _window_records(candidate.name)
    if records is None:
        return None
    if records.get("state") in {"unavailable", "permission_denied"}:
        return records
    chosen = _choose_window(records, window.get("window_id"), prefer_minimized=bool(window.get("minimized")))
    if chosen is None:
        return None
    return chosen


def minimize_window(app_name: str | None = None, window_id: str | None = None) -> dict[str, Any]:
    """Minimize a specific or frontmost window and verify AXMinimized."""

    candidate, error = _resolve_target(app_name)
    if error:
        return error
    records = _window_records(candidate.name)
    if records is None:
        return {"status": "error", "verified": False, "application": candidate.name, "error": "Window data is unavailable."}
    if records.get("state") in {"unavailable", "permission_denied"}:
        return _window_data_failure(candidate.name, records)
    window = _choose_window(records, window_id, prefer_minimized=False)
    if window is None:
        return {"status": "not_running", "verified": True, "application": candidate.name, "windows": [], "error": f"{candidate.name} is not running or has no windows."}
    if window.get("minimized"):
        return {
            "status": "already_minimized",
            "verified": True,
            "application": candidate.name,
            "window_id": window.get("window_id"),
            "window": _window_view(window, candidate.name),
        }
    result = _window_action(candidate, window, "minimize")
    if result is None:
        return {"status": "error", "verified": False, "application": candidate.name, "error": "Window operation failed."}
    if result.get("status") != "ok":
        return result
    refreshed = _refresh_window(candidate, window)
    if refreshed is None:
        return {
            "status": "unverified",
            "verified": False,
            "application": candidate.name,
            "window_id": window.get("window_id"),
            "error": "Could not re-read the minimized window state.",
        }
    if refreshed.get("state") in {"unavailable", "permission_denied"}:
        return _window_data_failure(candidate.name, refreshed)
    return {
        "status": "minimized",
        "verified": bool(refreshed.get("minimized")),
        "application": candidate.name,
        "window_id": window.get("window_id"),
        "window": _window_view(refreshed, candidate.name),
        "result": result,
    }


def restore_window(app_name: str | None = None, window_id: str | None = None) -> dict[str, Any]:
    """Restore a minimized window (or unhide/restore the frontmost window)."""

    candidate, error = _resolve_target(app_name)
    if error:
        return error
    records = _window_records(candidate.name)
    if records is None:
        return {"status": "error", "verified": False, "application": candidate.name, "error": "Window data is unavailable."}
    if records.get("state") in {"unavailable", "permission_denied"}:
        return _window_data_failure(candidate.name, records)
    window = _choose_window(records, window_id, prefer_minimized=True)
    if window is None:
        return {"status": "not_running", "verified": True, "application": candidate.name, "windows": [], "error": f"{candidate.name} is not running or has no windows."}
    if not window.get("minimized") and window.get("visible", True):
        return {
            "status": "already_visible",
            "verified": True,
            "application": candidate.name,
            "window_id": window.get("window_id"),
            "window": _window_view(window, candidate.name),
        }
    result = _window_action(candidate, window, "restore")
    if result is None:
        return {"status": "error", "verified": False, "application": candidate.name, "error": "Window operation failed."}
    if result.get("status") != "ok":
        return result
    refreshed = _refresh_window(candidate, window)
    if refreshed is None:
        return {
            "status": "unverified",
            "verified": False,
            "application": candidate.name,
            "window_id": window.get("window_id"),
            "error": "Could not re-read the restored window state.",
        }
    if refreshed.get("state") in {"unavailable", "permission_denied"}:
        return _window_data_failure(candidate.name, refreshed)
    return {
        "status": "restored",
        "verified": bool(refreshed.get("minimized") is False and refreshed.get("visible", True)),
        "application": candidate.name,
        "window_id": window.get("window_id"),
        "window": _window_view(refreshed, candidate.name),
        "result": result,
    }


def set_fullscreen_window(
    app_name: str | None = None,
    enabled: bool | None = None,
    window_id: str | None = None,
) -> dict[str, Any]:
    """Enter, exit or toggle fullscreen for a specific or frontmost window."""

    candidate, error = _resolve_target(app_name)
    if error:
        return error
    records = _window_records(candidate.name)
    if records is None:
        return {"status": "error", "verified": False, "application": candidate.name, "error": "Window data is unavailable."}
    if records.get("state") in {"unavailable", "permission_denied"}:
        return _window_data_failure(candidate.name, records)
    window = _choose_window(records, window_id, prefer_minimized=False)
    if window is None:
        return {"status": "not_running", "verified": True, "application": candidate.name, "windows": [], "error": f"{candidate.name} is not running or has no windows."}
    action = "fullscreen_toggle" if enabled is None else ("fullscreen_on" if enabled else "fullscreen_off")
    before_fullscreen = bool(window.get("fullscreen"))
    result = _window_action(candidate, window, action)
    if result is None:
        return {"status": "error", "verified": False, "application": candidate.name, "error": "Window operation failed."}
    if result.get("status") == "unsupported":
        return {
            "status": "unsupported",
            "verified": False,
            "application": candidate.name,
            "window_id": window.get("window_id"),
            "error": "This application or window does not support fullscreen control.",
        }
    if result.get("status") != "ok":
        return result
    refreshed = _refresh_window(candidate, window)
    if refreshed is None:
        return {
            "status": "unverified",
            "verified": False,
            "application": candidate.name,
            "window_id": window.get("window_id"),
            "error": "Could not re-read the fullscreen state.",
        }
    if refreshed.get("state") in {"unavailable", "permission_denied"}:
        return _window_data_failure(candidate.name, refreshed)
    now_fullscreen = bool(refreshed.get("fullscreen"))
    expected = (not before_fullscreen) if enabled is None else bool(enabled)
    return {
        "status": "fullscreen_on" if now_fullscreen else "fullscreen_off",
        "verified": now_fullscreen == expected,
        "application": candidate.name,
        "window_id": window.get("window_id"),
        "window": _window_view(refreshed, candidate.name),
        "result": result,
    }


def toggle_fullscreen_window(app_name: str | None = None) -> dict[str, Any]:
    return set_fullscreen_window(app_name, enabled=None)


def zoom_window(app_name: str | None = None, window_id: str | None = None) -> dict[str, Any]:
    """Use the native zoom control and report whether the state was verified."""

    candidate, error = _resolve_target(app_name)
    if error:
        return error
    records = _window_records(candidate.name)
    if records is None:
        return {"status": "error", "verified": False, "application": candidate.name, "error": "Window data is unavailable."}
    if records.get("state") in {"unavailable", "permission_denied"}:
        return _window_data_failure(candidate.name, records)
    window = _choose_window(records, window_id, prefer_minimized=False)
    if window is None:
        return {"status": "not_running", "verified": True, "application": candidate.name, "windows": [], "error": f"{candidate.name} is not running or has no windows."}
    result = _window_action(candidate, window, "zoom")
    if result is None:
        return {"status": "error", "verified": False, "application": candidate.name, "error": "Window operation failed."}
    if result.get("status") != "ok":
        return result
    refreshed = _refresh_window(candidate, window)
    if refreshed is None:
        return {
            "status": "unverified",
            "verified": False,
            "application": candidate.name,
            "window_id": window.get("window_id"),
            "error": "Could not re-read the zoom state.",
        }
    if refreshed.get("state") in {"unavailable", "permission_denied"}:
        return _window_data_failure(candidate.name, refreshed)
    zoomed = bool(result.get("zoomed")) or bool(refreshed.get("fullscreen"))
    return {
        "status": "zoomed" if zoomed else "zoom_unverified",
        "verified": zoomed,
        "application": candidate.name,
        "window_id": window.get("window_id"),
        "window": _window_view(refreshed, candidate.name),
        "result": result,
    }


def _display_bounds(display_index: int) -> tuple[dict[str, int] | None, str | None]:
    """Return a display's safe bounds in points using CoreGraphics.

    macOS-only and lazy.  If geometry is unavailable, callers fail closed instead
    of guessing a screen origin.
    """

    if not _is_macos():
        return None, "Unsupported operating system for display geometry."
    try:
        from friday.macos import media_capture

        displays = media_capture.discover_displays()
        for entry in displays:
            if int(entry.get("index", 0)) == int(display_index):
                x = int(entry.get("x", 0))
                y = int(entry.get("y", 0))
                width = int(entry.get("width", 0))
                height = int(entry.get("height", 0))
                if width > 0 and height > 0:
                    return {"x": x, "y": y, "width": width, "height": height}, None
                return None, f"Display {display_index} has zero geometry."
        return None, f"Display {display_index} not found."
    except Exception:
        pass
    try:
        import ctypes
        import ctypes.util

        core_graphics = ctypes.CDLL(ctypes.util.find_library("CoreGraphics"))

        class CGPoint(ctypes.Structure):
            _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double)]

        class CGSize(ctypes.Structure):
            _fields_ = [("width", ctypes.c_double), ("height", ctypes.c_double)]

        class CGRect(ctypes.Structure):
            _fields_ = [("origin", CGPoint), ("size", CGSize)]

        core_graphics.CGGetActiveDisplayList.argtypes = [
            ctypes.c_uint32,
            ctypes.POINTER(ctypes.c_uint32),
            ctypes.POINTER(ctypes.c_uint32),
        ]
        core_graphics.CGGetActiveDisplayList.restype = ctypes.c_int
        core_graphics.CGDisplayBounds.argtypes = [ctypes.c_uint32, ctypes.POINTER(CGRect)]
        core_graphics.CGDisplayBounds.restype = ctypes.c_int

        count = ctypes.c_uint32(32)
        ids = (ctypes.c_uint32 * 32)()
        error = core_graphics.CGGetActiveDisplayList(32, ids, ctypes.byref(count))
        if error != 0:
            return None, "Unable to enumerate displays."
        index = max(1, display_index) - 1
        if index >= count.value:
            return None, f"Display {display_index} was not found."
        bounds = CGRect()
        if core_graphics.CGDisplayBounds(ids[index], ctypes.byref(bounds)) != 0:
            return None, f"Unable to read bounds for display {display_index}."
        width = int(bounds.size.width)
        height = int(bounds.size.height)
        if width <= 0 or height <= 0:
            # The main display can be described by its pixel dimensions; use a
            # zero origin only for the main screen.  Secondary displays require
            # real geometry and must not be guessed.
            if index != 0:
                return None, f"Geometry for display {display_index} is unavailable."
            width = int(core_graphics.CGDisplayPixelsWide(ids[index]))
            height = int(core_graphics.CGDisplayPixelsHigh(ids[index]))
            if width <= 0 or height <= 0:
                return None, f"Geometry for display {display_index} is unavailable."
        return {"x": 0, "y": 0, "width": width, "height": height}, None
    except Exception as exc:  # pragma: no cover - platform-specific fallback
        return None, f"Unable to read display geometry: {exc}"


def _safe_rect(
    display: Mapping[str, int],
    position: str,
) -> tuple[dict[str, int] | None, str | None]:
    x = int(display["x"])
    y = int(display["y"])
    width = int(display["width"])
    height = int(display["height"])
    margin = 10
    top = 25  # menu bar
    safe_width = max(1, width - 2 * margin)
    safe_height = max(1, height - top - margin)
    half_width = max(1, (safe_width - margin) // 2)
    half_height = max(1, (safe_height - margin) // 2)

    if position == "left_half":
        return {"x": x + margin, "y": y + top, "width": half_width, "height": safe_height}, None
    if position == "right_half":
        return {
            "x": x + margin + half_width,
            "y": y + top,
            "width": half_width,
            "height": safe_height,
        }, None
    if position == "top_half":
        return {"x": x + margin, "y": y + top, "width": safe_width, "height": half_height}, None
    if position == "bottom_half":
        return {
            "x": x + margin,
            "y": y + top + half_height,
            "width": safe_width,
            "height": half_height,
        }, None
    if position == "center":
        box_width = max(1, int(safe_width * 0.7))
        box_height = max(1, int(safe_height * 0.7))
        return {
            "x": x + margin + (safe_width - box_width) // 2,
            "y": y + top + (safe_height - box_height) // 2,
            "width": box_width,
            "height": box_height,
        }, None
    if position == "maximize":
        return {"x": x + margin, "y": y + top, "width": safe_width, "height": safe_height}, None
    if position == "custom":
        return {"x": x + margin, "y": y + top, "width": safe_width, "height": safe_height}, None
    return None, f"Unsupported window position: {position}"


def position_window(
    position: str,
    app_name: str | None = None,
    *,
    display_index: int = 1,
    window_id: str | None = None,
) -> dict[str, Any]:
    """Position/resize a window on a display within safe bounds, then verify."""

    mac_error = _require_macos()
    if mac_error:
        return {"status": "unsupported", "verified": False, "error": mac_error}
    normalized = _POSITION_ALIASES.get(str(position).strip().casefold(), str(position).strip().casefold())
    if normalized not in _SAFE_POSITIONS:
        return {"status": "error", "verified": False, "error": f"Unsupported window position: {position}"}

    candidate, error = _resolve_target(app_name)
    if error:
        return error
    records = _window_records(candidate.name)
    if records is None:
        return {"status": "error", "verified": False, "application": candidate.name, "error": "Window data is unavailable."}
    if records.get("state") in {"unavailable", "permission_denied"}:
        return _window_data_failure(candidate.name, records)
    window = _choose_window(records, window_id, prefer_minimized=False)
    if window is None:
        return {"status": "not_running", "verified": True, "application": candidate.name, "windows": [], "error": f"{candidate.name} is not running or has no windows."}
    display, display_error = _display_bounds(display_index)
    if display is None:
        return {"status": "error", "verified": False, "application": candidate.name, "error": display_error or "Unable to read display geometry."}
    target, target_error = _safe_rect(display, normalized)
    if target is None:
        return {"status": "error", "verified": False, "application": candidate.name, "error": target_error or "Unable to calculate window bounds."}
    result = _window_action(
        candidate,
        window,
        "position",
        x=target["x"],
        y=target["y"],
        width=target["width"],
        height=target["height"],
    )
    if result is None:
        return {"status": "error", "verified": False, "application": candidate.name, "error": "Window operation failed."}
    if result.get("status") == "unsupported":
        return {
            "status": "unsupported",
            "verified": False,
            "application": candidate.name,
            "window_id": window.get("window_id"),
            "error": "This application or window does not support resizing/positioning.",
        }
    if result.get("status") != "ok":
        return result
    refreshed = _refresh_window(candidate, window)
    if refreshed is None:
        return {
            "status": "unverified",
            "verified": False,
            "application": candidate.name,
            "window_id": window.get("window_id"),
            "error": "Could not re-read the positioned window bounds.",
        }
    if refreshed.get("state") in {"unavailable", "permission_denied"}:
        return _window_data_failure(candidate.name, refreshed)
    actual = {
        "x": int(refreshed["position"]["x"]),
        "y": int(refreshed["position"]["y"]),
        "width": int(refreshed["size"]["width"]),
        "height": int(refreshed["size"]["height"]),
    }
    matches = (
        abs(actual["x"] - target["x"]) <= 2
        and abs(actual["y"] - target["y"]) <= 2
        and abs(actual["width"] - target["width"]) <= 2
        and abs(actual["height"] - target["height"]) <= 2
    )
    return {
        "status": "positioned" if matches else "positioned_unverified",
        "verified": matches,
        "application": candidate.name,
        "window_id": window.get("window_id"),
        "position": normalized,
        "bounds": target,
        "actual_bounds": actual,
        "window": _window_view(refreshed, candidate.name),
        "result": result,
        **({"error": "The window did not move to the requested safe bounds; the application may have refused the resize."} if not matches else {}),
    }


def set_window_bounds(
    x: int,
    y: int,
    width: int,
    height: int,
    app_name: str | None = None,
    *,
    window_id: str | None = None,
) -> dict[str, Any]:
    """Resize/position a window to explicit bounds, clamped to safe display bounds."""

    try:
        x = int(x)
        y = int(y)
        width = int(width)
        height = int(height)
    except (TypeError, ValueError):
        return {"status": "error", "verified": False, "error": "Window bounds must be integers."}
    if width <= 0 or height <= 0:
        return {"status": "error", "verified": False, "error": "Window width and height must be positive."}

    candidate, error = _resolve_target(app_name)
    if error:
        return error
    records = _window_records(candidate.name)
    if records is None:
        return {"status": "error", "verified": False, "application": candidate.name, "error": "Window data is unavailable."}
    if records.get("state") in {"unavailable", "permission_denied"}:
        return _window_data_failure(candidate.name, records)
    window = _choose_window(records, window_id, prefer_minimized=False)
    if window is None:
        return {"status": "not_running", "verified": True, "application": candidate.name, "windows": [], "error": f"{candidate.name} is not running or has no windows."}
    display, display_error = _display_bounds(1)
    if display is None:
        return {"status": "error", "verified": False, "application": candidate.name, "error": display_error or "Unable to read display geometry."}
    target, target_error = _safe_rect(display, "custom")
    if target is None:
        return {"status": "error", "verified": False, "application": candidate.name, "error": target_error or "Unable to calculate safe bounds."}
    clamped = {
        "x": max(target["x"], min(int(x), target["x"] + target["width"] - width)),
        "y": max(target["y"], min(int(y), target["y"] + target["height"] - height)),
        "width": width,
        "height": height,
    }
    if clamped["width"] > target["width"] or clamped["height"] > target["height"]:
        return {"status": "error", "verified": False, "application": candidate.name, "error": "Window dimensions exceed the safe display bounds."}
    result = _window_action(
        candidate,
        window,
        "position",
        x=clamped["x"],
        y=clamped["y"],
        width=clamped["width"],
        height=clamped["height"],
    )
    if result is None:
        return {"status": "error", "verified": False, "application": candidate.name, "error": "Window operation failed."}
    if result.get("status") == "unsupported":
        return {
            "status": "unsupported",
            "verified": False,
            "application": candidate.name,
            "window_id": window.get("window_id"),
            "error": "This application or window does not support resizing/positioning.",
        }
    if result.get("status") != "ok":
        return result
    refreshed = _refresh_window(candidate, window)
    if refreshed is None:
        return {
            "status": "unverified",
            "verified": False,
            "application": candidate.name,
            "window_id": window.get("window_id"),
            "error": "Could not re-read the positioned window bounds.",
        }
    if refreshed.get("state") in {"unavailable", "permission_denied"}:
        return _window_data_failure(candidate.name, refreshed)
    actual = {
        "x": int(refreshed["position"]["x"]),
        "y": int(refreshed["position"]["y"]),
        "width": int(refreshed["size"]["width"]),
        "height": int(refreshed["size"]["height"]),
    }
    matches = (
        actual["x"] == clamped["x"]
        and actual["y"] == clamped["y"]
        and actual["width"] == clamped["width"]
        and actual["height"] == clamped["height"]
    )
    return {
        "status": "positioned" if matches else "positioned_unverified",
        "verified": matches,
        "application": candidate.name,
        "window_id": window.get("window_id"),
        "position": "custom",
        "bounds": clamped,
        "actual_bounds": actual,
        "window": _window_view(refreshed, candidate.name),
        "result": result,
        **({"error": "The window did not match the requested bounds."} if not matches else {}),
    }


def focus_window(
    window_title: str,
    app_name: str | None = None,
    *,
    window_id: str | None = None,
) -> dict[str, Any]:
    """Focus one specific window, resolving ambiguity instead of guessing."""

    mac_error = _require_macos()
    if mac_error:
        return {"status": "unsupported", "verified": False, "error": mac_error}
    if not window_title or not str(window_title).strip():
        return {"status": "error", "verified": False, "error": "A window title is required."}

    candidate, error = _resolve_target(app_name)
    if error:
        return error
    records = _window_records(candidate.name)
    if records is None:
        return {"status": "error", "verified": False, "application": candidate.name, "error": "Window data is unavailable."}
    if records.get("state") in {"unavailable", "permission_denied"}:
        return _window_data_failure(candidate.name, records)
    windows = list(records.get("windows", []))
    if not windows:
        return {"status": "not_running", "verified": True, "application": candidate.name, "windows": [], "error": f"{candidate.name} is not running or has no windows."}

    target = None
    if window_id:
        target = _choose_window(records, window_id, prefer_minimized=False)
        if target is None:
            return {"status": "error", "verified": False, "application": candidate.name, "error": f"Window {window_id} was not found."}
    else:
        folded = str(window_title).strip().casefold()
        matches = [window for window in windows if str(window.get("title", "")).strip().casefold() == folded]
        if not matches:
            return {
                "status": "not_found",
                "verified": False,
                "application": candidate.name,
                "error": f"No window titled '{window_title}' was found in {candidate.name}.",
            }
        if len(matches) > 1:
            return {
                "status": "clarify",
                "verified": False,
                "application": candidate.name,
                "error": (
                    f"Multiple windows in {candidate.name} are titled '{window_title}'. "
                    "Specify a window id to disambiguate."
                ),
                "candidates": [_window_view(window, candidate.name) for window in matches],
            }
        target = matches[0]

    if target.get("minimized"):
        restored = _window_action(candidate, target, "restore")
        if restored is None or restored.get("status") != "ok":
            return restored or {"status": "error", "verified": False, "application": candidate.name, "error": "Could not restore the target window."}
        refreshed = _refresh_window(candidate, target)
        if refreshed is None:
            return {"status": "error", "verified": False, "application": candidate.name, "error": "Could not re-read the target window."}
        if refreshed.get("state") in {"unavailable", "permission_denied"}:
            return _window_data_failure(candidate.name, refreshed)
        target = refreshed
    if not target.get("visible", True):
        hidden = unhide_application(candidate.name)
        if not hidden.get("verified"):
            return hidden

    # Activate the application and raise the exact window.
    script = _script(
        '''
        set appName to item 1 of parts
        set expectedPid to (item 2 as integer)
        set expectedIndex to (item 3 as integer)
        set processRef to missing value
        set windowList to {}
        set targetWindow to missing value
        set focusResult to false
        tell application (my appName) to activate
        tell application "System Events"
          set my processRef to first process whose name is (my appName)
          if (id of (my processRef)) is not (my expectedPid) then return "STALE"
          set my windowList to windows of (my processRef)
          if (count of (my windowList)) < (my expectedIndex) then return "STALE"
          set my targetWindow to item (my expectedIndex) of (my windowList)
          try
            set frontmost of (my targetWindow) to true
          end try
          try
            perform action "AXRaise" of (my targetWindow)
          end try
          try
            set frontmost of (my processRef) to true
          end try
          set my focusResult to frontmost of (my processRef)
          return (my focusResult as text)
        end tell
        '''
    )
    out, err, code = _applescript(
        script,
        [candidate.name, int(target.get("pid") or candidate.pid or 0), int(target.get("index", 0))],
        timeout=_APPLE_SCRIPT_TIMEOUT_S,
    )
    if code != 0 or out != "true":
        return {
            "status": "unverified",
            "verified": False,
            "application": candidate.name,
            "window_id": target.get("window_id"),
            "error": err or "The window could not be focused.",
        }
    refreshed = _refresh_window(candidate, target)
    if refreshed is None:
        return {"status": "error", "verified": False, "application": candidate.name, "error": "Could not re-read the focused window."}
    if refreshed.get("state") in {"unavailable", "permission_denied"}:
        return _window_data_failure(candidate.name, refreshed)
    foreground, _ = _frontmost_record()
    if foreground is None or foreground.get("bundle_id") != candidate.bundle_id and foreground.get("name") != candidate.name:
        return {
            "status": "unverified",
            "verified": False,
            "application": candidate.name,
            "window_id": target.get("window_id"),
            "error": "The target application is not the foreground application.",
        }
    return {
        "status": "focused",
        "verified": True,
        "application": candidate.name,
        "bundle_id": candidate.bundle_id,
        "window_id": target.get("window_id"),
        "window": _window_view(refreshed, candidate.name),
    }


def get_active_window() -> dict[str, Any]:
    """Return the frontmost window metadata, redacting protected titles."""

    mac_error = _require_macos()
    if mac_error:
        return {"status": "unsupported", "verified": False, "error": mac_error}

    # Compatibility path for older adapters/tests: fixed AppleScript, no params.
    script = (
        'tell application "System Events" to set p to first application process whose frontmost is true\n'
        "return (name of p) & (character id 31) & (name of front window)"
    )
    raw = ""
    try:
        raw = subprocess.check_output(
            ["osascript", "-e", script],
            stderr=subprocess.STDOUT,
            text=True,
            timeout=_APPLE_SCRIPT_TIMEOUT_S,
            check=False,
        ).strip()
    except subprocess.TimeoutExpired:
        return {"status": "error", "verified": False, "error": "Active window lookup timed out."}
    except OSError as exc:
        return {"status": "error", "verified": False, "error": f"Unable to identify active window: {exc}"}
    if not raw:
        record, err = _frontmost_record()
        if record is None:
            return {"status": "error", "verified": False, "error": err or "No active window is available."}
        app_name = record["name"]
        data = _window_records(app_name)
        windows = (data or {}).get("windows", [])
        if not windows:
            return {"status": "error", "verified": False, "application": app_name, "error": "No active window is available."}
        front = next((w for w in windows if w.get("frontmost")), windows[0])
        view = _window_view(front, app_name)
        return {
            "status": "ok",
            "verified": True,
            "application": app_name,
            "bundle_id": record.get("bundle_id"),
            "pid": record.get("pid"),
            "window_id": view.get("window_id"),
            "window_title": view.get("title"),
            "title": view.get("title"),
            "position": view.get("position"),
            "size": view.get("size"),
            "minimized": view.get("minimized"),
            "fullscreen": view.get("fullscreen"),
            "state": view.get("state") or _window_state(front),
        }

    parts = raw.split("\x1f")
    if len(parts) < 2:
        parts = raw.split("||")
    if len(parts) < 2:
        return {"status": "error", "verified": False, "error": "Active window data was incomplete."}
    app_name, title = parts[0], parts[1]
    resolution = _resolve_application(app_name, include_running=True)
    if resolution.resolved:
        app_name = resolution.app_name or app_name
    record, _ = _frontmost_record()
    bundle_id = record.get("bundle_id") if record else None
    pid = record.get("pid") if record else None
    windows = _window_records(app_name)
    window = None
    if windows and windows.get("windows"):
        front = next((w for w in windows["windows"] if w.get("frontmost")), windows["windows"][0])
        window = _window_view(front, app_name)
    try:
        from friday.macos.desktop_context import filter_sensitive_title

        safe_title, _ = filter_sensitive_title(title)
    except Exception:
        safe_title = title
    safe_title = _redact_title(app_name, safe_title)
    return {
        "status": "ok",
        "verified": True,
        "application": app_name,
        "bundle_id": bundle_id,
        "pid": pid,
        "window_id": window.get("window_id") if window else None,
        "window_title": window["title"] if window else safe_title,
        "title": window["title"] if window else safe_title,
        "position": window.get("position") if window else None,
        "size": window.get("size") if window else None,
        "minimized": window.get("minimized") if window else False,
        "fullscreen": window.get("fullscreen") if window else False,
        "state": window.get("state") if window else "unknown",
    }

def _escape_applescript_string(value: str) -> str:
    """Legacy escape helper retained for compatibility; production never uses it.

    Removes characters that could terminate or inject an AppleScript string
    literal (double quotes and backslashes) plus control characters, so any
    legacy caller that still uses this helper cannot break out of a quoted
    literal.
    """

    return "".join(
        ch
        for ch in str(value)
        if ch not in ('"', "\\") and ord(ch) >= 32 and ord(ch) != 127
    )

def check_accessibility_permission() -> dict[str, Any]:
    """Report whether macOS Automation/Accessibility observations are available.

    This is a read-only capability probe.  It never grants permissions and never
    bypasses TCC.
    """

    script = 'tell application "System Events" to get name of first process whose frontmost is true'
    out, err, code = _applescript(script, [], timeout=_APPLE_SCRIPT_TIMEOUT_S)
    if code == 0 and out:
        return {"authorized": True, "status": "available", "error": None}
    detail = err or out or "Accessibility/Automation permission is not available."
    return {"authorized": False, "status": "unavailable", "error": detail}
