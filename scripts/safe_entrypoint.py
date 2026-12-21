#!/usr/bin/env python3
"""Safe entrypoint for standalone FRIDAY scripts and benchmarks.

Standalone scripts (benchmarks, dry runs, audits) are **not** run through
``tests/conftest.py``, so nothing turns on isolation for them automatically.
Running such a script directly therefore exercises the *production* path with
**no** guard, which is how a benchmark or dry run can accidentally change the
real Mac (appearance, volume, apps, Terminal, ...).

Import and call :func:`enable_isolation` **before** importing ``friday`` (and
before any adapter becomes reachable) so the OS execution boundary is guarded
for the whole process and inherited by child processes.

Usage (at the very top of a script, before ``from friday...``)::

    import os, sys
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
    from safe_entrypoint import enable_isolation
    enable_isolation()

This is FRIDAY *process* isolation only. It is not an OS sandbox and does not
constrain an independent coding agent running its own shell.
"""

from __future__ import annotations

import os
import sys


def enable_isolation() -> bool:
    """Force ``FRIDAY_TEST_MODE`` on, establish the verified disposable state
    root, and install the guard. Idempotent.

    Must be called before importing ``friday`` so that import-time database
    initialization targets verified disposable storage, never the owner's real
    memory database.
    """
    os.environ["FRIDAY_TEST_MODE"] = "1"
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    src = os.path.join(root, "src")
    if src not in sys.path:
        sys.path.insert(0, src)
    from friday import isolation

    # Establish the verified disposable root before any friday memory module
    # is imported, so DB = resolve_db_path(None) targets disposable storage.
    from friday.memory.local import _establish_verified_disposable_root

    _establish_verified_disposable_root()

    return isolation.install()


if __name__ == "__main__":
    # Allow ``python scripts/safe_entrypoint.py`` to self-check safely.
    installed = enable_isolation()
    from friday import isolation

    print(
        "isolation installed:",
        installed,
        "| test_mode:",
        isolation.is_test_mode(),
    )
