"""One foreground confirmation for one production mutation."""
import os
import secrets
import select
import threading
import time

from friday import _storage
from friday._storage import StorageIsolationError


def _confirm(operation, target, deadline):
    # Do not use stdin, model responses, CLI flags or inherited secrets.
    if not os.isatty(0) or os.tcgetpgrp(0) != os.getpgrp():
        return False
    code = secrets.token_hex(4)
    fd = os.open("/dev/tty", os.O_RDWR | os.O_NOCTTY)
    try:
        if os.tcgetpgrp(fd) != os.getpgrp():
            return False
        prompt = (f"\nFRIDAY production memory — {operation} {ascii(target)}\n"
                  f"Type DELETE {code} within 30 seconds to approve, or Enter to cancel\n")
        os.write(fd, prompt.encode())
        if not select.select([fd], [], [], max(0, deadline - time.monotonic()))[0]:
            return False
        return (os.read(fd, 128) == f"DELETE {code}\n".encode()
                and os.tcgetpgrp(fd) == os.getpgrp())
    finally:
        os.close(fd)


_prompt = threading.Lock()


def request(operation, target, path):
    _storage.check_mode()
    if _storage.MODE != "production" or threading.current_thread() is not threading.main_thread():
        raise StorageIsolationError("Production approval unavailable")
    identity = _storage.validate(path)
    if identity is None:
        raise StorageIsolationError("No existing database to delete from")
    if not _prompt.acquire(blocking=False):
        raise StorageIsolationError("Confirmation already pending")
    deadline = time.monotonic() + 30
    try:
        accepted = _confirm(operation, target, deadline)
    except OSError:
        accepted = False
    finally:
        _prompt.release()
    if not accepted:
        raise StorageIsolationError("Deletion cancelled or owner terminal unavailable")

    # Never register a process-wide grant. A failed comparison also burns it.
    owner = threading.get_ident()
    lock = threading.Lock()

    def consume(action, subject, database):
        nonlocal accepted
        with lock:
            valid, accepted = accepted, False
        if (not valid or threading.get_ident() != owner or time.monotonic() >= deadline
                or (action, subject, database) != (operation, target, path)
                or _storage.validate(database) != identity):
            raise StorageIsolationError("Invalid or expired deletion approval")

    return consume
