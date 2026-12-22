#!/usr/bin/env python3
"""Standalone generator for the Phase 2 M1 English-only voice audition extension.

Writes English audition samples and a benchmark summary under
``~/Desktop/friday_workspace/voice_auditions/english/``.

This is a file-rendering evaluation runner: it synthesizes text to WAV files in
the authorized workspace only. It does NOT play audio, change system settings,
download weights, or touch protected folders, so the physical-control isolation
guard (which simulates ``say``/audio playback) is intentionally not installed
here; automated tests run under that guard via ``tests/conftest.py``. Weights
are never downloaded automatically. For the neural Pocket TTS voice, set
``FRIDAY_POCKET_BIN`` to a standalone ``pocket-tts`` binary already on disk
(optional: ``FRIDAY_POCKET_VOICE``, ``FRIDAY_POCKET_LANG``,
``FRIDAY_POCKET_MODEL_DIR``, ``FRIDAY_POCKET_DISK_MB``).
"""

from __future__ import annotations

import argparse
import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(_ROOT, "src"))

from friday.audio import voice_audition as va  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate English-only female voice auditions and benchmarks."
    )
    parser.add_argument("--out-dir", default=None, help="Override the English output directory.")
    parser.add_argument("--no-benchmark", action="store_true", help="Skip benchmarking.")
    parser.add_argument(
        "--comparator-only", action="store_true",
        help="Only audition the prior-baseline comparator (Samantha).",
    )
    args = parser.parse_args(argv)

    out_dir = va.Path(args.out_dir) if args.out_dir else None
    candidates = va.ENGLISH_COMPARATOR if args.comparator_only else (va.ENGLISH_SHORTLIST + va.ENGLISH_COMPARATOR)
    results, _benchmarks, summary = va.run_english_audition(
        candidates=candidates, out_dir=out_dir, with_benchmark=not args.no_benchmark
    )
    ok = sum(1 for r in results if r.ok)
    print(f"English auditions: {ok}/{len(results)} samples written.")
    print(summary)
    return 0 if ok > 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
