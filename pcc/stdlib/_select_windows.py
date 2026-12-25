"""``select`` of the ``select`` module for Windows, over WSAPoll."""
import _posixcall as _k
from _select_wait import timeout_argument as _timeout_argument, wait as _wait
from pcc.unsafe import (
    free as _free, load_i32 as _load_i32, malloc as _malloc, ptr_is_null as _ptr_is_null, store_i32 as _store_i32,
)

# CPython has these functions in C.
__pcc_builtin_functions__ = True

_SET_SIZE = 512  # FD_SETSIZE
_READABLE = 1 | 8 | 16   # POLLIN; a closed or failed connection reads too
_WRITABLE = 4            # POLLOUT
_FAILING = 2 | 8         # POLLPRI; a connection that could not be made


def _members(items):
    try:
        items = tuple(items)
    except TypeError:
        if hasattr(type(items), "__iter__"):
            raise
        raise TypeError("arguments 1-3 must be sequences") from None
    if len(items) > _SET_SIZE:
        raise ValueError("too many file descriptors in select()")
    return [(_k.fileno(item), item) for item in items]


# A builtin function of CPython: it does not become a method of the class in
# selectors.py that holds it.
@staticmethod
def select(rlist, wlist, xlist, timeout=None, /):
    """Wait until one or more file descriptors are ready for some kind of I/O.

    The first three arguments are iterables of file descriptors to be waited
    for:
    rlist -- wait until ready for reading
    wlist -- wait until ready for writing
    xlist -- wait for an "exceptional condition"
    If only one kind of condition is required, pass [] for the other lists.

    A file descriptor is either a socket or file object, or a small integer
    gotten from a fileno() method call on one of those.

    The optional 4th argument specifies a timeout in seconds; it may be
    a non-integer to specify fractions of seconds.  If it is absent
    or None, the call will never time out.

    The return value is a tuple of three lists corresponding to the first
    three arguments; each contains the subset of the corresponding file
    descriptors that are ready.

    *** IMPORTANT NOTICE ***
    On Windows, only sockets are supported; on Unix, all file
    descriptors can be used."""
    duration = None
    if timeout is not None:
        duration = _timeout_argument(timeout)
        if duration < 0:
            raise ValueError("timeout must be non-negative")
    groups = ((_members(rlist), 1, _READABLE), (_members(wlist), 4, _WRITABLE), (_members(xlist), 2, _FAILING))
    count = sum([len(members) for members, _, _ in groups])
    if count == 0:
        _k.fail(-22)  # WSAEINVAL
    records = _malloc(8 * count)
    if _ptr_is_null(records):
        raise MemoryError()
    try:
        place = 0
        for members, events, _ in groups:
            for descriptor, _ in members:
                _store_i32(records, place, descriptor)
                _store_i32(records, place + 4, events)
                place += 8
        _wait(lambda left: _k.call_blocking(7, records, count, -1 if left < 0 else (left + 999999) // 1000000,
                                            0, 0, 0), duration)
        result = []
        place = 0
        for members, _, wanted in groups:
            ready = []
            for _, item in members:
                happened = _load_i32(records, place + 4) >> 16 & 0xFFFF
                if happened & 32:  # POLLNVAL
                    _k.fail(-88)  # WSAENOTSOCK
                if happened & wanted:
                    ready.append(item)
                place += 8
            result.append(ready)
        return tuple(result)
    finally:
        _free(records)
