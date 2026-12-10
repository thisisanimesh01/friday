"""Legacy command entrypoints using the workspace execution boundary."""

from friday.sandbox.workspace_io import operate

_UNAVAILABLE = "This file operation is unavailable through FRIDAY."


def create_file(name: str, content: str) -> str:
    result = operate("write", path=name, content=content)
    return result.get("error", "File created successfully.")


def read_file(name: str) -> str:
    result = operate("read", path=name)
    return result.get("error", result.get("content", ""))


def list_files() -> list:
    result = operate("list")
    return [entry["path"] for entry in result.get("entries", [])]


def create_folder(folder_name):
    result = operate("mkdir", path=folder_name)
    return result.get("error", "Folder created inside workspace.")


def open_file(name: str) -> str:
    return _UNAVAILABLE


def delete_file(name: str, confirm: bool = False) -> str:
    return _UNAVAILABLE


def restore_file(name: str) -> str:
    return _UNAVAILABLE


def delete_folder(folder_name, confirm=False):
    return _UNAVAILABLE


def empty_trash() -> str:
    return _UNAVAILABLE


def list_trash() -> list:
    return []
