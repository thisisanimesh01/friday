"""Resolve the reviewed Git range without relying on runner-specific defaults."""

import os
import subprocess

NULL_SHA = "0" * 40


def git(*args: str) -> bytes:
    return subprocess.check_output(["git", *args])


def reviewed_range() -> tuple[str, str]:
    head = os.environ.get("HEAD_SHA") or "HEAD"
    base = os.environ.get("BASE_SHA")
    if not base or base == NULL_SHA:
        base = "origin/main"
    return git("merge-base", base, head).decode().strip(), git("rev-parse", head).decode().strip()
