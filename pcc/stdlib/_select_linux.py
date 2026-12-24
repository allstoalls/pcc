"""The Linux side of ``select``: constants and ``epoll``."""
import _posixcall as _k
from _select_wait import timeout_argument as _timeout_argument, wait as _wait
from pcc.unsafe import (
    free as _free, load_i32 as _load_i32, load_i8 as _load_i8, malloc as _malloc, ptr_is_null as _ptr_is_null,
    stack_alloc as _stack_alloc, store_i32 as _store_i32, store_i64 as _store_i64,
    target_platform_machine as _target_platform_machine,
)

PIPE_BUF = 4096
POLLIN = 1
POLLPRI = 2
POLLOUT = 4
POLLERR = 8
POLLHUP = 16
POLLNVAL = 32
POLLRDNORM = 64
POLLRDBAND = 128
POLLWRNORM = 256
POLLWRBAND = 512
POLLMSG = 1024
POLLRDHUP = 8192
EPOLLIN = 1
EPOLLOUT = 4
EPOLLPRI = 2
EPOLLERR = 8
EPOLLHUP = 16
EPOLLRDHUP = 8192
EPOLLET = 2147483648
EPOLLONESHOT = 1073741824
EPOLLEXCLUSIVE = 268435456
EPOLLRDNORM = 64
EPOLLRDBAND = 128
EPOLLWRNORM = 256
EPOLLWRBAND = 512
EPOLLMSG = 1024
EPOLLWAKEUP = 536870912
EPOLL_CLOEXEC = 524288

# struct epoll_event has no padding on x86-64; elsewhere its data is aligned.
_DATA = 4 if _load_i8(_target_platform_machine(), 0) == 120 else 8
_EVENT = _DATA + 8


class epoll:
    """select.epoll(sizehint=-1, flags=0)

    Returns an epolling object

    sizehint must be a positive integer or -1 for the default size. The
    sizehint is used to optimize internal data structures. It doesn't limit
    the maximum number of monitored events."""

    __module__ = "select"
    __slots__ = ("_descriptor",)

    def __new__(cls, sizehint=-1, flags=0):
        sizehint = _k.int_argument(sizehint)
        flags = _k.int_argument(flags)
        if sizehint != -1 and sizehint <= 0:
            raise ValueError("negative sizehint")
        if flags and flags != EPOLL_CLOEXEC:
            raise OSError("invalid flags")
        self = object.__new__(cls)
        self._descriptor = -1
        self._descriptor = _k.check(_k.call(291, EPOLL_CLOEXEC, 0, 0, 0, 0, 0))
        return self

    @classmethod
    def fromfd(cls, fd, /):
        """Create an epoll object from a given control fd."""
        descriptor = _k.int_argument(fd)
        self = object.__new__(cls)
        self._descriptor = -1
        if descriptor == -1:
            descriptor = _k.check(_k.call(291, EPOLL_CLOEXEC, 0, 0, 0, 0, 0))
        self._descriptor = descriptor
        return self

    def __del__(self):
        if self._descriptor >= 0:
            _k.call_blocking(3, self._descriptor, 0, 0, 0, 0, 0)
            self._descriptor = -1

    def _open(self):
        if self._descriptor < 0:
            raise ValueError("I/O operation on closed epoll object")
        return self._descriptor

    def close(self):
        """Close the epoll control file descriptor.

        Further operations on the epoll object will raise an exception."""
        descriptor = self._descriptor
        if descriptor >= 0:
            self._descriptor = -1
            _k.check(_k.call_blocking(3, descriptor, 0, 0, 0, 0, 0))

    @property
    def closed(self):
        """True if the epoll handler is closed"""
        return self._descriptor < 0

    def fileno(self):
        """Return the epoll control file descriptor."""
        return self._open()

    def _control(self, operation, fd, events):
        event = _stack_alloc(16)
        _store_i32(event, 0, events)
        _store_i64(event, _DATA, fd)
        _k.check(_k.call(233, self._open(), operation, fd, event, 0, 0))

    def register(self, fd, eventmask=EPOLLIN | EPOLLPRI | EPOLLOUT):
        """Registers a new fd or raises an OSError if the fd is already registered.

          fd
            the target file descriptor of the operation
          eventmask
            a bit set composed of the various EPOLL constants

        The epoll interface supports all file descriptors that support poll."""
        self._control(1, _k.fileno(fd), _k.short_integer(eventmask, 0xFFFFFFFF, "unsigned int"))

    def modify(self, fd, eventmask):
        """Modify event mask for a registered file descriptor.

          fd
            the target file descriptor of the operation
          eventmask
            a bit set composed of the various EPOLL constants"""
        self._control(3, _k.fileno(fd), _k.short_integer(eventmask, 0xFFFFFFFF, "unsigned int"))

    def unregister(self, fd):
        """Remove a registered file descriptor from the epoll object.

          fd
            the target file descriptor of the operation"""
        self._control(2, _k.fileno(fd), 0)

    def poll(self, timeout=None, maxevents=-1):
        """Wait for an event on the epoll file descriptor.

          timeout
            the maximum time to wait in seconds (as float);
            a timeout of None or -1 makes poll wait indefinitely
          maxevents
            the maximum number of events returned; -1 means no limit

        Returns a list containing any descriptors that have events to report,
        as a list of (fd, events) 2-tuples."""
        maxevents = _k.int_argument(maxevents)
        queue = self._open()
        duration = None
        if timeout is not None:
            duration = _timeout_argument(timeout)
            if not -2147483648000000 <= duration <= 2147483647000000:
                raise OverflowError("timeout is too large")
            if duration < 0:
                duration = None
        if maxevents == -1:
            maxevents = 1023
        elif maxevents < 1:
            raise ValueError("maxevents must be greater than 0, got " + str(maxevents))
        records = _malloc(maxevents * _EVENT)
        if _ptr_is_null(records):
            raise MemoryError()
        try:
            found = _wait(lambda left: _k.call_blocking(
                232, queue, records, maxevents, -1 if left < 0 else (left + 999999) // 1000000, 0, 0), duration)
            events = []
            for place in range(0, found * _EVENT, _EVENT):
                events.append((_load_i32(records, place + _DATA), _load_i32(records, place) & 0xFFFFFFFF))
            return events
        finally:
            _free(records)

    def __enter__(self):
        self._open()
        return self

    def __exit__(self, exc_type=None, exc_value=None, exc_tb=None, /):
        self.close()
