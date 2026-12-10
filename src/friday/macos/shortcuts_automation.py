"""Privacy-safe Shortcuts discovery with fail-closed execution."""

from __future__ import annotations

import subprocess
import unicodedata
from pathlib import Path

from friday.security.privacy_guard import references_protected_location

MAX_NAMES = 100
MAX_NAME_LENGTH = 128


def _valid_name(name: str) -> bool:
    return (
        type(name) is str
        and 1 <= len(name) <= MAX_NAME_LENGTH
        and name.isprintable()
        and name == name.strip()
        and not references_protected_location(name)
    )


def _name_key(name: str) -> str:
    return unicodedata.normalize("NFKC", name).casefold()


class ShortcutsManager:
    """Lists installed names. Legacy approvals confer no execution permission."""

    def __init__(self, approvals_file: Path | None = None):
        # Preserve callers and leave any legacy approval file untouched.
        self.approvals_file = approvals_file

    def _discover(self) -> list[str] | dict:
        try:
            result = subprocess.run(
                ["/usr/bin/shortcuts", "list"], capture_output=True, text=True, timeout=5, check=False,
            )
        except subprocess.TimeoutExpired:
            return {"status": "unverified", "error": "Shortcut discovery timed out."}
        except (OSError, UnicodeError):
            return {"status": "unverified", "error": "Shortcut discovery is unavailable."}
        if result.returncode:
            return {"status": "unverified", "error": "macOS did not return a shortcut inventory."}
        names = result.stdout.splitlines()
        if len(names) > MAX_NAMES:
            return {"status": "unverified", "error": "Shortcut inventory exceeds the supported size."}
        return [name for name in names if _valid_name(name)]

    def list_installed_shortcuts(self) -> list[str]:
        available = self._discover()
        return available if isinstance(available, list) else []

    def get_shortcut_status(self, name: str) -> dict:
        if not _valid_name(name):
            return {"installed": False, "approved": False, "status": "invalid_name"}
        available = self._discover()
        if isinstance(available, dict):
            return {**available, "installed": False, "approved": False}
        equivalents = [label for label in available if _name_key(label) == _name_key(name)]
        if len(equivalents) > 1:
            return {"installed": False, "approved": False, "status": "ambiguous"}
        installed = equivalents == [name]
        return {
            "installed": installed,
            "approved": False,
            "status": "definition_unverified" if installed else "not_found",
        }

    def approve_shortcut(self, shortcut_name: str, **kwargs) -> dict:
        return {"status": "unsupported", "error": "Shortcuts approval requires a verifiable workflow definition."}

    def revoke_shortcut(self, name: str) -> dict:
        return {"status": "unsupported", "error": "Legacy shortcut approvals do not grant execution permission."}

    def list_all_shortcuts(self, approved_only: bool = False) -> list[dict] | dict:
        if approved_only:
            return []
        available = self._discover()
        if isinstance(available, dict):
            return available
        return [{"name": name, "approved": False} for name in available]

    def run_shortcut(
        self,
        name: str,
        input_path: str | Path | None = None,
        output_filename: str | None = None,
        dry_run: bool = False,
        timeout_s: float = 10.0,
    ) -> dict:
        if not _valid_name(name):
            return {"status": "unsupported", "error": "Shortcut name is invalid or references a protected location."}
        if input_path is not None or output_filename is not None:
            return {"status": "unsupported", "error": "Shortcut file inputs and outputs are unavailable."}
        # Inventory proves only a title. Confirmation cannot bind that title
        # to a definition or ensure that the definition stays unchanged.
        return {"status": "unsupported", "error": "Shortcut execution is unavailable because its workflow cannot be verified."}
