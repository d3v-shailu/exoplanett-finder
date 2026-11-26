"""Atomic publication and exclusive recovery-lock helpers."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

DEFAULT_LOCK_RELATIVE = Path("outputs/metrics/.recovery.lock")


def project_root() -> Path:
    """Return the canonical repository root derived from this module's location."""
    return Path(__file__).resolve().parents[2]


def canonical_path(path: Path, root: Path | None = None) -> Path:
    """Resolve a path against one canonical project root, never the caller's cwd."""
    base = Path(root).resolve() if root is not None else project_root()
    return path.resolve() if path.is_absolute() else (base / path).resolve()


def canonical_lock_path(root: Path | None = None) -> Path:
    """Return the single recovery-lock path for a project root."""
    return canonical_path(DEFAULT_LOCK_RELATIVE, root)


def sha256_file(path: Path) -> str:
    """Return the SHA-256 digest of one file without modifying it."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _fallback_exclusive_copy(source: Path, destination: Path) -> None:
    """Create destination exclusively and copy source bytes into it."""
    descriptor = os.open(
        destination,
        os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0),
        0o600,
    )
    try:
        with os.fdopen(descriptor, "wb") as target, source.open("rb") as handle:
            shutil.copyfileobj(handle, target)
            target.flush()
            os.fsync(target.fileno())
    except BaseException:
        try:
            destination.unlink()
        except OSError:
            pass
        raise


def exclusive_publish(temporary_path: Path, destination: Path) -> None:
    """Publish a temporary file without ever replacing an existing destination."""
    try:
        os.link(temporary_path, destination)
    except FileExistsError:
        raise
    except OSError:
        # Some filesystems do not support hard links. Fall back to an
        # exclusive-create copy, which still cannot overwrite an existing file.
        _fallback_exclusive_copy(temporary_path, destination)
        temporary_path.unlink(missing_ok=True)
    else:
        temporary_path.unlink(missing_ok=True)


def write_text_atomically(
    path: Path,
    text: str,
    *,
    overwrite: bool = True,
) -> None:
    """Publish text through a temporary file, optionally without overwriting."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            mode="w",
            encoding="utf-8",
            delete=False,
        ) as temporary:
            temporary_path = Path(temporary.name)
            temporary.write(text)
            temporary.flush()
            os.fsync(temporary.fileno())
        if overwrite:
            os.replace(temporary_path, path)
            temporary_path = None
        else:
            exclusive_publish(temporary_path, path)
            temporary_path = None
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


@contextmanager
def recovery_lock(lock_path: Path) -> Iterator[Path]:
    """Hold an OS-level exclusive lock for the duration of a recovery run."""
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    handle = lock_path.open("a+b")
    acquired = False
    try:
        # Acquire the lock before reading or writing the payload. On Windows a
        # second handle cannot read a byte that is already locked, so probing
        # the file first would raise PermissionError instead of our controlled
        # lock-conflict error.
        if os.name == "nt":
            import msvcrt

            handle.seek(0, os.SEEK_END)
            if handle.tell() == 0:
                handle.write(b"0")
                handle.flush()
            handle.seek(0)
            try:
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as error:
                raise RuntimeError(
                    f"Another recovery process holds the lock: {lock_path}"
                ) from error
        else:
            import fcntl

            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as error:
                raise RuntimeError(
                    f"Another recovery process holds the lock: {lock_path}"
                ) from error
        acquired = True
        payload = {
            "pid": os.getpid(),
            "acquired_at": datetime.now(timezone.utc).isoformat(),
            "command_line": [],
        }
        handle.seek(0)
        handle.truncate()
        handle.write(json.dumps(payload, sort_keys=True).encode("utf-8"))
        handle.flush()
        os.fsync(handle.fileno())
        yield lock_path
    finally:
        if acquired:
            try:
                handle.seek(0)
                if os.name == "nt":
                    import msvcrt

                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            except OSError:
                pass
        handle.close()
        # Keep the lock file in place. Removing it after unlocking creates a
        # race where a third process can create a new file and acquire a second
        # lock while another process still holds the old file handle.
