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
import math
import os
import plistlib
import re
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
    "com.apple.TextEdit": "TextEdit",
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


def _resolve_application_core(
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

    def finalize(matched: Sequence[AppCandidate]) -> AppResolution:
        identities = {candidate.identity_key for candidate in matched if candidate.bundle_id}
        return _finalize_candidates(
            [
                candidate for candidate in candidates
                if candidate in matched or candidate.identity_key in identities
            ],
            query,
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
        return finalize(by_bundle)
    if re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+){2,}", folded):
        if running_error:
            return AppResolution("unavailable", error=running_error, discovery_complete=False)
        return AppResolution("unknown", error=f"No application matches bundle identifier '{query}'.")

    canonical = APP_ALIASES.get(folded)
    alias_bundles = {
        key.casefold() for key, value in BUNDLE_ID_ALIASES.items()
        if canonical and value.casefold() == canonical.casefold()
    }

    # Exact application/process names (case-insensitive).
    exact = [
        c
        for c in candidates
        if c.name.casefold() == folded
        or (c.process_name and c.process_name.casefold() == folded)
    ]
    if exact and alias_bundles:
        exact.extend(c for c in candidates if c.bundle_id and c.bundle_id.casefold() in alias_bundles)
    if exact:
        return finalize(exact)

    # Common aliases.  An alias resolves to its canonical display name; the
    # application must still be installed or running to be launched, so an
    # alias for an absent application is reported as unknown, not launched.
    if canonical:
        alias_matched = [
            c
            for c in candidates
            if c.name.casefold() == canonical.casefold()
            or (
                c.process_name
                and c.process_name.casefold() in ALIAS_PROCESS_NAMES.get(folded, set())
                and (not alias_bundles or (c.bundle_id and c.bundle_id.casefold() in alias_bundles))
            )
        ]
        if alias_matched:
            return finalize(alias_matched)
        # Bundle-identifier alias chain for a running app whose display name is
        # not the canonical one (e.g. accessory/helper processes).
        bundle_matched = [
            c
            for c in candidates
            if c.bundle_id and c.bundle_id.casefold() in alias_bundles
        ]
        if bundle_matched:
            return finalize(bundle_matched)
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
        return finalize(prefixed)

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
            if candidate not in fuzzy_candidates:
                fuzzy_candidates.append(candidate)

    if fuzzy_candidates:
        return finalize(fuzzy_candidates)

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


def _probe_bundle(bundle_id: str) -> dict[str, Any] | None:
    """Return live state for one bundle identifier.

    ``None`` means System Events verified that no process owns the bundle.
    A mapping with ``verified=False`` means the lookup failed and is not
    evidence that the application is stopped.
    """

    if not isinstance(bundle_id, str) or not bundle_id:
        return {
            "application": None,
            "bundle_id": bundle_id,
            "state": "unavailable",
            "running": None,
            "verified": False,
            "error": "A bundle identifier is required to probe process state.",
        }
    if any(ch in bundle_id for ch in '"\n\r\x1f\x1e') or "  " in bundle_id:
        return {
            "application": None,
            "bundle_id": bundle_id,
            "state": "unavailable",
            "running": None,
            "verified": False,
            "error": "The bundle identifier is not safe for native lookup.",
        }
    script = _script(
        """
        set bundleId to item 1 of parts
        set delimiter to character id 31
        tell application "System Events"
          set processMatches to get every application process whose bundle identifier is (my bundleId)
          if (count of processMatches) is 0 then return "false"
          if (count of processMatches) is not 1 then return "AMBIGUOUS_PROCESS"
          set p to item 1 of processMatches
          set actualBundle to ""
          try
            set actualBundle to bundle identifier of p
            if actualBundle is missing value then set actualBundle to ""
          end try
          return "true" & delimiter & ((unix id of p) as text) & delimiter & (name of p) & delimiter & (visible of p) & delimiter & (frontmost of p) & delimiter & actualBundle
        end tell
        """
    )
    out, err, code = _applescript(script, [bundle_id], timeout=_APPLE_SCRIPT_TIMEOUT_S)
    if code != 0:
        return {
            "application": None,
            "bundle_id": bundle_id,
            "state": _native_error_state(err or ""),
            "running": None,
            "verified": False,
            "error": err or "Native bundle lookup failed.",
        }
    if out.strip().casefold() == "false":
        return None
    if out.strip() == "AMBIGUOUS_PROCESS":
        return {
            "application": None,
            "bundle_id": bundle_id,
            "state": "ambiguous",
            "running": None,
            "verified": False,
            "error": "Multiple application processes own the bundle identifier.",
        }
    parts = out.split(_PARAM_SEP)
    if len(parts) < 6:
        return {
            "application": None,
            "bundle_id": bundle_id,
            "state": "enumeration_failed",
            "running": None,
            "verified": False,
            "error": "Native bundle lookup returned incomplete data.",
        }
    try:
        pid = int(parts[1])
        if pid <= 0:
            raise ValueError("Invalid native PID")
    except ValueError:
        return {
            "application": None,
            "bundle_id": bundle_id,
            "state": "enumeration_failed",
            "running": None,
            "verified": False,
            "error": "Native bundle lookup returned an invalid PID.",
        }
    return {
        "application": parts[2],
        "bundle_id": parts[5] or bundle_id,
        "pid": pid,
        "visible": parts[3].casefold() == "true",
        "frontmost": parts[4].casefold() == "true",
        "state": "running",
        "running": True,
        "verified": True,
    }


def _probe_candidate(candidate: AppCandidate) -> tuple[dict[str, Any] | None, str | None]:
    """Probe a candidate using bundle identity first, then its process name.

    Returns ``(None, None)`` only when both lookups verified absence. Any
    unavailable lookup wins over an absence result, so a failed native lookup
    can never be reported as a verified stop.
    """

    bundle_probe: dict[str, Any] | None = None
    process_probe: dict[str, Any] | None = None
    if candidate.bundle_id:
        bundle_probe = _probe_bundle(candidate.bundle_id)
    process_name = candidate.process_name or candidate.name
    if process_name:
        process_probe = _probe_process(process_name)

    probes = [probe for probe in (bundle_probe, process_probe) if probe is not None]
    for probe in probes:
        if _probe_confirms_running(probe):
            return probe, None
    if all(probe is None for probe in (bundle_probe, process_probe)):
        return None, None
    return None, "unavailable"


def _refresh_candidate(candidate: AppCandidate) -> tuple[AppCandidate | None, str | None]:
    """Return a candidate carrying live PID/process data, or a not-running copy."""

    probe, state = _probe_candidate(candidate)
    if state == "unavailable":
        return None, "unavailable"
    if probe is None:
        return (
            AppCandidate(
                name=candidate.name,
                bundle_id=candidate.bundle_id,
                path=candidate.path,
                process_name=None,
                pid=None,
                source="installed",
            ),
            "not_running",
        )
    return (
        AppCandidate(
            name=candidate.name,
            bundle_id=candidate.bundle_id or probe.get("bundle_id"),
            path=candidate.path,
            process_name=probe.get("application") or probe.get("name") or candidate.process_name,
            pid=probe.get("pid"),
            visible=probe.get("visible"),
            frontmost=probe.get("frontmost"),
            source="installed_running",
        ),
        "running",
    )


def _resolution_with_candidate(resolution: AppResolution, candidate: AppCandidate) -> AppResolution:
    return AppResolution(
        status=resolution.status,
        app_name=resolution.app_name,
        bundle_id=candidate.bundle_id or resolution.bundle_id,
        path=candidate.path or resolution.path,
        source=candidate.source,
        candidates=(candidate,),
        error=resolution.error,
        discovery_complete=resolution.discovery_complete,
    )


def _resolve_live_application(name_query: str) -> AppResolution:
    full = _resolve_application_core(name_query, include_running=True)
    if full.status == "ambiguous":
        return full
    if full.status == "resolved" and full.candidates and full.candidates[0].pid is not None:
        return full
    if (
        full.status == "resolved"
        and full.candidates
        and full.candidates[0].source == "installed"
        and full.discovery_complete
        and not full.error
    ):
        return full

    installed_only = _resolve_application_core(name_query, include_running=False)
    if installed_only.status == "unknown":
        return full
    if installed_only.status == "ambiguous":
        return full if full.status == "ambiguous" else installed_only

    candidate = installed_only.candidates[0]
    refreshed, state = _refresh_candidate(candidate)
    if state == "running" and refreshed is not None:
        return _resolution_with_candidate(installed_only, refreshed)
    if state == "not_running" and refreshed is not None:
        return installed_only
    return AppResolution(
        "unavailable",
        error="Native application state is unavailable; running presence cannot be verified.",
        discovery_complete=False,
    )


def _resolve_application(
    name_query: str,
    *,
    include_running: bool = True,
) -> AppResolution:
    if not include_running:
        return _resolve_application_core(name_query, include_running=False)
    return _resolve_live_application(name_query)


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
        if len(running) > 1:
            return _ambiguous(group, query)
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

    # Separate running processes without a bundle cannot be reconciled by name.
    final: list[AppCandidate] = []
    seen: set[tuple[str, str, str]] = set()
    for candidate in reconciled:
        if candidate.identity_key in seen:
            return _ambiguous(reconciled, query)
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
        """
        set delimiter to character id 31
        set recordSep to character id 30
        tell application "System Events"
          set names to get name of every application process
          set bundles to get bundle identifier of every application process
          set pids to get unix id of every application process
          set visibles to get visible of every application process
          set frontmosts to get frontmost of every application process
          set outputText to ""
          repeat with i from 1 to count of names
            set n to item i of names
            set b to item i of bundles
            if b is missing value then set b to ""
            set p to item i of pids
            set v to item i of visibles
            set f to item i of frontmosts
            set outputText to outputText & n & delimiter & b & delimiter & (p as text) & delimiter & (v as text) & delimiter & (f as text) & recordSep
          end repeat
          return outputText
        end tell
        """
    )
    out, err, code = _applescript(script, [], timeout=_APPLE_SCRIPT_TIMEOUT_S)
    if code != 0:
        if _native_error_state(err or "") == "permission_denied":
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
        if len(parts) != 5 or not parts[0]:
            malformed = True
            continue
        try:
            pid = int(parts[2])
            if pid <= 0:
                raise ValueError("Invalid native PID")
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
    if malformed or len({record["pid"] for record in records}) != len(records):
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
            if bundleId is missing value then set bundleId to ""
          end try
          return (name of p) & delimiter & bundleId & delimiter & ((unix id of p) as text) & delimiter & (visible of p) & delimiter & (frontmost of p)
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
        if pid <= 0:
            raise ValueError("Invalid native PID")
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


def _native_error_state(detail: str) -> str:
    lower = detail.casefold()
    if (
        "-1743" in lower
        or "-25211" in lower
        or "not authorized" in lower
        or "not authorised" in lower
        or "assistive access" in lower
    ):
        return "permission_denied"
    return "enumeration_failed"


def _probe_process(app_name: str) -> dict[str, Any] | None:
    """Return live process state.

    ``None`` is a verified absent process. A returned mapping with
    ``verified=False`` or a native failure state is never a negative result.
    """

    script = _script(
        '''
        set delimiter to character id 31
        set appName to item 1 of parts
        tell application "System Events"
          set processMatches to get every application process whose name is (my appName)
          if (count of processMatches) = 0 then return "false"
          if (count of processMatches) is not 1 then return "AMBIGUOUS_PROCESS"
          set p to item 1 of processMatches
          set bundleId to ""
          try
            set bundleId to bundle identifier of p
            if bundleId is missing value then set bundleId to ""
          end try
          return "true" & delimiter & ((unix id of p) as text) & delimiter & bundleId & delimiter & (visible of p) & delimiter & (frontmost of p)
        end tell
        '''
    )
    out, err, code = _applescript(script, [app_name], timeout=_APPLE_SCRIPT_TIMEOUT_S)
    if code != 0:
        return {
            "application": app_name,
            "state": _native_error_state(err or ""),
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
            "state": "ambiguous" if out == "AMBIGUOUS_PROCESS" else "enumeration_failed",
            "running": None,
            "verified": False,
            "error": (
                "Multiple application processes have the requested name."
                if out == "AMBIGUOUS_PROCESS"
                else "Native process inspection returned malformed data."
            ),
        }
    try:
        pid = int(parts[1])
        if pid <= 0:
            raise ValueError("Invalid native PID")
    except ValueError:
        return {
            "application": app_name,
            "state": "enumeration_failed",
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


def _bundle_running(bundle_id: str) -> bool | None:
    """Check whether a bundle identifier reports itself as running.

    ``None`` means native inspection failed; it is not evidence that the app is
    stopped. The bundle ID is passed as data to a fixed AppleScript template.
    """

    if not isinstance(bundle_id, str) or not bundle_id:
        return None
    if any(ch in bundle_id for ch in '"\n\r\x1f\x1e') or "  " in bundle_id:
        return None
    script = _script(
        '''
        set bundleId to item 1 of parts
        set processMatches to {}
        tell application "System Events"
          set my processMatches to get every application process whose bundle identifier is (my bundleId)
          return ((count of (my processMatches)) > 0) as text
        end tell
        '''
    )
    out, err, code = _applescript(script, [bundle_id], timeout=_APPLE_SCRIPT_TIMEOUT_S)
    if code != 0:
        return None
    normalized = out.strip().casefold()
    return normalized == "true" if normalized in {"true", "false"} else None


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
    return completed.stdout.strip(" \t\r\n"), completed.stderr.strip(" \t\r\n"), completed.returncode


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
            "status": "ambiguous",
            "running": False,
            "verified": False,
            "error": resolution.error or "Application is ambiguous.",
        }
    if resolution.status == "unavailable":
        detail = resolution.error or "Native application inspection failed."
        return {
            "application": app_name,
            "status": _native_error_state(detail),
            "running": False,
            "verified": False,
            "error": detail,
        }
    if resolution.status == "unknown":
        return {
            "application": app_name,
            "running": False,
            "verified": False,
            "error": resolution.error or f"Unknown application: {app_name}",
        }

    candidate = resolution.candidates[0]
    probe, state = _probe_candidate(candidate)
    if state == "unavailable":
        return {
            "application": candidate.name,
            "bundle_id": candidate.bundle_id,
            "status": "unavailable",
            "running": None,
            "verified": False,
            "error": "Native process inspection is unavailable; running presence is not verified.",
        }
    if probe is None:
        return {
            "application": candidate.name,
            "bundle_id": candidate.bundle_id,
            "running": False,
            "verified": True,
            "pid": None,
        }
    probe_bundle = probe.get("bundle_id")
    if (
        candidate.bundle_id
        and probe_bundle
        and probe_bundle.casefold() != candidate.bundle_id.casefold()
    ):
        return {
            "application": candidate.name,
            "bundle_id": candidate.bundle_id,
            "status": "stale",
            "running": None,
            "verified": False,
            "error": "The live process identity does not match the resolved application bundle.",
        }
    return {
        "application": candidate.name,
        "bundle_id": probe_bundle or candidate.bundle_id,
        "running": True,
        "verified": True,
        "pid": probe.get("pid"),
        "visible": probe.get("visible"),
        "frontmost": probe.get("frontmost"),
        "restarted": candidate.pid is not None and probe.get("pid") != candidate.pid,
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
    if probe.get("state") in {"unavailable", "enumeration_failed", "permission_denied"}:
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
        or probe.get("state") in {"unavailable", "enumeration_failed", "permission_denied"}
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
        detail = resolution.error or "Native application inspection failed."
        return {"status": _native_error_state(detail), "verified": False, "error": detail}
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

    last_probe: dict[str, Any] | None = None

    def _app_is_running_now() -> bool | None:
        nonlocal last_probe
        bundle_running = _bundle_running(resolved_bundle) if resolved_bundle else None
        if bundle_running is True:
            return True
        last_probe = _probe_process(candidate.process_name or resolved_name)
        if _probe_confirms_running(last_probe):
            return True
        if last_probe is None:
            return False
        if _probe_is_unavailable(last_probe) or bundle_running is None:
            return None
        return False

    initial_running_state = _app_is_running_now()
    if initial_running_state is None:
        state = (last_probe or {}).get("state", "enumeration_failed")
        return {
            "status": state,
            "verified": False,
            "application": resolved_name,
            "bundle_id": resolved_bundle,
            "error": (last_probe or {}).get("error") or "Native application-state inspection failed.",
        }

    if initial_running_state:
        # Already running: activate without launching a duplicate.
        probe = last_probe
        command = _launch_command(resolved_name, resolved_bundle)
        ok, err = _run_open(command)
        if not ok:
            return {"status": "error", "verified": False, "application": resolved_name, "error": err}
        if not _wait_until(lambda: _app_is_running_now() is True, timeout=2.0):
            if _app_is_running_now() is None:
                state = (last_probe or {}).get("state", "enumeration_failed")
                return {
                    "status": state,
                    "verified": False,
                    "application": resolved_name,
                    "bundle_id": resolved_bundle,
                    "error": (last_probe or {}).get("error") or "Native activation verification failed.",
                }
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

    if not _wait_until(lambda: _app_is_running_now() is True, timeout=_VERIFY_TIMEOUT_S):
        if _app_is_running_now() is None:
            state = (last_probe or {}).get("state", "enumeration_failed")
            return {
                "status": state,
                "verified": False,
                "application": resolved_name,
                "bundle_id": resolved_bundle,
                "error": (last_probe or {}).get("error") or "Native launch verification failed.",
            }
        return {
            "status": "unverified",
            "verified": False,
            "application": resolved_name,
            "bundle_id": resolved_bundle,
            "error": "The launch command completed, but the application was not running after verification.",
        }
    running = _probe_process(candidate.process_name or resolved_name)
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
          if (my bundleId) is not "" then
            set matches to get every application process whose bundle identifier is (my bundleId)
          else
            set matches to get every application process whose name is (my appName)
          end if
          if (count of matches) is not 1 then return ""
          set out to ""
          repeat with p in matches
            set out to out & ((unix id of p) as text) & delimiter
          end repeat
          return out
        end tell
        '''
    )
    out, _err, code = _applescript(
        script, [candidate.process_name or candidate.name, candidate.bundle_id or ""],
        timeout=_APPLE_SCRIPT_TIMEOUT_S,
    )
    if code != 0:
        return []
    pids: list[int] = []
    for part in out.split(_PARAM_SEP):
        try:
            pid = int(part)
            if pid > 0 and (candidate.pid is None or pid == candidate.pid):
                pids.append(pid)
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
        detail = resolution.error or "Native application inspection failed."
        return {"status": _native_error_state(detail), "verified": False, "error": detail}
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
        if not _wait_for_not_running(candidate.process_name or candidate.name, timeout=_VERIFY_TIMEOUT_S):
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

    probe = _probe_process(candidate.process_name or candidate.name)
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

    if not _wait_for_not_running(candidate.process_name or candidate.name, timeout=_VERIFY_TIMEOUT_S):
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
        detail = resolution.error or "Native application inspection failed."
        return {"status": _native_error_state(detail), "verified": False, "error": detail}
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
        if candidate.bundle_id:
            return record.get("bundle_id") == candidate.bundle_id
        return record.get("name") == (candidate.process_name or candidate.name)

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
            detail = err or "No foreground application."
            return {"status": _native_error_state(detail), "verified": False, "error": detail}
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
        )
    except subprocess.CalledProcessError as exc:
        detail = (exc.output or "").strip() if isinstance(exc.output, str) else ""
        return {"error": detail or "Unable to list running applications."}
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
        )
    except subprocess.CalledProcessError as exc:
        detail = (exc.output or "").strip() if isinstance(exc.output, str) else ""
        return {
            "application": None,
            "active_application": None,
            "verified": False,
            "error": detail or "Unable to identify foreground application.",
        }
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
        set expectedBundle to item 2 of parts
        set expectedPid to (item 3 of parts as integer)
        set windowFieldDelimiter to character id 31
        set windowRecordSeparator to character id 30
        set windowOrdinal to 0
        set processRef to missing value
        set processMatches to {}
        set windowList to {}
        set windowCount to 0
        set currentWindow to missing value
        set positionPair to {}
        set sizePair to {}
        set positionX to ""
        set positionY to ""
        set sizeWidth to ""
        set sizeHeight to ""
        set windowTitle to ""
        set minimizedText to ""
        set fullscreenText to ""
        set visibleText to ""
        set frontmostText to ""
        set windowFocused to missing value
        set windowMain to missing value
        set windowOutput to ""
        tell application "System Events"
          if (my expectedPid) > 0 then
            set my processMatches to get every application process whose unix id is (my expectedPid)
          else if (my expectedBundle) is not "" then
            set my processMatches to get every application process whose bundle identifier is (my expectedBundle)
          else
            set my processMatches to get every application process whose name is (my appName)
          end if
          if (count of (my processMatches)) is 0 then
            if (my expectedPid) > 0 then return "STALE_PROCESS"
            return "NO_PROCESS"
          end if
          if (count of (my processMatches)) > 1 then return "AMBIGUOUS_PROCESS"
          set my processRef to item 1 of (my processMatches)
          if (name of (my processRef)) is not (my appName) then return "IDENTITY_MISMATCH"
          if (my expectedBundle) is not "" then
            try
              if (bundle identifier of (my processRef)) is not (my expectedBundle) then return "IDENTITY_MISMATCH"
            on error
              return "IDENTITY_MISMATCH"
            end try
          end if
          set my windowList to windows of (my processRef)
          set my windowCount to count of (my windowList)
          if (my windowCount) is 0 then return "NO_WINDOWS"
          repeat (my windowCount) times
            set my windowOrdinal to (my windowOrdinal) + 1
            set my currentWindow to item (my windowOrdinal) of (my windowList)
            set my positionX to ""
            set my positionY to ""
            set my sizeWidth to ""
            set my sizeHeight to ""
            set my windowTitle to ""
            try
              set my positionPair to position of (my currentWindow)
              if (count of (my positionPair)) is 2 then
                set my positionX to (item 1 of (my positionPair)) as text
                set my positionY to (item 2 of (my positionPair)) as text
              end if
            on error
              set my positionX to ""
              set my positionY to ""
            end try
            try
              set my sizePair to size of (my currentWindow)
              if (count of (my sizePair)) is 2 then
                set my sizeWidth to (item 1 of (my sizePair)) as text
                set my sizeHeight to (item 2 of (my sizePair)) as text
              end if
            on error
              set my sizeWidth to ""
              set my sizeHeight to ""
            end try
            try
              set my windowTitle to (get name of (my currentWindow)) as text
            on error
              set my windowTitle to ""
            end try
            set my minimizedText to ""
            try
              set my minimizedText to (value of attribute "AXMinimized" of (my currentWindow)) as text
            on error
              set my minimizedText to ""
            end try
            set my fullscreenText to ""
            try
              set my fullscreenText to (value of attribute "AXFullScreen" of (my currentWindow)) as text
            on error
              set my fullscreenText to ""
            end try
            set my visibleText to ""
            try
              set my visibleText to (visible of (my processRef)) as text
            on error
              set my visibleText to ""
            end try
            set my frontmostText to ""
            try
              if (frontmost of (my processRef)) is false then
                set my frontmostText to "false"
              else
                set my windowFocused to missing value
                try
                  set my windowFocused to value of attribute "AXFocused" of (my currentWindow)
                end try
                set my windowMain to missing value
                try
                  set my windowMain to value of attribute "AXMain" of (my currentWindow)
                end try
                if (my windowFocused) is true or (my windowMain) is true then
                  set my frontmostText to "true"
                else if (my windowFocused) is false or (my windowMain) is false then
                  set my frontmostText to "false"
                end if
              end if
            on error
              set my frontmostText to ""
            end try
            set my windowOutput to (my windowOutput) & (((unix id of (my processRef)) as text) & (my windowFieldDelimiter) & ((my windowOrdinal) as text) & (my windowFieldDelimiter) & (my positionX) & (my windowFieldDelimiter) & (my positionY) & (my windowFieldDelimiter) & (my sizeWidth) & (my windowFieldDelimiter) & (my sizeHeight) & (my windowFieldDelimiter) & (my minimizedText) & (my windowFieldDelimiter) & (my fullscreenText) & (my windowFieldDelimiter) & (my visibleText) & (my windowFieldDelimiter) & (my frontmostText) & (my windowFieldDelimiter) & (my windowTitle) & (my windowRecordSeparator))
          end repeat
          return my windowOutput
        end tell
        '''
    )


def _parse_window_pair(first: str, second: str, *, positive: bool = False) -> dict[str, int] | None:
    if not first and not second:
        return None
    if not first or not second:
        raise ValueError("Incomplete native window geometry.")
    values = (float(first), float(second))
    if any(not math.isfinite(value) or not value.is_integer() for value in values):
        raise ValueError("Invalid native window geometry.")
    pair = (int(values[0]), int(values[1]))
    if positive and any(value <= 0 for value in pair):
        return None
    return pair


def _parse_native_bool(value: str) -> bool | None:
    normalized = value.casefold()
    if normalized == "":
        return None
    if normalized == "true":
        return True
    if normalized == "false":
        return False
    raise ValueError("Invalid native window state.")


def _parse_window_records(
    out: str,
    app_name: str,
    expected_pid: int | None = None,
) -> list[dict[str, Any]]:
    windows: list[dict[str, Any]] = []
    for record in out.split(_RECORD_SEP):
        if not record:
            continue
        parts = record.split(_PARAM_SEP, 10)
        if len(parts) != 11:
            return []
        try:
            pid = int(parts[0])
            index = int(parts[1])
            if pid <= 0 or index <= 0 or (expected_pid is not None and pid != expected_pid):
                return []
            position = _parse_window_pair(parts[2], parts[3])
            size = _parse_window_pair(parts[4], parts[5], positive=True)
            minimized = _parse_native_bool(parts[6])
            fullscreen = _parse_native_bool(parts[7])
            visible = _parse_native_bool(parts[8])
            frontmost = _parse_native_bool(parts[9])
        except (OverflowError, ValueError):
            return []
        windows.append(
            {
                "window_id": f"{pid}:{index}",
                "application": app_name,
                "pid": pid,
                "index": index,
                "title": parts[10],
                "position": {"x": position[0], "y": position[1]} if position is not None else None,
                "size": {"width": size[0], "height": size[1]} if size is not None else None,
                "minimized": minimized,
                "fullscreen": fullscreen,
                "visible": visible,
                "frontmost": frontmost,
            }
        )
    return windows


def _window_records(
    app_name: str,
    *,
    bundle_id: str | None = None,
    pid: int | None = None,
    process_name: str | None = None,
) -> dict[str, Any] | None:
    script = _list_windows_script()
    expected_pid = int(pid or 0)
    out, err, code = _applescript(
        script,
        [process_name or app_name, bundle_id or "", expected_pid],
        timeout=_APPLE_SCRIPT_TIMEOUT_S,
    )
    if code != 0:
        detail = err or out or "osascript failed without diagnostic details."
        state = _native_error_state(detail)
        return {
            "application": app_name,
            "pid": None,
            "windows": [],
            "state": state,
            "error": detail,
        }
    marker_states = {
        "NO_PROCESS": ("not_running", "System Events found no matching application process."),
        "NO_WINDOWS": ("no_windows", None),
        "AMBIGUOUS_PROCESS": ("ambiguous", "More than one application process matched the requested identity."),
        "STALE_PROCESS": ("stale", "The resolved application process is no longer available."),
        "IDENTITY_MISMATCH": ("stale", "The live process identity did not match the resolved application."),
    }
    if out in marker_states:
        state, error = marker_states[out]
        return {"application": app_name, "pid": None, "windows": [], "state": state, "error": error}
    windows = _parse_window_records(out, app_name, expected_pid or None)
    if not windows:
        return {
            "application": app_name,
            "pid": None,
            "windows": [],
            "state": "enumeration_failed",
            "error": "Native window inspection returned malformed window data.",
        }
    result_pid = windows[0]["pid"]
    if any(window["pid"] != result_pid for window in windows):
        return {
            "application": app_name,
            "pid": None,
            "windows": [],
            "state": "enumeration_failed",
            "error": "Native window inspection mixed multiple process identities.",
        }
    visibility = [window["visible"] for window in windows]
    if any(value is True for value in visibility):
        state = "running"
    elif visibility and all(value is False for value in visibility):
        state = "hidden"
    else:
        state = "unknown"
    return {"application": app_name, "pid": result_pid, "windows": windows, "state": state}


def _candidate_window_records(
    candidate: AppCandidate, *, pid: int | None = None
) -> dict[str, Any] | None:
    return _window_records(
        candidate.name,
        bundle_id=candidate.bundle_id,
        pid=pid or candidate.pid,
        process_name=getattr(candidate, "process_name", None),
    )


def _window_data_failure(app_name: str, records: Mapping[str, Any]) -> dict[str, Any]:
    state = str(records.get("state", "enumeration_failed"))
    error = str(records.get("error") or "Native window inspection failed without diagnostic details.")
    if state == "permission_denied":
        message = f"Automation permission was denied while inspecting windows for {app_name}: {error}"
    elif state == "ambiguous":
        message = f"Application process selection is ambiguous for {app_name}: {error}"
    elif state == "stale":
        message = f"The resolved application identity is stale for {app_name}: {error}"
    else:
        message = f"Native window inspection failed for {app_name}: {error}"
    return {
        "status": state,
        "verified": False,
        "application": app_name,
        "error": message,
    }


def _window_records_state_result(
    app_name: str,
    records: Mapping[str, Any],
) -> dict[str, Any] | None:
    state = records.get("state")
    if state in {"enumeration_failed", "unavailable", "permission_denied", "ambiguous", "stale"}:
        return _window_data_failure(app_name, records)
    if state in {"not_running", "no_windows"}:
        return {
            "status": state,
            "verified": True,
            "application": app_name,
            "windows": [],
            "count": 0,
            "state": state,
        }
    return None


def _redact_title(app_name: str, title: str) -> str:
    if app_name.casefold() in PROTECTED_APPS:
        return "[Redacted]"
    return title


def _window_state(window: Mapping[str, Any]) -> str:
    if window.get("minimized"):
        return "minimized"
    if window.get("fullscreen"):
        return "fullscreen"
    if window.get("visible") is False:
        return "hidden"
    if (
        window.get("minimized") is False
        and window.get("fullscreen") is False
        and window.get("visible") is True
    ):
        return "normal"
    return "unknown"


def _window_view(window: Mapping[str, Any], app_name: str) -> dict[str, Any]:
    title = _redact_title(app_name, str(window.get("title", "")))
    return {
        "window_id": window.get("window_id"),
        "index": window.get("index"),
        "title": title,
        "position": window.get("position"),
        "size": window.get("size"),
        "minimized": window.get("minimized"),
        "fullscreen": window.get("fullscreen"),
        "visible": window.get("visible"),
        "frontmost": window.get("frontmost"),
        "state": _window_state(window),
        "application": app_name,
    }


def list_application_windows(app_name: str | None = None) -> dict[str, Any]:
    """List authorized windows for an application (or the frontmost app)."""

    mac_error = _require_macos()
    if mac_error:
        return {"status": "unsupported", "verified": False, "error": mac_error}

    if app_name is not None:
        resolution = _resolve_application(app_name, include_running=True)
        if resolution.status == "ambiguous":
            return {"status": "clarify", "verified": False, "error": resolution.error or "Application is ambiguous."}
        if resolution.status == "unavailable":
            detail = resolution.error or "Native application inspection failed."
            return {"status": _native_error_state(detail), "verified": False, "error": detail}
        if resolution.status == "unknown":
            return {"status": "error", "verified": False, "error": resolution.error or f"Unknown application: {app_name}"}
        candidate = resolution.candidates[0]
        target_name = candidate.name
        data = _candidate_window_records(candidate)
    else:
        record, err = _frontmost_record()
        if record is None:
            detail = err or "No foreground application."
            return {"status": _native_error_state(detail), "verified": False, "error": detail}
        target_name = record["name"]
        data = _window_records(target_name, bundle_id=record.get("bundle_id"), pid=record.get("pid"))

    if data is None:
        return {"status": "error", "verified": False, "application": target_name, "error": "Window data is unavailable."}
    state_result = _window_records_state_result(target_name, data)
    if state_result is not None:
        return state_result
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
    if app_name is not None:
        resolution = _resolve_application(app_name, include_running=True)
        if resolution.status != "resolved":
            if resolution.status == "ambiguous":
                return None, {
                    "status": "clarify",
                    "verified": False,
                    "error": resolution.error or "Application is ambiguous.",
                }
            if resolution.status == "unavailable":
                detail = resolution.error or "Native application inspection failed."
                return None, {
                    "status": _native_error_state(detail),
                    "verified": False,
                    "error": detail,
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
        detail = err or "No foreground application."
        return None, {"status": _native_error_state(detail), "verified": False, "error": detail}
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
        minimized = [window for window in windows if window.get("minimized") is True]
        if len(minimized) == 1:
            return minimized[0]
        if len(minimized) > 1:
            return None
    frontmost = [window for window in windows if window.get("frontmost") is True]
    if len(frontmost) == 1:
        return frontmost[0]
    if len(frontmost) > 1:
        return None
    return windows[0] if len(windows) == 1 else None


def _window_selection_failure(
    app_name: str,
    records: Mapping[str, Any],
    window_id: str | None,
) -> dict[str, Any]:
    windows = list(records.get("windows", []))
    if window_id:
        return {
            "status": "not_found",
            "verified": False,
            "application": app_name,
            "error": f"Window {window_id} was not found in {app_name}.",
        }
    if len(windows) > 1:
        return {
            "status": "clarify",
            "verified": False,
            "application": app_name,
            "error": f"More than one window is available in {app_name}; specify a window id.",
            "candidates": [_window_view(window, app_name) for window in windows],
        }
    return {
        "status": "no_windows",
        "verified": True,
        "application": app_name,
        "windows": [],
        "count": 0,
    }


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

    window_pid = window.get("pid") or candidate.pid
    if candidate.pid is not None and window_pid != candidate.pid:
        return {"status": "stale", "verified": False, "application": candidate.name}

    script = _script(
        '''
        set appName to item 1 of parts
        set expectedPid to (item 2 of parts as integer)
        set expectedIndex to (item 3 of parts as integer)
        set expectedTitle to item 4 of parts
        set actionName to item 5 of parts
        set xPos to (item 6 of parts as integer)
        set yPos to (item 7 of parts as integer)
        set wSize to (item 8 of parts as integer)
        set hSize to (item 9 of parts as integer)
        set enabledValue to (item 10 of parts as text)
        set expectedBundle to item 11 of parts
        set fieldDelimiter to character id 31
        set processRef to missing value
        set processMatches to {}
        set windowList to {}
        set targetWindow to missing value
        set currentTitle to ""
        set minimizedValue to missing value
        set fullscreenValue to missing value
        set desiredFullscreen to false
        set zoomedValue to missing value
        set minimizedOutput to ""
        set fullscreenOutput to ""
        set zoomedOutput to ""
        set outputPosition to {}
        set outputSize to {}
        set outputX to ""
        set outputY to ""
        set outputWidth to ""
        set outputHeight to ""
        tell application "System Events"
          if (my expectedPid) < 1 then return "STALE"
          set my processMatches to get every application process whose unix id is (my expectedPid)
          if (count of (my processMatches)) is not 1 then return "STALE"
          set my processRef to item 1 of (my processMatches)
          if (name of (my processRef)) is not (my appName) then return "STALE"
          if (my expectedBundle) is not "" then
            try
              if (bundle identifier of (my processRef)) is not (my expectedBundle) then return "STALE"
            on error
              return "STALE"
            end try
          end if
          set my windowList to windows of (my processRef)
          if (count of (my windowList)) < (my expectedIndex) then return "STALE"
          set my targetWindow to item (my expectedIndex) of (my windowList)
          try
            set my currentTitle to (get name of (my targetWindow)) as text
          on error
            return "STALE"
          end try
          if (my currentTitle) is not (my expectedTitle) then return "STALE"
          set my minimizedValue to missing value
          try
            set my minimizedValue to value of attribute "AXMinimized" of (my targetWindow)
          end try
          set my fullscreenValue to missing value
          try
            set my fullscreenValue to value of attribute "AXFullScreen" of (my targetWindow)
          end try
          if (my actionName) is "minimize" then
            if (my minimizedValue) is true then return "ALREADY_MINIMIZED"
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
            if (my minimizedValue) is true then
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
              if (my fullscreenValue) is missing value then return "UNVERIFIED_STATE"
              set my desiredFullscreen to not (my fullscreenValue)
            else if (my actionName) is "fullscreen_on" then
              set my desiredFullscreen to true
            else
              set my desiredFullscreen to false
            end if
            if (my fullscreenValue) is not missing value and (my fullscreenValue) is (my desiredFullscreen) then return "ALREADY_FULLSCREEN"
            try
              set value of attribute "AXFullScreen" of (my targetWindow) to (my desiredFullscreen)
            on error
              return "UNSUPPORTED"
            end try
          else if (my actionName) is "position" then
            if (my fullscreenValue) is true then return "FULLSCREEN_LAYOUT"
            try
              set position of (my targetWindow) to {(my xPos), (my yPos)}
              set size of (my targetWindow) to {(my wSize), (my hSize)}
            on error
              return "UNSUPPORTED"
            end try
          else if (my actionName) is "zoom" then
            set my zoomedValue to missing value
            try
              set my zoomedValue to zoomed of (my targetWindow)
            end try
            if (my zoomedValue) is true then return "ALREADY_ZOOMED"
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
          set my minimizedOutput to ""
          try
            set my minimizedOutput to (value of attribute "AXMinimized" of (my targetWindow)) as text
          on error
            set my minimizedOutput to ""
          end try
          set my fullscreenOutput to ""
          try
            set my fullscreenOutput to (value of attribute "AXFullScreen" of (my targetWindow)) as text
          on error
            set my fullscreenOutput to ""
          end try
          set my zoomedOutput to ""
          try
            set my zoomedOutput to (zoomed of (my targetWindow)) as text
          on error
            set my zoomedOutput to ""
          end try
          set my outputX to ""
          set my outputY to ""
          set my outputWidth to ""
          set my outputHeight to ""
          try
            set my outputPosition to position of (my targetWindow)
            if (count of (my outputPosition)) is 2 then
              set my outputX to (item 1 of (my outputPosition)) as text
              set my outputY to (item 2 of (my outputPosition)) as text
            end if
          on error
            set my outputX to ""
            set my outputY to ""
          end try
          try
            set my outputSize to size of (my targetWindow)
            if (count of (my outputSize)) is 2 then
              set my outputWidth to (item 1 of (my outputSize)) as text
              set my outputHeight to (item 2 of (my outputSize)) as text
            end if
          on error
            set my outputWidth to ""
            set my outputHeight to ""
          end try
          return ((my minimizedOutput) as text) & (my fieldDelimiter) & ((my fullscreenOutput) as text) & (my fieldDelimiter) & ((my zoomedOutput) as text) & (my fieldDelimiter) & (my outputX) & (my fieldDelimiter) & (my outputY) & (my fieldDelimiter) & (my outputWidth) & (my fieldDelimiter) & (my outputHeight)
        end tell
        '''
    )

    params = [
        getattr(candidate, "process_name", None) or candidate.name,
        int(window_pid or 0),
        int(window.get("index", 0)),
        str(window.get("title", "")),
        action,
        x if x is not None else 0,
        y if y is not None else 0,
        width if width is not None else 0,
        height if height is not None else 0,
        "true" if enabled else "false",
        candidate.bundle_id or "",
    ]
    out, err, code = _applescript(script, params, timeout=_APPLE_SCRIPT_TIMEOUT_S)
    if code != 0:
        detail = err or out or "The window operation failed."
        return {
            "status": _native_error_state(detail),
            "verified": False,
            "application": candidate.name,
            "error": detail,
        }
    if out in {
        "STALE",
        "STALE_PROCESS",
        "IDENTITY_MISMATCH",
        "UNSUPPORTED",
        "ALREADY_MINIMIZED",
        "ALREADY_FULLSCREEN",
        "ALREADY_ZOOMED",
        "UNVERIFIED_STATE",
        "FULLSCREEN_LAYOUT",
    }:
        status = {
            "STALE": "stale",
            "STALE_PROCESS": "stale",
            "IDENTITY_MISMATCH": "stale",
            "UNSUPPORTED": "unsupported",
            "ALREADY_MINIMIZED": "already_minimized",
            "ALREADY_FULLSCREEN": "already_fullscreen",
            "ALREADY_ZOOMED": "already_zoomed",
            "UNVERIFIED_STATE": "unverified",
            "FULLSCREEN_LAYOUT": "fullscreen_layout",
        }[out]
        result = {"status": status, "verified": False, "application": candidate.name}
        if status == "fullscreen_layout":
            result["error"] = "Desktop positioning is unavailable while the window is fullscreen or in Split View."
        return result
    parts = out.split(_PARAM_SEP)
    if len(parts) != 7:
        return {"status": "unverified", "verified": False, "application": candidate.name, "error": "The window operation result could not be parsed."}
    try:
        position = _parse_window_pair(parts[3], parts[4])
        size = _parse_window_pair(parts[5], parts[6], positive=True)
        minimized = _parse_native_bool(parts[0])
        fullscreen = _parse_native_bool(parts[1])
        zoomed = _parse_native_bool(parts[2])
    except (OverflowError, ValueError):
        return {
            "status": "unverified",
            "verified": False,
            "application": candidate.name,
            "error": "The window operation returned invalid native state.",
        }
    return {
        "status": "ok",
        "verified": True,
        "application": candidate.name,
        "minimized": minimized,
        "fullscreen": fullscreen,
        "zoomed": zoomed,
        "position": {"x": position[0], "y": position[1]} if position is not None else None,
        "size": {"width": size[0], "height": size[1]} if size is not None else None,
    }


def _refresh_window(candidate: AppCandidate, window: Mapping[str, Any]) -> dict[str, Any] | None:
    records = _candidate_window_records(candidate, pid=window.get("pid"))
    if records is None:
        return None
    state_result = _window_records_state_result(candidate.name, records)
    if state_result is not None:
        return records
    chosen = _choose_window(records, window.get("window_id"), prefer_minimized=bool(window.get("minimized")))
    if chosen is None or chosen.get("title") != window.get("title"):
        return None
    return chosen


def _measured_window_bounds(window: Mapping[str, Any]) -> dict[str, int] | None:
    position = window.get("position")
    size = window.get("size")
    if not (
        isinstance(position, Mapping)
        and isinstance(size, Mapping)
        and all(type(position.get(key)) is int for key in ("x", "y"))
        and all(type(size.get(key)) is int for key in ("width", "height"))
        and size["width"] > 0
        and size["height"] > 0
    ):
        return None
    return {
        "x": position["x"],
        "y": position["y"],
        "width": size["width"],
        "height": size["height"],
    }


def _classify_window_geometry(
    actual: Mapping[str, int] | None,
    target: Mapping[str, int],
    *,
    tolerance: int = 2,
) -> dict[str, Any]:
    if actual is None:
        return {
            "status": "measurement_unavailable",
            "verified": False,
            "movement_verified": False,
            "layout_verified": False,
        }
    movement = (
        abs(actual["x"] - target["x"]) <= tolerance
        and abs(actual["y"] - target["y"]) <= tolerance
    )
    exact = movement and (
        abs(actual["width"] - target["width"]) <= tolerance
        and abs(actual["height"] - target["height"]) <= tolerance
    )
    return {
        "status": "positioned" if exact else "constrained_layout" if movement else "positioned_unverified",
        "verified": exact,
        "movement_verified": movement,
        "layout_verified": exact,
    }


def minimize_window(app_name: str | None = None, window_id: str | None = None) -> dict[str, Any]:
    """Minimize a specific or frontmost window and verify AXMinimized."""

    candidate, error = _resolve_target(app_name)
    if error:
        return error
    records = _candidate_window_records(candidate)
    if records is None:
        return {"status": "error", "verified": False, "application": candidate.name, "error": "Window data is unavailable."}
    state_result = _window_records_state_result(candidate.name, records)
    if state_result is not None:
        return state_result
    window = _choose_window(records, window_id, prefer_minimized=False)
    if window is None:
        return _window_selection_failure(candidate.name, records, window_id)
    if window.get("minimized") is True:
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
    state_result = _window_records_state_result(candidate.name, refreshed)
    if state_result is not None:
        return state_result
    minimized = refreshed.get("minimized")
    return {
        "status": "minimized" if minimized is True else "minimized_unverified",
        "verified": minimized is True,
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
    records = _candidate_window_records(candidate)
    if records is None:
        return {"status": "error", "verified": False, "application": candidate.name, "error": "Window data is unavailable."}
    state_result = _window_records_state_result(candidate.name, records)
    if state_result is not None:
        return state_result
    window = _choose_window(records, window_id, prefer_minimized=True)
    if window is None:
        return _window_selection_failure(candidate.name, records, window_id)
    if window.get("minimized") is False and window.get("visible") is True:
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
    state_result = _window_records_state_result(candidate.name, refreshed)
    if state_result is not None:
        return state_result
    restored_verified = refreshed.get("minimized") is False and refreshed.get("visible") is True
    return {
        "status": "restored" if restored_verified else "restore_unverified",
        "verified": restored_verified,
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
    records = _candidate_window_records(candidate)
    if records is None:
        return {"status": "error", "verified": False, "application": candidate.name, "error": "Window data is unavailable."}
    state_result = _window_records_state_result(candidate.name, records)
    if state_result is not None:
        return state_result
    window = _choose_window(records, window_id, prefer_minimized=False)
    if window is None:
        return _window_selection_failure(candidate.name, records, window_id)
    action = "fullscreen_toggle" if enabled is None else ("fullscreen_on" if enabled else "fullscreen_off")
    before_fullscreen = window.get("fullscreen")
    if enabled is None and type(before_fullscreen) is not bool:
        return {
            "status": "unverified",
            "verified": False,
            "application": candidate.name,
            "window_id": window.get("window_id"),
            "error": "The current fullscreen state could not be read, so toggle was not attempted.",
        }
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
    expected = (not before_fullscreen) if enabled is None else bool(enabled)
    deadline = time.monotonic() + _VERIFY_TIMEOUT_S
    refreshed: dict[str, Any] | None = None
    state_result: dict[str, Any] | None = None
    while True:
        refreshed = _refresh_window(candidate, window)
        if refreshed is None:
            state_result = None
        else:
            state_result = _window_records_state_result(candidate.name, refreshed)
            if state_result is None:
                now_fullscreen = refreshed.get("fullscreen")
                if type(now_fullscreen) is bool and now_fullscreen == expected:
                    return {
                        "status": "fullscreen_on" if now_fullscreen else "fullscreen_off",
                        "verified": True,
                        "application": candidate.name,
                        "window_id": window.get("window_id"),
                        "window": _window_view(refreshed, candidate.name),
                        "result": result,
                    }
            elif refreshed.get("state") in {"permission_denied", "stale", "ambiguous", "not_running"}:
                return state_result
        if time.monotonic() >= deadline:
            break
        time.sleep(_POLL_INTERVAL_S)

    if refreshed is None:
        return {
            "status": "unverified",
            "verified": False,
            "application": candidate.name,
            "window_id": window.get("window_id"),
            "error": "Could not re-read the fullscreen state.",
        }
    if state_result is not None:
        if refreshed.get("state") == "no_windows":
            return {
                "status": "unverified",
                "verified": False,
                "application": candidate.name,
                "window_id": window.get("window_id"),
                "error": "The target window remained unavailable during the fullscreen transition.",
            }
        return state_result
    now_fullscreen = refreshed.get("fullscreen")
    if type(now_fullscreen) is not bool:
        return {
            "status": "fullscreen_unverified",
            "verified": False,
            "application": candidate.name,
            "window_id": window.get("window_id"),
            "window": _window_view(refreshed, candidate.name),
            "error": "The resulting fullscreen state could not be read.",
        }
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
    records = _candidate_window_records(candidate)
    if records is None:
        return {"status": "error", "verified": False, "application": candidate.name, "error": "Window data is unavailable."}
    state_result = _window_records_state_result(candidate.name, records)
    if state_result is not None:
        return state_result
    window = _choose_window(records, window_id, prefer_minimized=False)
    if window is None:
        return _window_selection_failure(candidate.name, records, window_id)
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
    state_result = _window_records_state_result(candidate.name, refreshed)
    if state_result is not None:
        return state_result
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
    """Return the native visible frame for a display in Accessibility points.

    macOS-only and lazy.  If geometry is unavailable, callers fail closed instead
    of guessing a screen origin.
    """

    if not _is_macos():
        return None, "Unsupported operating system for display geometry."
    from friday.macos.desktop_context import observe_desktop_context

    observation = observe_desktop_context("displays")
    if observation.get("status") != "success":
        return None, observation.get("error", "Native display geometry is unavailable.")
    displays = observation.get("displays")
    if not isinstance(displays, list):
        return None, "Native display geometry is unavailable."
    selected = next(
        (display for display in displays if display.get("number") == display_index),
        None,
    )
    if selected is None:
        return None, f"Display {display_index} was not found."
    visible = selected.get("visible_frame")
    if not isinstance(visible, Mapping):
        return None, f"Visible bounds for display {display_index} are unavailable."
    try:
        left = math.ceil(visible["x"])
        top = math.ceil(visible["y"])
        right = math.floor(visible["x"] + visible["width"])
        bottom = math.floor(visible["y"] + visible["height"])
    except (KeyError, TypeError, ValueError, OverflowError):
        return None, f"Visible bounds for display {display_index} are malformed."
    if right <= left or bottom <= top:
        return None, f"Visible bounds for display {display_index} are invalid."
    return {"x": left, "y": top, "width": right - left, "height": bottom - top}, None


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
    records = _candidate_window_records(candidate)
    if records is None:
        return {"status": "error", "verified": False, "application": candidate.name, "error": "Window data is unavailable."}
    state_result = _window_records_state_result(candidate.name, records)
    if state_result is not None:
        return state_result
    window = _choose_window(records, window_id, prefer_minimized=False)
    if window is None:
        return _window_selection_failure(candidate.name, records, window_id)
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
    refreshed = None
    def refresh_matches() -> bool:
        nonlocal refreshed
        refreshed = _refresh_window(candidate, window)
        if refreshed is None:
            return False
        state_result = _window_records_state_result(candidate.name, refreshed)
        if state_result is not None:
            return False
        return _measured_window_bounds(refreshed) is not None
    _wait_until(refresh_matches, timeout=_VERIFY_TIMEOUT_S)
    if refreshed is not None:
        state_result = _window_records_state_result(candidate.name, refreshed)
        if state_result is not None:
            return state_result
    actual = _measured_window_bounds(refreshed) if refreshed is not None else None
    if refreshed is None or actual is None:
        return {
            "status": "measurement_unavailable",
            "verified": False,
            "movement_verified": False,
            "layout_verified": False,
            "actual_bounds": None,
            "application": candidate.name,
            "window_id": window.get("window_id"),
            "error": "Native window position and size measurements are unavailable after dispatch.",
        }
    state_result = _window_records_state_result(candidate.name, refreshed)
    if state_result is not None:
        return state_result
    classification = _classify_window_geometry(actual, target)
    movement_matches = classification["movement_verified"]
    layout_matches = classification["layout_verified"]
    return {
        **classification,
        "application": candidate.name,
        "window_id": window.get("window_id"),
        "position": normalized,
        "bounds": target,
        "actual_bounds": actual,
        "window": _window_view(refreshed, candidate.name),
        "result": result,
        **(
            {
                "error": "The window reached the requested position, but its measured size did not match the requested layout; the app may impose a minimum or fixed size."
                if movement_matches
                else "The measured window geometry did not reach the requested safe bounds."
            }
            if not layout_matches
            else {}
        ),
    }


def set_window_bounds(
    x: int,
    y: int,
    width: int,
    height: int,
    app_name: str | None = None,
    *,
    window_id: str | None = None,
    keep_position: bool = False,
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
    records = _candidate_window_records(candidate)
    if records is None:
        return {"status": "error", "verified": False, "application": candidate.name, "error": "Window data is unavailable."}
    state_result = _window_records_state_result(candidate.name, records)
    if state_result is not None:
        return state_result
    window = _choose_window(records, window_id, prefer_minimized=False)
    if window is None:
        return _window_selection_failure(candidate.name, records, window_id)
    if keep_position:
        actual = _measured_window_bounds(window)
        if actual is None:
            return {"status": "measurement_unavailable", "verified": False, "application": candidate.name,
                    "window_id": window.get("window_id"), "error": "Current window position could not be measured."}
        x, y = int(actual.get("x", 0)), int(actual.get("y", 0))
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
    refreshed = None
    def refresh_matches() -> bool:
        nonlocal refreshed
        refreshed = _refresh_window(candidate, window)
        if refreshed is None:
            return False
        state_result = _window_records_state_result(candidate.name, refreshed)
        if state_result is not None:
            return False
        return _measured_window_bounds(refreshed) is not None
    _wait_until(refresh_matches, timeout=_VERIFY_TIMEOUT_S)
    if refreshed is not None:
        state_result = _window_records_state_result(candidate.name, refreshed)
        if state_result is not None:
            return state_result
    actual = _measured_window_bounds(refreshed) if refreshed is not None else None
    if refreshed is None or actual is None:
        return {
            "status": "measurement_unavailable",
            "verified": False,
            "movement_verified": False,
            "layout_verified": False,
            "actual_bounds": None,
            "application": candidate.name,
            "window_id": window.get("window_id"),
            "error": "The native window position and size could not both be measured after dispatch.",
        }
    state_result = _window_records_state_result(candidate.name, refreshed)
    if state_result is not None:
        return state_result
    classification = _classify_window_geometry(actual, clamped, tolerance=0)
    movement_matches = classification["movement_verified"]
    layout_matches = classification["layout_verified"]
    return {
        **classification,
        "application": candidate.name,
        "window_id": window.get("window_id"),
        "position": "custom",
        "bounds": clamped,
        "actual_bounds": actual,
        "window": _window_view(refreshed, candidate.name),
        "result": result,
        **(
            {
                "error": "The window reached the requested position, but its measured size did not match the requested bounds."
                if movement_matches
                else "The measured window geometry did not reach the requested bounds."
            }
            if not layout_matches
            else {}
        ),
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
    records = _candidate_window_records(candidate)
    if records is None:
        return {"status": "error", "verified": False, "application": candidate.name, "error": "Window data is unavailable."}
    state_result = _window_records_state_result(candidate.name, records)
    if state_result is not None:
        return state_result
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
        state_result = _window_records_state_result(candidate.name, refreshed)
        if state_result is not None:
            return state_result
        target = refreshed
    # Activate the application and raise the exact window.
    script = _script(
        '''
        set appName to item 1 of parts
        set expectedBundle to item 2 of parts
        set expectedPid to (item 3 of parts as integer)
        set expectedIndex to (item 4 of parts as integer)
        set expectedTitle to item 5 of parts
        set processRef to missing value
        set processMatches to {}
        set windowList to {}
        set targetWindow to missing value
        set currentTitle to ""
        set focusResult to false
        tell application "System Events"
          if (my expectedPid) < 1 then return "STALE"
          set my processMatches to get every application process whose unix id is (my expectedPid)
          if (count of (my processMatches)) is not 1 then return "STALE"
          set my processRef to item 1 of (my processMatches)
          if (name of (my processRef)) is not (my appName) then return "STALE"
          if (my expectedBundle) is not "" then
            try
              if (bundle identifier of (my processRef)) is not (my expectedBundle) then return "STALE"
            on error
              return "STALE"
            end try
          end if
          set my windowList to windows of (my processRef)
          if (count of (my windowList)) < (my expectedIndex) then return "STALE"
          set my targetWindow to item (my expectedIndex) of (my windowList)
          try
            set my currentTitle to (get name of (my targetWindow)) as text
          on error
            return "STALE"
          end try
          if (my currentTitle) is not (my expectedTitle) then return "STALE"
          try
            set visible of (my processRef) to true
          end try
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
        [
            getattr(candidate, "process_name", None) or candidate.name,
            candidate.bundle_id or "",
            int(target.get("pid") or candidate.pid or 0),
            int(target.get("index", 0)),
            str(target.get("title", "")),
        ],
        timeout=_APPLE_SCRIPT_TIMEOUT_S,
    )
    if code != 0:
        detail = err or out or "The window could not be focused."
        return {
            "status": _native_error_state(detail),
            "verified": False,
            "application": candidate.name,
            "window_id": target.get("window_id"),
            "error": detail,
        }
    if out == "STALE":
        return {
            "status": "stale",
            "verified": False,
            "application": candidate.name,
            "window_id": target.get("window_id"),
            "error": "The resolved application or window identity changed before focus.",
        }
    if out != "true":
        return {
            "status": "unverified",
            "verified": False,
            "application": candidate.name,
            "window_id": target.get("window_id"),
            "error": "The window could not be focused.",
        }
    refreshed = _refresh_window(candidate, target)
    if refreshed is None:
        return {"status": "error", "verified": False, "application": candidate.name, "error": "Could not re-read the focused window."}
    state_result = _window_records_state_result(candidate.name, refreshed)
    if state_result is not None:
        return state_result
    foreground, foreground_error = _frontmost_record()
    if foreground is None:
        detail = foreground_error or "Foreground application inspection failed."
        return {
            "status": _native_error_state(detail),
            "verified": False,
            "application": candidate.name,
            "window_id": target.get("window_id"),
            "error": detail,
        }
    expected_pid = target.get("pid") or candidate.pid
    identity_matches = (
        foreground.get("name") == candidate.name
        and foreground.get("pid") == expected_pid
        and (
            not candidate.bundle_id
            or str(foreground.get("bundle_id") or "").casefold() == candidate.bundle_id.casefold()
        )
        and foreground.get("frontmost") is True
        and foreground.get("visible") is True
        and refreshed.get("frontmost") is True
        and refreshed.get("minimized") is False
        and refreshed.get("visible") is True
    )
    if not identity_matches:
        return {
            "status": "unverified",
            "verified": False,
            "application": candidate.name,
            "window_id": target.get("window_id"),
            "error": "The selected window's focused and visible state could not be verified.",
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

    record, err = _frontmost_record()
    if record is None:
        detail = err or "No foreground application is available."
        return {
            "status": _native_error_state(detail),
            "verified": False,
            "error": detail,
        }
    app_name = record["name"]
    data = _window_records(
        app_name,
        bundle_id=record.get("bundle_id"),
        pid=record.get("pid"),
    )
    if data is None:
        return {"status": "enumeration_failed", "verified": False, "application": app_name, "error": "Active window data is unavailable."}
    state_result = _window_records_state_result(app_name, data)
    if state_result is not None:
        return state_result
    front = _choose_window(data, None)
    if front is None:
        return {
            "status": "ambiguous",
            "verified": False,
            "application": app_name,
            "error": "The frontmost window could not be identified unambiguously.",
        }
    window = _window_view(front, app_name)
    try:
        from friday.macos.desktop_context import filter_sensitive_title

        safe_title, _ = filter_sensitive_title(str(window.get("title") or ""))
    except Exception:
        safe_title = str(window.get("title") or "")
    safe_title = _redact_title(app_name, safe_title)
    return {
        "status": "ok",
        "verified": True,
        "application": app_name,
        "bundle_id": record.get("bundle_id"),
        "pid": record.get("pid"),
        "window_id": window.get("window_id"),
        "window_title": safe_title,
        "title": safe_title,
        "position": window.get("position"),
        "size": window.get("size"),
        "minimized": window.get("minimized"),
        "fullscreen": window.get("fullscreen"),
        "state": window.get("state"),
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
