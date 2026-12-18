"""pcc.stdlib.io: in-memory streams and the io names around them.

``StringIO`` and ``BytesIO`` follow CPython's C implementations (Modules/_io):
argument checks, newline translation, positions past the end, ``truncate``,
iteration and the closed-file errors. Appending, the common case, keeps the
written pieces and joins them when the text is read, so a stream built by many
writes costs linear time. ``open`` is the builtin.
"""
from __future__ import annotations

import builtins

SEEK_SET = 0
SEEK_CUR = 1
SEEK_END = 2
DEFAULT_BUFFER_SIZE = 131072

open = builtins.open


class UnsupportedOperation(OSError, ValueError):
    pass


def text_encoding(encoding, stacklevel=2):
    """The encoding a text stream uses for ``encoding`` (UTF-8 mode)."""
    if encoding is None:
        return "utf-8"
    return encoding


class IOBase:
    pass


class RawIOBase(IOBase):
    pass


class BufferedIOBase(IOBase):
    pass


class TextIOBase(IOBase):
    pass


# IncrementalNewlineDecoder.newlines for its seen-newline bits LF=1, CR=2,
# CRLF=4.
_NEWLINE_KINDS = (None, "\n", "\r", ("\r", "\n"), "\r\n", ("\n", "\r\n"),
                  ("\r", "\r\n"), ("\r", "\n", "\r\n"))


def _closed_error():
    return ValueError("I/O operation on closed file")


def _size_argument(size):
    if size is None:
        return -1
    if not isinstance(size, int):
        raise TypeError("argument should be integer or None, not '"
                        + type(size).__name__ + "'")
    return size


class StringIO(TextIOBase):
    def __init__(self, initial_value="", newline="\n"):
        if newline is not None and not isinstance(newline, str):
            raise TypeError("newline must be str or None, not "
                            + type(newline).__name__)
        if newline is not None and newline not in ("", "\n", "\r", "\r\n"):
            raise ValueError("illegal newline value: " + repr(newline))
        if initial_value is not None and not isinstance(initial_value, str):
            raise TypeError("initial_value must be str or None, not "
                            + type(initial_value).__name__)
        self._closed = False
        self._newline = newline
        # None translates "\r\n" and "\r" written to "\n"; "\r" and "\r\n"
        # write each "\n" as themselves.
        self._universal = newline is None or newline == ""
        self._seen = 0
        self._text = ""
        self._pieces = []
        self._length = 0
        self._pos = 0
        if initial_value:
            self.write(initial_value)
            self._pos = 0

    # -- state

    def _check(self):
        if self._closed:
            raise _closed_error()

    def _joined(self):
        if self._pieces:
            self._text = self._text + "".join(self._pieces)
            self._pieces = []
        return self._text

    @property
    def closed(self):
        return self._closed

    @property
    def newlines(self):
        self._check()
        if not self._universal:
            return None
        return _NEWLINE_KINDS[self._seen]

    @property
    def line_buffering(self):
        self._check()
        return False

    @property
    def encoding(self):
        return None

    @property
    def errors(self):
        return None

    def readable(self):
        self._check()
        return True

    def writable(self):
        self._check()
        return True

    def seekable(self):
        self._check()
        return True

    def isatty(self):
        self._check()
        return False

    def fileno(self):
        raise UnsupportedOperation("fileno")

    def flush(self):
        self._check()

    def detach(self):
        raise UnsupportedOperation("detach")

    def close(self):
        self._closed = True
        self._text = ""
        self._pieces = []
        self._length = 0

    def __enter__(self):
        self._check()
        return self

    def __exit__(self, *exc):
        self.close()

    def __iter__(self):
        self._check()
        return self

    def __next__(self):
        self._check()
        line = self.readline()
        if not line:
            raise StopIteration
        return line

    # -- writing

    def _translated(self, text):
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
        return text

    def write(self, s):
        self._check()
        if not isinstance(s, str):
            raise TypeError("string argument expected, got '" + type(s).__name__ + "'")
        count = len(s)
        if count == 0:
            return 0
        text = self._translated(s)
        size = len(text)
        if self._pos == self._length:
            self._pieces.append(text)
        else:
            current = self._joined()
            if self._pos > self._length:
                current = current + "\0" * (self._pos - self._length)
            self._text = current[:self._pos] + text + current[self._pos + size:]
        self._pos += size
        if self._pos > self._length:
            self._length = self._pos
        return count

    def writelines(self, lines):
        self._check()
        for line in lines:
            self.write(line)

    def truncate(self, pos=None):
        self._check()
        if pos is None:
            pos = self._pos
        elif not isinstance(pos, int):
            raise TypeError("argument should be integer or None, not '"
                            + type(pos).__name__ + "'")
        if pos < 0:
            raise ValueError("negative pos value " + str(pos))
        if pos < self._length:
            self._text = self._joined()[:pos]
            self._length = pos
        return pos

    # -- reading

    def getvalue(self):
        self._check()
        return self._joined()

    def read(self, size=-1):
        self._check()
        size = _size_argument(size)
        text = self._joined()
        start = self._pos
        if start >= self._length:
            return ""
        end = self._length if size < 0 else min(start + size, self._length)
        self._pos = end
        return text[start:end]

    def _line_end(self, text, start, stop):
        """The end of the line starting at ``start``, before ``stop``."""
        newline = self._newline
        if newline == "":
            index = start
            while index < stop:
                char = text[index]
                if char == "\n":
                    return index + 1
                if char == "\r":
                    if index + 1 < stop and text[index + 1] == "\n":
                        return index + 2
                    return index + 1
                index += 1
            return stop
        marker = "\n" if newline is None else newline
        found = text.find(marker, start, stop)
        if found < 0:
            return stop
        return found + len(marker)

    def readline(self, size=-1):
        self._check()
        size = _size_argument(size)
        text = self._joined()
        start = self._pos
        if start >= self._length:
            return ""
        stop = self._length if size < 0 else min(start + size, self._length)
        end = self._line_end(text, start, stop)
        self._pos = end
        return text[start:end]

    def readlines(self, hint=-1):
        self._check()
        hint = _size_argument(hint)
        lines = []
        total = 0
        while True:
            line = self.readline()
            if not line:
                break
            lines.append(line)
            total += len(line)
            if 0 < hint <= total:
                break
        return lines

    # -- position

    def tell(self):
        self._check()
        return self._pos

    def seek(self, pos, whence=0):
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


def _bytes_argument(value):
    if isinstance(value, (bytes, bytearray)):
        return value
    if isinstance(value, memoryview):
        return bytes(value)
    raise TypeError("a bytes-like object is required, not '" + type(value).__name__ + "'")


class BytesIO(BufferedIOBase):
    def __init__(self, initial_bytes=b""):
        self._closed = False
        self._buf = bytearray(b"")
        if initial_bytes is not None:
            self._buf.extend(_bytes_argument(initial_bytes))
        self._pos = 0

    def _check(self):
        if self._closed:
            raise _closed_error()

    @property
    def closed(self):
        return self._closed

    def readable(self):
        self._check()
        return True

    def writable(self):
        self._check()
        return True

    def seekable(self):
        self._check()
        return True

    def isatty(self):
        self._check()
        return False

    def fileno(self):
        raise UnsupportedOperation("fileno")

    def flush(self):
        self._check()

    def close(self):
        self._closed = True
        self._buf = bytearray(b"")

    def __enter__(self):
        self._check()
        return self

    def __exit__(self, *exc):
        self.close()

    def __iter__(self):
        self._check()
        return self

    def __next__(self):
        self._check()
        line = self.readline()
        if not line:
            raise StopIteration
        return line

    def getvalue(self):
        self._check()
        return bytes(self._buf)

    def getbuffer(self):
        self._check()
        return memoryview(self._buf)

    def write(self, b):
        self._check()
        data = _bytes_argument(b)
        count = len(data)
        if count == 0:
            return 0
        length = len(self._buf)
        if self._pos > length:
            self._buf.extend(bytes(self._pos - length))
            length = self._pos
        inside = min(count, length - self._pos)
        if inside > 0:
            self._buf[self._pos:self._pos + inside] = data[:inside]
        if inside < count:
            self._buf.extend(data[inside:])
        self._pos += count
        return count

    def writelines(self, lines):
        self._check()
        for line in lines:
            self.write(line)

    def read(self, size=-1):
        self._check()
        size = _size_argument(size)
        start = self._pos
        if start >= len(self._buf):
            return b""
        end = len(self._buf) if size < 0 else min(start + size, len(self._buf))
        self._pos = end
        return bytes(self._buf[start:end])

    def read1(self, size=-1):
        return self.read(size)

    def readinto(self, buffer):
        self._check()
        data = self.read(len(buffer))
        buffer[:len(data)] = data
        return len(data)

    def readline(self, size=-1):
        self._check()
        size = _size_argument(size)
        start = self._pos
        length = len(self._buf)
        if start >= length:
            return b""
        stop = length if size < 0 else min(start + size, length)
        found = self._buf.find(b"\n", start, stop)
        end = stop if found < 0 else found + 1
        self._pos = end
        return bytes(self._buf[start:end])

    def readlines(self, hint=-1):
        self._check()
        hint = _size_argument(hint)
        lines = []
        total = 0
        while True:
            line = self.readline()
            if not line:
                break
            lines.append(line)
            total += len(line)
            if 0 < hint <= total:
                break
        return lines

    def truncate(self, size=None):
        self._check()
        if size is None:
            size = self._pos
        if size < 0:
            raise ValueError("negative size value " + str(size))
        if size < len(self._buf):
            del self._buf[size:]
        return size

    def tell(self):
        self._check()
        return self._pos

    def seek(self, pos, whence=0):
        self._check()
        if whence == 0:
            if pos < 0:
                raise ValueError("negative seek value " + str(pos))
        elif whence == 1:
            pos = max(0, self._pos + pos)
        elif whence == 2:
            pos = max(0, len(self._buf) + pos)
        else:
            raise ValueError("invalid whence (" + str(whence) + ", should be 0, 1 or 2)")
        self._pos = pos
        return pos
