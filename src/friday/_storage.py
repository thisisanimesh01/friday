"""Process-bound storage policy. Environment hints can restrict, never grant."""
import atexit
import os
import shutil
import sqlite3
import stat
import sys
import tempfile
from contextlib import contextmanager
from contextvars import ContextVar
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
    _ROOT_ID = _identity(ROOT)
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


def _file(directory, name):
    try:
        info = os.stat(name, dir_fd=directory, follow_symlinks=False)
    except FileNotFoundError:
        return None
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or info.st_uid != os.geteuid()):
        raise StorageIsolationError("Unsafe database or sidecar")
    return info.st_dev, info.st_ino


_mutation = ContextVar("memory_mutation", default=None)


@contextmanager
def mutation(path, identity):
    """Carry the approved object identity through schema checks and SQL."""
    token = _mutation.set((path, identity))
    try:
        yield
    finally:
        _mutation.reset(token)


@contextmanager
def _parent(path):
    # Walk from the filesystem root one component at a time, never following
    # a symlink. Retain the actual directory during relative lookup/creation.
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open(os.sep, flags)
    try:
        for component in path.parent.parts[1:]:
            child = os.open(component, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        info = os.fstat(fd)
        yield fd, (info.st_dev, info.st_ino)
    finally:
        os.close(fd)


def _inspect(raw, *, create=False, transaction=False):
    check_mode()
    path = Path(raw)
    if (str(path) != os.fspath(raw) or ".." in path.parts or ROOT not in path.parents
            or (MODE == "production" and path != PRODUCTION)):
        raise StorageIsolationError("Database outside storage policy")
    if _identity(ROOT) != _ROOT_ID:
        raise StorageIsolationError("Storage directory replaced")
    expected = _ROOT_ID
    directory = ROOT
    for component in path.parent.relative_to(ROOT).parts:
        directory /= component
        expected = _identity(directory)
    with _parent(path) as (fd, parent):
        if parent != expected:
            raise StorageIsolationError("Database parent changed")
        for suffix in ("-journal", "-wal", "-shm"):
            side = _file(fd, path.name + suffix)
            if side and not (transaction and suffix == "-journal"):
                raise StorageIsolationError("Unexpected SQLite sidecar, recovery required")
        file_id = _file(fd, path.name)
        approved = _mutation.get()
        if approved and (approved[0] != raw or (approved[1] and approved[1] != (parent, file_id))):
            raise StorageIsolationError("Mutation target changed")
        if create and file_id is None:
            flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW
            new = os.open(path.name, flags, 0o600, dir_fd=fd)
            try:
                info = os.fstat(new)
                file_id = (info.st_dev, info.st_ino)
                if _file(fd, path.name) != file_id:
                    raise StorageIsolationError("Database changed during creation")
            finally:
                os.close(new)
        return (parent, file_id) if file_id else None


def validate(raw, *, create=False, transaction=False):
    try:
        return _inspect(raw, create=create, transaction=transaction)
    except StorageIsolationError:
        raise
    except OSError as error:
        raise StorageIsolationError("Cannot verify database path") from error


class _Cursor(sqlite3.Cursor):
    def execute(self, *args, **kwargs):
        self.connection.verify()
        return super().execute(*args, **kwargs)


class _Connection(sqlite3.Connection):
    def verify(self):
        try:
            if validate(self.raw, transaction=self.in_transaction) != self.identity:
                raise StorageIsolationError("Database changed during use")
        except BaseException:
            self.rollback()
            raise

    def cursor(self):
        return super().cursor(factory=_Cursor)

    def execute(self, *args, **kwargs):
        return self.cursor().execute(*args, **kwargs)

    def commit(self):
        self.verify()
        return super().commit()

    def __exit__(self, kind, value, traceback):
        if kind is None:
            self.verify()
        return super().__exit__(kind, value, traceback)


def connect(raw):
    original = validate(raw, create=True)
    conn = sqlite3.connect(Path(raw).as_uri() + "?mode=rw", uri=True,
                           check_same_thread=False, factory=_Connection)
    try:
        conn.raw, conn.identity = raw, original
        conn.verify()
        if conn.execute("PRAGMA journal_mode").fetchone()[0] != "delete":
            raise StorageIsolationError("Unsupported SQLite journal mode")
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
