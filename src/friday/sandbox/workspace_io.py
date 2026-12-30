"""Bounded local workspace I/O behind the existing permanent privacy guard."""

import ctypes
import errno
import json
import os
import stat
import sys
import time
import unicodedata
from collections.abc import Callable
from contextlib import ExitStack, contextmanager
from pathlib import Path
from secrets import token_hex
from threading import Lock

from friday.security import privacy_guard

MAX_BYTES = 1024 * 1024
MAX_ENTRIES = 500
MAX_RESULTS = 50
MAX_DEPTH = 8
_PLAN_LOCK = Lock()
_PLANS: dict[str, tuple] = {}
MAX_PLANS = 20
MAX_BATCH = 10


class UnverifiedMutationError(OSError):
    """A filesystem mutation occurred but its final identity could not be verified."""

_TEXT_TYPES = {".txt", ".md", ".csv", ".json", ".log"}
_INTERNAL = {"trash", "projects", "temp", "models", "credentials", "memory"}
_DIR = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
_READ = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK


def _parts(value: str, root: Path) -> tuple[str, ...]:
    if privacy_guard.references_protected_location(value):
        raise PermissionError("Protected locations are permanently denied.")
    if any(char in value for char in "%\\\x00") or any(ord(char) < 32 for char in value):
        raise PermissionError("Encoded or invalid workspace path.")
    candidate = Path(value)
    if candidate.is_absolute():
        candidate = candidate.relative_to(root)
    parts = candidate.parts
    if len(parts) > MAX_DEPTH or any(
        unicodedata.normalize("NFKC", part).startswith(".")
        or unicodedata.normalize("NFKC", part).casefold() in _INTERNAL
        or "/" in unicodedata.normalize("NFKC", part)
        or "\\" in unicodedata.normalize("NFKC", part)
        for part in parts
    ):
        raise PermissionError("Workspace path is reserved or outside the operation limits.")
    return parts


@contextmanager
def _directory(root: Path, parts: tuple[str, ...]):
    # /var is a system-managed symlink on macOS. Resolve the system temporary
    # root in fixtures before passing it here. Runtime roots are opened as named.
    with ExitStack() as stack:
        fd = os.open(root.anchor, _DIR)
        stack.callback(os.close, fd)
        for name in (*root.parts[1:], *parts):
            fd = os.open(name, _DIR, dir_fd=fd)
            stack.callback(os.close, fd)
        yield fd


def _reject_alias(descriptor):
    if sys.platform != "darwin":
        return
    get_attribute = ctypes.CDLL(None, use_errno=True).fgetxattr
    get_attribute.argtypes = [
        ctypes.c_int, ctypes.c_char_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_uint32, ctypes.c_int,
    ]
    get_attribute.restype = ctypes.c_ssize_t
    finder_info = ctypes.create_string_buffer(32)
    length = get_attribute(descriptor, b"com.apple.FinderInfo", finder_info, len(finder_info), 0, 0)
    if length < 0 and ctypes.get_errno() not in {errno.ENOATTR, errno.ENOTSUP}:
        raise PermissionError("Finder metadata could not be verified.")
    if length > 0 and (length != 32 or int.from_bytes(finder_info.raw[8:10], "big") & 0x8000):
        raise PermissionError("Finder aliases are not supported.")


def _identity(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


@contextmanager
def _file(directory: int, name: str):
    before = os.stat(name, dir_fd=directory, follow_symlinks=False)
    if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
        raise PermissionError("Only regular files with one link are supported.")
    fd = os.open(name, _READ, dir_fd=directory)
    with os.fdopen(fd, "rb") as stream:
        current = os.fstat(stream.fileno())
        if not stat.S_ISREG(current.st_mode) or current.st_nlink != 1 or _identity(current) != _identity(before):
            raise PermissionError("File changed before it could be opened.")
        _reject_alias(stream.fileno())
        yield stream, current
        if _identity(os.fstat(stream.fileno())) != _identity(current):
            raise PermissionError("File changed during the operation.")
        if _identity(os.stat(name, dir_fd=directory, follow_symlinks=False)) != _identity(current):
            raise PermissionError("File was replaced during the operation.")


def _read(directory: int, name: str, *, max_bytes: int = MAX_BYTES) -> bytes:
    with _file(directory, name) as (stream, info):
        if info.st_size > max_bytes:
            raise ValueError("File exceeds the workspace size limit.")
        data = stream.read(max_bytes + 1)
        if len(data) > max_bytes:
            raise ValueError("File exceeds the workspace size limit.")
        return data


def _publish(
    directory: int, name: str, data: bytes, *, verify: Callable[[bytes], None] | None = None,
) -> None:
    if len(data) > MAX_BYTES:
        raise ValueError("File exceeds the workspace size limit.")
    temporary = ".friday-" + token_hex(16)
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=directory)
    renamed = False
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
            written = os.fstat(stream.fileno())
            if verify is not None:
                _rename_exclusive(directory, temporary, directory, name)
                renamed = True
                try:
                    with _file(directory, name) as (published_stream, published):
                        if (written.st_dev, written.st_ino, written.st_size) != (
                            published.st_dev, published.st_ino, published.st_size,
                        ):
                            raise UnverifiedMutationError("The published artifact identity changed.")
                        observed = published_stream.read(MAX_BYTES + 1)
                        if observed != data:
                            raise UnverifiedMutationError("The published artifact bytes changed.")
                        verify(observed)
                except Exception:
                    current = os.stat(name, dir_fd=directory, follow_symlinks=False)
                    if (current.st_dev, current.st_ino) == (written.st_dev, written.st_ino):
                        os.unlink(name, dir_fd=directory)
                    raise
                return
            os.link(temporary, name, src_dir_fd=directory, dst_dir_fd=directory, follow_symlinks=False)
            published = os.stat(name, dir_fd=directory, follow_symlinks=False)
            if (written.st_dev, written.st_ino, written.st_size) != (
                published.st_dev, published.st_ino, published.st_size,
            ):
                raise UnverifiedMutationError("Inspect the destination. Publication could not be verified.")
    finally:
        if not renamed:
            os.unlink(temporary, dir_fd=directory)


def _rename_exclusive(source_dir, name, destination_dir, destination):
    # Python rename overwrites on POSIX. Use the platform exclusive primitive
    # and leave the source in place when the filesystem lacks atomic rename.
    libc = ctypes.CDLL(None, use_errno=True)
    if sys.platform == "darwin":
        rename = libc.renameatx_np
        flags = 4  # RENAME_EXCL
    elif sys.platform.startswith("linux"):
        rename = libc.renameat2
        flags = 1  # RENAME_NOREPLACE
    else:
        raise OSError(errno.ENOTSUP, "Exclusive rename is unavailable.")
    rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    rename.restype = ctypes.c_int
    if rename(source_dir, os.fsencode(name), destination_dir, os.fsencode(destination), flags):
        raise OSError(ctypes.get_errno(), "Exclusive workspace rename failed.")


def _transfer(root, source_dir, name, destination, *, move, expected=None):
    parts = _parts(destination, root)
    if not parts:
        raise ValueError("Specify the exact destination filename.")
    if Path(name).suffix.casefold() not in _TEXT_TYPES or Path(parts[-1]).suffix.casefold() not in _TEXT_TYPES:
        raise ValueError("Choose supported text extensions for both paths.")
    with _directory(root, parts[:-1]) as output:
        if not move:
            if expected is None:
                data = _read(source_dir, name)
            else:
                target = os.fstat(output)
                with _file(source_dir, name) as (stream, info):
                    if (_identity(info), (target.st_dev, target.st_ino)) != expected:
                        raise PermissionError("Copy plan file identity changed.")
                    data = stream.read(MAX_BYTES + 1)
            data.decode("utf-8")
            _publish(output, parts[-1], data)
        else:
            with _file_for_rename(source_dir, name) as (descriptor, before):
                if os.fstat(output).st_dev != before.st_dev:
                    raise OSError(errno.EXDEV, "Cross-filesystem move is unavailable.")
                if _identity(os.stat(name, dir_fd=source_dir, follow_symlinks=False)) != _identity(before):
                    raise PermissionError("Source changed before rename.")
                _rename_exclusive(source_dir, name, output, parts[-1])
                observed = os.stat(parts[-1], dir_fd=output, follow_symlinks=False)
                pinned = os.fstat(descriptor)
                if observed.st_nlink != 1 or _identity(observed) != _identity(pinned):
                    raise UnverifiedMutationError("Inspect both paths. Rename could not be verified.")
    return str(Path(*parts))


@contextmanager
def _file_for_rename(directory, name):
    initial = os.stat(name, dir_fd=directory, follow_symlinks=False)
    if not stat.S_ISREG(initial.st_mode) or initial.st_nlink != 1:
        raise PermissionError("Only regular files with one link can be moved.")
    descriptor = os.open(name, _READ, dir_fd=directory)
    try:
        before = os.fstat(descriptor)
        if _identity(initial) != _identity(before) or before.st_nlink != 1:
            raise PermissionError("Source changed before opening.")
        _reject_alias(descriptor)
        yield descriptor, before
    finally:
        os.close(descriptor)


def _append(directory: int, name: str, data: bytes) -> None:
    if len(data) > MAX_BYTES:
        raise ValueError("File exceeds the workspace size limit.")
    descriptor = os.open(
        name, os.O_WRONLY | os.O_APPEND | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory,
    )
    try:
        before = os.fstat(descriptor)
        if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
            raise PermissionError("Only regular files with one link can be appended to.")
        if before.st_size + len(data) > MAX_BYTES:
            raise ValueError("File exceeds the workspace size limit.")
        current = os.stat(name, dir_fd=directory, follow_symlinks=False)
        if _identity(current) != _identity(before):
            raise PermissionError("File changed before it could be appended to.")
        with os.fdopen(os.dup(descriptor), "ab") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        after = os.fstat(descriptor)
        if (
            (after.st_dev, after.st_ino) != (before.st_dev, before.st_ino)
            or after.st_size != before.st_size + len(data)
        ):
            raise UnverifiedMutationError("File changed during the append.")
        current = os.stat(name, dir_fd=directory, follow_symlinks=False)
        if (
            (current.st_dev, current.st_ino) != (before.st_dev, before.st_ino)
            or current.st_size != before.st_size + len(data)
        ):
            raise UnverifiedMutationError("File was replaced during the append.")
    finally:
        os.close(descriptor)


def _replace(directory: int, root: Path, name: str, data: bytes, expected: tuple) -> None:
    if len(data) > MAX_BYTES:
        raise ValueError("File exceeds the workspace size limit.")
    temporary = ".friday-" + token_hex(16)
    descriptor = os.open(
        temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=directory,
    )
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
            written = os.fstat(stream.fileno())
        current = os.stat(name, dir_fd=directory, follow_symlinks=False)
        if _identity(current) != expected:
            raise PermissionError("File changed before replacement.")
        os.replace(str(root / temporary), str(root / name))
        published = os.stat(name, dir_fd=directory, follow_symlinks=False)
        if (published.st_dev, published.st_ino, published.st_size) != (
            written.st_dev, written.st_ino, written.st_size,
        ):
            raise UnverifiedMutationError("Inspect the destination. Replacement could not be verified.")
    finally:
        try:
            os.unlink(temporary, dir_fd=directory)
        except FileNotFoundError:
            pass


def _planned_transfer(root, source, destination):
    source_parts = _parts(source, root)
    destination_parts = _parts(destination, root)
    if not source_parts or not destination_parts:
        raise ValueError("Specify both file names.")
    with _directory(root, source_parts[:-1]) as source_dir, _directory(root, destination_parts[:-1]) as target_dir:
        source_name, target_name = source_parts[-1], destination_parts[-1]
        if any(Path(name).suffix.casefold() not in _TEXT_TYPES for name in (source_name, target_name)):
            raise ValueError("Choose supported text extensions.")
        with _file(source_dir, source_name) as (_, info):
            if info.st_size > MAX_BYTES:
                raise ValueError("File exceeds the workspace size limit.")
            source_identity = _identity(info)
        try:
            os.stat(target_name, dir_fd=target_dir, follow_symlinks=False)
        except FileNotFoundError:
            pass
        else:
            raise FileExistsError("Destination already exists.")
        parent = os.fstat(target_dir)
        return source_identity, (parent.st_dev, parent.st_ino)


def plan_copies(content: str) -> dict:
    """Validate and preview a bounded batch of exact source/destination pairs."""
    try:
        if len(content) > 8192:
            raise ValueError
        pairs = json.loads(content)
        if not isinstance(pairs, list) or not 2 <= len(pairs) <= MAX_BATCH:
            raise ValueError
        if any(not isinstance(pair, list) or len(pair) != 2 or any(not isinstance(path, str) for path in pair)
               for pair in pairs):
            raise ValueError
        root = privacy_guard.WORKSPACE_ROOT
        names = [
            tuple(str(Path(*_parts(path, root))) for path in pair)
            for pair in pairs
        ]
        destinations = [unicodedata.normalize("NFKC", dest).casefold() for _, dest in names]
        if len(set(destinations)) != len(destinations):
            raise ValueError
        identities = [_planned_transfer(root, *pair) for pair in names]
        with _PLAN_LOCK:
            for token, (_, _, expiry, _) in tuple(_PLANS.items()):
                if time.monotonic() >= expiry:
                    del _PLANS[token]
            if len(_PLANS) >= MAX_PLANS:
                return {"error": "Too many pending workspace plans."}
            token = token_hex(12)
            _PLANS[token] = (names, identities, time.monotonic() + 60, root)
        return {"operation": "copy", "plan": token, "preview": names, "status": "confirmation_required"}
    except (OSError, ValueError):
        return {"error": "Plan rejected. Check file types, duplicate destinations and existing files."}


def apply_copies(token: str, *, confirmed: bool = False) -> dict:
    if not confirmed:
        return {"error": "Explicit approval of the reviewed copy plan is required."}
    with _PLAN_LOCK:
        plan = _PLANS.pop(token, None)
    if plan is None or time.monotonic() >= plan[2] or plan[3] != privacy_guard.WORKSPACE_ROOT:
        return {"error": "Copy plan is expired, unrecognized or already used."}
    pairs, identities, _, root = plan
    try:
        if [_planned_transfer(root, *pair) for pair in pairs] != identities:
            raise PermissionError
    except (OSError, ValueError):
        return {"error": "Copy plan invalidated because a source or destination changed."}
    completed = []
    for (source, destination), identity in zip(pairs, identities):
        # Recheck each pair, in addition to validating the whole batch before its first write.
        try:
            if _planned_transfer(root, source, destination) != identity:
                raise PermissionError
        except (OSError, ValueError):
            return {"error": "Copy plan stopped after a path changed.", "completed": completed}
        result = operate("copy", path=source, destination=destination, _expected=identity)
        if "error" in result:
            return {"error": "Copy plan stopped after an operation failed.", "completed": completed}
        completed.append(destination)
    return {"operation": "copy", "status": "success", "completed": completed, "verified": True}


def _entries(directory: int, root: Path, budget: list, *, recursive: bool, depth: int = 0):
    if depth >= MAX_DEPTH:
        return
    with os.scandir(directory) as entries:
        for entry in entries:
            if budget[0] == 0 or time.monotonic() >= budget[1]:
                budget[2] = True
                return
            budget[0] -= 1
            try:
                _parts(entry.name, root)
                info = entry.stat(follow_symlinks=False)
                if stat.S_ISDIR(info.st_mode):
                    yield entry.name, "directory", directory, entry.name
                    if recursive:
                        child = os.open(entry.name, _DIR, dir_fd=directory)
                        try:
                            for relative, kind, parent, name in _entries(
                                child, root, budget, recursive=True, depth=depth + 1,
                            ):
                                yield f"{entry.name}/{relative}", kind, parent, name
                        finally:
                            os.close(child)
                elif stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
                    yield entry.name, "file", directory, entry.name
            except (OSError, ValueError):
                continue


def review_new_directory(path: str, *, simulated: bool, exist_ok: bool = False) -> tuple | None:
    """Bind a prospective folder to its existing authorized parent."""
    root = privacy_guard.WORKSPACE_ROOT
    parts = _parts(path, root)
    if not parts or Path(path).is_absolute() or str(Path(*parts)) != path:
        raise ValueError("Use an exact relative workspace folder path.")
    if simulated:
        return None
    with _directory(root, parts[:-1]) as directory:
        info = os.fstat(directory)
        try:
            existing = os.stat(parts[-1], dir_fd=directory, follow_symlinks=False)
        except FileNotFoundError:
            return str(root), info.st_dev, info.st_ino
        if exist_ok and stat.S_ISDIR(existing.st_mode):
            return str(root), info.st_dev, info.st_ino
        raise FileExistsError("The workflow folder already exists.")


_ORGANIZE_BUCKETS = {
    ".txt": "documents", ".md": "documents", ".pdf": "documents", ".docx": "documents", ".rtf": "documents",
    ".png": "images", ".jpg": "images", ".jpeg": "images", ".webp": "images", ".gif": "images",
    ".py": "code", ".js": "code", ".ts": "code", ".json": "code", ".yaml": "code", ".yml": "code",
    ".csv": "data", ".tsv": "data", ".sql": "data",
    ".zip": "archives", ".tar": "archives", ".gz": "archives",
}


def operate(
    operation: str, path: str = ".", destination: str = "", content: str = "", query: str = "", *, \
    _expected: tuple | None = None, expected_parent: tuple | None = None, limit: int = 20, \
    exist_ok: bool = False, confirmed: bool = False,
) -> dict:
    """Execute one specifically requested operation. Results stay local."""
    root = privacy_guard.WORKSPACE_ROOT
    try:
        parts = _parts(path, root)
        target = str(Path(*parts))
        result = {"operation": operation, "target": target, "verified": True, "status": "success"}
        if operation in {"list", "find", "search", "duplicates", "recent", "organize_preview"}:
            budget = [MAX_ENTRIES, time.monotonic() + 2, False]
            matches = []
            if operation == "duplicates":
                import hashlib

                by_hash: dict[str, list[str]] = {}
                with _directory(root, parts) as directory:
                    for relative, kind, parent, name in _entries(directory, root, budget, recursive=True):
                        if kind != "file":
                            continue
                        try:
                            digest = hashlib.sha256(_read(parent, name)).hexdigest()
                            by_hash.setdefault(digest, []).append(relative)
                        except (OSError, ValueError):
                            continue
                groups = [{"sha256": d[:12], "paths": paths} for d, paths in by_hash.items() if len(paths) > 1]
                return {**result, "duplicate_groups": groups, "limited": budget[2]}
            if operation == "recent":
                dated: list[tuple[float, str]] = []
                with _directory(root, parts) as directory:
                    for relative, kind, parent, name in _entries(directory, root, budget, recursive=True):
                        if kind != "file":
                            continue
                        try:
                            with _file(parent, name) as (_, info):
                                dated.append((info.st_mtime, relative))
                        except (OSError, ValueError):
                            continue
                dated.sort(reverse=True)
                entries = [
                    {"path": rel, "modified_iso": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ts))}
                    for ts, rel in dated[: max(1, min(limit, MAX_RESULTS))]
                ]
                return {**result, "entries": entries, "limited": budget[2]}
            if operation == "organize_preview":
                plan = []
                with _directory(root, parts) as directory:
                    for relative, kind, _, name in _entries(directory, root, budget, recursive=False):
                        if kind != "file":
                            continue
                        bucket = _ORGANIZE_BUCKETS.get(Path(name).suffix.casefold(), "other")
                        dest_rel = f"{target}/{bucket}/{name}" if target != "." else f"{bucket}/{name}"
                        plan.append({"source": relative, "destination": dest_rel, "bucket": bucket})
                        if len(plan) >= MAX_RESULTS:
                            budget[2] = True
                            break
                return {**result, "plan": plan, "limited": budget[2]}
            with _directory(root, parts) as directory:
                for relative, kind, parent, name in _entries(directory, root, budget, recursive=operation != "list"):
                    if operation == "find":
                        match = (
                            Path(name).suffix.casefold() == query.casefold() if query.startswith(".")
                            else query.casefold() in name.casefold()
                        )
                        if not match or kind != "file":
                            continue
                    if operation == "search":
                        if kind != "file" or Path(name).suffix.casefold() not in _TEXT_TYPES:
                            continue
                        try:
                            if query.casefold() not in _read(parent, name).decode("utf-8").casefold():
                                continue
                        except (OSError, ValueError):
                            continue
                    matches.append({"path": relative, "kind": kind})
                    if len(matches) >= MAX_RESULTS:
                        budget[2] = True
                        break
            return {**result, "entries": matches, "limited": budget[2]}
        if operation == "organize":
            budget = [MAX_ENTRIES, time.monotonic() + 2, False]
            moved: list[dict[str, str]] = []
            with _directory(root, parts) as directory:
                top_files = [
                    (relative, name)
                    for relative, kind, _, name in _entries(directory, root, budget, recursive=False)
                    if kind == "file"
                ]
                for relative, name in top_files[:MAX_RESULTS]:
                    bucket = _ORGANIZE_BUCKETS.get(Path(name).suffix.casefold(), "other")
                    os.makedirs(root / Path(*parts) / bucket, mode=0o700, exist_ok=True)
                    dest_rel = f"{target}/{bucket}/{name}" if target != "." else f"{bucket}/{name}"
                    dest_out = _transfer(root, directory, name, dest_rel, move=True)
                    moved.append({"source": relative, "destination": dest_out})
            return {**result, "moved": moved, "count": len(moved)}
        if not parts:
            raise ValueError("Specify a file or a new workspace directory.")
        with _directory(root, parts[:-1]) as directory:
            name = parts[-1]
            if operation == "mkdir":
                parent = os.fstat(directory)
                if expected_parent is not None and expected_parent != (str(root), parent.st_dev, parent.st_ino):
                    raise PermissionError("The reviewed folder parent changed.")
                created = True
                try:
                    os.mkdir(name, mode=0o700, dir_fd=directory)
                except FileExistsError:
                    if not exist_ok:
                        raise
                    observed = os.stat(name, dir_fd=directory, follow_symlinks=False)
                    if not stat.S_ISDIR(observed.st_mode):
                        raise PermissionError("Existing target is not a regular directory.")
                    created = False
                if expected_parent is not None:
                    try:
                        observed = os.stat(name, dir_fd=directory, follow_symlinks=False)
                        if not stat.S_ISDIR(observed.st_mode):
                            raise OSError
                    except OSError as exc:
                        raise UnverifiedMutationError("The created folder could not be verified.") from exc
                result["already_existed"] = not created
                result["recoverable"] = False
            elif operation == "write":
                if Path(name).suffix.casefold() not in _TEXT_TYPES:
                    raise ValueError("Choose a supported text extension.")
                _publish(directory, name, content.encode("utf-8"))
            elif operation == "read":
                if Path(name).suffix.casefold() not in _TEXT_TYPES:
                    raise ValueError("Choose a supported text extension.")
                try:
                    result["content"] = _read(directory, name).decode("utf-8")
                except FileNotFoundError:
                    return {"error": "File not found."}
            elif operation == "metadata":
                if Path(name).suffix.casefold() not in _TEXT_TYPES:
                    raise ValueError("Choose a supported text extension.")
                try:
                    with _file(directory, name) as (_, info):
                        result["size_bytes"] = info.st_size
                        result["modified_iso"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(info.st_mtime))
                        result["extension"] = Path(name).suffix.casefold()
                except FileNotFoundError:
                    return {"error": "File not found."}
            elif operation == "append":
                if Path(name).suffix.casefold() not in _TEXT_TYPES:
                    raise ValueError("Choose a supported text extension.")
                try:
                    with _file(directory, name) as (stream, info):
                        existing = stream.read(MAX_BYTES + 1)
                        if len(existing) != info.st_size:
                            raise PermissionError("File changed while it was being read.")
                except FileNotFoundError:
                    _publish(directory, name, content.encode("utf-8"))
                else:
                    _append(directory, name, content.encode("utf-8"))
            elif operation in {"update", "replace"}:
                if Path(name).suffix.casefold() not in _TEXT_TYPES:
                    raise ValueError("Choose a supported text extension.")
                if not confirmed:
                    return {"error": "Explicit approval is required to replace an existing workspace file."}
                try:
                    with _file(directory, name) as (stream, info):
                        existing = stream.read(MAX_BYTES + 1)
                        if len(existing) != info.st_size:
                            raise PermissionError("File changed while it was being read.")
                        expected = _identity(info)
                except FileNotFoundError:
                    _publish(directory, name, content.encode("utf-8"))
                else:
                    _replace(directory, privacy_guard.WORKSPACE_ROOT, name, content.encode("utf-8"), expected)
            elif operation in {"copy", "move"}:
                result["destination"] = _transfer(
                    root, directory, name, destination, move=operation == "move", expected=_expected,
                )
            else:
                raise ValueError("Unsupported workspace operation.")
        return result
    except FileExistsError:
        return {"error": "Destination already exists. No overwrite was performed."}
    except UnverifiedMutationError as exc:
        return {"error": str(exc), "status": "unverified", "verified": False}
    except AttributeError:
        return {"error": "This platform lacks the required safe workspace operations."}
    except (OSError, ValueError):
        return {"error": "Workspace operation could not be verified. Check path, permissions, type and limits."}
