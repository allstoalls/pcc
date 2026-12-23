"""Portable advisory file locking for build/qualification drivers.

The repository's build tools and pytest provisioning share lock files across
xdist workers and concurrent agents.  ``fcntl`` does not exist on Windows, so
every one of those call sites needs the same POSIX/Windows split; this module
owns it so a caller does not have to import the platform module itself.

The lock is advisory and process-scoped: the OS releases it when the process
exits, so a crashed holder never blocks the next run.
"""

from __future__ import annotations

import contextlib
import errno
import os
import time
from pathlib import Path
from typing import IO, Iterator


def main_checkout(root: Path) -> Path:
    """Find the checkout owning a linked worktree, even with Git off PATH.

    Git stores a linked tree's private admin directory in its .git file
    and the shared directory in that admin directory's commondir file.
    Read only this tree's metadata. A source snapshot can be nested in
    an unrelated repository and must never inherit that repository's lock.
    """
    marker = root / ".git"
    if not marker.is_file():
        return root
    gitfile = os.fsdecode(marker.read_bytes()).rstrip("\r\n")
    if not gitfile.startswith("gitdir: "):
        raise ValueError(f"invalid Git worktree file: {marker}")
    admin = (root / gitfile.removeprefix("gitdir: ")).resolve(strict=True)
    common = admin / "commondir"
    if not common.exists():  # e.g. a submodule with a separate git directory
        return root
    shared = os.fsdecode(common.read_bytes()).rstrip("\r\n")
    if not shared:
        raise ValueError(f"empty Git common directory: {common}")
    return (admin / shared).resolve(strict=True).parent


def performance_lock_path(root: Path) -> Path:
    """Share only the performance lock. Outputs still belong to each tree."""
    return main_checkout(root) / "build" / ".pcc-performance.lock"


def _acquire(stream: IO[bytes], blocking: bool) -> None:
    if os.name == "nt":  # pragma: no cover - Windows host
        import msvcrt

        # Lock byte 0 without reading it: another owner's lock is mandatory
        # there, and Windows can lock a byte past the end of an empty file.
        stream.seek(0)
        while True:
            try:
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                return
            except OSError as error:
                if not blocking or error.errno != errno.EACCES:
                    raise
            time.sleep(0.1)
    import fcntl

    flags = fcntl.LOCK_EX
    if not blocking:
        flags |= fcntl.LOCK_NB
    fcntl.flock(stream.fileno(), flags)


def _release(stream: IO[bytes]) -> None:
    if os.name == "nt":  # pragma: no cover - Windows host
        import msvcrt

        stream.seek(0)
        try:
            msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
        except OSError:
            pass
        return
    import fcntl

    fcntl.flock(stream.fileno(), fcntl.LOCK_UN)


@contextlib.contextmanager
def exclusive_file_lock(
    path: str | os.PathLike[str], *, blocking: bool = True
) -> Iterator[IO[bytes]]:
    """Hold an exclusive advisory lock on ``path`` for the ``with`` block."""

    lock_path = Path(path)
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a+b") as stream:
        _acquire(stream, blocking)
        try:
            yield stream
        finally:
            _release(stream)


@contextlib.contextmanager
def try_exclusive_file_lock(
    path: str | os.PathLike[str],
) -> Iterator[bool]:
    """Yield True when the lock was taken, False when another owner holds it."""

    with contextlib.ExitStack() as stack:
        try:
            stack.enter_context(exclusive_file_lock(path, blocking=False))
        except OSError:
            yield False
            return
        # An I/O error in the protected operation must reach its caller.
        yield True
