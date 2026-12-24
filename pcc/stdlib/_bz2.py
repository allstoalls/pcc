# A port of CPython's Modules/_bz2module.c over the system's libbz2.

from _clibrary import (
    int_argument as _int_argument, library_function as _library_function, octets as _octets,
    octets_address as _octets_address, open_library as _open_library, signed as _signed,
    size_argument as _size_argument,
)
from _compression_library import (
    Codec as _Codec, Decompressor as _Decompressor, Output as _Output, State as _State,
    refuse_subclass as _refuse_subclass,
)
from pcc.unsafe import (
    call_c_abi as _call_c_abi, call_i32_ptr1 as _call_i32_ptr1, call_i32_ptr_i32 as _call_i32_ptr_i32,
    int_to_ptr as _int_to_ptr, load_i32 as _load_i32, stack_alloc as _stack_alloc,
    store_i32 as _store_i32, store_ptr as _store_ptr,
)

_BZ_RUN = 0
_BZ_FINISH = 2
_BZ_STREAM_END = 4

# The bz_stream of 64-bit Unix systems.
_NEXT_IN = 0
_AVAIL_IN = 8
_NEXT_OUT = 24
_AVAIL_OUT = 32
_BZ_STREAM_SIZE = 80

_UINT_MAX = 0xFFFFFFFF

_library = _open_library(
    (b"/usr/lib/libbz2.1.0.dylib\0", b"/usr/lib/libbz2.dylib\0"),
    (b"libbz2.so.1.0\0", b"libbz2.so.1\0"))
if not _library:
    raise ImportError("the bzip2 library is not available", name="_bz2")
_compress_init = _library_function(_library, b"BZ2_bzCompressInit\0")
_compress = _library_function(_library, b"BZ2_bzCompress\0")
_compress_end = _library_function(_library, b"BZ2_bzCompressEnd\0")
_decompress_init = _library_function(_library, b"BZ2_bzDecompressInit\0")
_decompress = _library_function(_library, b"BZ2_bzDecompress\0")
_decompress_end = _library_function(_library, b"BZ2_bzDecompressEnd\0")


def _check(result):
    """Raise the exception of a negative result."""
    if result >= 0:
        return
    if result == -9:  # BZ_CONFIG_ERROR
        raise SystemError("libbzip2 was not compiled correctly")
    if result == -2:  # BZ_PARAM_ERROR
        raise ValueError("Internal error - invalid parameters passed to libbzip2")
    if result == -3:  # BZ_MEM_ERROR
        raise MemoryError()
    if result == -4 or result == -5:  # BZ_DATA_ERROR, BZ_DATA_ERROR_MAGIC
        raise OSError("Invalid data stream")
    if result == -6:  # BZ_IO_ERROR
        raise OSError("Unknown I/O error")
    if result == -7:  # BZ_UNEXPECTED_EOF
        raise EOFError("Compressed file ended before the logical end-of-stream was detected")
    if result == -1:  # BZ_SEQUENCE_ERROR
        raise RuntimeError("Internal error - Invalid sequence of commands sent to libbzip2")
    raise OSError("Unrecognized error from libbzip2: " + str(result))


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


class BZ2Compressor(_Codec):
    """Create a compressor object for compressing data incrementally.

      compresslevel
        Compression level, as a number between 1 and 9.

    For one-shot compression, use the compress() function instead."""

    __slots__ = ("_flushed",)

    def __new__(cls, compresslevel=9, /):
        level = _int_argument(compresslevel)
        if not 1 <= level <= 9:
            raise ValueError("compresslevel must be between 1 and 9")
        state = _State(_BZ_STREAM_SIZE)
        result = _stack_alloc(8)
        _call_c_abi(_int_to_ptr(_compress_init), "i32", ("ptr", "i32", "i32", "i32"),
                    (_int_to_ptr(state.address), level, 0, 0), result)
        _check(_signed(_load_i32(result, 0)))
        state.end = _compress_end
        self = object.__new__(cls)
        self._own(state)
        self._flushed = False
        return self

    def __init_subclass__(cls):
        _refuse_subclass("_bz2.BZ2Compressor")

    def _run(self, data, action):
        state = self._state
        address = _octets_address(data)
        left = len(data)
        output = _Output(-1)
        try:
            _give_room(state, output)
            _store_i32(_int_to_ptr(state.address), _AVAIL_IN, 0)
            while True:
                if left and not _unused_input(state):
                    part = _give_input(state, address, left)
                    address += part
                    left -= part
                if action == _BZ_RUN and not _unused_input(state):
                    break
                if not _unused_room(state):
                    _give_room(state, output)
                result = _signed(_call_i32_ptr_i32(_int_to_ptr(_compress), _int_to_ptr(state.address), action))
                _check(result)
                if action == _BZ_FINISH and result == _BZ_STREAM_END:
                    break
            return output.finish(_unused_room(state))
        finally:
            output.discard()

    def compress(self, data, /):
        """Provide data to the compressor object.

        Returns a chunk of compressed data if possible, or b'' otherwise.

        When you have finished providing data to the compressor, call the
        flush() method to finish the compression process."""
        data = _octets(data)
        with self._lock:
            if self._flushed:
                raise ValueError("Compressor has been flushed")
            return self._run(data, _BZ_RUN)

    def flush(self):
        """Finish the compression process.

        Returns the compressed data left in internal buffers.

        The compressor object may not be used after this method is called."""
        with self._lock:
            if self._flushed:
                raise ValueError("Repeated call to flush()")
            self._flushed = True
            return self._run(b"", _BZ_FINISH)


class BZ2Decompressor(_Decompressor):
    """Create a decompressor object for decompressing data incrementally.

    For one-shot decompression, use the decompress() function instead."""

    __slots__ = ("_failed",)

    def __new__(cls):
        state = _State(_BZ_STREAM_SIZE)
        result = _stack_alloc(8)
        _call_c_abi(_int_to_ptr(_decompress_init), "i32", ("ptr", "i32", "i32"),
                    (_int_to_ptr(state.address), 0, 0), result)
        _check(_signed(_load_i32(result, 0)))
        state.end = _decompress_end
        self = object.__new__(cls)
        self._own(state)
        self._failed = False
        return self

    def __init_subclass__(cls):
        _refuse_subclass("_bz2.BZ2Decompressor")

    def _run(self, data, start, limit):
        state = self._state
        address = _octets_address(data)
        size = len(data)
        output = _Output(limit)
        try:
            _give_room(state, output)
            while True:
                start += _give_input(state, address + start, size - start)
                result = _signed(_call_i32_ptr1(_int_to_ptr(_decompress), _int_to_ptr(state.address)))
                start -= _unused_input(state)
                if result < 0:
                    self._failed = True
                    self._needs_input = False
                    _check(result)
                if result == _BZ_STREAM_END:
                    self._eof = True
                    break
                if start == size:
                    break
                if not _unused_room(state):
                    if output.used == limit:
                        break
                    _give_room(state, output)
            return output.finish(_unused_room(state)), start, False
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
            if self._failed:
                # libbz2 can write out of bounds after an error.
                raise ValueError("Decompressor is unusable after a previous error")
            return self._feed(data, limit)
