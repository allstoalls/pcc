"""POSIX select for a single read stream, using the owned poll primitive."""
from __future__ import annotations

import sys
import time

from pcc.extern import c_int64, c_void, extern
from pcc.unsafe import poll_fd

_safepoint = extern("pcc_thread_safepoint", (), c_void)
_pending = extern("py_err_occurred", (), c_int64)


def select(rlist, wlist, xlist, timeout=None, /):
    """Retain the input object, including when readiness is due to EOF."""
    if sys.implementation.name != "pcc":
        import select as host
        return host.select(rlist, wlist, xlist, timeout)
    inputs = list(rlist)
    if list(wlist) or list(xlist) or len(inputs) != 1:
        raise NotImplementedError("select requires one read descriptor and no other lists")
    stream = inputs[0]
    if isinstance(stream, int):
        fd = stream
    else:
        if not hasattr(stream, "fileno"):
            raise TypeError("argument must be an int, or have a fileno() method.")
        fd = stream.fileno()
        if not isinstance(fd, int):
            raise TypeError("fileno() must return an integer")
    if fd < 0 or fd >= 1024:
        raise ValueError("filedescriptor out of range in select()")
    delay = -1
    deadline = 0
    if timeout is not None:
        if not isinstance(timeout, (int, float)):
            raise TypeError("timeout must be a float or None")
        if timeout < 0 or timeout != timeout:
            raise ValueError("invalid timeout")
        if timeout > 2147483.647:
            raise OverflowError("timeout exceeds poll interval")
        ns = int(timeout * 1000000000)
        deadline = time.monotonic_ns() + ns
        delay = (ns + 999999) // 1000000
    while True:
        events = poll_fd(fd, 1, delay)
        if events != -4:
            break
        _safepoint()
        if _pending():
            raise
        if timeout is not None:
            left = deadline - time.monotonic_ns()
            delay = (left + 999999) // 1000000 if left > 0 else 0
    if events < 0:
        raise OSError(-events, "poll failed")
    if events & 32:
        raise OSError(9, "Bad file descriptor")
    # POLLIN, POLLERR and POLLHUP all warrant a read attempt.
    if events & 25:
        return ([stream], [], [])
    return ([], [], [])
