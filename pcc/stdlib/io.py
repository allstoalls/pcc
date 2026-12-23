"""pcc.stdlib.io: in-memory streams and the io names around them.

``StringIO`` and ``BytesIO`` follow CPython's C implementations (Modules/_io):
argument checks, newline translation, positions past the end, ``truncate``,
iteration and the closed-file errors. Appending, the common case, keeps the
written pieces and joins them when the text is read, so a stream built by many
writes costs linear time. ``open`` is the builtin.
"""
from __future__ import annotations

import builtins
import codecs

from pcc.extern import c_int64, c_obj, extern

SEEK_SET = 0
SEEK_CUR = 1
SEEK_END = 2
DEFAULT_BUFFER_SIZE = 131072

open = builtins.open

# The classes of the binary files ``open`` makes, numbered as
# py_file_type_kind does. An unbuffered file is a BufferedReader or
# BufferedWriter too.
_file_class = extern("py_file_type_class", (c_int64,), c_obj)
BufferedReader = _file_class(1)
BufferedWriter = _file_class(2)
BufferedRandom = _file_class(3)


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


class FileIO(RawIOBase):
    """``FileIO(name, mode)`` opens an unbuffered binary file."""

    def __new__(cls, file, mode="r", closefd=True, opener=None):
        if "b" not in mode:
            mode += "b"
        return builtins.open(file, mode, 0, None, None, None, closefd, opener)


class TextIOBase(IOBase):
    def _line_end(self, text, start, stop):
        """Find a line terminator within a decoded character range."""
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


def _complete_bytes(data, codec):
    """Leave a partial UTF sequence for the next read of the binary buffer."""
    end = len(data)
    if codec == "utf-8" and end:
        start = end - 1
        while start > 0 and end - start < 4 and 128 <= data[start] < 192:
            start -= 1
        first = data[start]
        if 194 <= first <= 244:
            width = 2 if first < 224 else 3 if first < 240 else 4
            if end - start < width:
                return start
    elif codec == "utf-16-le" or codec == "utf-16-be":
        end -= end % 2
        if end >= 2:
            high = data[end - 1] if codec == "utf-16-le" else data[end - 2]
            if 216 <= high <= 219:
                end -= 2
    return end


class TextIOWrapper(TextIOBase):
    """Decode and encode a caller-supplied binary stream, retaining its owner."""

    def __init__(self, buffer, encoding=None, errors=None, newline=None,
                 line_buffering=False, write_through=False):
        self._buffer = None
        if newline not in (None, "", "\n", "\r", "\r\n"):
            raise ValueError("illegal newline value: " + repr(newline))
        self.encoding = text_encoding(encoding)
        self.errors = "strict" if errors is None else errors
        if not isinstance(self.errors, str):
            raise TypeError("errors must be a string or None")
        self._name = codecs.lookup(self.encoding).name
        if self._name not in ("ascii", "iso8859-1", "utf-8", "utf-8-sig",
                              "utf-16", "utf-16-le", "utf-16-be"):
            raise NotImplementedError("incremental text stream codec: " + self._name)
        self._codec = self._name
        self._newline = newline
        self._seen = 0
        self._pending = b""
        self._cr = ""
        self._raw = ""
        self._text = ""
        self._pos = 0
        self._output = []
        self._output_bytes = 0
        self.line_buffering = bool(line_buffering)
        self.write_through = bool(write_through)
        self._buffer = buffer

    @property
    def buffer(self):
        return self._buffer

    @property
    def closed(self):
        if self._buffer is None:
            raise ValueError("underlying buffer has been detached")
        return self._buffer.closed

    @property
    def name(self):
        return self._buffer.name

    @property
    def newlines(self):
        return _NEWLINE_KINDS[self._seen]

    def _check(self):
        if self.closed:
            raise _closed_error()

    def readable(self):
        self._check()
        return self._buffer.readable()

    def writable(self):
        self._check()
        return self._buffer.writable()

    def seekable(self):
        self._check()
        return self._buffer.seekable()

    def fileno(self):
        self._check()
        return self._buffer.fileno()

    def isatty(self):
        self._check()
        return self._buffer.isatty()

    def _fill(self):
        while True:
            chunk = self._buffer.read(8192)
            data = self._pending + chunk
            if self._codec == "utf-8-sig":
                if chunk and len(data) < 3 and codecs.BOM_UTF8.startswith(data):
                    self._pending = data
                    continue
                if data.startswith(codecs.BOM_UTF8):
                    data = data[3:]
                self._codec = "utf-8"
            if self._codec == "utf-16":
                if chunk and len(data) < 2:
                    self._pending = data
                    continue
                if data.startswith(codecs.BOM_UTF16_BE):
                    self._codec = "utf-16-be"
                elif data.startswith(codecs.BOM_UTF16_LE):
                    self._codec = "utf-16-le"
                elif not data:
                    return False
                else:
                    raise UnicodeError("UTF-16 stream does not start with BOM")
                data = data[2:]
            end = _complete_bytes(data, self._codec) if chunk else len(data)
            self._pending = data[end:]
            text = self._cr + data[:end].decode(self._codec, self.errors)
            self._cr = ""
            if chunk and self._newline in (None, "", "\r\n") and text.endswith("\r"):
                text = text[:-1]
                self._cr = "\r"
            if text:
                self._raw = text
                if self._newline is None or self._newline == "":
                    pairs = text.count("\r\n")
                    if pairs:
                        self._seen |= 4
                    if text.count("\n") > pairs:
                        self._seen |= 1
                    if text.count("\r") > pairs:
                        self._seen |= 2
                    if self._newline is None:
                        text = text.replace("\r\n", "\n").replace("\r", "\n")
                self._text = text
                self._pos = 0
                return True
            if not chunk:
                return False

    def _read(self, size, line):
        self._check()
        size = _size_argument(size)
        if self._output:
            self.flush()
        pieces = []
        while size != 0:
            if self._pos == len(self._text) and not self._fill():
                break
            start = self._pos
            stop = len(self._text)
            if size > 0:
                stop = min(stop, start + size)
            if line:
                stop = self._line_end(self._text, start, stop)
            part = self._text[start:stop]
            pieces.append(part)
            self._pos = stop
            if size > 0:
                size -= len(part)
            if line:
                marker = self._newline or "\n"
                if part.endswith(marker) or (self._newline == "" and part.endswith("\r")):
                    break
        return "".join(pieces)

    def read(self, size=-1):
        return self._read(size, False)

    def readline(self, size=-1):
        return self._read(size, True)

    def readlines(self, hint=-1):
        hint = _size_argument(hint)
        lines = []
        total = 0
        for line in self:
            lines.append(line)
            total += len(line)
            if 0 < hint < total:
                break
        return lines

    def __iter__(self):
        self._check()
        return self

    def __next__(self):
        line = self.readline()
        if not line:
            raise StopIteration
        return line

    def tell(self):
        self.flush()
        # The underlying cursor is past the current buffered block. Count
        # original bytes, including both bytes of a translated CRLF.
        position = self._buffer.tell() - len(self._pending)
        if not self._raw and not self._cr:
            return position
        index = self._pos
        if self._newline is None and "\r\n" in self._raw:
            index = 0
            remaining = self._pos
            while remaining:
                index += 2 if self._raw.startswith("\r\n", index) else 1
                remaining -= 1
        unread = self._raw[index:] + self._cr
        return position - len(unread.encode(self._codec, self.errors))

    def seek(self, pos, whence=0):
        self._check()
        if whence not in (0, 1, 2):
            raise ValueError("invalid whence")
        if whence != 0 and pos != 0:
            raise UnsupportedOperation("can't do nonzero relative seeks")
        if whence == 1:
            pos = self.tell()
            whence = 0
        if pos < 0:
            raise ValueError("negative seek position " + str(pos))
        self.flush()
        result = self._buffer.seek(pos, whence)
        self._text = ""
        self._pos = 0
        self._raw = ""
        self._pending = b""
        self._cr = ""
        self._seen = 0
        if result == 0:
            self._codec = self._name
        elif self._codec == "utf-8-sig":
            self._codec = "utf-8"
        return result

    def _write_pending(self):
        if self._output:
            data = b"".join(self._output)
            self._buffer.write(data)
            self._output = []
            self._output_bytes = 0

    def write(self, value):
        self._check()
        if not self._buffer.writable():
            raise UnsupportedOperation("not writable")
        if not isinstance(value, str):
            raise TypeError("write() argument must be str")
        text = value
        if self._newline == "\r" or self._newline == "\r\n":
            text = text.replace("\n", self._newline)
        prefix = b""
        if self._codec in ("utf-8-sig", "utf-16"):
            if not self._buffer.seekable() or self._buffer.tell() == 0:
                prefix = codecs.BOM_UTF8 if self._codec == "utf-8-sig" else codecs.BOM_UTF16
            self._codec = "utf-8" if self._codec == "utf-8-sig" else "utf-16-le"
        data = prefix + text.encode(self._codec, self.errors)
        self._output.append(data)
        self._output_bytes += len(data)
        self._text = ""
        self._raw = ""
        self._pos = 0
        self._cr = ""
        self._pending = b""
        if self.line_buffering and ("\n" in value or "\r" in value):
            self.flush()
        elif self.write_through or self._output_bytes >= 8192:
            self._write_pending()
        return len(value)

    def writelines(self, lines):
        self._check()
        for line in lines:
            self.write(line)

    def truncate(self, size=None):
        self.flush()
        return self._buffer.truncate(size)

    def flush(self):
        self._check()
        self._write_pending()
        self._buffer.flush()

    def detach(self):
        self.flush()
        buffer = self._buffer
        self._buffer = None
        return buffer

    def close(self):
        if not self.closed:
            try:
                self.flush()
            finally:
                self._buffer.close()

    def __del__(self):
        if self._buffer is not None:
            self.close()

    def __enter__(self):
        self._check()
        return self

    def __exit__(self, *exc):
        self.close()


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
