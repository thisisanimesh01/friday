"""Check all production files and reject new diagnostics against the merge base."""

import io
import json
import subprocess
import tarfile
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from git_scope import git, reviewed_range


def findings(root: Path) -> Counter:
    result = subprocess.run(
        ["ruff", "check", "--no-cache", "--output-format", "json", "main.py", "src"],
        cwd=root, check=False, capture_output=True, text=True,
    )
    if result.returncode not in (0, 1):
        raise RuntimeError(f"Ruff could not complete (exit {result.returncode}).")
    return Counter(
        (str(Path(item["filename"]).relative_to(root)), item["code"], item["message"])
        for item in json.loads(result.stdout)
    )


def main() -> int:
    base, _ = reviewed_range()
    actual = findings(Path.cwd())
    with TemporaryDirectory() as temporary:
        root = Path(temporary).resolve()
        with tarfile.open(fileobj=io.BytesIO(git("archive", base, "src", "main.py", "pyproject.toml"))) as archive:
            archive.extractall(root, filter="data")
        baseline = findings(root)
    new = actual - baseline
    print(f"Production Ruff findings: {actual.total()} current, {baseline.total()} baseline, {new.total()} new.")
    for (path, code, message), count in sorted(new.items()):
        print(f"{path}: {code} {message} ({count})")
    return int(bool(new))


if __name__ == "__main__":
    raise SystemExit(main())
