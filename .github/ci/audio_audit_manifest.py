"""Emit the published optional audio extra without installing FRIDAY or models."""

from pathlib import Path

import tomllib

manifest = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))
print("\n".join(manifest["project"]["optional-dependencies"]["audio"]))
