"""``select`` and ``poll`` of the ``select`` module, for macOS and Linux."""
import sys as _sys

import _posixcall as _k
from _select_wait import timeout_argument as _timeout_argument, timespec as _timespec, wait as _wait
from pcc.unsafe import (
    free as _free, load_i32 as _load_i32, load_i8 as _load_i8, malloc as _malloc, ptr_is_null as _ptr_is_null,
    stack_alloc as _stack_alloc, store_i32 as _store_i32, store_i64 as _store_i64, store_i8 as _store_i8,
)

# CPython has these functions in C, in the module select.
__name__ = "select"
__pcc_builtin_functions__ = True

if _sys.platform in ("darwin", "ios"):
    from _select_darwin import *
else:
    from _select_linux import *

_SET_SIZE = 1024  # FD_SETSIZE
# Linux has ppoll, whose timespec has no limit of 2**31 milliseconds.
_HAS_PPOLL = _sys.platform not in ("darwin", "ios")


def _fill(items, address: int):
    """Put the descriptors in a cleared fd_set. Returns the pairs (descriptor,
    object) and the largest descriptor + 1."""
    try:
        items = tuple(items)
    except TypeError:
        if hasattr(type(items), "__iter__"):
            raise
        raise TypeError("arguments 1-3 must be sequences") from None
    for place in range(0, _SET_SIZE // 8, 8):
        _store_i64(address, place, 0)
    pairs = []
    limit = 0
    for item in items:
        descriptor = _k.fileno(item)
        if descriptor >= _SET_SIZE:
            raise ValueError("filedescriptor out of range in select()")
        if len(pairs) >= _SET_SIZE:
            raise ValueError("too many file descriptors in select()")
        place = descriptor >> 3
        _store_i8(address, place, _load_i8(address, place) | 1 << (descriptor & 7))
        if descriptor >= limit:
            limit = descriptor + 1
        pairs.append((descriptor, item))
    return pairs, limit


def _members(pairs, address: int):
    return [item for descriptor, item in pairs
            if _load_i8(address, descriptor >> 3) >> (descriptor & 7) & 1]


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
    sets = _stack_alloc(3 * _SET_SIZE // 8 + 16)
    others = sets + _SET_SIZE // 8
    failures = others + _SET_SIZE // 8
    readable, limit = _fill(rlist, sets)
    writable, bound = _fill(wlist, others)
    if bound > limit:
        limit = bound
    failing, bound = _fill(xlist, failures)
    if bound > limit:
        limit = bound
    duration_record = failures + _SET_SIZE // 8

    def call(left):
        record = 0
        if left >= 0:
            # A struct timeval, rounded up to a microsecond.
            left = (left + 999) // 1000
            _store_i64(duration_record, 0, left // 1000000)
            _store_i64(duration_record, 8, left % 1000000)
            record = duration_record
        return _k.call_blocking(23, limit, sets if readable else 0, others if writable else 0,
                                failures if failing else 0, record, 0)

    if _wait(call, duration) == 0:
        return [], [], []
    return _members(readable, sets), _members(writable, others), _members(failing, failures)


class _Polling:
    __slots__ = ("_events", "_running")

    def __new__(cls, *args, **kwargs):
        raise TypeError("cannot create 'select.poll' instances")

    def register(self, fd, eventmask=POLLIN | POLLPRI | POLLOUT, /):
        """Register a file descriptor with the polling object.

          fd
            either an integer, or an object with a fileno() method returning an int
          eventmask
            an optional bitmask describing the type of events to check for"""
        descriptor = _k.fileno(fd)
        self._events[descriptor] = _k.short_integer(eventmask, 0xFFFF, "unsigned short")

    def modify(self, fd, eventmask, /):
        """Modify an already registered file descriptor.

          fd
            either an integer, or an object with a fileno() method returning
            an int
          eventmask
            a bitmask describing the type of events to check for"""
        descriptor = _k.fileno(fd)
        eventmask = _k.short_integer(eventmask, 0xFFFF, "unsigned short")
        if descriptor not in self._events:
            _k.fail(-2)
        self._events[descriptor] = eventmask

    def unregister(self, fd, /):
        """Remove a file descriptor being tracked by the polling object."""
        del self._events[_k.fileno(fd)]

    def poll(self, timeout=None, /):
        """Polls the set of registered file descriptors.

          timeout
            The maximum time to wait in milliseconds, or else None (or a negative
            value) to wait indefinitely.

        Returns a list containing any descriptors that have events or errors
        to report, as a list of (fd, event) 2-tuples."""
        duration = None
        if timeout is not None:
            duration = _timeout_argument(timeout, 1000000)
            if not _HAS_PPOLL and not -2147483648000000 <= duration <= 2147483647000000:
                raise OverflowError("timeout is too large")
            if duration < 0:
                duration = None
        if self._running:
            raise RuntimeError("concurrent poll() invocation")
        count = len(self._events)
        records = _malloc(8 * count + 8)
        if _ptr_is_null(records):
            raise MemoryError()
        place = 0
        for descriptor, eventmask in self._events.items():
            _store_i32(records, place, descriptor)
            _store_i32(records, place + 4, eventmask)
            place += 8
        self._running = True
        try:
            if _HAS_PPOLL:
                limit = _stack_alloc(16)
                found = _wait(lambda left: _k.call_blocking(271, records, count, _timespec(left, limit), 0, 8, 0),
                              duration)
            else:
                found = _wait(lambda left: _k.call_blocking(7, records, count, _milliseconds(left), 0, 0, 0),
                              duration)
            events = []
            place = 0
            while len(events) < found:
                happened = _load_i32(records, place + 4) >> 16 & 0xFFFF
                if happened:
                    events.append((_load_i32(records, place), happened))
                place += 8
            return events
        finally:
            self._running = False
            _free(records)


def _milliseconds(duration):
    return -1 if duration < 0 else (duration + 999999) // 1000000


_Polling.__name__ = _Polling.__qualname__ = "poll"
_Polling.__module__ = "select"


def poll():
    """Returns a polling object.

    This object supports registering and unregistering file descriptors, and
    then polling them for I/O events."""
    result = object.__new__(_Polling)
    result._events = {}
    result._running = False
    return result
