"""Temporary directories of the compiler that outlive no killed process for long.

A ``with`` block removes its directory on every way out but one: a killed
process never gets there, and one killed build leaves hundreds of megabytes.
The name therefore carries the process id. The first directory that a process
makes looks for those whose process is gone, and removes them.
"""

from __future__ import annotations

import os
import shutil
import stat
import tempfile
import time

# What `tempfile` adds to a prefix.
_RANDOM_CHARACTERS = 8
# A process of another container may share the directory but not its process
# ids, so a directory that has just been written to stays.
_QUIET_SECONDS = 3600.0
# Without a process to ask about, only time tells. No compile lasts that long.
_ABANDONED_SECONDS = 86400.0
# Directories of earlier versions, which carried no process id. Those that held
# a running program are not among them.
_FORMER_PREFIXES = (
    "pcc_frontends_python_workers_",
    "pcc_owned_passes_",
    "pcc_py_ir_passes_",
    "pcc_py_self_",
    "pcc_test_compile_cache_",
)

_looked = False


def retention_enabled() -> bool:
    """Whether pcc may remove old files of its own without being asked."""
    value = str(os.environ.get("PCC_COMPILER_CACHE_RETENTION", "") or "")
    return value.strip().lower() not in (
        "0",
        "false",
        "no",
        "off",
        "disable",
        "disabled",
    )


def process_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except PermissionError:
        return True
    except OSError:
        return False


def owned_prefix(prefix: str) -> str:
    """``prefix`` with the mark of this process, for `tempfile`."""
    return prefix + "pid" + str(os.getpid()) + "_"


def _owner(name: str) -> int:
    """The process that a directory name carries, or 0."""
    marked = name[:-_RANDOM_CHARACTERS]
    if not marked.endswith("_"):
        return 0
    digits = marked[:-1].rpartition("pid")[2]
    if not digits.isascii() or not digits.isdecimal():
        return 0
    return int(digits)


def _former(name: str) -> bool:
    for prefix in _FORMER_PREFIXES:
        if name.startswith(prefix) and len(name) == len(prefix) + _RANDOM_CHARACTERS:
            return True
    return False


def _left_behind(path: str, name: str, now: float) -> bool:
    pid = _owner(name)
    if pid == 0 and not _former(name):
        return False
    state = os.lstat(path)
    if not stat.S_ISDIR(state.st_mode):
        return False
    quiet = now - state.st_mtime
    if os.name == "nt":
        # Asking about a process there would send it Ctrl-C.
        return quiet >= _ABANDONED_SECONDS
    if state.st_uid != os.getuid():
        return False
    if pid == 0:
        return quiet >= _ABANDONED_SECONDS
    return quiet >= _QUIET_SECONDS and not process_alive(pid)


def remove_left_behind(seconds: float = 1.0) -> int:
    """Remove what killed compilers left in the temporary directory.

    Starts no further directory after ``seconds``, so that a compile does not
    wait for a large backlog. The next one goes on. Returns the directories
    removed.
    """
    root = tempfile.gettempdir()
    now = time.time()
    stop = time.monotonic() + seconds
    removed = 0
    for name in os.listdir(root):
        if not name.startswith("pcc"):
            continue
        path = os.path.join(root, name)
        try:
            if not _left_behind(path, name, now):
                continue
        except OSError:
            continue
        # Another compiler may be removing it as well.
        shutil.rmtree(path, ignore_errors=True)
        removed += 1
        if time.monotonic() >= stop:
            break
    return removed


def work_directory(prefix: str) -> tempfile.TemporaryDirectory:
    """A temporary directory for a ``with`` block of this process."""
    global _looked
    if not _looked:
        _looked = True
        if retention_enabled():
            try:
                remove_left_behind()
            except OSError:
                pass
    return tempfile.TemporaryDirectory(prefix=owned_prefix(prefix))
