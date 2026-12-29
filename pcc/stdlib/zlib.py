"""The functions in this module allow compression and decompression using the
zlib library, which is based on GNU zip.

adler32(string[, start]) -- Compute an Adler-32 checksum.
adler32_combine(adler1, adler2, len2, /) -- Combine two Adler-32 checksums.
compress(data[, level]) -- Compress data, with compression level 0-9 or -1.
compressobj([level[, ...]]) -- Return a compressor object.
crc32(string[, start]) -- Compute a CRC-32 checksum.
crc32_combine(crc1, crc2, len2, /) -- Combine two CRC-32 checksums.
decompress(string,[wbits],[bufsize]) -- Decompresses a compressed string.
decompressobj([wbits[, zdict]]) -- Return a decompressor object.

'wbits' is window buffer size and container format.
Compressor objects support compress() and flush() methods; decompressor
objects support decompress() and flush()."""

# A port of CPython's Modules/zlibmodule.c over the system's zlib, or over the
# runtime's own (freestanding_inflate, freestanding_deflate) where there is none:
# on Windows, in WebAssembly, and on a Linux without the library.
from __future__ import annotations

from _clibrary import (
    bits_argument as _bits_argument, c_text as _c_text, int_argument as _int_argument,
    library_function as _library_function, octets as _octets, octets_address as _octets_address,
    open_library as _open_library, signed as _signed, size_argument as _size_argument,
)
from _compression_library import (
    Codec as _Codec, Decompressor as _Decompressor, Output as _Output, State as _State,
    refuse_subclass as _refuse_subclass,
)
from pcc.extern import c_int64 as _c_int64, c_rawptr as _c_rawptr, extern as _extern
from pcc.unsafe import (
    call_c_abi as _call_c_abi, call_i64_ptr2 as _call_i64_ptr2, call_i32_ptr_i32 as _call_i32_ptr_i32,
    call_ptr0 as _call_ptr0, int_to_ptr as _int_to_ptr, load_i32 as _load_i32, load_i64 as _load_i64,
    load_ptr as _load_ptr, ptr_to_int as _ptr_to_int, stack_alloc as _stack_alloc,
    store_i32 as _store_i32, store_ptr as _store_ptr,
)

# CPython has these functions in C.
__pcc_builtin_functions__ = True

MAX_WBITS = 15
DEFLATED = 8
DEF_MEM_LEVEL = 8
DEF_BUF_SIZE = 16384
Z_NO_COMPRESSION = 0
Z_BEST_SPEED = 1
Z_BEST_COMPRESSION = 9
Z_DEFAULT_COMPRESSION = -1
Z_FILTERED = 1
Z_HUFFMAN_ONLY = 2
Z_RLE = 3
Z_FIXED = 4
Z_DEFAULT_STRATEGY = 0
Z_NO_FLUSH = 0
Z_PARTIAL_FLUSH = 1
Z_SYNC_FLUSH = 2
Z_FULL_FLUSH = 3
Z_FINISH = 4
Z_BLOCK = 5
Z_TREES = 6

_Z_OK = 0
_Z_STREAM_END = 1
_Z_NEED_DICT = 2
_Z_STREAM_ERROR = -2
_Z_DATA_ERROR = -3
_Z_MEM_ERROR = -4
_Z_BUF_ERROR = -5
_Z_VERSION_ERROR = -6

# The z_stream of 64-bit Unix systems.
_NEXT_IN = 0
_AVAIL_IN = 8
_NEXT_OUT = 24
_AVAIL_OUT = 32
_MSG = 48
_Z_STREAM_SIZE = 112

_UINT_MAX = 0xFFFFFFFF
# One call of crc32(); see https://github.com/python/cpython/issues/105967.
_CHECKSUM_PART = 0x40000000
_MISSING = object()

_own_inflate = _extern("pcc_zlib_inflate_function", (_c_int64,), _c_rawptr)
_own_deflate = _extern("pcc_zlib_deflate_function", (_c_int64,), _c_rawptr)
_library = _open_library((b"/usr/lib/libz.1.dylib\0", b"/usr/lib/libz.dylib\0"), (b"libz.so.1\0",))


def _inflate_function(name, number):
    """The system library's function, or the runtime's own where there is no library."""
    if _library:
        return _library_function(_library, name)
    return _ptr_to_int(_own_inflate(number))


def _deflate_function(name, number):
    if _library:
        return _library_function(_library, name)
    return _ptr_to_int(_own_deflate(number))


_version_function = _inflate_function(b"zlibVersion\0", 0)
_deflate_init = _deflate_function(b"deflateInit2_\0", 0)
_deflate = _deflate_function(b"deflate\0", 1)
_deflate_end = _deflate_function(b"deflateEnd\0", 2)
_deflate_copy = _deflate_function(b"deflateCopy\0", 3)
_deflate_set_dictionary = _deflate_function(b"deflateSetDictionary\0", 4)
_inflate_init = _inflate_function(b"inflateInit2_\0", 1)
_inflate = _inflate_function(b"inflate\0", 2)
_inflate_end = _inflate_function(b"inflateEnd\0", 3)
_inflate_copy = _inflate_function(b"inflateCopy\0", 4)
_inflate_set_dictionary = _inflate_function(b"inflateSetDictionary\0", 5)
_adler32 = _inflate_function(b"adler32\0", 6)
_adler32_combine = _deflate_function(b"adler32_combine\0", 5)
_crc32 = _inflate_function(b"crc32\0", 7)
_crc32_combine = _deflate_function(b"crc32_combine\0", 6)


def _library_version():
    if not _version_function:
        return None
    return _ptr_to_int(_call_ptr0(_int_to_ptr(_version_function)))


_version_address = _library_version()
ZLIB_RUNTIME_VERSION = _c_text(_version_address) or ""
ZLIB_VERSION = ZLIB_RUNTIME_VERSION


class error(Exception):
    pass


def _failure(state, result, action):
    """The error of a library call, which the stream may describe."""
    text = None
    if result == _Z_VERSION_ERROR:
        text = "library version mismatch"
    if text is None:
        text = _c_text(_ptr_to_int(_load_ptr(_int_to_ptr(state.address), _MSG)))
    if text is None:
        if result == _Z_BUF_ERROR:
            text = "incomplete or truncated stream"
        elif result == _Z_STREAM_ERROR:
            text = "inconsistent stream state"
        elif result == _Z_DATA_ERROR:
            text = "invalid input data"
    message = "Error " + str(result) + " " + action
    return error(message if text is None else message + ": " + text[:200])


def _new_state():
    if not _library:
        raise error("the zlib library is not available")
    return _State(_Z_STREAM_SIZE)


def _start_deflate(state, level, method, wbits, mem_level, strategy):
    result = _stack_alloc(8)
    _call_c_abi(_int_to_ptr(_deflate_init), "i32", ("ptr", "i32", "i32", "i32", "i32", "i32", "ptr", "i32"),
                (_int_to_ptr(state.address), level, method, wbits, mem_level, strategy,
                 _int_to_ptr(_version_address), _Z_STREAM_SIZE), result)
    status = _signed(_load_i32(result, 0))
    if status == _Z_OK:
        state.end = _deflate_end
    return status


def _start_inflate(state, wbits):
    result = _stack_alloc(8)
    _call_c_abi(_int_to_ptr(_inflate_init), "i32", ("ptr", "i32", "ptr", "i32"),
                (_int_to_ptr(state.address), wbits, _int_to_ptr(_version_address), _Z_STREAM_SIZE), result)
    status = _signed(_load_i32(result, 0))
    if status == _Z_OK:
        state.end = _inflate_end
    return status


def _set_dictionary(function, state, data):
    result = _stack_alloc(8)
    _call_c_abi(_int_to_ptr(function), "i32", ("ptr", "ptr", "i32"),
                (_int_to_ptr(state.address), _int_to_ptr(_octets_address(data)), len(data)), result)
    return _signed(_load_i32(result, 0))


def _dictionary_octets(zdict):
    data = _octets(zdict)
    if len(data) > _UINT_MAX:
        raise OverflowError("zdict length does not fit in an unsigned int")
    return data


def _set_inflate_dictionary(state, zdict):
    result = _set_dictionary(_inflate_set_dictionary, state, _dictionary_octets(zdict))
    if result != _Z_OK:
        raise _failure(state, result, "while setting zdict")


def _give_input(state, address, left):
    """Let the stream read from ``address``. The size of the part that fits."""
    part = left if left < _UINT_MAX else _UINT_MAX
    stream = _int_to_ptr(state.address)
    _store_ptr(stream, _NEXT_IN, _int_to_ptr(address))
    _store_i32(stream, _AVAIL_IN, part)
    return part


def _give_room(state, output):
    room = output.grow()
    stream = _int_to_ptr(state.address)
    _store_ptr(stream, _NEXT_OUT, _int_to_ptr(output.position))
    _store_i32(stream, _AVAIL_OUT, room)


def _unused_input(state):
    return _load_i32(_int_to_ptr(state.address), _AVAIL_IN) & _UINT_MAX


def _unused_room(state):
    return _load_i32(_int_to_ptr(state.address), _AVAIL_OUT) & _UINT_MAX


def _run(function, state, flush):
    return _signed(_call_i32_ptr_i32(_int_to_ptr(function), _int_to_ptr(state.address), flush))


def _deflate_all(state, data, output, last, action):
    """Compress ``data``, with ``last`` as the flush mode of its last part."""
    address = _octets_address(data)
    left = len(data)
    _give_room(state, output)
    while True:
        part = _give_input(state, address, left)
        address += part
        left -= part
        flush = Z_NO_FLUSH if left else last
        while True:
            result = _run(_deflate, state, flush)
            if result == _Z_STREAM_ERROR:
                raise _failure(state, result, action)
            if _unused_room(state):
                break
            _give_room(state, output)
        if not left:
            return result


def compress(data, /, level=Z_DEFAULT_COMPRESSION, wbits=MAX_WBITS):
    """Returns a bytes object containing compressed data.

      data
        Binary data to be compressed.
      level
        Compression level, in 0-9 or -1.
      wbits
        The window buffer size and container format."""
    data = _octets(data)
    level = _int_argument(level)
    wbits = _int_argument(wbits)
    state = _new_state()
    result = _start_deflate(state, level, DEFLATED, wbits, DEF_MEM_LEVEL, Z_DEFAULT_STRATEGY)
    if result == _Z_MEM_ERROR:
        raise MemoryError("Out of memory while compressing data")
    if result == _Z_STREAM_ERROR:
        raise error("Bad compression level")
    if result != _Z_OK:
        raise _failure(state, result, "while compressing data")
    output = _Output(-1)
    try:
        _deflate_all(state, data, output, Z_FINISH, "while compressing data")
        result = state.close()
        if result != _Z_OK:
            raise _failure(state, result, "while finishing compression")
        return output.finish(_unused_room(state))
    finally:
        output.discard()


def _inflate_all(state, data, output):
    """Decompress ``data`` to its end or to the end of the stream."""
    address = _octets_address(data)
    left = len(data)
    _give_room(state, output)
    while True:
        part = _give_input(state, address, left)
        address += part
        left -= part
        flush = Z_NO_FLUSH if left else Z_FINISH
        while True:
            result = _run(_inflate, state, flush)
            if result != _Z_OK and result != _Z_BUF_ERROR and result != _Z_STREAM_END:
                return result
            if _unused_room(state):
                break
            _give_room(state, output)
        if result == _Z_STREAM_END or not left:
            return result


def decompress(data, /, wbits=MAX_WBITS, bufsize=DEF_BUF_SIZE):
    """Returns a bytes object containing the uncompressed data.

      data
        Compressed data.
      wbits
        The window buffer size and container format.
      bufsize
        The initial output buffer size."""
    data = _octets(data)
    wbits = _int_argument(wbits)
    bufsize = _size_argument(bufsize)
    if bufsize < 0:
        raise ValueError("bufsize cannot be negative")
    output = _Output(-1, bufsize if bufsize else 1)
    try:
        state = _new_state()
        result = _start_inflate(state, wbits)
        if result == _Z_MEM_ERROR:
            raise MemoryError("Out of memory while decompressing data")
        if result != _Z_OK:
            raise _failure(state, result, "while preparing to decompress data")
        result = _inflate_all(state, data, output)
        if result == _Z_MEM_ERROR:
            raise MemoryError("Out of memory while decompressing data")
        if result != _Z_STREAM_END:
            raise _failure(state, result, "while decompressing data")
        result = state.close()
        if result != _Z_OK:
            raise _failure(state, result, "while finishing decompression")
        return output.finish(_unused_room(state))
    finally:
        output.discard()


class Compress(_Codec):
    __slots__ = ()

    def __init_subclass__(cls):
        _refuse_subclass("zlib.Compress")

    def _compress(self, data, flush, action):
        output = _Output(-1)
        try:
            result = _deflate_all(self._state, data, output, flush, action)
            unused = _unused_room(self._state)
            if flush == Z_FINISH and result == _Z_STREAM_END:
                result = self._state.close()
                if result != _Z_OK:
                    raise _failure(self._state, result, "while finishing compression")
            elif flush != Z_NO_FLUSH and result != _Z_OK and result != _Z_BUF_ERROR:
                raise _failure(self._state, result, action)
            return output.finish(unused)
        finally:
            output.discard()

    def compress(self, data, /):
        """Returns a bytes object containing compressed data.

          data
            Binary data to be compressed.

        After calling this function, some of the input data may still
        be stored in internal buffers for later processing.
        Call the flush() method to clear these buffers."""
        data = _octets(data)
        with self._lock:
            return self._compress(data, Z_NO_FLUSH, "while compressing data")

    def flush(self, mode=Z_FINISH, /):
        """Return a bytes object containing any remaining compressed data.

          mode
            One of the constants Z_SYNC_FLUSH, Z_FULL_FLUSH, Z_FINISH.
            If mode == Z_FINISH, the compressor object can no longer be
            used after calling the flush() method.  Otherwise, more data
            can still be compressed."""
        mode = _int_argument(mode)
        if mode == Z_NO_FLUSH:
            return b""
        with self._lock:
            return self._compress(b"", mode, "while flushing")

    def copy(self):
        """Return a copy of the compression object."""
        with self._lock:
            state = _copy_state(_deflate_copy, _deflate_end, self._state, "compression")
        other = object.__new__(_Compress)
        other._own(state)
        return other

    def __copy__(self):
        return self.copy()

    def __deepcopy__(self, memo, /):
        return self.copy()


# The types of the C module have names there but no attributes.
_Compress = Compress
del Compress


def _copy_state(function, end, state, kind):
    other = _new_state()
    result = _signed(_call_i64_ptr2(_int_to_ptr(function), _int_to_ptr(other.address), _int_to_ptr(state.address)))
    if result == _Z_STREAM_ERROR:
        raise ValueError("Inconsistent stream state")
    if result == _Z_MEM_ERROR:
        raise MemoryError("Can't allocate memory for " + kind + " object")
    if result != _Z_OK:
        raise _failure(state, result, "while copying " + kind + " object")
    other.end = end
    return other


def compressobj(level=Z_DEFAULT_COMPRESSION, method=DEFLATED, wbits=MAX_WBITS, memLevel=DEF_MEM_LEVEL,
                strategy=Z_DEFAULT_STRATEGY, zdict=_MISSING):
    """Return a compressor object.

      level
        The compression level (an integer in the range 0-9 or -1; default is
        currently equivalent to 6).  Higher compression levels are slower,
        but produce smaller results.
      method
        The compression algorithm.  If given, this must be DEFLATED.
      wbits
        +9 to +15: The base-two logarithm of the window size.  Include a zlib
            container.
        -9 to -15: Generate a raw stream.
        +25 to +31: Include a gzip container.
      memLevel
        Controls the amount of memory used for internal compression state.
        Valid values range from 1 to 9.  Higher values result in higher memory
        usage, faster compression, and smaller output.
      strategy
        Used to tune the compression algorithm.  Possible values are
        Z_DEFAULT_STRATEGY, Z_FILTERED, and Z_HUFFMAN_ONLY.
      zdict
        The predefined compression dictionary - a sequence of bytes
        containing subsequences that are likely to occur in the input data."""
    level = _int_argument(level)
    method = _int_argument(method)
    wbits = _int_argument(wbits)
    mem_level = _int_argument(memLevel)
    strategy = _int_argument(strategy)
    dictionary = None if zdict is _MISSING else _dictionary_octets(zdict)
    state = _new_state()
    result = _start_deflate(state, level, method, wbits, mem_level, strategy)
    if result == _Z_MEM_ERROR:
        raise MemoryError("Can't allocate memory for compression object")
    if result == _Z_STREAM_ERROR:
        raise ValueError("Invalid initialization option")
    if result != _Z_OK:
        raise _failure(state, result, "while creating compression object")
    if dictionary is not None:
        result = _set_dictionary(_deflate_set_dictionary, state, dictionary)
        if result == _Z_STREAM_ERROR:
            raise ValueError("Invalid dictionary")
        if result != _Z_OK:
            raise ValueError("deflateSetDictionary()")
    compressor = object.__new__(_Compress)
    compressor._own(state)
    return compressor


def _started_inflate(wbits, zdict):
    """The state of a new decompressor. The library asks for the dictionary
    of a stream with a header; a raw stream needs it at the start."""
    state = _new_state()
    result = _start_inflate(state, wbits)
    if result == _Z_STREAM_ERROR:
        raise ValueError("Invalid initialization option")
    if result == _Z_MEM_ERROR:
        raise MemoryError("Can't allocate memory for decompression object")
    if result != _Z_OK:
        raise _failure(state, result, "while creating decompression object")
    if zdict is not _MISSING and wbits < 0:
        _set_inflate_dictionary(state, zdict)
    return state


def _inflate_some(state, data, start, output, limit, zdict):
    """Decompress ``data`` from ``start`` until the stream or the input ends,
    or ``limit`` bytes are there. The library's result and the new start."""
    address = _octets_address(data)
    size = len(data)
    _give_room(state, output)
    while True:
        part = _give_input(state, address + start, size - start)
        start += part
        while True:
            result = _run(_inflate, state, Z_SYNC_FLUSH)
            if result == _Z_NEED_DICT and zdict is not _MISSING:
                _set_inflate_dictionary(state, zdict)
                continue
            if result != _Z_OK and result != _Z_BUF_ERROR and result != _Z_STREAM_END:
                return result, start - _unused_input(state)
            if _unused_room(state):
                break
            if output.used == limit:
                return result, start - _unused_input(state)
            _give_room(state, output)
        if result == _Z_STREAM_END or start == size:
            return result, start - _unused_input(state)


class Decompress(_Codec):
    __slots__ = ("_dictionary", "_eof", "_unused_data", "_unconsumed_tail")

    def __init_subclass__(cls):
        _refuse_subclass("zlib.Decompress")

    def _open(self, state, zdict):
        self._own(state)
        self._dictionary = zdict
        self._eof = False
        self._unused_data = b""
        self._unconsumed_tail = b""
        return self

    @property
    def eof(self):
        return self._eof

    @property
    def unused_data(self):
        return self._unused_data

    @property
    def unconsumed_tail(self):
        return self._unconsumed_tail

    def _keep_rest(self, data, start, ended):
        """Keep input that was not used: after the end of the stream, or
        when the output reached its limit."""
        if ended:
            if start < len(data):
                self._unused_data += data[start:]
                start = len(data)
        if start < len(data) or self._unconsumed_tail:
            self._unconsumed_tail = data[start:]

    def decompress(self, data, /, max_length=0):
        """Return a bytes object containing the decompressed version of the data.

          data
            The binary data to decompress.
          max_length
            The maximum allowable length of the decompressed data.
            Unconsumed input data will be stored in
            the unconsumed_tail attribute.

        After calling this function, some of the input data may still be
        stored in internal buffers for later processing.
        Call the flush() method to clear these buffers."""
        data = _octets(data)
        limit = _size_argument(max_length)
        if limit < 0:
            raise ValueError("max_length cannot be negative")
        if limit == 0:
            limit = -1
        with self._lock:
            state = self._state
            output = _Output(limit)
            try:
                result, start = _inflate_some(state, data, 0, output, limit, self._dictionary)
                self._keep_rest(data, start, result == _Z_STREAM_END)
                if result == _Z_STREAM_END:
                    self._eof = True
                elif result != _Z_OK and result != _Z_BUF_ERROR:
                    raise _failure(state, result, "while decompressing data")
                return output.finish(_unused_room(state))
            finally:
                output.discard()

    def flush(self, length=DEF_BUF_SIZE, /):
        """Return a bytes object containing any remaining decompressed data.

          length
            the initial size of the output buffer."""
        length = _size_argument(length)
        if length <= 0:
            raise ValueError("length must be greater than zero")
        with self._lock:
            state = self._state
            if not state.end:  # freed at the end of the stream
                return b""
            data = self._unconsumed_tail
            output = _Output(-1, length)
            try:
                result = _inflate_all(state, data, output)
                self._keep_rest(data, len(data) - _unused_input(state), result == _Z_STREAM_END)
                unused = _unused_room(state)
                if result == _Z_STREAM_END:
                    self._eof = True
                    result = state.close()
                    if result != _Z_OK:
                        raise _failure(state, result, "while finishing decompression")
                elif result != _Z_OK and result != _Z_BUF_ERROR:
                    raise _failure(state, result, "while decompressing data")
                return output.finish(unused)
            finally:
                output.discard()

    def copy(self):
        """Return a copy of the decompression object."""
        with self._lock:
            state = _copy_state(_inflate_copy, _inflate_end, self._state, "decompression")
            other = object.__new__(_Decompress)._open(state, self._dictionary)
            other._eof = self._eof
            other._unused_data = self._unused_data
            other._unconsumed_tail = self._unconsumed_tail
            return other

    def __copy__(self):
        return self.copy()

    def __deepcopy__(self, memo, /):
        return self.copy()


_Decompress = Decompress
del Decompress


def decompressobj(wbits=MAX_WBITS, zdict=_MISSING):
    """Return a decompressor object.

      wbits
        The window buffer size and container format.
      zdict
        The predefined compression dictionary.  This must be the same
        dictionary as used by the compressor that produced the input data."""
    wbits = _int_argument(wbits)
    if zdict is not _MISSING:
        try:
            memoryview(zdict)
        except TypeError:
            raise TypeError("zdict argument must support the buffer protocol") from None
    return object.__new__(_Decompress)._open(_started_inflate(wbits, zdict), zdict)


class _ZlibDecompressor(_Decompressor):
    """Create a decompressor object for decompressing data incrementally.

      zdict
        The predefined compression dictionary. This is a sequence of bytes
        (such as a bytes object) containing subsequences that are expected
        to occur frequently in the data that is to be compressed. Those
        subsequences that are expected to be most common should come at the
        end of the dictionary. This must be the same dictionary as used by the
        compressor that produced the input data."""

    __slots__ = ("_dictionary",)

    def __new__(cls, wbits=MAX_WBITS, zdict=_MISSING):
        wbits = _int_argument(wbits)
        self = object.__new__(cls)
        self._own(_started_inflate(wbits, zdict))
        self._dictionary = zdict
        return self

    def __init_subclass__(cls):
        _refuse_subclass("zlib._ZlibDecompressor")

    def _run(self, data, start, limit):
        state = self._state
        output = _Output(limit)
        try:
            # CPython 3.15 reports a SystemError where the stream needs a
            # dictionary; here the one given is used, as decompressobj() does.
            result, start = _inflate_some(state, data, start, output, limit, self._dictionary)
            unused = _unused_room(state)
            if result == _Z_STREAM_END:
                self._eof = True
                result = state.close()
                if result != _Z_OK:
                    raise _failure(state, result, "while finishing decompression")
            elif result != _Z_OK and result != _Z_BUF_ERROR:
                raise _failure(state, result, "while decompressing data")
            return output.finish(unused), start, False
        finally:
            output.discard()

    def decompress(self, data, max_length=-1):
        """Decompress *data*, returning uncompressed data as bytes.

        If *max_length* is nonnegative, returns at most *max_length* bytes
        of decompressed data.  If this limit is reached and further output
        can be produced, *self.needs_input* will be set to ``False``.  In
        this case, the next call to *decompress()* may provide *data* as b''
        to obtain more of the output.

        If all of the input data was decompressed and returned (either
        because this was less than *max_length* bytes, or because
        *max_length* was negative), *self.needs_input* will be set to True.

        Attempting to decompress data after the end of stream is reached
        raises an EOFError.  Any data found after the end of the stream is
        ignored and saved in the unused_data attribute."""
        data = _octets(data)
        limit = _size_argument(max_length)
        with self._lock:
            if self._eof:
                raise EOFError("End of stream already reached")
            return self._feed(data, limit)


def _checksum(function, data, value):
    result = _stack_alloc(8)
    address = _octets_address(data)
    left = len(data)
    while True:
        part = left if left < _CHECKSUM_PART else _CHECKSUM_PART
        _call_c_abi(_int_to_ptr(function), "i64", ("i64", "ptr", "i32"), (value, _int_to_ptr(address), part), result)
        value = _load_i64(result, 0) & _UINT_MAX
        address += part
        left -= part
        if not left:
            return value


def _combine(function, first, second, size):
    result = _stack_alloc(8)
    _call_c_abi(_int_to_ptr(function), "i64", ("i64", "i64", "i64"), (first, second, size), result)
    return _load_i64(result, 0) & _UINT_MAX


def _second_length(size, function):
    if not isinstance(size, int):
        raise TypeError(function + "() argument 3 must be int, not "
                        + ("None" if size is None else type(size).__name__))
    size = _size_argument(size)
    if size < 0:
        raise ValueError("len2 must be non-negative")
    return size


def adler32(data, value=1, /):
    """Compute an Adler-32 checksum of data.

      value
        Starting value of the checksum.

    The returned checksum is an integer."""
    data = _octets(data)
    value = _bits_argument(value)
    if _adler32:
        return _checksum(_adler32, data, value)
    low = value & 0xFFFF
    high = value >> 16
    for start in range(0, len(data), 5552):
        for octet in data[start:start + 5552]:
            low += octet
            high += low
        low %= 65521
        high %= 65521
    return high << 16 | low


def crc32(data, value=0, /):
    """Compute a CRC-32 checksum of data.

      value
        Starting value of the checksum.

    The returned checksum is an integer."""
    data = _octets(data)
    value = _bits_argument(value)
    if _crc32:
        return _checksum(_crc32, data, value)
    import binascii
    return binascii.crc32(data, value)


def adler32_combine(adler1, adler2, len2, /):
    """Combine two Adler-32 checksums into one.

      adler1
        Adler-32 checksum for sequence A
      adler2
        Adler-32 checksum for sequence B
      len2
        Length of sequence B

    Given the Adler-32 checksum 'adler1' of a sequence A and the
    Adler-32 checksum 'adler2' of a sequence B of length 'len2',
    return the Adler-32 checksum of A and B concatenated."""
    adler1 = _bits_argument(adler1)
    adler2 = _bits_argument(adler2)
    size = _second_length(len2, "adler32_combine")
    _new_state()
    return _combine(_adler32_combine, adler1, adler2, size)


def crc32_combine(crc1, crc2, len2, /):
    """Combine two CRC-32 checksums into one.

      crc1
        CRC-32 checksum for sequence A
      crc2
        CRC-32 checksum for sequence B
      len2
        Length of sequence B

    Given the CRC-32 checksum 'crc1' of a sequence A and the
    CRC-32 checksum 'crc2' of a sequence B of length 'len2',
    return the CRC-32 checksum of A and B concatenated."""
    crc1 = _bits_argument(crc1)
    crc2 = _bits_argument(crc2)
    size = _second_length(len2, "crc32_combine")
    _new_state()
    return _combine(_crc32_combine, crc1, crc2, size)


def __getattr__(name):
    if name == "__version__":
        from _pcc_warn import warn
        warn(DeprecationWarning, "'__version__' is deprecated and slated for removal in Python 3.20")
        return "1.0"
    raise AttributeError(f"module 'zlib' has no attribute {name!r}")
