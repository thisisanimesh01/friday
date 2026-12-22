"""Run the real CLI with a synthetic restart image in a fresh private root.

Only the test harness passes an unlinked file. No database path or storage
authority crosses the process boundary. The application never sees this API.
"""
import os
import runpy
import shutil
import stat
import sys
from pathlib import Path


def main():
    fd = int(sys.argv.pop(1))
    info = os.fstat(fd)
    if not stat.S_ISREG(info.st_mode) or info.st_nlink or info.st_uid != os.geteuid():
        raise PermissionError("Expected a private anonymous fixture")
    os.set_inheritable(fd, False)
    sys.argv.pop(0)
    entry = Path(sys.argv[0])
    sys.path.insert(0, str(entry.parent / "src"))
    from friday import _storage, isolation

    if _storage.MODE != "test" or not isolation.is_installed():
        raise PermissionError("Restart fixture requires automated isolation")
    path = _storage.ROOT / "memory.db"
    if _storage.validate(path) is not None:
        raise PermissionError("Restart requires a fresh database")
    with os.fdopen(fd, "r+b") as image:
        if info.st_size:
            image.seek(0)
            with path.open("xb") as restored:
                shutil.copyfileobj(image, restored)
            _storage.validate(path)
        try:
            runpy.run_path(str(entry), run_name="__main__")
        except SystemExit as exit_status:
            if exit_status.code not in (None, 0):
                raise
        identity = _storage.validate(path)
        if identity is None:
            raise AssertionError("CLI did not persist synthetic memory")
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as saved:
            current = os.fstat(saved.fileno())
            if identity[1] != (current.st_dev, current.st_ino) or current.st_nlink != 1:
                raise PermissionError("Snapshot source changed")
            image.seek(0)
            shutil.copyfileobj(saved, image)
            image.truncate()
        if _storage.validate(path) != identity:
            raise PermissionError("Database changed during checkpoint")


if __name__ == "__main__":
    main()
