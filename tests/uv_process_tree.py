"""Stop what ``uv run`` started when a test stops ``uv``.

``subprocess.run(["uv", "run", "pcc", ...], timeout=...)`` kills uv at the
timeout, and uv cannot pass that signal on. The compiler and its workers went
on without a parent and took the processor from every later test.
"""
import os
import signal
import subprocess

_REAL_KILL = subprocess.Popen.kill


def _parents():
    table = subprocess.run(["ps", "-axo", "pid=,ppid="], capture_output=True, text=True, check=True).stdout
    return {int(pid): int(parent) for pid, parent in map(str.split, table.splitlines())}


def _signal(pid, signum):
    try:
        os.kill(pid, signum)
    except ProcessLookupError:
        pass


def _descendants(root):
    """Stop the whole tree under root and return it, without root.

    A stopped process starts no other one, so a look that finds nothing new
    has found them all.
    """
    tree, stopped = {root}, set()
    while tree != stopped:
        for pid in tree - stopped:
            _signal(pid, signal.SIGSTOP)
        stopped = set(tree)
        tree |= {pid for pid, parent in _parents().items() if parent in tree}
    return tree - {root}


def _runs_uv(process):
    command = process.args
    first = command[0] if isinstance(command, (list, tuple)) and command else command
    return isinstance(first, (str, os.PathLike)) and os.path.basename(os.fspath(first)) == "uv"


def _kill(process):
    if process.poll() is not None or not _runs_uv(process):
        return _REAL_KILL(process)
    descendants = _descendants(process.pid)
    _REAL_KILL(process)
    for pid in descendants:
        _signal(pid, signal.SIGKILL)


def install():
    if os.name == "posix":
        subprocess.Popen.kill = _kill
