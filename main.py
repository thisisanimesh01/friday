"""Backward-compatible entry point for `python3 main.py`."""

import os
import sys

_ROOT = os.path.dirname(os.path.abspath(__file__))
_SRC = os.path.join(_ROOT, "src")

# Ensure 'src' is on sys.path so 'friday' package is resolvable
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from friday.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())

