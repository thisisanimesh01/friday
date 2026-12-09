"""Redacted credential and private-artifact checks for changes and commit history."""

import re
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
PRIVATE_EXTENSIONS = {
    ".wav", ".mp3", ".m4a", ".ogg", ".flac", ".aiff", ".mov", ".mp4", ".webm",
    ".png", ".jpeg", ".jpg", ".heic", ".gif", ".db", ".sqlite", ".sqlite3",
    ".onnx", ".safetensors", ".gguf", ".pt", ".pth", ".npy", ".npz", ".pkl", ".ckpt",
    ".pem", ".key", ".log",
}
PRIVATE_DIRS = {"audio_samples", "recordings", "transcripts", "screenshots", "models", ".ssh", ".aws"}
ENV_TEMPLATES = {".env.example", ".env.sample", ".env.template"}


def disallowed_path(name: str) -> bool:
    path = PurePosixPath(name.lower())
    return (
        (path.name.startswith(".env") and path.name not in ENV_TEMPLATES)
        or path.suffix in PRIVATE_EXTENSIONS
        or bool(PRIVATE_DIRS.intersection(path.parts[:-1]))
        or bool(re.fullmatch(r"(?:private[_-])?(?:transcript|recording|screenshot)(?:[_-].+)?", path.stem))
    )


def sensitive_lines(diff: bytes) -> list[int]:
    lines = []
    in_hunk = False
    for number, line in enumerate(diff.splitlines(), 1):
        if line.startswith(b"diff --git "):
            in_hunk = False
        elif line.startswith(b"@@ "):
            in_hunk = True
        elif in_hunk and line.startswith(b"+") and any(rule.search(line[1:]) for rule in SIGNATURES):
            lines.append(number)
    return lines


def path_count(raw: bytes) -> int:
    return sum(disallowed_path(name.decode(errors="surrogateescape"))
               for name in raw.split(b"\0") if name)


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
