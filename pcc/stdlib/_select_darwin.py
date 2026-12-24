"""The macOS side of ``select``: constants, ``kevent`` and ``kqueue``."""
import _posixcall as _k
from _select_wait import timeout_argument as _timeout_argument, timespec as _timespec, wait as _wait
from pcc.unsafe import (
    free as _free, load_i32 as _load_i32, load_i64 as _load_i64, malloc as _malloc, ptr_is_null as _ptr_is_null,
    stack_alloc as _stack_alloc, store_i32 as _store_i32, store_i64 as _store_i64,
)

PIPE_BUF = 512
POLLIN = 1
POLLPRI = 2
POLLOUT = 4
POLLERR = 8
POLLHUP = 16
POLLNVAL = 32
POLLRDNORM = 64
POLLRDBAND = 128
POLLWRNORM = 4
POLLWRBAND = 256
KQ_FILTER_READ = -1
KQ_FILTER_WRITE = -2
KQ_FILTER_AIO = -3
KQ_FILTER_VNODE = -4
KQ_FILTER_PROC = -5
KQ_FILTER_SIGNAL = -6
KQ_FILTER_TIMER = -7
KQ_EV_ADD = 1
KQ_EV_DELETE = 2
KQ_EV_ENABLE = 4
KQ_EV_DISABLE = 8
KQ_EV_ONESHOT = 16
KQ_EV_CLEAR = 32
KQ_EV_SYSFLAGS = 61440
KQ_EV_FLAG1 = 8192
KQ_EV_EOF = 32768
KQ_EV_ERROR = 16384
KQ_NOTE_LOWAT = 1
KQ_NOTE_DELETE = 1
KQ_NOTE_WRITE = 2
KQ_NOTE_EXTEND = 4
KQ_NOTE_ATTRIB = 8
KQ_NOTE_LINK = 16
KQ_NOTE_RENAME = 32
KQ_NOTE_REVOKE = 64
KQ_NOTE_EXIT = 2147483648
KQ_NOTE_FORK = 1073741824
KQ_NOTE_EXEC = 536870912
KQ_NOTE_PCTRLMASK = -1048576
KQ_NOTE_PDATAMASK = 1048575
KQ_NOTE_TRACK = 1
KQ_NOTE_CHILD = 4
KQ_NOTE_TRACKERR = 2

_EVENT = 32  # struct kevent


def _field(name, bits, signed, place):
    """An attribute that holds one member of the C structure. A value that
    does not fit loses its high bits with a warning."""
    limit = 1 << bits
    kind = {16: "short", 32: "int", 64: "long"}[bits]

    def read(self):
        return self._values[place]

    def write(self, value):
        number = _k.index(value)
        kept = number & limit - 1
        if signed and kept >> bits - 1:
            kept -= limit
        if number < 0 and not signed:
            _k.warn(RuntimeWarning, "Writing negative value into unsigned field")
        elif kept != number:
            if bits == 64:
                raise OverflowError("Python int too large to convert to C " + ("" if signed else "unsigned ") + kind)
            _k.warn(RuntimeWarning, "Truncation of value to " + ("" if signed else "unsigned ") + kind)
        self._values[place] = kept

    return property(read, write)


class kevent:
    """kevent(ident, filter=KQ_FILTER_READ, flags=KQ_EV_ADD, fflags=0, data=0, udata=0)

    This object is the equivalent of the struct kevent for the C API.

    See the kqueue manpage for more detailed information about the meaning
    of the arguments.

    One minor note: while you might hope that udata could store a
    reference to a python object, it cannot, because it is impossible to
    keep a proper reference count of the object once it's passed into the
    kernel. Therefore, I have restricted it to only storing an integer.  I
    recommend ignoring it and simply using the 'ident' field to key off
    of. You could also set up a dictionary on the python side to store a
    udata->object mapping."""

    __module__ = "select"
    __slots__ = ("_values",)

    def __init__(self, ident, filter=KQ_FILTER_READ, flags=KQ_EV_ADD, fflags=0, data=0, udata=0):
        filter = _k.integer(filter)
        if filter > 32767:
            raise OverflowError("signed short integer is greater than maximum")
        if filter < -32768:
            raise OverflowError("signed short integer is less than minimum")
        flags = _k.index(flags) & 0xFFFF
        fflags = _k.index(fflags) & 0xFFFFFFFF
        data = _k.index(data)
        if not -9223372036854775808 <= data <= 9223372036854775807:
            raise OverflowError("int too big to convert")
        udata = _k.index(udata) & 0xFFFFFFFFFFFFFFFF
        if hasattr(type(ident), "__index__"):
            ident = _k.short_integer(ident, 0xFFFFFFFFFFFFFFFF, "kqueue event identifier")
        else:
            ident = _k.fileno(ident)
        self._values = [ident, filter, flags, fflags, data, udata]

    ident = _field("ident", 64, False, 0)
    filter = _field("filter", 16, True, 1)
    flags = _field("flags", 16, False, 2)
    fflags = _field("fflags", 32, False, 3)
    data = _field("data", 64, True, 4)
    udata = _field("udata", 64, False, 5)

    def __repr__(self):
        ident, filter, flags, fflags, data, udata = self._values
        return ("<select.kevent ident=" + str(ident) + " filter=" + str(filter) + " flags=" + hex(flags)
                + " fflags=" + hex(fflags) + " data=" + hex(data & 0xFFFFFFFFFFFFFFFF)
                + " udata=" + hex(udata) + ">")

    __hash__ = None

    def __eq__(self, other):
        return self._values == other._values if isinstance(other, kevent) else NotImplemented

    def __ne__(self, other):
        return self._values != other._values if isinstance(other, kevent) else NotImplemented

    def __lt__(self, other):
        return self._values < other._values if isinstance(other, kevent) else NotImplemented

    def __le__(self, other):
        return self._values <= other._values if isinstance(other, kevent) else NotImplemented

    def __gt__(self, other):
        return self._values > other._values if isinstance(other, kevent) else NotImplemented

    def __ge__(self, other):
        return self._values >= other._values if isinstance(other, kevent) else NotImplemented

    def _write(self, address: int):
        ident, filter, flags, fflags, data, udata = self._values
        _store_i64(address, 0, _signed(ident))
        _store_i32(address, 8, filter & 0xFFFF | flags << 16)
        _store_i32(address, 12, fflags)
        _store_i64(address, 16, data)
        _store_i64(address, 24, _signed(udata))


def _signed(number):
    return number - (1 << 64) if number >> 63 else number


def _read_event(address: int):
    pair = _load_i32(address, 8) & 0xFFFFFFFF
    filter = pair & 0xFFFF
    event = kevent.__new__(kevent)
    event._values = [
        _load_i64(address, 0) & 0xFFFFFFFFFFFFFFFF, filter - 0x10000 if filter & 0x8000 else filter,
        pair >> 16, _load_i32(address, 12) & 0xFFFFFFFF, _load_i64(address, 16),
        _load_i64(address, 24) & 0xFFFFFFFFFFFFFFFF]
    return event


class kqueue:
    """Kqueue syscall wrapper.

    For example, to start watching a socket for input:
    >>> kq = kqueue()
    >>> sock = socket()
    >>> sock.connect((host, port))
    >>> kq.control([kevent(sock, KQ_FILTER_WRITE, KQ_EV_ADD)], 0)

    To wait one second for it to become writeable:
    >>> kq.control(None, 1, 1000)

    To stop listening:
    >>> kq.control([kevent(sock, KQ_FILTER_WRITE, KQ_EV_DELETE)], 0)"""

    __module__ = "select"
    __slots__ = ("_descriptor", "_process")

    def __new__(cls):
        self = object.__new__(cls)
        self._descriptor = -1
        self._process = _k.call(39, 0, 0, 0, 0, 0, 0)
        descriptor = _k.check(_k.call(1070, 0, 0, 0, 0, 0, 0))
        _k.call(1061, descriptor, 0, 0, 0, 0, 0)
        self._descriptor = descriptor
        return self

    @classmethod
    def fromfd(cls, fd, /):
        """Create a kqueue object from a given control fd."""
        descriptor = _k.int_argument(fd)
        self = object.__new__(cls)
        self._descriptor = -1
        self._process = _k.call(39, 0, 0, 0, 0, 0, 0)
        if descriptor == -1:
            descriptor = _k.check(_k.call(1070, 0, 0, 0, 0, 0, 0))
        self._descriptor = descriptor
        return self

    def _held(self):
        """The descriptor, or -1. A child process does not have its parent's
        queues; the number may belong to something else there."""
        if self._descriptor >= 0 and self._process != _k.call(39, 0, 0, 0, 0, 0, 0):
            self._descriptor = -1
        return self._descriptor

    def __del__(self):
        descriptor = self._held()
        if descriptor >= 0:
            self._descriptor = -1
            _k.call_blocking(3, descriptor, 0, 0, 0, 0, 0)

    def _open(self):
        descriptor = self._held()
        if descriptor < 0:
            raise ValueError("I/O operation on closed kqueue object")
        return descriptor

    def close(self):
        """Close the kqueue control file descriptor.

        Further operations on the kqueue object will raise an exception."""
        descriptor = self._held()
        if descriptor >= 0:
            self._descriptor = -1
            _k.check(_k.call_blocking(3, descriptor, 0, 0, 0, 0, 0))

    @property
    def closed(self):
        """True if the kqueue handler is closed"""
        return self._held() < 0

    def fileno(self):
        """Return the kqueue control file descriptor."""
        return self._open()

    def control(self, changelist, maxevents, timeout=None, /):
        """Calls the kernel kevent function.

          changelist
            Must be an iterable of kevent objects describing the changes to be made
            to the kernel's watch list or None.
          maxevents
            The maximum number of events that the kernel will return.
          timeout
            The maximum time to wait in seconds, or else None to wait forever.
            This accepts non-integers for smaller timeouts, too."""
        maxevents = _k.int_argument(maxevents)
        queue = self._open()
        if maxevents < 0:
            raise ValueError("Length of eventlist must be 0 or positive, got " + str(maxevents))
        duration = None
        if timeout is not None:
            duration = _timeout_argument(timeout)
            if duration < 0:
                raise ValueError("timeout must be positive or None")
        changes = ()
        if changelist is not None:
            if not hasattr(type(changelist), "__iter__") and not hasattr(type(changelist), "__getitem__"):
                raise TypeError("changelist is not iterable")
            changes = tuple(changelist)
            for change in changes:
                if not isinstance(change, kevent):
                    raise TypeError("changelist must be an iterable of select.kevent objects")
        count = len(changes)
        memory = _malloc((count if count > maxevents else maxevents) * _EVENT + _EVENT)
        if _ptr_is_null(memory):
            raise MemoryError()
        try:
            for place in range(count):
                changes[place]._write(memory + place * _EVENT)
            limit = _stack_alloc(16)
            found = _wait(lambda left: _k.call_blocking(1071, queue, memory, count, memory, maxevents,
                                                        _timespec(left, limit)), duration)
            return [_read_event(memory + place * _EVENT) for place in range(found)]
        finally:
            _free(memory)
