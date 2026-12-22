"""Legacy command entrypoints using the workspace execution boundary.

All file read/write operations pass through the centralized fail-closed
filesystem authorization in ``friday.security.privacy_guard`` before reaching
the workspace execution boundary. Protected-directory denial always overrides
authorization.
"""

from friday.sandbox.workspace_io import operate
from friday.security import privacy_guard
from friday.security.privacy_guard import (
    AuthorizationDecision,
    authorize_filesystem_operation,
)

_UNAVAILABLE = "This file operation is unavailable through FRIDAY."


def _authorized_path(name: str) -> str:
    """Resolve a user-supplied name against the authorized workspace root so
    relative and traversal paths are evaluated at their real target."""
    return str(privacy_guard.WORKSPACE_ROOT / name)


def _authorize(name: str, operation: str) -> str | None:
    """Return a sanitized denial message when the operation is not authorized,
    otherwise None."""
    decision = authorize_filesystem_operation(_authorized_path(name), operation)
    if decision is not AuthorizationDecision.ALLOWED:
        return f"File {operation} is not authorized for this location."
    return None


def create_file(name: str, content: str) -> str:
    denial = _authorize(name, "write")
    if denial is not None:
        return denial
    result = operate("write", path=name, content=content)
    return result.get("error", "File created successfully.")


def read_file(name: str) -> str:
    denial = _authorize(name, "read")
    if denial is not None:
        return denial
    result = operate("read", path=name)
    return result.get("error", result.get("content", ""))


def list_files() -> list:
    denial = _authorize(str(privacy_guard.WORKSPACE_ROOT), "list")
    if denial is not None:
        return []
    result = operate("list")
    return [entry["path"] for entry in result.get("entries", [])]


def create_folder(folder_name: str) -> str:
    denial = _authorize(folder_name, "write")
    if denial is not None:
        return denial
    result = operate("mkdir", path=folder_name)
    return result.get("error", "Folder created inside workspace.")


def open_file(name: str) -> str:
    return _UNAVAILABLE


def delete_file(name: str, confirm: bool = False) -> str:
    return _UNAVAILABLE


def restore_file(name: str) -> str:
    return _UNAVAILABLE


def delete_folder(folder_name: str, confirm=False) -> str:
    return _UNAVAILABLE


def empty_trash() -> str:
    return _UNAVAILABLE


def list_trash() -> list:
    return []
