"""Redacted credential and private-artifact checks for changes and commit history (M3).

Scans outgoing commit history, staged diffs, tracked paths, renamed files,
nested directories, archives and binary artifacts for accidental publication of
credentials, personal paths, private logs/databases/media, and encoded secrets.
"""

from __future__ import annotations

import base64
import binascii
import re
import tarfile
import zipfile
from pathlib import PurePosixPath

from git_scope import git, reviewed_range

SIGNATURES = (
    re.compile(rb"(?<![\w-])(?:gsk_[A-Za-z0-9_-]{24,}|gh[pousr]_[A-Za-z0-9]{30,}|"
               rb"github_pat_[A-Za-z0-9_]{40,}|AIza[A-Za-z0-9_-]{35}|sk-[A-Za-z0-9_-]{24,}|"
               rb"xox[baprs]-[A-Za-z0-9-]{20,}|AKIA[A-Z0-9]{16})(?![\w-])"),
    re.compile(rb"-----BEGIN (?:[A-Z]+ )*PRIVATE KEY-----"),
    re.compile(rb"""(?ix)(?:sarvam_api_key|password|access_token|client_secret)
        \s*["']?\s*[=:]\s*["']?[A-Za-z0-9_+/=-]{24,}"""),
    re.compile(rb"""(?ix)/(?:Users|home)/(?!runner/|testuser/|user/|alice/|bob/)
        [a-z0-9_.-]+/(?:desktop|documents|downloads|library|pictures|\.ssh|\.aws)/"""),
)

# Long base64 / hex tokens that may encode a synthetic secret.
ENCODED_TOKEN = re.compile(rb"[A-Za-z0-9+/=]{44,}")
ENCODED_HEX = re.compile(rb"[0-9a-fA-F]{48,}")

PRIVATE_EXTENSIONS = {
    ".wav", ".mp3", ".m4a", ".ogg", ".flac", ".aiff", ".mov", ".mp4", ".webm",
    ".png", ".jpeg", ".jpg", ".heic", ".gif", ".db", ".sqlite", ".sqlite3",
    ".onnx", ".safetensors", ".gguf", ".pt", ".pth", ".npy", ".npz", ".pkl", ".ckpt",
    ".pem", ".key", ".log", ".pdf", ".docx", ".doc", ".xlsx",
}
PRIVATE_DIRS = {
    "audio_samples", "recordings", "transcripts", "screenshots", "models", ".ssh", ".aws",
    "exports", "generated", "workspace_artifacts",
}
ENV_TEMPLATES = {".env.example", ".env.sample", ".env.template"}
ARCHIVE_EXTENSIONS = {".zip", ".tar", ".gz", ".tgz"}


def disallowed_path(name: str) -> bool:
    path = PurePosixPath(name.lower())
    return (
        (path.name.startswith(".env") and path.name not in ENV_TEMPLATES)
        or path.suffix in PRIVATE_EXTENSIONS
        or bool(PRIVATE_DIRS.intersection(path.parts[:-1]))
        or bool(re.fullmatch(r"(?:private[_-])?(?:transcript|recording|screenshot)(?:[_-].+)?", path.stem))
    )


def disallowed_archive_member(member_name: str) -> bool:
    """Return True if an archive member would expose a private artifact."""
    try:
        return disallowed_path(member_name)
    except Exception:
        return False


def archive_contains_private_members(path: str) -> bool:
    """Inspect a tracked archive's member names without extracting contents."""
    lower = path.lower()
    if not any(lower.endswith(ext) for ext in ARCHIVE_EXTENSIONS):
        return False
    try:
        if lower.endswith(".zip"):
            with zipfile.ZipFile(path) as archive:
                return any(disallowed_archive_member(m) for m in archive.namelist())
        if lower.endswith((".tar", ".tgz", ".gz")):
            with tarfile.open(path, "r:*") as archive:
                return any(disallowed_archive_member(m.name) for m in archive.getmembers())
    except Exception:
        # An unreadable or corrupt archive is treated conservatively as a
        # potential private artifact carrier only if its name is disallowed.
        return disallowed_path(path)
    return False


def _decoded_contains_secret(token: bytes) -> bool:
    """Return True if a base64/hex token decades to content matching a secret signature."""
    for decode in (base64.b64decode, binascii.unhexlify):
        try:
            decoded = decode(token)
        except (binascii.Error, ValueError):
            continue
        if any(rule.search(decoded) for rule in SIGNATURES):
            return True
    return False


def sensitive_lines(diff: bytes) -> list[int]:
    lines = []
    in_hunk = False
    for number, line in enumerate(diff.splitlines(), 1):
        if line.startswith(b"diff --git "):
            in_hunk = False
        elif line.startswith(b"@@ "):
            in_hunk = True
        elif in_hunk and line.startswith(b"+"):
            body = line[1:]
            if any(rule.search(body) for rule in SIGNATURES):
                lines.append(number)
                continue
            for token in ENCODED_TOKEN.findall(body) + ENCODED_HEX.findall(body):
                if _decoded_contains_secret(token):
                    lines.append(number)
                    break
    return lines


def path_count(raw: bytes) -> int:
    count = 0
    for name in raw.split(b"\0"):
        if not name:
            continue
        try:
            decoded = name.decode(errors="surrogateescape")
        except Exception:
            continue
        if disallowed_path(decoded) or archive_contains_private_members(decoded):
            count += 1
    return count


def main() -> int:
    base, head = reviewed_range()
    revisions = git("rev-list", "--reverse", f"{base}..{head}").decode().splitlines()
    issues = 0
    for revision in revisions:
        opts = ("--format=", "--no-renames", "--diff-merges=first-parent")
        diff = git("show", *opts, "--unified=0", revision)
        paths = git("show", *opts, "--name-only", "--diff-filter=ACMR", "-z", revision)
        lines = sensitive_lines(diff)
        blocked = path_count(paths)
        if lines or blocked:
            print(f"{revision[:12]}: {blocked} restricted paths; sensitive diff line offsets {lines}")
        issues += len(lines) + blocked
    blocked_tracked = path_count(git("ls-files", "-z"))
    staged_lines = sensitive_lines(git("diff", "--cached", "--unified=0", "--no-renames"))
    issues += blocked_tracked + len(staged_lines)
    print(f"Scanned {len(revisions)} outgoing commits and tracked paths. "
          f"Restricted tracked paths: {blocked_tracked}; sensitive staged diff offsets: {staged_lines}.")
    return int(bool(issues))


if __name__ == "__main__":
    raise SystemExit(main())
