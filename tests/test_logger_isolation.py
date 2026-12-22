"""Logging works without a writable installation and isolates child processes."""

import logging
import os
import subprocess
import sys
from pathlib import Path

from friday import _storage
from friday.logger import LOG_FILE, _PrivateModeFileHandler


def test_log_write_does_not_require_a_writable_installation(monkeypatch):
    open_log = _PrivateModeFileHandler._open

    def check_path(handler):
        assert handler.baseFilename == str(LOG_FILE)
        assert LOG_FILE.parent == _storage.ROOT
        return open_log(handler)

    monkeypatch.setattr(_PrivateModeFileHandler, "_open", check_path)
    monkeypatch.setattr("friday.runtime_mode.is_private_mode", lambda: False)

    handler = _PrivateModeFileHandler(LOG_FILE, delay=True)
    try:
        assert handler.stream is None
        handler.emit(logging.LogRecord(
            "logger-isolation", logging.ERROR, "", 0, "synthetic marker", (), None,
        ))
        assert handler.stream is not None
    finally:
        handler.close()


def test_child_logger_uses_its_own_disposable_root(tmp_path):
    script = tmp_path / "test_log_child.py"
    script.write_text(
        "from friday import _storage\nfrom friday.logger import LOG_FILE\n"
        "assert LOG_FILE.parent == _storage.ROOT\nprint(LOG_FILE)\n"
    )
    child = subprocess.run(
        [sys.executable, "-B", str(script)],
        env={**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src")},
        capture_output=True,
        text=True,
        check=True,
    )
    assert child.stdout.strip() != str(LOG_FILE)
