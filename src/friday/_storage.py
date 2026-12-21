"""Process-bound storage policy. Environment hints can restrict, never grant."""
import atexit
import os
import shutil
import sqlite3
import stat
import sys
import tempfile
from pathlib import Path


class StorageIsolationError(PermissionError):
    """No verified database for this request."""


PRODUCTION = Path(__file__).absolute().parent / "memory.db"
_FLAGS = ("FRIDAY_TEST_MODE", "FRIDAY_DRY_RUN", "CI")
_MARKER = "FRIDAY_DISPOSABLE_MODE"


def _mode():
    flags = [os.getenv(k, "").strip().lower() for k in _FLAGS]
    if any(v not in ("", "0", "false", "no", "off", "1", "true", "yes", "on")
           for v in flags):
        raise StorageIsolationError("Invalid automation flag")
    test, dry, ci = [v in ("1", "true", "yes", "on") for v in flags]
    inherited = os.getenv(_MARKER)
    if inherited not in (None, "test", "dry-run"):
        raise StorageIsolationError("Invalid storage mode")
    entry = Path(sys.argv[0] if sys.argv else "")
    if (dry or inherited == "dry-run" or {"--dry-run", "--conversation-test"} & set(sys.argv)
            or "dry_run" in entry.stem or "benchmark" in entry.stem):
        return "dry-run"
    if (test or ci or inherited or "pytest" in sys.modules or "PYTEST_CURRENT_TEST" in os.environ
            or "tests" in entry.absolute().parts or entry.name.startswith(("test_", "pytest", "unittest"))):
        return "test"
    return "production"


def _identity(path):
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o022:
        raise StorageIsolationError("Unsafe storage directory")
    return info.st_dev, info.st_ino


MODE = _mode()
_PID = os.getpid()
if MODE == "production":
    if any(k in os.environ for k in ("FRIDAY_DB", "FRIDAY_TEST_STATE_ROOT")):
        raise StorageIsolationError("Unbound database override")
    ROOT = PRODUCTION.parent
else:
    # Never follow TMPDIR, inherited DB or state-root hints, even in children.
    base = (Path(os.sep) / "tmp").resolve(strict=True)
    info = base.stat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != 0 or not info.st_mode & stat.S_ISVTX:
        raise StorageIsolationError("System temporary directory is not root-owned and sticky")
    ROOT = Path(tempfile.mkdtemp(prefix=f"friday-{MODE}-", dir=base))
    _ROOT_ID = _identity(ROOT)
    tempfile.tempdir = str(ROOT)
    os.environ.update({
        _MARKER: MODE, "FRIDAY_TEST_STATE_ROOT": str(ROOT),
        "FRIDAY_DB": str(ROOT / "memory.db"), "FRIDAY_TEST_MODE": "1",
    })


def check_mode():
    current = _mode()
    if os.getpid() != _PID or (current != MODE and (MODE, current) != ("test", "dry-run")):
        raise StorageIsolationError("Storage mode changed, start a fresh process")
    if MODE == "production":
        if "FRIDAY_TEST_STATE_ROOT" in os.environ or "FRIDAY_DB" in os.environ:
            raise StorageIsolationError("Production path is fixed")
    elif (os.getenv(_MARKER) != MODE or os.getenv("FRIDAY_TEST_STATE_ROOT") != str(ROOT)
          or _identity(ROOT) != _ROOT_ID or ROOT.stat().st_mode & 0o077):
        raise StorageIsolationError("Disposable root changed")


def _file(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or info.st_uid != os.geteuid()):
        raise StorageIsolationError("Unsafe database or sidecar")
    return info.st_dev, info.st_ino


def validate(raw):
    check_mode()
    path = Path(raw)
    if (str(path) != os.fspath(raw) or ".." in path.parts or ROOT not in path.parents
            or (MODE == "production" and path != PRODUCTION)):
        raise StorageIsolationError("Database outside storage policy")
    parents = list(path.parents)
    for directory in reversed(parents[:parents.index(ROOT) + 1]):
        _identity(directory)
        if directory.resolve(strict=True) != directory:
            raise StorageIsolationError("Aliased database directory")
    for suffix in ("-journal", "-wal", "-shm"):
        _file(Path(str(path) + suffix))
    return _file(path)


def connect(raw):
    original = validate(raw)
    if original is None:
        try:
            fd = os.open(raw, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
        except FileExistsError:
            pass
        else:
            os.close(fd)
        original = validate(raw)
    conn = sqlite3.connect(Path(raw).as_uri() + "?mode=rw", uri=True, check_same_thread=False)
    try:
        if original is None or validate(raw) != original:
            raise StorageIsolationError("Database changed while opening")
        return conn
    except BaseException:
        conn.close()
        raise


def _cleanup():
    if _PID == os.getpid() and ROOT.exists() and _identity(ROOT) == _ROOT_ID:
        shutil.rmtree(ROOT)


def _check_child(event, args):
    """Do not let a sanitized subprocess environment silently select production."""
    if event in ("subprocess.Popen", "os.exec", "os.posix_spawn", "os.spawn"):
        env = args[-1]
        if env is None:
            env = os.environ
        if env.get(_MARKER) != MODE and env.get(_MARKER.encode()) != MODE.encode():
            raise StorageIsolationError("Child lost disposable storage marker")


if MODE != "production":
    sys.addaudithook(_check_child)
    atexit.register(_cleanup)
