"""CPython's ``_io``: the streams of the io module.

``open`` is the runtime's own: a file it opens reads, decodes and writes
without any of the Python code below, and its class is one of the classes
here (``type(f) is TextIOWrapper``). This module holds what a program builds
around other objects: buffers over a raw stream of its own, a text layer over
any binary stream, and streams in memory. The buffered classes, the newline
decoder and the text layer follow CPython 3.15's ``Lib/_pyio.py`` with the
argument checks, errors and raw reads of ``Modules/_io``. The runtime calls
``_open_text`` for a text file whose codec it has no native code for.

``StringIO`` and ``BytesIO`` keep the written pieces and join them when the
text is read, so a stream built by many writes costs linear time.
"""
import sys
from _thread import allocate_lock, get_ident
from errno import EAGAIN as _would_block

from _codecs import lookup
from pcc.extern import c_int64, c_obj, extern

# CPython has these functions in C.
__pcc_builtin_functions__ = True

DEFAULT_BUFFER_SIZE = 128 * 1024

# The builtins themselves. Importing the builtins module for them would link
# everything that it names, eval() and its parser included.
BlockingIOError = BlockingIOError
open = open

# Files raise it in programs that never import io, so the runtime makes it.
_file_unsupported_class = extern("py_file_unsupported_class", (), c_obj)
_native_linked_close = extern("pcc_file_gc_linked_close", (c_obj, c_obj), c_obj)
UnsupportedOperation = _file_unsupported_class()


def open_code(path):
    """Opens the provided file with the intent to import the contents.

This may perform extra validation beyond open(), but is otherwise interchangeable
with calling open(path, 'rb')."""
    if not isinstance(path, str):
        raise TypeError("open_code() argument 'path' must be str, not " + type(path).__name__)
    return open(path, "rb")


def text_encoding(encoding, stacklevel=2, /):
    """A helper function to choose the text encoding.

When encoding is not None, this function returns it.
Otherwise, this function returns the default text encoding
(i.e. "locale" or "utf-8" depends on UTF-8 mode).

This function emits an EncodingWarning if encoding is None and
sys.flags.warn_default_encoding is true.

This can be used in APIs that have an encoding=None parameter.
However, please consider using encoding="utf-8" for new APIs."""
    return "utf-8" if encoding is None else encoding


# value.__index__(), or CPython's TypeError.
_has_index = extern("py_obj_has_index", (c_obj,), c_int64)
_as_index = extern("py_obj_index", (c_obj,), c_obj)
_bytearray_exports = extern("pcc_bytearray_exports", (c_obj,), c_int64)
_member_view = extern("py_bytearray_member_view", (c_obj, c_obj), c_obj)
_MOST = (1 << 63) - 1
_LEAST = -_MOST - 1


def _index(value) -> int:
    """An optional size argument, -1 for None."""
    if value is None:
        return -1
    if type(value) is int:
        # The default for read() and readline() already fits Py_ssize_t.
        if value == -1:
            return -1
        number = value
    else:
        if not _has_index(value) and not issubclass(type(value), int):
            raise TypeError("argument should be integer or None, not '" + type(value).__name__ + "'")
        number = _as_index(value)
    if number > _MOST or number < _LEAST:
        raise OverflowError("cannot fit '" + type(value).__name__ + "' into an index-sized integer")
    return number


def _as_size(value):
    value = _as_index(value)
    if value > _MOST or value < -_MOST - 1:
        raise OverflowError("Python int too large to convert to C ssize_t")
    return value


def _as_length(value):
    value = _as_index(value)
    if value > _MOST or value < -_MOST - 1:
        raise OverflowError("cannot fit 'int' into an index-sized integer")
    return value


def _as_offset(value):
    value = _as_index(value)
    if value > _MOST or value < -_MOST - 1:
        raise ValueError("cannot fit 'int' into an offset-sized integer")
    return value


def _c_text(value):
    """Check a string that CPython passes on as a C one."""
    value.encode("utf-8")
    if "\0" in value:
        raise ValueError("embedded null character")


class _IOBase:
    """The abstract base class for all I/O classes.

This class provides dummy implementations for many methods that
derived classes can override selectively; the default implementations
represent a file that cannot be read, written or seeked.

Even though IOBase does not declare read, readinto, or write because
their signatures will vary, implementations and clients should
consider those methods part of the interface. Also, implementations
may raise UnsupportedOperation when operations they do not support are
called.

The basic type used for binary data read from or written to a file is
bytes. Other bytes-like objects are accepted as method arguments too.
In some cases (such as readinto), a writable object is required. Text
I/O classes work with str data.

Note that calling any method (except additional calls to close(),
which are ignored) on a closed stream should raise a ValueError.

IOBase (and its subclasses) support the iterator protocol, meaning
that an IOBase object can be iterated over yielding the lines in a
stream.

IOBase also supports the :keyword:`with` statement. In this example,
fp is closed after the suite of the with statement is complete:

with open('spam.txt', 'r') as fp:
    fp.write('Spam and eggs!')
"""

    __closed = False

    def seek(self, offset, whence=0, /):
        """Change the stream position to the given byte offset.

  offset
    The stream position, relative to 'whence'.
  whence
    The relative position to seek from.

The offset is interpreted relative to the position indicated by whence.
Values for whence are:

* os.SEEK_SET or 0 -- start of stream (the default); offset should be zero or positive
* os.SEEK_CUR or 1 -- current stream position; offset may be negative
* os.SEEK_END or 2 -- end of stream; offset is usually negative

Return the new absolute position."""
        raise UnsupportedOperation("seek")

    def tell(self):
        """Return current stream position."""
        return self.seek(0, 1)

    def truncate(self, size=None, /):
        """Truncate file to size bytes.

File pointer is left unchanged. Size defaults to the current IO position
as reported by tell(). Return the new size."""
        raise UnsupportedOperation("truncate")

    def flush(self):
        """Flush write buffers, if applicable.

This is not implemented for read-only and non-blocking streams."""
        if self.__closed:
            raise ValueError("I/O operation on closed file.")

    def close(self):
        """Flush and close the IO object.

This method has no effect if the file is already closed."""
        if not self.__closed:
            try:
                self.flush()
            finally:
                self.__closed = True

    def __del__(self):
        _IOBase._finalize_close(self, False)

    def _finalize_close(self, native_gc):
        # Without a usable ``closed`` there is nothing to finish.
        try:
            if self.closed:
                return
        except BaseException:
            return
        try:
            self._finalizing = True
        except BaseException:
            pass
        try:
            if native_gc:
                self._native_gc_close()
            else:
                self.close()
        except BaseException as error:
            sys._report_unraisable(error, f"Exception ignored while finalizing file {self!r}", None)

    @property
    def closed(self):
        return self.__closed

    def seekable(self):
        """Return whether object supports random access.

If False, seek(), tell() and truncate() will raise OSError.
This method may need to do a test seek()."""
        return False

    def readable(self):
        """Return whether object was opened for reading.

If False, read() will raise OSError."""
        return False

    def writable(self):
        """Return whether object was opened for writing.

If False, write() will raise OSError."""
        return False

    def _checkClosed(self):
        if self.closed:
            raise ValueError("I/O operation on closed file.")

    def _checkSeekable(self):
        if self.seekable() is not True:
            raise UnsupportedOperation("File or stream is not seekable.")
        return True

    def _checkReadable(self):
        if self.readable() is not True:
            raise UnsupportedOperation("File or stream is not readable.")
        return True

    def _checkWritable(self):
        if self.writable() is not True:
            raise UnsupportedOperation("File or stream is not writable.")
        return True

    def fileno(self):
        """Return underlying file descriptor if one exists.

Raise OSError if the IO object does not use a file descriptor."""
        raise UnsupportedOperation("fileno")

    def isatty(self):
        """Return whether this is an 'interactive' stream.

Return False if it can't be determined."""
        self._checkClosed()
        return False

    def __enter__(self):
        self._checkClosed()
        return self

    def __exit__(self, *args):
        self.close()

    def readline(self, size=-1, /):
        """Read and return a line from the stream.

If size is specified, at most size bytes will be read.

The line terminator is always b'\\n' for binary files; for text
files, the newlines argument to open can be used to select the line
terminator(s) recognized."""
        size = _index(size)
        # A read-ahead of the stream's own tells how much ends the line.
        peek = getattr(self, "peek", None)
        line = bytearray()
        while size < 0 or len(line) < size:
            wanted = 1
            if peek is not None:
                ahead = peek(1)
                if not isinstance(ahead, bytes):
                    raise OSError("peek() should have returned a bytes object, not '" + type(ahead).__name__ + "'")
                if ahead:
                    wanted = ahead.find(b"\n") + 1 or len(ahead)
                    if size >= 0:
                        wanted = min(wanted, size - len(line))
            piece = self.read(wanted)
            if not isinstance(piece, bytes):
                raise OSError("read() should have returned a bytes object, not '" + type(piece).__name__ + "'")
            if not piece:
                break
            line += piece
            if piece.endswith(b"\n"):
                break
        return bytes(line)

    def __iter__(self):
        self._checkClosed()
        return self

    def __next__(self):
        line = self.readline()
        if not line:
            raise StopIteration
        return line

    def readlines(self, hint=-1, /):
        """Return a list of lines from the stream.

hint can be specified to control the number of lines read: no more
lines will be read if the total size (in bytes/characters) of all
lines so far exceeds hint."""
        hint = _index(hint)
        if hint <= 0:
            return list(self)
        lines = []
        total = 0
        for line in self:
            lines.append(line)
            total += len(line)
            if total > hint:
                break
        return lines

    def writelines(self, lines, /):
        """Write a list of lines to stream.

Line separators are not added, so it is usual for each of the
lines provided to have a line separator at the end."""
        self._checkClosed()
        for line in lines:
            self.write(line)


class _RawIOBase(_IOBase):
    """Base class for raw binary I/O."""

    def read(self, size=-1, /):
        size = _index(size)
        if size < 0:
            return self.readall()
        data = bytearray(size)
        count = self.readinto(data)
        if count is None:
            return None
        count = _as_index(count)
        if count < 0 or count > size:
            raise ValueError(f"readinto returned {count} outside buffer size {size}")
        # A view of the bytes that readinto() kept stops both.
        del data[count:]
        return data.take_bytes()

    def readall(self):
        """Read until EOF, using multiple read() call."""
        pieces = []
        while True:
            data = self.read(DEFAULT_BUFFER_SIZE)
            if data is None and not pieces:
                return None
            if data is None or data == b"":
                return b"".join(pieces)
            if not isinstance(data, bytes):
                raise TypeError("read() should return bytes")
            pieces.append(data)

    def readinto(self, buffer, /):
        raise UnsupportedOperation("readinto")

    def write(self, b, /):
        raise UnsupportedOperation("write")


class _BufferedIOBase(_IOBase):
    """Base class for buffered IO objects.

The main difference with RawIOBase is that the read() method
supports omitting the size argument, and does not have a default
implementation that defers to readinto().

In addition, read(), readinto() and write() may raise
BlockingIOError if the underlying raw stream is in non-blocking
mode and not ready; unlike their raw counterparts, they will never
return None.

A typical implementation should not inherit from a RawIOBase
implementation, but wrap one.
"""

    def read(self, size=-1, /):
        """Read and return up to n bytes.

If the size argument is omitted, None, or negative, read and
return all data until EOF.

If the size argument is positive, and the underlying raw stream is
not 'interactive', multiple raw reads may be issued to satisfy
the byte count (unless EOF is reached first).
However, for interactive raw streams (as well as sockets and pipes),
at most one raw read will be issued, and a short result does not
imply that EOF is imminent.

Return an empty bytes object on EOF.

Return None if the underlying raw stream was open in non-blocking
mode and no data is available at the moment."""
        raise UnsupportedOperation("read")

    def read1(self, size=-1, /):
        """Read and return up to size bytes, with at most one read() call to the underlying raw stream.

Return an empty bytes object on EOF.
A short result does not imply that EOF is imminent."""
        raise UnsupportedOperation("read1")

    def readinto(self, buffer, /):
        return self._read_into(buffer, False)

    def readinto1(self, buffer, /):
        return self._read_into(buffer, True)

    def _read_into(self, buffer, once):
        view = memoryview(buffer).cast("B")
        data = self.read1(len(view)) if once else self.read(len(view))
        if not isinstance(data, bytes):
            raise TypeError("read() should return bytes")
        if len(data) > len(view):
            raise ValueError(f"read() returned too much data: {len(view)} bytes requested, {len(data)} returned")
        view[:len(data)] = data
        return len(data)

    def write(self, buffer, /):
        """Write buffer b to the IO stream.

Return the number of bytes written, which is always
the length of b in bytes.

Raise BlockingIOError if the buffer is full and the
underlying raw stream cannot accept more data at the moment."""
        raise UnsupportedOperation("write")

    def detach(self):
        """Disconnect this buffer from its underlying raw stream and return it.

After the raw stream has been detached, the buffer is in an unusable
state."""
        raise UnsupportedOperation("detach")


class _TextIOBase(_IOBase):
    """Base class for text I/O.

This class provides a character and line based interface to stream
I/O. There is no readinto method because Python's character strings
are immutable.
"""

    def read(self, size=-1, /):
        """Read at most size characters from stream.

Read from underlying buffer until we have size characters or we hit EOF.
If size is negative or omitted, read until EOF."""
        raise UnsupportedOperation("read")

    def readline(self, size=-1, /):
        """Read until newline or EOF.

Return an empty string if EOF is hit immediately.
If size is specified, at most size characters will be read."""
        raise UnsupportedOperation("readline")

    def write(self, s, /):
        """Write string s to stream.

Return the number of characters written
(which is always equal to the length of the string)."""
        raise UnsupportedOperation("write")

    def detach(self):
        """Separate the underlying buffer from the TextIOBase and return it.

After the underlying buffer has been detached, the TextIO is in an unusable state."""
        raise UnsupportedOperation("detach")

    @property
    def encoding(self):
        """Encoding of the text stream.

Subclasses should override."""
        return None

    @property
    def newlines(self):
        """Line endings translated so far.

Only line endings translated during reading are considered.

Subclasses should override."""
        return None

    @property
    def errors(self):
        """The error setting of the decoder or encoder.

Subclasses should override."""
        return None


class _Exclusive:
    """The lock of a buffered stream, which reports a call from a signal
    handler or a finalizer into the call it interrupted."""

    __slots__ = ("_lock", "_owner", "_stream")

    def __init__(self):
        self._lock = allocate_lock()
        self._owner = 0

    def enter(self, stream):
        if not self._lock.acquire(False):
            if self._owner == get_ident():
                raise RuntimeError(f"reentrant call inside {stream!r}")
            self._lock.acquire()
        self._owner = get_ident()

    def leave(self):
        self._owner = 0
        self._lock.release()


class _Buffered(_BufferedIOBase):
    """What the buffers around a raw stream share."""

    _raw = None
    _ready = False

    def _start(self, raw, buffer_size):
        if buffer_size <= 0:
            raise ValueError("buffer size must be strictly positive")
        self._raw = raw
        self._size = buffer_size
        self._gate = _Exclusive()
        # The raw position, -1 when it is not known.
        self._raw_at = -1
        self._ready = True
        try:
            self._raw_tell()
        except Exception:
            pass

    def _check(self):
        if self._raw is None:
            if self._ready:
                raise ValueError("raw stream has been detached")
            raise ValueError("I/O operation on uninitialized object")

    def _check_open(self, message):
        self._check()
        if self._raw.closed:
            raise ValueError(message)

    def _raw_tell(self):
        position = _as_index(self._raw.tell())
        if position < 0:
            raise OSError(f"Raw stream returned invalid position {position}")
        self._raw_at = position
        return position

    def _raw_position(self):
        return self._raw_at if self._raw_at >= 0 else self._raw_tell()

    def _raw_seek(self, target, whence):
        position = _as_index(self._raw.seek(target, whence))
        if position < 0:
            raise OSError(f"Raw stream returned invalid position {position}")
        self._raw_at = position
        return position

    def _check_seekable(self):
        if self._raw.seekable() is not True:
            raise UnsupportedOperation("File or stream is not seekable.")

    def flush(self):
        self._check()
        return self._raw.flush()

    def close(self):
        self._check()
        self._gate.enter(self)
        try:
            if self._raw.closed:
                return None
        finally:
            self._gate.leave()
        # flush takes the gate again, and a subclass may have its own.
        try:
            self.flush()
        finally:
            self._check()
            self._gate.enter(self)
            try:
                self._raw.close()
            finally:
                self._gate.leave()

    def detach(self):
        """Disconnect this buffer from its underlying raw stream and return it.

After the raw stream has been detached, the buffer is in an unusable
state."""
        self._check()
        self.flush()
        self._gate.enter(self)
        try:
            self._check()
            raw = self._raw
            self._raw = None
        finally:
            self._gate.leave()
        return raw

    def seekable(self):
        self._check()
        return self._raw.seekable()

    def fileno(self):
        self._check()
        return self._raw.fileno()

    def isatty(self):
        self._check()
        return self._raw.isatty()

    @property
    def raw(self):
        return self._raw

    @property
    def closed(self):
        self._check()
        return self._raw.closed

    @property
    def name(self):
        self._check()
        return self._raw.name

    @property
    def mode(self):
        self._check()
        return self._raw.mode

    def __getstate__(self):
        raise TypeError("cannot pickle '" + type(self).__name__ + "' instances")

    def __repr__(self):
        kind = _type_name(self)
        try:
            name = self.name
        except (AttributeError, ValueError):
            return "<" + kind + ">"
        return f"<{kind} name={name!r}>"


class _Reading(_Buffered):
    """The reading half: bytes [_at, _end) of _store are read ahead."""

    def _start_reading(self):
        self._store = bytearray(self._size)
        self._view = memoryview(self._store)
        self._at = 0
        self._end = 0

    def readable(self):
        self._check()
        return self._raw.readable()

    def _take(self, count):
        at = self._at
        self._at = at + count
        return self._view[at:at + count].tobytes()

    def _raw_read(self, view):
        """One raw read: the byte count, 0 at the end, None when nothing is
        there yet."""
        count = self._raw.readinto(view)
        if count is None:
            return None
        try:
            count = _as_index(count)
        except BaseException as error:
            raise OSError("raw readinto() failed") from error
        if count < 0 or count > len(view):
            raise OSError(f"raw readinto() returned invalid length {count} "
                          f"(should have been between 0 and {len(view)})")
        if count and self._raw_at >= 0:
            self._raw_at += count
        return count

    def _fill(self):
        """Read more behind what is buffered."""
        if self._at == self._end:
            self._at = self._end = 0
        count = self._raw_read(self._view[self._end:])
        if count:
            self._end += count
        return count

    def _before_reading(self):
        pass

    def read(self, size=-1, /):
        self._check()
        size = _index(size)
        if size < -1:
            raise ValueError("read length must be non-negative or -1")
        self._check_open("read of closed file")
        self._gate.enter(self)
        try:
            if size == -1:
                return self._read_all()
            if size <= self._end - self._at:
                return self._take(size)
            return self._read_more(size)
        finally:
            self._gate.leave()

    def _read_all(self):
        first = self._take(self._end - self._at)
        self._at = self._end = 0
        self._before_reading()
        readall = getattr(self._raw, "readall", None)
        if readall is not None:
            rest = readall()
            if rest is not None and not isinstance(rest, bytes):
                raise TypeError("readall() should return bytes")
            self._raw_at = -1
            if rest is None:
                return first or None
            return first + rest if first else rest
        pieces = [first] if first else []
        while True:
            data = self._raw.read()
            if data is not None and not isinstance(data, bytes):
                raise TypeError("read() should return bytes")
            if not data:
                return data if not pieces else b"".join(pieces)
            self._raw_at = -1
            pieces.append(data)

    def _read_more(self, size):
        pieces = [self._take(self._end - self._at)]
        remaining = size - len(pieces[0])
        self._at = self._end = 0
        self._before_reading()
        blocked = False
        while remaining > 0:
            wanted = remaining - remaining % self._size
            if not wanted:
                break
            block = bytearray(wanted)
            count = self._raw_read(memoryview(block))
            if not count:
                blocked = count is None
                remaining = -remaining
                break
            pieces.append(bytes(block[:count]))
            remaining -= count
        while remaining > 0:
            count = self._fill()
            if not count:
                blocked = count is None
                break
            piece = self._take(min(remaining, self._end - self._at))
            pieces.append(piece)
            remaining -= len(piece)
        data = b"".join(pieces)
        return None if blocked and not data else data

    def peek(self, size=0, /):
        self._check_open("peek of closed file")
        self._gate.enter(self)
        try:
            self._before_reading()
            if self._at == self._end:
                self._fill()
            return self._view[self._at:self._end].tobytes()
        finally:
            self._gate.leave()

    def read1(self, size=-1, /):
        """Read and return up to size bytes, with at most one read() call to the underlying raw stream.

Return an empty bytes object on EOF.
A short result does not imply that EOF is imminent."""
        self._check()
        size = _as_size(size)
        if size < 0:
            size = self._size
        self._check_open("read of closed file")
        if size == 0:
            return b""
        self._gate.enter(self)
        try:
            ready = self._end - self._at
            if ready:
                return self._take(min(size, ready))
            self._before_reading()
            block = bytearray(size)
            count = self._raw_read(memoryview(block)) or 0
            return bytes(block[:count])
        finally:
            self._gate.leave()

    def _read_into(self, buffer, once):
        self._check()
        view = memoryview(buffer).cast("B")
        self._check_open("readinto of closed file")
        self._gate.enter(self)
        try:
            written = 0
            ready = self._end - self._at
            if ready:
                written = min(ready, len(view))
                view[:written] = self._view[self._at:self._at + written]
                self._at += written
                if written == len(view):
                    return written
            self._at = self._end = 0
            self._before_reading()
            while written < len(view):
                remaining = len(view) - written
                # Past the size of the buffer, read straight into the caller's.
                if remaining > self._size:
                    count = self._raw_read(view[written:])
                elif once and written:
                    break
                else:
                    count = self._fill()
                    if count:
                        count = min(count, remaining)
                        view[written:written + count] = self._view[self._at:self._at + count]
                        self._at += count
                if not count:
                    if count is None and not written:
                        return None
                    break
                written += count
                if once:
                    break
            return written
        finally:
            self._gate.leave()

    def readline(self, size=-1, /):
        self._check()
        size = _index(size)
        self._check_open("readline of closed file")
        self._gate.enter(self)
        try:
            pieces = []
            while size != 0:
                if self._at == self._end:
                    self._before_reading()
                    if not self._fill():
                        break
                stop = self._end if size < 0 else min(self._end, self._at + size)
                found = self._store.find(b"\n", self._at, stop)
                if found >= 0:
                    pieces.append(self._take(found + 1 - self._at))
                    break
                pieces.append(self._take(stop - self._at))
                if size > 0:
                    size -= len(pieces[-1])
            return pieces[0] if len(pieces) == 1 else b"".join(pieces)
        finally:
            self._gate.leave()

    def __next__(self):
        self._check()
        line = self.readline()
        if not line:
            raise StopIteration
        return line

    def tell(self):
        self._check()
        position = self._raw_tell() - (self._end - self._at)
        return position if position > 0 else 0

    def seek(self, target, whence=0, /):
        self._check()
        if not 0 <= whence <= 4:
            raise ValueError(f"whence value {whence} unsupported")
        self._check_open("seek of closed file")
        self._check_seekable()
        target = _as_offset(target)
        self._gate.enter(self)
        try:
            if whence < 2:
                # Within what is read ahead no raw seek is needed.
                current = self._raw_position() - (self._end - self._at)
                offset = target - current if whence == 0 else target
                if self._end > self._at and -self._at <= offset <= self._end - self._at:
                    self._at += offset
                    return max(0, current + offset)
                if whence == 1:
                    target -= self._end - self._at
            position = self._raw_seek(target, whence)
            self._at = self._end = 0
            return position
        finally:
            self._gate.leave()


class BufferedReader(_Reading):
    """Create a new buffered reader using the given readable raw IO object."""

    def __init__(self, raw, buffer_size=DEFAULT_BUFFER_SIZE):
        self._ready = False
        self._raw = None
        if raw.readable() is not True:
            raise UnsupportedOperation("File or stream is not readable.")
        self._start(raw, buffer_size)
        self._start_reading()

    def truncate(self, pos=None, /):
        self._check_open("truncate of closed file")
        raise UnsupportedOperation("truncate")


class _Writing(_Buffered):
    """What a writer and a random-access file share."""

    def writable(self):
        self._check()
        return self._raw.writable()

    def _raw_write(self, data):
        """One raw write: the byte count, or None when it would block."""
        count = self._raw.write(data)
        if count is None:
            return None
        count = _as_index(count)
        if count < 0 or count > len(data):
            raise OSError(f"raw write() returned invalid length {count} "
                          f"(should have been between 0 and {len(data)})")
        if count and self._raw_at >= 0:
            self._raw_at += count
        return count

    def _write_out(self):
        output = self._output
        while output:
            count = self._raw_write(bytes(output))
            if count is None:
                raise BlockingIOError(_would_block, "write could not complete without blocking", 0)
            del output[:count]

    def _before_writing(self):
        pass

    def write(self, buffer, /):
        """Write buffer b to the IO stream.

Return the number of bytes written, which is always
the length of b in bytes.

Raise BlockingIOError if the buffer is full and the
underlying raw stream cannot accept more data at the moment."""
        self._check()
        data = _bytes_argument(buffer)
        self._gate.enter(self)
        try:
            self._check()
            if self._raw.closed:
                raise ValueError("write to closed file")
            self._before_writing()
            output = self._output
            size = len(data)
            room = self._size - len(output)
            if size <= room and size < self._size:
                output += data
                return size
            try:
                self._write_out()
            except BlockingIOError as error:
                error.characters_written = 0
                room = self._size - len(output)
                if size <= room:
                    output += data
                    return size
                output += data[:room]
                raise BlockingIOError(_would_block, "write could not complete without blocking", room) from None
            # What fills the empty buffer goes straight to the stream.
            written = 0
            while size - written >= self._size:
                count = self._raw_write(data[written:] if written else data)
                if count is None:
                    if size - written == self._size:
                        break
                    kept = data[written:written + self._size]
                    output += kept
                    raise BlockingIOError(_would_block, "write could not complete without blocking",
                                          written + len(kept))
                written += count
            output += data[written:] if written else data
            return size
        finally:
            self._gate.leave()

    def flush(self):
        self._check_open("flush of closed file")
        self._gate.enter(self)
        try:
            self._write_out()
        finally:
            self._gate.leave()

    def tell(self):
        self._check()
        return self._raw_tell() + len(self._output)

    def seek(self, target, whence=0, /):
        self._check()
        if not 0 <= whence <= 4:
            raise ValueError(f"whence value {whence} unsupported")
        self._check_open("seek of closed file")
        self._check_seekable()
        target = _as_offset(target)
        self._gate.enter(self)
        try:
            self._write_out()
            return self._raw_seek(target, whence)
        finally:
            self._gate.leave()

    def truncate(self, pos=None, /):
        self._check_open("truncate of closed file")
        if self._raw.writable() is not True:
            raise UnsupportedOperation("truncate")
        self._gate.enter(self)
        try:
            self._write_out()
            self._raw_at = -1
            return self._raw.truncate(pos)
        finally:
            self._gate.leave()


class BufferedWriter(_Writing):
    """A buffer for a writeable sequential RawIO object.

The constructor creates a BufferedWriter for the given writeable raw
stream. If the buffer_size is not given, it defaults to
DEFAULT_BUFFER_SIZE."""

    def __init__(self, raw, buffer_size=DEFAULT_BUFFER_SIZE):
        self._ready = False
        self._raw = None
        if raw.writable() is not True:
            raise UnsupportedOperation("File or stream is not writable.")
        self._start(raw, buffer_size)
        self._output = bytearray()


class BufferedRandom(_Reading, _Writing):
    """A buffered interface to random access streams.

The constructor creates a reader and writer for a seekable stream,
raw, given in the first argument. If the buffer_size is omitted it
defaults to DEFAULT_BUFFER_SIZE."""

    def __init__(self, raw, buffer_size=DEFAULT_BUFFER_SIZE):
        self._ready = False
        self._raw = None
        if raw.seekable() is not True:
            raise UnsupportedOperation("File or stream is not seekable.")
        if raw.readable() is not True:
            raise UnsupportedOperation("File or stream is not readable.")
        if raw.writable() is not True:
            raise UnsupportedOperation("File or stream is not writable.")
        self._start(raw, buffer_size)
        self._start_reading()
        self._output = bytearray()

    # Either bytes are read ahead or bytes wait to be written, never both.

    def _before_reading(self):
        if self._output:
            self._write_out()

    def _before_writing(self):
        ahead = self._end - self._at
        if self._end:
            self._at = self._end = 0
        if ahead:
            self._raw_seek(-ahead, 1)

    def flush(self):
        self._check_open("flush of closed file")
        self._gate.enter(self)
        try:
            self._write_out()
            self._before_writing()
        finally:
            self._gate.leave()

    def tell(self):
        self._check()
        position = self._raw_tell() - (self._end - self._at) + len(self._output)
        return position if position > 0 else 0

    def seek(self, target, whence=0, /):
        self._check()
        if self._output and 0 <= whence <= 4 and not self._raw.closed:
            self._check_seekable()
            self._gate.enter(self)
            try:
                self._write_out()
            finally:
                self._gate.leave()
        return _Reading.seek(self, target, whence)

    def truncate(self, pos=None, /):
        self._check_open("truncate of closed file")
        self._gate.enter(self)
        try:
            self._write_out()
            self._before_writing()
            self._raw_at = -1
            return self._raw.truncate(pos)
        finally:
            self._gate.leave()


class BufferedRWPair(_BufferedIOBase):
    """A buffered reader and writer object together.

A buffered reader object and buffered writer object put together to
form a sequential IO object that can read and write. This is typically
used with a socket or two-way pipe.

reader and writer are RawIOBase objects that are readable and
writeable respectively. If the buffer_size is omitted it defaults to
DEFAULT_BUFFER_SIZE."""

    _reader = None
    _writer = None

    def __init__(self, reader, writer, buffer_size=DEFAULT_BUFFER_SIZE, /):
        if reader.readable() is not True:
            raise UnsupportedOperation("File or stream is not readable.")
        if writer.writable() is not True:
            raise UnsupportedOperation("File or stream is not writable.")
        new_reader = BufferedReader(reader, buffer_size)
        new_writer = BufferedWriter(writer, buffer_size)
        self._writer = new_writer
        self._reader = new_reader

    def _half(self, half):
        if half is None:
            raise ValueError("I/O operation on uninitialized object")
        return half

    def read(self, *args):
        return self._half(self._reader).read(*args)

    def peek(self, *args):
        return self._half(self._reader).peek(*args)

    def read1(self, *args):
        return self._half(self._reader).read1(*args)

    def readinto(self, buffer, /):
        return self._half(self._reader).readinto(buffer)

    def readinto1(self, buffer, /):
        return self._half(self._reader).readinto1(buffer)

    def write(self, buffer, /):
        return self._half(self._writer).write(buffer)

    def flush(self):
        return self._half(self._writer).flush()

    def readable(self):
        return self._half(self._reader).readable()

    def writable(self):
        return self._half(self._writer).writable()

    def close(self):
        try:
            self._half(self._writer).close()
        finally:
            self._half(self._reader).close()

    def isatty(self):
        return self._half(self._writer).isatty() or self._half(self._reader).isatty()

    @property
    def closed(self):
        return self._half(self._writer).closed

    def __getstate__(self):
        raise TypeError("cannot pickle '" + type(self).__name__ + "' instances")


_CREATE_LETTERS = "xwar"


class FileIO(_RawIOBase):
    """Open a file.

The mode can be 'r' (default), 'w', 'x' or 'a' for reading,
writing, exclusive creation or appending.  The file will be created if it
doesn't exist when opened for writing or appending; it will be truncated
when opened for writing.  A FileExistsError will be raised if it already
exists when opened for creating. Opening a file for creating implies
writing so this mode behaves in a similar way to 'w'.Add a '+' to the mode
to allow simultaneous reading and writing. A custom opener can be used by
passing a callable as *opener*. The underlying file descriptor for the file
object is then obtained by calling opener with (*name*, *flags*).
*opener* must return an open file descriptor (passing os.open as *opener*
results in functionality similar to passing None)."""

    # FileIO(...) is a file of the runtime's own; an instance of a subclass
    # holds one.

    _file = None

    def __new__(cls, file, mode="r", closefd=True, opener=None):
        if cls is not FileIO:
            return object.__new__(cls)
        return _open_raw(file, mode, closefd, opener)

    def __init__(self, file, mode="r", closefd=True, opener=None):
        self._file = _open_raw(file, mode, closefd, opener)
        self.name = file

    def read(self, size=-1, /):
        return self._file.read(size)

    def readall(self):
        return self._file.readall()

    def readinto(self, buffer, /):
        return self._file.readinto(buffer)

    def write(self, b, /):
        return self._file.write(b)

    def seek(self, pos, whence=0, /):
        return self._file.seek(pos, whence)

    def tell(self):
        return self._file.tell()

    def truncate(self, size=None, /):
        return self._file.truncate(size)

    def close(self):
        try:
            _RawIOBase.close(self)
        finally:
            if self._file is not None:
                self._file.close()

    def seekable(self):
        return self._file.seekable()

    def readable(self):
        return self._file.readable()

    def writable(self):
        return self._file.writable()

    def fileno(self):
        return self._file.fileno()

    def isatty(self):
        return self._file.isatty()

    @property
    def closed(self):
        return self._file is None or self._file.closed

    @property
    def closefd(self):
        return self._file.closefd

    @property
    def mode(self):
        return self._file.mode

    def __getstate__(self):
        raise TypeError("cannot pickle '" + type(self).__name__ + "' instances")

    def __repr__(self):
        kind = _type_name(self)
        if self.closed:
            return f"<{kind} [closed]>"
        return f"<{kind} name={self.name!r} mode={self.mode!r} closefd={self.closefd}>"


def _open_raw(file, mode, closefd, opener):
    if not isinstance(mode, str):
        raise TypeError("FileIO() argument 'mode' must be str, not " + type(mode).__name__)
    kinds = 0
    plus = 0
    for letter in mode:
        if letter in _CREATE_LETTERS:
            kinds += 1
        elif letter == "+":
            plus += 1
        elif letter != "b":
            raise ValueError("invalid mode: " + mode)
    if kinds != 1 or plus > 1:
        raise ValueError("Must have exactly one of create/read/write/append mode and at most one plus")
    if isinstance(file, float):
        raise TypeError("integer argument expected, got float")
    if not closefd and not isinstance(file, int):
        raise ValueError("Cannot use closefd=False with file name")
    if "b" not in mode:
        mode += "b"
    return open(file, mode, 0, None, None, None, closefd, opener)


# IncrementalNewlineDecoder.newlines for its seen-newline bits LF=1, CR=2,
# CRLF=4.
_NEWLINE_KINDS = (None, "\n", "\r", ("\r", "\n"), "\r\n", ("\n", "\r\n"),
                  ("\r", "\r\n"), ("\r", "\n", "\r\n"))


def _newline_bits(text):
    """The newline kinds in a text that has a carriage return."""
    pairs = text.count("\r\n")
    seen = 4 if pairs else 0
    if text.count("\n") > pairs:
        seen |= 1
    if text.count("\r") > pairs:
        seen |= 2
    return seen


class IncrementalNewlineDecoder:
    """Codec used when reading a file in universal newlines mode.

It wraps another incremental decoder, translating \\r\\n and \\r into \\n.
It also records the types of newlines encountered.  When used with
translate=False, it ensures that the newline sequence is returned in
one piece. When used with decoder=None, it expects unicode strings as
decode input and translates newlines without first invoking an external
decoder."""

    _seen = -1

    def __init__(self, decoder, translate, errors="strict"):
        self._decoder = decoder
        self._translate = bool(translate)
        self.errors = errors
        self._cr = False
        self._seen = 0

    def _check(self):
        if self._seen < 0:
            raise ValueError("IncrementalNewlineDecoder.__init__() not called")

    def decode(self, input, final=False):
        self._check()
        if self._decoder is None:
            output = input
        else:
            output = self._decoder.decode(input, bool(final))
        if not isinstance(output, str):
            raise TypeError("decoder should return a string result, not '" + type(output).__name__ + "'")
        if self._cr and (final or output):
            output = "\r" + output
            self._cr = False
        # A last \r waits, so that readline() gets \r\n in one piece.
        if not final and output.endswith("\r"):
            output = output[:-1]
            self._cr = True
        if "\r" in output:
            self._seen |= _newline_bits(output)
            if self._translate:
                output = output.replace("\r\n", "\n").replace("\r", "\n")
        elif not self._seen & 1 and "\n" in output:
            self._seen |= 1
        return output

    def getstate(self):
        self._check()
        if self._decoder is None:
            data = b""
            flag = 0
        else:
            state = self._decoder.getstate()
            if not isinstance(state, tuple) or len(state) != 2:
                raise TypeError("illegal decoder state")
            data, flag = state
        return data, (flag << 1) | self._cr

    def setstate(self, state, /):
        self._check()
        if not isinstance(state, tuple):
            raise TypeError("state argument must be a tuple")
        data, flag = state
        self._cr = bool(flag & 1)
        if self._decoder is not None:
            self._decoder.setstate((data, flag >> 1))

    def reset(self):
        self._check()
        self._seen = 0
        self._cr = False
        if self._decoder is not None:
            self._decoder.reset()

    @property
    def newlines(self):
        self._check()
        return _NEWLINE_KINDS[self._seen]


def _check_newline(newline):
    if newline is not None and newline not in ("", "\n", "\r", "\r\n"):
        raise ValueError("illegal newline value: " + newline)


def _line_end(newline, text: str, start: int, stop: int) -> int:
    """The end of the line that begins at ``start``, or -1."""
    if newline is None or (type(newline) is str and newline == "\n"):
        found = text.find("\n", start, stop)
        return found + 1 if found >= 0 else -1
    if newline == "":
        # The decoder keeps \r\n in one piece.
        feed = text.find("\n", start, stop)
        found = text.find("\r", start, stop if feed < 0 else feed)
        if found < 0:
            return feed + 1 if feed >= 0 else -1
        return found + 2 if found + 1 == feed else found + 1
    found = text.find(newline, start, stop)
    return found + len(newline) if found >= 0 else -1


class TextIOWrapper(_TextIOBase):
    """Character and line based layer over a BufferedIOBase object, buffer.

encoding gives the name of the encoding that the stream will be
decoded or encoded with. It defaults to UTF-8; if UTF-8 Mode is
disabled, the encoding returned by locale.getencoding() is used
instead.

errors determines the strictness of encoding and decoding (see
help(codecs.Codec) or the documentation for codecs.register) and
defaults to "strict".

newline controls how line endings are handled. It can be None, '',
'\\n', '\\r', and '\\r\\n'.  It works as follows:

* On input, if newline is None, universal newlines mode is
  enabled. Lines in the input can end in '\\n', '\\r', or '\\r\\n', and
  these are translated into '\\n' before being returned to the
  caller. If it is '', universal newline mode is enabled, but line
  endings are returned to the caller untranslated. If it has any of
  the other legal values, input lines are only terminated by the given
  string, and the line ending is returned to the caller untranslated.

* On output, if newline is None, any '\\n' characters written are
  translated to the system default line separator, os.linesep. If
  newline is '' or '\\n', no translation takes place. If newline is any
  of the other legal values, any '\\n' characters written are translated
  to the given string.

If line_buffering is True, a call to flush is implied when a call to
write contains a newline character."""

    _buffer = None
    _ready = False
    _native_close_owner = False
    _native_gc_owner = False

    def __del__(self):
        if not self._native_close_owner:
            _IOBase._finalize_close(self, self._native_gc_owner)

    def __init__(self, buffer, encoding=None, errors=None, newline=None,
                 line_buffering=False, write_through=False):
        self._ready = False
        if encoding is not None and not isinstance(encoding, str):
            raise TypeError("TextIOWrapper() argument 'encoding' must be str or None, not "
                            + type(encoding).__name__)
        if errors is not None and not isinstance(errors, str):
            raise TypeError("TextIOWrapper() argument 'errors' must be str or None, not "
                            + type(errors).__name__)
        if newline is not None and not isinstance(newline, str):
            raise TypeError("TextIOWrapper() argument 'newline' must be str or None, not "
                            + type(newline).__name__)
        if encoding is not None:
            _c_text(encoding)
        if newline is not None:
            _c_text(newline)
        _check_newline(newline)
        info = _text_codec(encoding)
        if errors is not None:
            _c_text(errors)
        self._detached = False
        if self._buffer is not buffer:
            # Public reinitialization can replace the private open() buffer.
            # Its GC reservation right belongs only to the original identity.
            self._native_gc_owner = False
        self._buffer = buffer
        self._chunk_size = 8192
        self._line_buffering = bool(line_buffering)
        self._write_through = bool(write_through)
        self._decoder = None
        self._encoder = None
        self._configure(info, encoding, errors, newline)
        self._text = ""  # decoded and not yet returned from _used on
        self._used = 0
        self._snapshot = None  # (decoder flags, input decoded since)
        self._ratio = 0.0
        self._output = []
        self._output_size = 0
        self._has_read1 = hasattr(buffer, "read1")
        self._seekable = self._telling = bool(buffer.seekable())
        self._ready = True
        self._fix_encoder()

    def _configure(self, info, encoding, errors, newline):
        """Take the codec's parts for the directions the buffer has."""
        self._info = info
        self._encoding = "utf-8" if encoding is None or encoding == "locale" else encoding
        self._errors = "strict" if errors is None else errors
        self._newline = newline
        self._decoder = None
        self._encoder = None
        buffer = self._buffer
        if buffer.readable():
            decoder = info.incrementaldecoder(self._errors)
            if not newline:
                decoder = IncrementalNewlineDecoder(decoder, newline is None)
            self._decoder = decoder
        if buffer.writable():
            self._encoder = info.incrementalencoder(self._errors)

    def _fix_encoder(self):
        # No byte order mark in the middle of a file.
        if self._seekable and self._encoder is not None and self._buffer.tell() != 0:
            self._encoder.setstate(0)

    def _check(self):
        if self._buffer is None or not self._ready:
            if not self._ready:
                raise ValueError("I/O operation on uninitialized object")
            raise ValueError("underlying buffer has been detached")

    def _check_open(self):
        self._check()
        if self._buffer.closed:
            raise ValueError("I/O operation on closed file.")

    @property
    def _CHUNK_SIZE(self):
        self._check()
        return self._chunk_size

    @_CHUNK_SIZE.setter
    def _CHUNK_SIZE(self, value):
        self._check()
        size = _as_index(value)
        if size > _MOST or size < -_MOST - 1:
            raise ValueError("cannot fit 'int' into an index-sized integer")
        if size <= 0:
            raise ValueError("a strictly positive integer is required")
        self._chunk_size = size

    @_CHUNK_SIZE.deleter
    def _CHUNK_SIZE(self):
        raise AttributeError("attribute cannot be deleted")

    @property
    def encoding(self):
        return self._encoding if self._ready else None

    @property
    def errors(self):
        if not self._ready:
            raise ValueError("I/O operation on uninitialized object")
        return self._errors

    @property
    def line_buffering(self):
        return self._line_buffering

    @property
    def write_through(self):
        return self._write_through

    @property
    def buffer(self):
        return self._buffer

    @property
    def closed(self):
        self._check()
        return self._buffer.closed

    @property
    def name(self):
        self._check()
        return self._buffer.name

    @property
    def newlines(self):
        self._check()
        return None if self._decoder is None else getattr(self._decoder, "newlines", None)

    def __repr__(self):
        if not self._ready:
            raise ValueError("I/O operation on uninitialized object")
        text = "<" + _type_name(self)
        try:
            text += f" name={self.name!r}"
        except (AttributeError, ValueError):
            # ValueError: the buffer was detached.
            pass
        try:
            text += f" mode={self.mode!r}"
        except AttributeError:
            pass
        return text + f" encoding={self._encoding!r}>"

    def __getstate__(self):
        raise TypeError("cannot pickle '" + type(self).__name__ + "' instances")

    def reconfigure(self, *, encoding=None, errors=None, newline=Ellipsis,
                    line_buffering=None, write_through=None):
        """Reconfigure the text stream with new parameters.

This also does an implicit stream flush."""
        self._check()
        if encoding is not None and not isinstance(encoding, str):
            raise TypeError("reconfigure() argument 'encoding' must be str or None, not " + type(encoding).__name__)
        if errors is not None and not isinstance(errors, str):
            raise TypeError("reconfigure() argument 'errors' must be str or None, not " + type(errors).__name__)
        if newline is not None and newline is not Ellipsis and not isinstance(newline, str):
            raise TypeError("reconfigure() argument 'newline' must be str or None, not " + type(newline).__name__)
        changed = encoding is not None or errors is not None or newline is not Ellipsis
        if changed and self._snapshot is not None or changed and self._text:
            raise UnsupportedOperation(
                "It is not possible to set the encoding or newline of stream after the first read")
        if newline is Ellipsis:
            newline = self._newline
        else:
            _check_newline(newline)
        line_buffering = self._line_buffering if line_buffering is None else _as_flag(line_buffering)
        write_through = self._write_through if write_through is None else _as_flag(write_through)
        if encoding is not None:
            encoding.encode("utf-8")
        if errors is not None:
            errors.encode("utf-8")
        self.flush()
        if changed:
            if encoding is None:
                encoding = self._encoding
                if errors is None:
                    errors = self._errors
                info = self._info
            else:
                info = _text_codec(encoding) if "\0" not in encoding else lookup(encoding.partition("\0")[0])
            self._configure(info, encoding, errors, newline)
            self._fix_encoder()
        self._line_buffering = line_buffering
        self._write_through = write_through

    def detach(self):
        """Separate the underlying buffer from the TextIOBase and return it.

After the underlying buffer has been detached, the TextIO is in an unusable state."""
        self._check()
        self.flush()
        buffer = self._buffer
        self._buffer = None
        self._detached = True
        return buffer

    def seekable(self):
        self._check()
        return self._buffer.seekable()

    def readable(self):
        self._check()
        return self._buffer.readable()

    def writable(self):
        self._check()
        return self._buffer.writable()

    def fileno(self):
        self._check()
        return self._buffer.fileno()

    def isatty(self):
        self._check()
        return self._buffer.isatty()

    # -- writing

    def _write_out(self):
        if self._output:
            data = self._output[0] if len(self._output) == 1 else b"".join(self._output)
            self._output = []
            self._output_size = 0
            self._buffer.write(data)

    def write(self, s, /):
        self._check_open()
        if not isinstance(s, str):
            raise TypeError("write() argument must be str, not " + type(s).__name__)
        encoder = self._encoder
        if encoder is None:
            raise UnsupportedOperation("not writable")
        text = s
        newline = self._newline
        if (newline == "\r\n" or newline == "\r") and "\n" in text:
            text = text.replace("\n", newline)
        data = encoder.encode(text)
        if not isinstance(data, bytes):
            raise TypeError("encoder should return a bytes object, not '" + type(data).__name__ + "'")
        if len(data) >= self._chunk_size:
            # Never joined to what is waiting; the buffer's write() may put
            # more there.
            while self._output:
                self._write_out()
        if data:
            self._output.append(data)
            self._output_size += len(data)
        ended = self._line_buffering and ("\n" in text or "\r" in text)
        if ended or self._write_through or self._output_size >= self._chunk_size:
            self._write_out()
        if ended:
            self._check()
            self._buffer.flush()
        if self._snapshot is not None:
            self._text = ""
            self._used = 0
            self._snapshot = None
        if self._decoder is not None:
            self._decoder.reset()
        return len(s)

    def flush(self):
        self._check_open()
        self._telling = self._seekable
        self._write_out()
        return self._buffer.flush()

    def _native_gc_close(self):
        # The native parent may be unreachable while a lower operation is
        # active. The runtime reserves the chain, retaining this exact
        # wrapper, and calls ordinary close only after the borrowers leave.
        self._check()
        if self._buffer.closed or self._detached:
            return None
        return _native_linked_close(self._buffer, self)

    def close(self):
        self._check()
        if self._buffer.closed or self._detached:
            return None
        try:
            self.flush()
        finally:
            self._check()
            self._buffer.close()

    # -- reading

    def _read_chunk(self, hint):
        """Decode one more piece of the buffer; False at its end."""
        decoder = self._decoder
        if decoder is None:
            raise UnsupportedOperation("not readable")
        if self._telling:
            # Before this read the decoder held ``held``; with that input
            # and these flags tell() can start again here.
            state = decoder.getstate()
            if not isinstance(state, tuple) or len(state) != 2:
                raise TypeError("illegal decoder state")
            held, flags = state
            if not isinstance(held, bytes):
                raise TypeError("illegal decoder state: the first item should be a bytes object, not '"
                                + type(held).__name__ + "'")
        if hint > 0:
            hint = int(max(self._ratio, 1.0) * hint)
        size = self._chunk_size if self._chunk_size > hint else hint
        data = self._buffer.read1(size) if self._has_read1 else self._buffer.read(size)
        if not isinstance(data, bytes):
            try:
                data = memoryview(data).tobytes()
            except TypeError:
                raise TypeError("underlying " + ("read1" if self._has_read1 else "read")
                                + "() should have returned a bytes-like object, not '" + type(data).__name__
                                + "'") from None
        text = decoder.decode(data, not data)
        if not isinstance(text, str):
            raise TypeError("decoder should return a string result, not '" + type(text).__name__ + "'")
        self._text = text
        self._used = 0
        self._ratio = len(data) / len(text) if text else 0.0
        if self._telling:
            self._snapshot = (flags, held + data)
        # A decoder may still give text for the end of the input.
        return len(data) > 0 or len(text) > 0

    def read(self, size=-1, /):
        size = _index(size)
        self._check_open()
        if self._decoder is None:
            raise UnsupportedOperation("not readable")
        self._write_out()
        text = self._text[self._used:] if self._used else self._text
        if size < 0:
            data = self._buffer.read()
            if data is None:
                raise BlockingIOError("Read returned None.")
            if self._decoder is None:
                raise UnsupportedOperation("not readable")
            more = self._decoder.decode(data, True)
            if not isinstance(more, str):
                raise TypeError("decoder should return a string result, not '" + type(more).__name__ + "'")
            self._text = ""
            self._used = 0
            self._snapshot = None
            return text + more if text else more
        if len(text) >= size:
            self._used += size
            return text[:size]
        pieces = [text]
        remaining = size - len(text)
        self._used = len(self._text)
        while remaining > 0:
            if not self._read_chunk(remaining):
                break
            text = self._text[:remaining]
            self._used = len(text)
            pieces.append(text)
            remaining -= len(text)
        return "".join(pieces)

    def readline(self, size=-1, /):
        size = _as_size(size)
        self._check_open()
        self._write_out()
        newline = self._newline
        pieces = []
        # The start of a line ending that a chunk cut in two.
        held = ""
        while size != 0 or not pieces:
            if self._used >= len(self._text):
                if not self._read_chunk(0):
                    self._text = ""
                    self._used = 0
                    self._snapshot = None
                    break
                if not self._text:
                    continue
            text = self._text
            start = self._used
            if held:
                text = held + text[start:]
                start = 0
            stop = len(text) if size < 0 else min(len(text), start + size)
            end = _line_end(newline, text, start, stop)
            found = end >= 0
            if not found:
                end = stop
                if newline == "\r\n" and size < 0 and end > start and text[end - 1] == "\r":
                    # Only as much as is decoded is here: wait for the rest.
                    pieces.append(text[start:end - 1])
                    held = "\r"
                    self._used = len(self._text)
                    continue
            pieces.append(text[start:end])
            if size > 0:
                size -= end - start
            self._used = len(self._text) - (len(text) - end)
            held = ""
            if found:
                break
        if held:
            pieces.append(held)
        return pieces[0] if len(pieces) == 1 else "".join(pieces)

    def __next__(self):
        self._check()
        self._telling = False
        line = self.readline()
        if not isinstance(line, str):
            raise OSError("readline() should have returned a str object, not '" + type(line).__name__ + "'")
        if not line:
            self._snapshot = None
            self._telling = self._seekable
            raise StopIteration
        return line

    # -- the position: a cookie of the byte offset, the decoder's flags, the
    # bytes to decode from there, the characters of them to skip and whether
    # the decoder has to be told that the input ends

    def tell(self):
        self._check_open()
        if not self._seekable:
            raise UnsupportedOperation("underlying stream is not seekable")
        if not self._telling:
            raise OSError("telling position disabled by next() call")
        self._write_out()
        self.flush()
        position = self._buffer.tell()
        decoder = self._decoder
        if decoder is None or self._snapshot is None:
            return position
        flags, data = self._snapshot
        position -= len(data)
        skip = self._used
        if skip == 0:
            return _cookie(position, flags, 0, 0, False)
        saved = decoder.getstate()
        try:
            # A good guess at how much input made the characters already read.
            start = int(self._ratio * skip)
            if start > len(data):
                start = 0
            back = 1
            while start > 0:
                decoder.setstate((b"", flags))
                count = len(decoder.decode(data[:start]))
                if count <= skip:
                    held, state = decoder.getstate()
                    if not held:
                        flags = state
                        skip -= count
                        break
                    start -= len(held)
                    back = 1
                else:
                    start -= back
                    back *= 2
            if start <= 0:
                start = 0
                decoder.setstate((b"", flags))
            position += start
            if skip == 0:
                return _cookie(position, flags, 0, 0, False)
            # Then byte by byte, from one point where the decoder holds
            # nothing to the next.
            start_flags = flags
            fed = 0
            count = 0
            while start < len(data):
                fed += 1
                count += len(decoder.decode(data[start:start + 1]))
                start += 1
                held, flags = decoder.getstate()
                if not held and count <= skip:
                    position += fed
                    skip -= count
                    start_flags = flags
                    fed = 0
                    count = 0
                if count >= skip:
                    return _cookie(position, start_flags, fed, skip, False)
            count += len(decoder.decode(b"", True))
            if count < skip:
                raise OSError("can't reconstruct logical file position")
            return _cookie(position, start_flags, fed, skip, True)
        finally:
            decoder.setstate(saved)

    def seek(self, cookie, whence=0, /):
        """Set the stream position, and return the new stream position.

  cookie
    Zero or an opaque number returned by tell().
  whence
    The relative position to seek from.

Four operations are supported, given by the following argument
combinations:

- seek(0, SEEK_SET): Rewind to the start of the stream.
- seek(cookie, SEEK_SET): Restore a previous position;
  'cookie' must be a number returned by tell().
- seek(0, SEEK_END): Fast-forward to the end of the stream.
- seek(0, SEEK_CUR): Leave the current stream position unchanged.

Any other argument combinations are invalid,
and may raise exceptions."""
        self._check_open()
        if not self._seekable:
            raise UnsupportedOperation("underlying stream is not seekable")
        if whence == 1:
            if cookie != 0:
                raise UnsupportedOperation("can't do nonzero cur-relative seeks")
            cookie = self.tell()
        elif whence == 2:
            if cookie != 0:
                raise UnsupportedOperation("can't do nonzero end-relative seeks")
            self.flush()
            self._forget()
            if self._decoder is not None:
                self._decoder.reset()
            position = self._buffer.seek(0, 2)
            self._reset_encoder(position)
            return position
        elif whence != 0:
            raise ValueError(f"invalid whence ({whence}, should be 0, 1 or 2)")
        if cookie < 0:
            raise ValueError(f"negative seek position {cookie!r}")
        self.flush()
        number = int(cookie)
        if number >> 168:
            raise OverflowError("int too big to convert")
        position = number & 0xFFFFFFFFFFFFFFFF
        flags = number >> 64 & 0xFFFFFFFF
        fed = number >> 96 & 0xFFFFFFFF
        skip = number >> 128 & 0xFFFFFFFF
        final = bool(number >> 160 & 0xFF)
        self._buffer.seek(position)
        self._forget()
        decoder = self._decoder
        if decoder is not None:
            if position == 0 and flags == 0:
                decoder.reset()
            else:
                decoder.setstate((b"", flags))
        if skip:
            data = self._buffer.read(fed)
            if not isinstance(data, bytes):
                raise TypeError("underlying read() should have returned a bytes object, not '"
                                + type(data).__name__ + "'")
            text = decoder.decode(data, final)
            self._text = text
            self._snapshot = (flags, data)
            if len(text) < skip:
                raise OSError("can't restore logical file position")
            self._used = skip
        elif decoder is not None:
            self._snapshot = (flags, b"")
        self._reset_encoder(cookie)
        return cookie

    def _forget(self):
        self._text = ""
        self._used = 0
        self._snapshot = None

    def _reset_encoder(self, position):
        if self._encoder is not None:
            if position == 0:
                self._encoder.reset()
            else:
                self._encoder.setstate(0)

    def truncate(self, pos=None, /):
        self._check()
        self.flush()
        return self._buffer.truncate(pos)


def _as_flag(value):
    value = _as_index(value)
    if value > 0x7FFFFFFF or value < -0x80000000:
        raise OverflowError("Python int too large to convert to C int")
    return value != 0


def _cookie(position, flags, fed, skip, final):
    if not (flags or fed or skip or final):
        return position
    return position | flags << 64 | fed << 96 | skip << 128 | final << 160


def _text_codec(encoding):
    if encoding is None or encoding == "locale":
        encoding = "utf-8"
    info = lookup(encoding)
    if not info._is_text_encoding:
        raise LookupError(f"'{encoding}' is not a text encoding; use codecs.open() to handle arbitrary codecs")
    return info


class StringIO(_TextIOBase):
    """Text I/O implementation using an in-memory buffer.

The initial_value argument sets the value of object.  The newline
argument is like the one of TextIOWrapper's constructor."""

    _ready = False
    _closed = False

    def __init__(self, initial_value="", newline="\n"):
        if newline is not None:
            if not isinstance(newline, str):
                raise TypeError("newline must be str or None, not " + type(newline).__name__)
            newline.encode("utf-8")
            if newline not in ("", "\n", "\r", "\r\n"):
                raise ValueError("illegal newline value: " + repr(newline))
        if initial_value is not None and not isinstance(initial_value, str):
            raise TypeError("initial_value must be str or None, not " + type(initial_value).__name__)
        self._newline = newline
        # None translates "\r\n" and "\r" written to "\n"; "\r" and "\r\n"
        # write each "\n" as themselves.
        self._universal = newline is None or newline == ""
        self._seen = 0
        # The value is _text followed by _pieces.
        self._text = ""
        self._pieces = []
        self._length = 0
        self._pos = 0
        self._closed = False
        self._ready = True
        if initial_value:
            self._append(initial_value)
            self._pos = 0

    def _check(self):
        if not self._ready:
            raise ValueError("I/O operation on uninitialized object")
        if self._closed:
            raise ValueError("I/O operation on closed file")

    def _joined(self):
        if self._pieces:
            self._text = self._text + "".join(self._pieces)
            self._pieces = []
        return self._text

    @property
    def closed(self):
        if not self._ready:
            raise ValueError("I/O operation on uninitialized object")
        return self._closed

    @property
    def newlines(self):
        self._check()
        return _NEWLINE_KINDS[self._seen] if self._universal else None

    @property
    def line_buffering(self):
        self._check()
        return False

    def readable(self):
        """Returns True if the IO object can be read."""
        self._check()
        return True

    def writable(self):
        """Returns True if the IO object can be written."""
        self._check()
        return True

    def seekable(self):
        """Returns True if the IO object can be seeked."""
        self._check()
        return True

    def close(self):
        """Close the IO object.

Attempting any further operation after the object is closed
will raise a ValueError.

This method has no effect if the file is already closed."""
        self._closed = True
        self._text = ""
        self._pieces = []
        self._length = 0

    def _append(self, text):
        if self._universal:
            if "\r" in text:
                crlf = text.count("\r\n")
                cr = text.count("\r") - crlf
                lf = text.count("\n") - crlf
                self._seen |= (1 if lf else 0) | (2 if cr else 0) | (4 if crlf else 0)
                if self._newline is None:
                    text = text.replace("\r\n", "\n").replace("\r", "\n")
            elif "\n" in text:
                self._seen |= 1
        elif self._newline == "\r" or self._newline == "\r\n":
            text = text.replace("\n", self._newline)
        at = self._pos
        end = at + len(text)
        if at == self._length:
            self._pieces.append(text)
        else:
            current = self._joined()
            if at > self._length:
                current = current + "\0" * (at - self._length)
            self._text = current[:at] + text + current[end:]
        self._pos = end
        if end > self._length:
            self._length = end

    def write(self, s, /):
        """Write string to file.

Returns the number of characters written, which is always equal to
the length of the string."""
        self._check()
        if type(s) is not str:
            if not isinstance(s, str):
                raise TypeError("string argument expected, got '" + type(s).__name__ + "'")
            s = str.__str__(s)
        size = len(s)
        if size:
            if self._newline == "\n" and self._pos == self._length:
                # At the end with no translation, the character count is
                # both the amount written and the change in stream length.
                self._pieces.append(s)
                self._pos += size
                self._length = self._pos
            else:
                self._append(s)
        return size

    def getvalue(self):
        """Retrieve the entire contents of the object."""
        self._check()
        return self._joined()

    def read(self, size=-1, /):
        """Read at most size characters, returned as a string.

If the argument is negative or omitted, read until EOF
is reached. Return an empty string at EOF."""
        size = _index(size)
        self._check()
        start = self._pos
        if start >= self._length:
            return ""
        end = self._length if size < 0 or size > self._length - start else start + size
        self._pos = end
        return self._joined()[start:end]

    def _next_line(self, size: int):
        start = self._pos
        stop = self._length
        if start >= stop:
            return ""
        if size >= 0 and size < stop - start:
            stop = start + size
        text = self._joined() if self._pieces else self._text
        end = _line_end(self._newline, text, start, stop)
        if end < 0:
            end = stop
        self._pos = end
        return text[start:end]

    def readline(self, size=-1, /):
        """Read until newline or EOF.

Returns an empty string if EOF is hit immediately."""
        size = _index(size)
        self._check()
        return self._next_line(size)

    def __next__(self):
        self._check()
        if type(self) is StringIO:
            line = self._next_line(-1)
        else:
            line = self.readline()
            if not isinstance(line, str):
                raise OSError("readline() should have returned a str object, not '" + type(line).__name__ + "'")
        if not line:
            raise StopIteration
        return line

    def truncate(self, pos=None, /):
        """Truncate size to pos.

The pos argument defaults to the current file position, as
returned by tell().  The current file position is unchanged.
Returns the new absolute position."""
        self._check()
        if pos is None:
            pos = self._pos
        else:
            pos = _as_length(pos)
            if pos < 0:
                raise ValueError("negative pos value " + str(pos))
            self._check()
        if pos < self._length:
            self._text = self._joined()[:pos]
            self._length = pos
        return pos

    def tell(self):
        """Tell the current file position."""
        self._check()
        return self._pos

    def seek(self, pos, whence=0, /):
        """Change stream position.

Seek to character offset pos relative to position indicated by
whence:

* 0  Start of stream (the default).  pos should be >= 0;
* 1  Current position - pos must be 0;
* 2  End of stream - pos must be 0.

Returns the new absolute position."""
        pos = _as_size(pos)
        self._check()
        if whence != 0 and whence != 1 and whence != 2:
            raise ValueError("Invalid whence (" + str(whence) + ", should be 0, 1 or 2)")
        if pos < 0 and whence == 0:
            raise ValueError("Negative seek position " + str(pos))
        if whence != 0 and pos != 0:
            raise OSError("Can't do nonzero cur-relative seeks")
        if whence == 1:
            pos = self._pos
        elif whence == 2:
            pos = self._length
        self._pos = pos
        return pos

    def __getstate__(self):
        initial = self.getvalue()
        return initial, self._newline, self._pos, _own_attributes(self, _TEXT_STATE)

    def __setstate__(self, state, /):
        if self._closed:
            raise ValueError("I/O operation on closed file")
        if not isinstance(state, tuple) or len(state) < 4:
            raise TypeError(f"{_type_name(self)}.__setstate__ argument should be 4-tuple, got {type(state).__name__}")
        StringIO.__init__(self, state[0], state[1])
        # The value was translated when it was written.
        self._text = state[0] or ""
        self._pieces = []
        self._length = len(self._text)
        _set_position(self, state[2], "third", ", got ")
        _set_attributes(self, state[3], "fourth")


class _BytesIOBuffer:
    """A saved view.obj keeps the stream, but does not itself prevent resizing."""

    __slots__ = ("_stream",)

    def __init__(self, stream):
        self._stream = stream

    def __buffer__(self, flags, /):
        stream = self._stream
        stream._check()
        storage = stream._buf
        return _member_view(_BytesIOExport(self, storage), storage)


class _BytesIOExport:
    """One pin shared by casts, slices and readonly views of this request."""

    __slots__ = ("_exporter", "_pin")

    def __init__(self, exporter, storage):
        self._exporter = exporter
        self._pin = memoryview(storage)

    def __del__(self):
        # Dropping the exporter may immediately finalize the stream. Return
        # its resize permission while we still own the exporter.
        pin = getattr(self, "_pin", None)
        if pin is not None:
            pin.release()

    @property
    def __pcc_exporter__(self):
        return self._exporter


class BytesIO(_BufferedIOBase):
    """Buffered I/O implementation using an in-memory bytes buffer."""

    _closed = False
    _pos = 0

    def __new__(cls, *args, **kwargs):
        self = super().__new__(cls)
        self._buf = bytearray()
        return self

    def __init__(self, initial_bytes=b""):
        self._check_exports()
        del self._buf[:]
        self._pos = 0
        if initial_bytes is not None:
            if not isinstance(initial_bytes, bytes):
                self._check()
            self._buf += _bytes_argument(initial_bytes)

    def _check_exports(self):
        # A view freezes stream writes, including equal-length overwrites.
        # Writes through the exported memoryview itself are still permitted.
        if _bytearray_exports(self._buf):
            raise BufferError("Existing exports of data: object cannot be re-sized")

    def _check(self):
        if self._closed:
            raise ValueError("I/O operation on closed file.")

    @property
    def closed(self):
        """True if the file is closed."""
        return self._closed

    def readable(self):
        """Returns True if the IO object can be read."""
        self._check()
        return True

    def writable(self):
        """Returns True if the IO object can be written."""
        self._check()
        return True

    def seekable(self):
        """Returns True if the IO object can be seeked."""
        self._check()
        return True

    def isatty(self):
        """Always returns False.

BytesIO objects are not connected to a TTY-like device."""
        self._check()
        return False

    def flush(self):
        """Does nothing."""
        self._check()

    def close(self):
        """Disable all I/O operations."""
        self._check_exports()
        del self._buf[:]
        self._closed = True

    def getvalue(self):
        """Retrieve the entire contents of the BytesIO object."""
        self._check()
        return bytes(self._buf)

    def getbuffer(self):
        """Get a read-write view over the contents of the BytesIO object."""
        self._check()
        return memoryview(_BytesIOBuffer(self))

    def write(self, b, /):
        """Write bytes to file.

Return the number of bytes written."""
        data = _bytes_argument(b)
        self._check()
        self._check_exports()
        count = len(data)
        buf = self._buf
        at = self._pos
        if at == len(buf):
            buf += data
        elif count:
            if at > len(buf):
                buf += bytes(at - len(buf))
            buf[at:at + count] = data
        self._pos = at + count
        return count

    def writelines(self, lines, /):
        """Write lines to the file.

Note that newlines are not added.  lines can be any iterable
object producing bytes-like objects. This is equivalent to calling
write() for each element."""
        self._check()
        for line in lines:
            BytesIO.write(self, line)

    def _read(self, size):
        start = self._pos
        ready = len(self._buf) - start
        if ready <= 0:
            return b""
        end = start + (ready if size < 0 or size > ready else size)
        self._pos = end
        return bytes(self._buf[start:end])

    def _next_line(self, size):
        start = self._pos
        ready = len(self._buf) - start
        if ready <= 0:
            return b""
        stop = start + (ready if size < 0 or size > ready else size)
        end = self._buf.find(b"\n", start, stop) + 1 or stop
        self._pos = end
        return bytes(self._buf[start:end])

    def read(self, size=-1, /):
        """Read at most size bytes, returned as a bytes object.

If the size argument is negative, read until EOF is reached.
Return an empty bytes object at EOF."""
        size = _index(size)
        self._check()
        return self._read(size)

    def read1(self, size=-1, /):
        """Read at most size bytes, returned as a bytes object.

If the size argument is negative or omitted, read until EOF is
reached.  Return an empty bytes object at EOF."""
        size = _index(size)
        self._check()
        return self._read(size)

    def readinto(self, buffer, /):
        """Read bytes into buffer.

Returns number of bytes read (0 for EOF), or None if the object
is set not to block and has no data to read."""
        return self._read_buffer(buffer, "readinto")

    def readinto1(self, buffer, /):
        return self._read_buffer(buffer, "readinto1")

    def _read_buffer(self, buffer, name):
        with _writable_view(buffer, name) as view:
            self._check()
            at = self._pos
            count = min(len(view), len(self._buf) - at)
            if count <= 0:
                return 0
            # The destination can be a subview of this very stream.
            with memoryview(self._buf) as source:
                with source[at:at + count] as piece:
                    view[:count] = piece
            self._pos = at + count
            return count

    def readline(self, size=-1, /):
        """Next line from the file, as a bytes object.

Retain newline.  A non-negative size argument limits the maximum
number of bytes to return (an incomplete line may be returned
then).  Return an empty bytes object at EOF."""
        size = _index(size)
        self._check()
        return self._next_line(size)

    def readlines(self, size=None, /):
        """List of bytes objects, each a line from the file.

Call readline() repeatedly and return a list of the lines so
read.  The optional size argument, if given, is an approximate
bound on the total number of bytes in the lines returned."""
        self._check()
        if size is None:
            size = -1
        elif not isinstance(size, int):
            raise TypeError("integer argument expected, got '" + type(size).__name__ + "'")
        else:
            size = _as_size(size)
        lines = []
        total = 0
        while True:
            line = self._next_line(-1)
            if not line:
                break
            lines.append(line)
            total += len(line)
            if 0 < size <= total:
                break
        return lines

    def __next__(self):
        self._check()
        line = self._next_line(-1)
        if not line:
            raise StopIteration
        return line

    def truncate(self, size=None, /):
        """Truncate the file to at most size bytes.

Size defaults to the current file position, as returned by
tell().  The current file position is unchanged.  Returns the
new size."""
        self._check()
        self._check_exports()
        if size is None:
            size = self._pos
        else:
            size = _as_length(size)
            if size < 0:
                raise ValueError("negative size value " + str(size))
            self._check()
        # Fails while a getbuffer() view is alive, also when nothing goes.
        del self._buf[min(size, len(self._buf)):]
        return size

    def tell(self):
        """Current file position, an integer."""
        self._check()
        return self._pos

    def seek(self, pos, whence=0, /):
        """Change stream position.

Seek to byte offset pos relative to position indicated by
whence:

* 0  Start of stream (the default).  pos should be >= 0;
* 1  Current position - pos may be negative;
* 2  End of stream - pos usually negative.

Returns the new absolute position."""
        pos = _as_size(pos)
        self._check()
        if pos < 0 and whence == 0:
            raise ValueError("negative seek value " + str(pos))
        if whence == 1:
            pos += self._pos
        elif whence == 2:
            pos += len(self._buf)
        elif whence != 0:
            raise ValueError("invalid whence (" + str(whence) + ", should be 0, 1 or 2)")
        if pos > _MOST:
            raise OverflowError("new position too large")
        if pos < 0:
            pos = 0
        self._pos = pos
        return pos

    def __getstate__(self):
        return self.getvalue(), self._pos, _own_attributes(self, _BYTES_STATE)

    def __setstate__(self, state, /):
        if not isinstance(state, tuple) or len(state) < 3:
            raise TypeError(f"{_type_name(self)}.__setstate__ argument should be 3-tuple, got {type(state).__name__}")
        self._check_exports()
        del self._buf[:]
        self._pos = 0
        BytesIO.write(self, state[0])
        _set_position(self, state[1], "second", ", not ")
        _set_attributes(self, state[2], "third")


# What an instance's own dictionary holds of the classes above; the rest is
# what a program set.
_TEXT_STATE = ("_newline", "_universal", "_seen", "_text", "_pieces", "_length", "_pos", "_closed", "_ready")
_BYTES_STATE = ("_buf", "_pos", "_closed")


def _own_attributes(stream, state):
    own = {name: value for name, value in stream.__dict__.items() if name not in state}
    return own or None


def _set_position(stream, position, item, word):
    if not isinstance(position, int):
        raise TypeError(f"{item} item of state must be an integer{word}{type(position).__name__}")
    position = _as_size(position)
    if position < 0:
        raise ValueError("position value cannot be negative")
    stream._pos = position


def _set_attributes(stream, attributes, item):
    if attributes is None:
        return
    if not isinstance(attributes, dict):
        raise TypeError(f"{item} item of state should be a dict, got a {type(attributes).__name__}")
    for name, value in attributes.items():
        setattr(stream, name, value)


def _type_name(stream):
    name = type(stream).__qualname__
    return "_io." + name if type(stream).__module__ in ("_io", "io") else name


def _bytes_argument(value):
    if isinstance(value, (bytes, bytearray)):
        return value
    if isinstance(value, str) or value is None:
        raise TypeError("a bytes-like object is required, not '" + type(value).__name__ + "'")
    try:
        with memoryview(value) as view:
            if not view.c_contiguous:
                raise BufferError("memoryview: underlying buffer is not C-contiguous")
            return view.tobytes()
    except TypeError as error:
        raise TypeError(str(error).removeprefix("memoryview: ")) from None


def _writable_view(buffer, name):
    try:
        with memoryview(buffer) as view:
            if not view.readonly and view.c_contiguous:
                return view.cast("B")
    except (TypeError, BufferError):
        pass
    raise TypeError(name + "() argument must be read-write bytes-like object, not " + type(buffer).__name__)


def _open_text(binary, mode, line_buffering, encoding, errors, newline):
    """The text layer that open() puts on ``binary`` for a codec that only
    this module has."""
    try:
        text = TextIOWrapper(binary, encoding, errors, newline, line_buffering)
        # This private maker receives the native binary FILE constructed by
        # open(). Unlike recode, this successful wrapper owns its GC close.
        text._native_gc_owner = True
    except BaseException:
        binary.close()
        raise
    text.mode = mode
    return text


def _recode_text(binary, mode, line_buffering, write_through, encoding, errors, newline):
    """The text layer for a file whose reconfigure() names such a codec."""
    # The native parent owns close custody, including after publication.
    # Allocate and mark the prospective wrapper before any codec callback:
    # a failed or losing construction must not close the native lower.
    text = object.__new__(TextIOWrapper)
    text._native_close_owner = True
    TextIOWrapper.__init__(text, binary, encoding, errors, newline, line_buffering, write_through)
    text.mode = mode
    return text


# type(f) for the files that open() makes: 0 text, 1 to 3 buffered for reading,
# writing and both, 4 raw.
_publish_file_class = extern("py_file_publish_class", (c_int64, c_obj), c_int64)
_publish_file_class(0, TextIOWrapper)
_publish_file_class(1, BufferedReader)
_publish_file_class(2, BufferedWriter)
_publish_file_class(3, BufferedRandom)
_publish_file_class(4, FileIO)

# input() discards the error raised by this implementation. A different
# method, including one attached to an instance, must still be called.
_publish_no_fileno = extern("py_file_publish_no_fileno", (c_obj,), c_int64)
_publish_no_fileno(_IOBase.fileno)
