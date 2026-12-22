"""logger.py — Centralized logging for Friday.

Design Principles (Milestone 8.8):
- Terminal: Clean by default. Warnings, timestamps, stack traces, and HTTP errors are
  suppressed from user interactive terminals.
  Only user-facing conversational outputs appear in the interactive session.
  When --debug or --verbose is active, console output is enabled for troubleshooting.
- Log file: Rotating local log file (`friday.log`, max 5MB, 3 backups) with automatic
  redaction of API keys, tokens, and sensitive patterns.
- Private mode: Suppresses file persistence entirely (neither logs nor cache written).
"""

from __future__ import annotations

import logging
import os
import re
from logging.handlers import RotatingFileHandler
from pathlib import Path

from friday import _storage

if _storage.MODE == "production":
    LOG_FILE = Path.home() / "Library" / "Logs" / "Friday" / "friday.log"
else:
    LOG_FILE = _storage.ROOT / "friday.log"

# ── Redaction filter for file logs ───────────────────────────────────────────
_SECRET_PATTERNS = [
    (re.compile(r"(gsk_[a-zA-Z0-9_-]{20,})"), "[REDACTED_GROQ_KEY]"),
    (re.compile(r"(AIza[a-zA-Z0-9_-]{30,})"), "[REDACTED_GEMINI_KEY]"),
    (re.compile(r"(ghp_[a-zA-Z0-9]{30,})"), "[REDACTED_GITHUB_KEY]"),
    (re.compile(r"(github_pat_[a-zA-Z0-9_]{50,})"), "[REDACTED_GITHUB_PAT]"),
    (re.compile(r"(sk-[a-zA-Z0-9_-]{20,})"), "[REDACTED_API_KEY]"),
    (re.compile(r"(Bearer\s+[a-zA-Z0-9_\-\.]{20,})", re.IGNORECASE), "Bearer [REDACTED_TOKEN]"),
    (re.compile(r"(\b[0-9]{9,10}:[a-zA-Z0-9_-]{30,}\b)"), "[REDACTED_TELEGRAM_BOT]"),
]


class _RedactingFormatter(logging.Formatter):
    """Formatter that redacts secrets and credentials from logged messages."""

    def format(self, record: logging.LogRecord) -> str:
        s = super().format(record)
        for pattern, replacement in _SECRET_PATTERNS:
            s = pattern.sub(replacement, s)
        return s


formatter = _RedactingFormatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")


class _PrivateModeFileHandler(RotatingFileHandler):
    """RotatingFileHandler that refuses to persist logs during private mode."""

    def emit(self, record: logging.LogRecord) -> None:
        from friday.runtime_mode import is_private_mode

        if is_private_mode():
            return
        try:
            _storage.check_mode()
            super().emit(record)
        except OSError:
            # A missing or unwritable log destination must not stop a turn.
            return

    def _open(self):
        Path(self.baseFilename).parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        return super()._open()


# ── File handler: 5MB rotating file log ───────────────────────────────────────
file_handler = _PrivateModeFileHandler(
    LOG_FILE,
    maxBytes=5 * 1024 * 1024,
    backupCount=3,
    encoding="utf-8",
    delay=True,
)
file_handler.setLevel(logging.DEBUG)
file_handler.setFormatter(formatter)


# ── Console filter: clean terminal unless --debug or --verbose ────────────────
class _TerminalSilenceFilter(logging.Filter):
    """Suppresses all diagnostic logging from terminal output unless DEBUG or VERBOSE is enabled."""

    def filter(self, record: logging.LogRecord) -> bool:
        debug_active = os.getenv("FRIDAY_DEBUG", "0").strip().lower() in ("1", "true", "yes")
        verbose_active = os.getenv("FRIDAY_VERBOSE", "0").strip().lower() in ("1", "true", "yes")

        if debug_active or verbose_active:
            # Under debug/verbose, still filter out excessive 3rd-party HTTP wire dumps
            name = record.name or ""
            if any(name.startswith(p) for p in ("httpx", "httpcore", "urllib3", "filelock")):
                return record.levelno >= logging.WARNING
            return True

        # In standard interactive mode, silence diagnostic logs from stdout/stderr.
        # Errors affecting operations are reported conversationally through the app.
        return False


console_handler = logging.StreamHandler()
console_handler.setLevel(logging.INFO)
console_handler.setFormatter(formatter)
console_handler.addFilter(_TerminalSilenceFilter())

# ── Root logger configuration ────────────────────────────────────────────────
root = logging.getLogger()
root.setLevel(logging.INFO)
root.handlers.clear()
root.addHandler(file_handler)
root.addHandler(console_handler)

# ── Explicitly silence noisy loggers ──────────────────────────────────────────
_NOISY_PREFIXES = (
    "httpx", "httpcore", "urllib3", "groq", "requests",
    "sentence_transformers", "transformers", "huggingface_hub",
    "filelock", "asyncio",
)
for _noisy in _NOISY_PREFIXES:
    logging.getLogger(_noisy).setLevel(logging.ERROR)


def configure_logging(debug: bool = False, verbose: bool = False) -> None:
    """Dynamically update logging verbosity."""
    if debug:
        os.environ["FRIDAY_DEBUG"] = "1"
        root.setLevel(logging.DEBUG)
        file_handler.setLevel(logging.DEBUG)
        console_handler.setLevel(logging.DEBUG)
    elif verbose:
        os.environ["FRIDAY_VERBOSE"] = "1"
        root.setLevel(logging.INFO)
        console_handler.setLevel(logging.INFO)
    else:
        root.setLevel(logging.INFO)
        console_handler.setLevel(logging.CRITICAL)  # Silence standard console logs


def get_logger(name: str) -> logging.Logger:
    """Return a named logger that propagates to root handlers."""
    named_logger = logging.getLogger(name)
    named_logger.setLevel(logging.DEBUG)
    named_logger.propagate = True
    return named_logger

