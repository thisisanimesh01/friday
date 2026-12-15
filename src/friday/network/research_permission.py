"""Local opt-in for public research requested through an interactive entry point."""

import os
import stat
import tempfile
from pathlib import Path

ASK = "always-ask"
AUTOMATIC = "automatic"
_SETTING = b"FRIDAY public research automatic v1\n"


def setting_path():
    if os.getenv("FRIDAY_TEST_MODE") == "1":
        raise OSError("Real research settings are unavailable in tests.")
    return Path.home() / "Library" / "Application Support" / "Friday" / "research" / "permission"


def _private_directory(path):
    info = path.lstat()
    return stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) == 0o700


def mode():
    try:
        path = setting_path()
        if not _private_directory(path.parent):
            return ASK
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                    or stat.S_IMODE(info.st_mode) != 0o600):
                return ASK
            return AUTOMATIC if stream.read(len(_SETTING) + 1) == _SETTING else ASK
    except OSError:
        return ASK


def enable():
    path = setting_path()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not _private_directory(path.parent):
        raise OSError("Research settings directory must be private.")
    fd, name = tempfile.mkstemp(prefix=".permission-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(_SETTING)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def revoke():
    path = setting_path()
    if not path.parent.exists():
        return
    if not _private_directory(path.parent):
        raise OSError("Research settings directory must be private.")
    path.unlink(missing_ok=True)
