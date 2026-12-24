# CPython 3.15.3's Modules/mmapmodule.c in Python, for macOS and Linux.
import sys as _sys

import _posixcall as _k
from _posixcall import error_pending as _error_pending
from _thread import allocate_lock as _allocate_lock
from os import fstat as _fstat
from pcc.extern import c_int, c_int64, c_obj, c_rawptr, extern
from pcc.unsafe import int_to_ptr, load_i8, memcpy, memmove, store_i8

if _sys.platform == "win32":
    raise ImportError("mmap is not implemented for Windows")

_page_size = extern("getpagesize", (), c_int)
_memory_view = extern("py_memoryview_over_memory", (c_obj, c_rawptr, c_int64, c_int64), c_obj)

PROT_EXEC = 4
PROT_READ = 1
PROT_WRITE = 2
MAP_SHARED = 1
MAP_PRIVATE = 2
MS_ASYNC = 1
MS_INVALIDATE = 2
MADV_NORMAL = 0
MADV_RANDOM = 1
MADV_SEQUENTIAL = 2
MADV_WILLNEED = 3
MADV_DONTNEED = 4
if _k.DARWIN:
    MAP_ANON = 0x1000
    MAP_ANONYMOUS = 0x1000
    MAP_NORESERVE = 0x40
    MAP_NOEXTEND = 0x100
    MAP_HASSEMAPHORE = 0x200
    MAP_NOCACHE = 0x400
    MAP_JIT = 0x800
    MAP_RESILIENT_CODESIGN = 0x2000
    MAP_RESILIENT_MEDIA = 0x4000
    MAP_32BIT = 0x8000
    MAP_TRANSLATED_ALLOW_EXECUTE = 0x20000
    MAP_UNIX03 = 0x40000
    MAP_TPRO = 0x80000
    MS_SYNC = 0x10
    MADV_FREE = 5
    MADV_FREE_REUSABLE = 7
    MADV_FREE_REUSE = 8
    _DUPLICATE = 67  # F_DUPFD_CLOEXEC
else:
    from _posix_linux import _ARM
    MAP_DENYWRITE = 0x800
    MAP_EXECUTABLE = 0x1000
    MAP_ANON = 0x20
    MAP_ANONYMOUS = 0x20
    MAP_POPULATE = 0x8000
    MAP_STACK = 0x20000
    MAP_NORESERVE = 0x4000
    if not _ARM:
        MAP_32BIT = 0x40
    MS_SYNC = 4
    MADV_REMOVE = 9
    MADV_DONTFORK = 10
    MADV_DOFORK = 11
    MADV_HWPOISON = 100
    MADV_MERGEABLE = 12
    MADV_UNMERGEABLE = 13
    MADV_SOFT_OFFLINE = 101
    MADV_HUGEPAGE = 14
    MADV_NOHUGEPAGE = 15
    MADV_DONTDUMP = 16
    MADV_DODUMP = 17
    MADV_FREE = 8
    _DUPLICATE = 1030  # F_DUPFD_CLOEXEC

PAGESIZE = _page_size()
ALLOCATIONGRANULARITY = PAGESIZE

ACCESS_DEFAULT = 0
ACCESS_READ = 1
ACCESS_WRITE = 2
ACCESS_COPY = 3
_ACCESS_NAMES = ("ACCESS_DEFAULT", "ACCESS_READ", "ACCESS_WRITE", "ACCESS_COPY")

error = OSError

_LARGEST = 0x7FFFFFFFFFFFFFFF
_WINDOW = 65536  # the bytes of a map that a search copies at a time


def _name_memory(address, size, name):
    """Name anonymous memory in /proc/self/maps; prctl(PR_SET_VMA, ...)."""
    text = name + b"\0"
    return _k.call(157, 0x53564D41, 0, address, size, _k.bytes_address(text), 0)


class _Export:
    """What the memoryviews of one buffer request hold. The map knows it
    until the last of them goes. Another thread may add or remove one at any
    time, and a finalizer cannot take the map's lock: each is one operation
    on a dictionary."""

    __slots__ = ("_exporter",)

    def __init__(self, exporter):
        exporter._exports[id(self)] = None
        self._exporter = exporter

    @property
    def __pcc_exporter__(self):
        """What memoryview.obj returns."""
        return self._exporter

    def __del__(self):
        self._exporter._exports.pop(id(self), None)


class mmap:
    """Windows: mmap(fileno, length[, tagname[, access[, offset[, trackfd]]]])

Maps length bytes from the file specified by the file handle fileno,
and returns a mmap object.  If length is larger than the current size
of the file, the file is extended to contain length bytes.  If length
is 0, the maximum length of the map is the current size of the file,
except that if the file is empty Windows raises an exception (you cannot
create an empty mapping on Windows).

Unix: mmap(fileno, length[, flags[, prot[, access[, offset[, trackfd]]]]])

Maps length bytes from the file specified by the file descriptor fileno,
and returns a mmap object.  If length is 0, the maximum length of the map
will be the current size of the file when mmap is called.
flags specifies the nature of the mapping. MAP_PRIVATE creates a
private copy-on-write mapping, so changes to the contents of the mmap
object will be private to this process, and MAP_SHARED creates a mapping
that's shared with all other processes mapping the same areas of the file.
The default value is MAP_SHARED.

To map anonymous memory, pass -1 as the fileno (both versions)."""

    # The lock keeps close() and resize() in one thread away from the memory
    # that another thread reads or writes.
    __slots__ = ("_data", "_size", "_pos", "_offset", "_exports", "_fd", "_flags", "_access", "_trackfd", "_lock",
                 "__weakref__")

    def __new__(cls, fileno, length, flags=MAP_SHARED, prot=PROT_WRITE | PROT_READ, access=ACCESS_DEFAULT,
                offset=0, *, trackfd=True):
        fileno = _k.int_argument(fileno)
        length = _k.size_integer(length)
        flags = _k.int_argument(flags)
        prot = _k.int_argument(prot)
        access = _k.int_argument(access)
        offset = _k.integer(offset)
        trackfd = bool(trackfd)
        if length < 0:
            raise OverflowError("memory mapped length must be positive")
        if offset < 0:
            raise OverflowError("memory mapped offset must be positive")
        if access != ACCESS_DEFAULT and (flags != MAP_SHARED or prot != PROT_WRITE | PROT_READ):
            raise ValueError("mmap can't specify both access and flags, prot.")
        if access == ACCESS_READ:
            prot = PROT_READ
        elif access == ACCESS_COPY:
            flags = MAP_PRIVATE
        elif access == ACCESS_DEFAULT:
            if not prot & PROT_WRITE:
                access = ACCESS_READ
            elif not prot & PROT_READ:
                access = ACCESS_WRITE
        elif access != ACCESS_WRITE:
            raise ValueError("mmap invalid access parameter.")
        _sys.audit("mmap.__new__", fileno, length, access, offset)
        if fileno != -1:
            if _k.DARWIN:
                _k.call_blocking(72, fileno, 51, 0, 0, 0, 0)  # F_FULLFSYNC: the map shows what write() wrote
            try:
                status = _fstat(fileno)
            except OSError:
                status = None
            if status is not None and status.st_mode & 0o170000 == 0o100000:
                size = status.st_size
                if length == 0:
                    if size == 0:
                        raise ValueError("cannot mmap an empty file")
                    if offset >= size:
                        raise ValueError("mmap offset is greater than file size")
                    length = size - offset
                elif offset > size or size - offset < length:
                    raise ValueError("mmap length is greater than file size")
        self = object.__new__(cls)
        self._data = 0
        self._size = length
        self._pos = 0
        self._offset = offset
        self._exports = {}
        self._fd = -1
        self._access = access
        self._trackfd = trackfd
        self._lock = _allocate_lock()
        if fileno == -1:
            flags |= MAP_ANONYMOUS
        elif trackfd:
            self._fd = _k.check(_k.call(72, fileno, _DUPLICATE, 0, 0, 0, 0))
        self._flags = flags
        self._data = _k.check(_k.call_blocking(9, 0, length, prot, flags, fileno, offset))
        if flags & MAP_ANONYMOUS and not _k.DARWIN:
            _name_memory(self._data, length, b"cpython:mmap")
        return self

    def __del__(self):
        self._unmap()

    def _unmap(self):
        fd = self._fd
        data = self._data
        self._fd = -1
        self._data = 0
        if fd >= 0:
            _k.call_blocking(3, fd, 0, 0, 0, 0, 0)
        if data:
            _k.call_blocking(11, data, self._size, 0, 0, 0, 0)

    def _valid(self):
        """The address of the memory."""
        data = self._data
        if not data:
            raise ValueError("mmap closed or invalid")
        return data

    def _writable(self):
        if self._access == ACCESS_READ:
            raise TypeError("mmap can't modify a readonly memory map.")

    def _copy(self, start, stop):
        return _k.new_bytes(int_to_ptr(self._valid() + start), stop - start)

    @property
    def closed(self):
        return not self._data

    def close(self, /):
        with self._lock:
            if self._exports:
                raise BufferError("cannot close exported pointers exist")
            self._unmap()

    def _first(self, needle, start, stop):
        """The first place of ``needle`` in the map from ``start``, or -1."""
        step = _WINDOW
        while start + len(needle) <= stop:
            end = start + step + len(needle)
            found = self._copy(start, end if end < stop else stop).find(needle)
            if found >= 0:
                return start + found
            start += step + 1
            step = 16 * _WINDOW
        return -1

    def _last(self, needle, start, stop):
        while start + len(needle) <= stop:
            begin = stop - _WINDOW - len(needle)
            if begin < start:
                begin = start
            found = self._copy(begin, stop).rfind(needle)
            if found >= 0:
                return begin + found
            if begin == start:
                break
            stop = begin + len(needle) - 1
        return -1

    def _search(self, view, start, end, last):
        if type(view) is bytes:
            needle = view
        else:
            views = _k.Buffers([view], False)
            try:
                needle = _k.new_bytes(int_to_ptr(views.data()), views.total)
            finally:
                views.release()
        self._valid()
        begin = self._pos
        stop = self._size
        if start is not None:
            begin = _k.size_integer(start)
            if end is not None:
                stop = _k.size_integer(end)
        with self._lock:
            self._valid()
            size = self._size
            if begin < 0:
                begin += size
                if begin < 0:
                    begin = 0
            if stop < 0:
                stop += size
                if stop < 0:
                    stop = 0
            elif stop > size:
                stop = size
            if stop < begin:
                return -1
            if last:
                return self._last(needle, begin, stop)
            return self._first(needle, begin, stop)

    def find(self, view, start=None, end=None, /):
        return self._search(view, start, end, False)

    def rfind(self, view, start=None, end=None, /):
        return self._search(view, start, end, True)

    def flush(self, offset=0, size=-1, /, *, flags=0):
        offset = _k.size_integer(offset)
        size = _k.size_integer(size)
        flags = _k.int_argument(flags)
        with self._lock:
            data = self._valid()
            if size == -1:
                size = self._size - offset
            if size < 0 or offset < 0 or self._size - offset < size:
                raise ValueError("flush values out of range")
            if self._access == ACCESS_READ or self._access == ACCESS_COPY:
                return
            _k.check(_k.call_blocking(26, data + offset, size, flags if flags else MS_SYNC, 0, 0, 0))

    def madvise(self, option, start=0, length=None, /):
        option = _k.int_argument(option)
        start = _k.size_integer(start)
        self._valid()
        length = self._size if length is None else _k.size_integer(length)
        with self._lock:
            size = self._size
            if start < 0 or start >= size:
                raise ValueError("madvise start out of bounds")
            if length < 0:
                raise ValueError("madvise length invalid")
            if _LARGEST - start < length:
                raise OverflowError("madvise length too large")
            if start + length > size:
                length = size - start
            _k.check(_k.call_blocking(28, self._valid() + start, length, option, 0, 0, 0))

    def move(self, dest, src, count, /):
        dest = _k.size_integer(dest)
        src = _k.size_integer(src)
        count = _k.size_integer(count)
        with self._lock:
            data = self._valid()
            self._writable()
            if dest < 0 or src < 0 or count < 0 or self._size - dest < count or self._size - src < count:
                raise ValueError("source, destination, or count out of range")
            memmove(int_to_ptr(data + dest), int_to_ptr(data + src), count)

    def read(self, n=None, /):
        count = -1 if n is None else _number_of_bytes(n)
        with self._lock:
            self._valid()
            start = self._pos
            rest = self._size - start if start < self._size else 0
            if count < 0 or count > rest:
                count = rest
            result = self._copy(start, start + count)
            self._pos = start + count
        return result

    def read_byte(self, /):
        with self._lock:
            data = self._valid()
            start = self._pos
            if start >= self._size:
                raise ValueError("read byte out of range")
            self._pos = start + 1
            return load_i8(int_to_ptr(data + start), 0) & 255

    def readline(self, /):
        with self._lock:
            self._valid()
            start = self._pos
            if start >= self._size:
                return b""
            end = self._first(b"\n", start, self._size) + 1
            if not end:
                end = self._size
            result = self._copy(start, end)
            self._pos = end
        return result

    if not _k.DARWIN:
        def resize(self, newsize, /):
            newsize = _k.size_integer(newsize)
            with self._lock:
                data = self._valid()
                if self._exports:
                    raise BufferError("mmap can't resize with extant buffers exported.")
                if not self._trackfd:
                    raise ValueError("mmap can't resize with trackfd=False.")
                if self._access != ACCESS_WRITE and self._access != ACCESS_DEFAULT:
                    raise TypeError("mmap can't resize a readonly or copy-on-write memory map.")
                if newsize < 0 or _LARGEST - newsize < self._offset:
                    raise ValueError("new size out of range")
                if self._fd == -1 and not self._flags & MAP_PRIVATE and newsize > self._size:
                    raise ValueError("mmap: can't expand a shared anonymous mapping")
                if self._fd != -1:
                    _k.check(_k.call_blocking(77, self._fd, self._offset + newsize, 0, 0, 0, 0))
                self._data = _k.check(_k.call_blocking(25, data, self._size, newsize, 1, 0, 0))  # MREMAP_MAYMOVE
                self._size = newsize

    def seek(self, pos, whence=0, /):
        pos = _k.size_integer(pos)
        whence = _k.int_argument(whence)
        with self._lock:
            self._valid()
            if whence == 1:
                pos += self._pos
            elif whence == 2:
                pos += self._size
            elif whence != 0:
                raise ValueError("unknown seek type")
            if pos > self._size or pos < 0:
                raise ValueError("seek out of range")
            self._pos = pos
            return pos

    def seekable(self, /):
        return True

    def set_name(self, name, /):
        if not isinstance(name, str):
            raise TypeError("set_name() argument must be str, not " + _k.type_name(name))
        text = name.encode("utf-8")
        if 0 in text:
            raise ValueError("embedded null character")
        if _k.DARWIN:
            raise NotImplementedError("Annotation of mmap is not supported on this platform")
        if len(text) + 13 > 79:
            raise ValueError("name is too long")
        if not self._flags & MAP_ANONYMOUS:
            raise ValueError("Cannot set annotation on non-anonymous mappings")
        with self._lock:
            _k.check(_name_memory(self._data, self._size, b"cpython:mmap:" + text))

    def size(self, /):
        self._valid()
        if self._fd != -1:
            return _fstat(self._fd).st_size
        if self._trackfd:
            return self._size
        raise ValueError("can't get size with trackfd=False")

    def tell(self, /):
        self._valid()
        return self._pos

    def write(self, bytes, /):
        views = _k.Buffers([bytes], False)
        try:
            count = views.total
            with self._lock:
                data = self._valid()
                self._writable()
                start = self._pos
                if start > self._size or self._size - start < count:
                    raise ValueError("data out of range")
                memcpy(int_to_ptr(data + start), int_to_ptr(views.data()), count)
                self._pos = start + count
        finally:
            views.release()
        return count

    def write_byte(self, byte, /):
        value = _k.integer(byte)
        if value < 0:
            raise OverflowError("unsigned byte integer is less than minimum")
        if value > 255:
            raise OverflowError("unsigned byte integer is greater than maximum")
        with self._lock:
            data = self._valid()
            self._writable()
            start = self._pos
            if start >= self._size:
                raise ValueError("write byte out of range")
            store_i8(int_to_ptr(data + start), 0, value)
            self._pos = start + 1

    def __enter__(self, /):
        self._valid()
        return self

    def __exit__(self, exc_type, exc_value, traceback, /):
        self.close()

    def __repr__(self, /):
        name = type(self).__name__ if type(self) is not mmap else "mmap.mmap"
        if not self._data:
            return f"<{name} closed=True>"
        return (f"<{name} closed=False, access={_ACCESS_NAMES[self._access]}, length={self._size}, "
                f"pos={self._pos}, offset={self._offset}>")

    def __reduce_ex__(self, protocol, /):
        raise TypeError("cannot pickle '" + _full_name(self) + "' object")

    def __buffer__(self, flags, /):
        with self._lock:
            data = self._valid()
            readonly = self._access == ACCESS_READ
            if readonly and flags & 1:
                raise BufferError("Object is not writable.")
            result = _memory_view(_Export(self), int_to_ptr(data), self._size, 1 if readonly else 0)
        if _error_pending():
            raise
        return result

    def __release_buffer__(self, buffer, /):
        buffer.release()

    def __len__(self, /):
        self._valid()
        return self._size

    def _octet(self, place):
        with self._lock:
            return self._copy(place, place + 1)

    def __iter__(self):
        # The items of the sequence are bytes; m[i] is a number.
        place = 0
        while place < len(self):
            yield self._octet(place)
            place += 1

    def __reversed__(self):
        place = len(self)
        while place > 0:
            place -= 1
            yield self._octet(place)

    def __getitem__(self, key, /):
        self._valid()
        if isinstance(key, slice):
            with self._lock:
                data = self._valid()
                start, stop, step = key.indices(self._size)
                if step == 1:
                    return self._copy(start, stop) if stop > start else b""
                picked = range(start, stop, step)
                if not picked:
                    return b""
                if step > 0:
                    return self._copy(start, picked[-1] + 1)[::step]
                return self._copy(picked[-1], start + 1)[::step]
        if getattr(type(key), "__index__", None) is None:
            raise TypeError("mmap indices must be integers")
        place = _place(key)
        with self._lock:
            data = self._valid()
            if place < 0:
                place += self._size
            if place < 0 or place >= self._size:
                raise IndexError("mmap index out of range")
            return load_i8(int_to_ptr(data + place), 0) & 255

    def __setitem__(self, key, value, /):
        self._writable()
        if isinstance(key, slice):
            views = _k.Buffers([value], False)
            try:
                with self._lock:
                    data = self._valid()
                    start, stop, step = key.indices(self._size)
                    picked = range(start, stop, step)
                    count = len(picked)
                    if views.total != count:
                        raise IndexError("mmap slice assignment is wrong size")
                    source = int_to_ptr(views.data())
                    if step == 1:
                        if count:
                            memmove(int_to_ptr(data + start), source, count)
                    else:
                        for index in range(count):
                            store_i8(int_to_ptr(data + start + index * step), 0, load_i8(source, index))
            finally:
                views.release()
            return
        if getattr(type(key), "__index__", None) is None:
            raise TypeError("mmap indices must be integer")
        place = _place(key)
        if getattr(type(value), "__index__", None) is None:
            raise TypeError("mmap item value must be an int")
        value = _k.index(value)
        if not -_LARGEST <= value <= _LARGEST:
            raise TypeError("cannot fit 'int' into an index-sized integer")
        if value < 0 or value > 255:
            raise ValueError("mmap item value must be in range(0, 256)")
        with self._lock:
            data = self._valid()
            if place < 0:
                place += self._size
            if place < 0 or place >= self._size:
                raise IndexError("mmap index out of range")
            store_i8(int_to_ptr(data + place), 0, value)

    def __delitem__(self, key, /):
        self._writable()
        if isinstance(key, slice):
            raise TypeError("mmap object doesn't support slice deletion")
        if getattr(type(key), "__index__", None) is None:
            raise TypeError("mmap indices must be integer")
        _place(key)
        raise TypeError("mmap doesn't support item deletion")


def _full_name(value):
    cls = type(value)
    return "mmap.mmap" if cls is mmap else cls.__name__


def _place(key):
    place = _k.index(key)
    if not -_LARGEST <= place <= _LARGEST:
        raise IndexError("cannot fit '" + type(key).__name__ + "' into an index-sized integer")
    return place


def _number_of_bytes(value):
    if getattr(type(value), "__index__", None) is None:
        raise TypeError("argument should be integer or None, not '" + type(value).__name__ + "'")
    return _k.size_integer(value)
