"""What ``zlib``, ``_bz2``, ``_lzma`` and ``_zstd`` have in common: the codec
libraries of the system, the arguments of C functions, and output that grows
in the block sizes of CPython's pycore_blocks_output_buffer.h. Private to pcc.
"""
from __future__ import annotations

from _pcc_warn import error_pending, warn
from _thread import allocate_lock
from pcc.extern import c_int, c_int64, c_obj, c_rawptr, c_void, extern
from pcc.unsafe import (
    call_i32_ptr1, calloc, dynamic_library_open, dynamic_library_symbol, free, int_to_ptr, load_i32,
    load_i64, load_ptr, malloc, ptr_is_null, ptr_to_int, realloc, stack_alloc, store_i32, strlen,
)

_new_bytes = extern("py_bytes_new", (c_rawptr, c_int64), c_obj)
_bytes_data = extern("py_bytes_data_ptr", (c_obj,), c_rawptr)
_get_buffer = extern("PyObject_GetBuffer", (c_obj, c_rawptr, c_int), c_int)
_release_buffer = extern("PyBuffer_Release", (c_rawptr,), c_void)
_index_value = extern("py_obj_index", (c_obj,), c_obj)
_int_to_i64 = extern("py_int_to_i64", (c_obj, c_rawptr), c_int64)

UINT_MAX = 0xFFFFFFFF
_KB = 1024
_MB = 1024 * 1024
_BLOCK_SIZES = (
    32 * _KB, 64 * _KB, 256 * _KB, _MB, 4 * _MB, 8 * _MB, 16 * _MB, 16 * _MB,
    32 * _MB, 32 * _MB, 32 * _MB, 32 * _MB, 64 * _MB, 64 * _MB, 128 * _MB, 128 * _MB,
    256 * _MB)


def open_library(darwin, linux):
    """The first library of the running system's list that opens, or 0.
    Names are bytes that end with a null character."""
    for name in darwin:
        handle = dynamic_library_open(_bytes_data(name), "darwin")
        if not ptr_is_null(handle):
            return ptr_to_int(handle)
    for name in linux:
        handle = dynamic_library_open(_bytes_data(name), "linux")
        if not ptr_is_null(handle):
            return ptr_to_int(handle)
    return 0


def library_function(library, name):
    """The address of a library's function, or 0."""
    if not library:
        return 0
    return ptr_to_int(dynamic_library_symbol(int_to_ptr(library), _bytes_data(name)))


def c_text(address):
    """The text of a C string, or None."""
    if not address:
        return None
    text = int_to_ptr(address)
    return _new_bytes(text, strlen(text)).decode("utf-8", "replace")


def signed(result):
    """A C int result as a signed number."""
    result &= UINT_MAX
    return result - 0x100000000 if result & 0x80000000 else result


def octets(data):
    """The bytes of a bytes-like object."""
    if type(data) is bytes:
        return data
    view = stack_alloc(80)  # one Py_buffer
    _get_buffer(data, view, 0)
    if error_pending():
        raise
    try:
        return _new_bytes(load_ptr(view, 0), load_i64(view, 16))
    finally:
        _release_buffer(view)


def octets_address(data):
    """The address of a bytes object's data. The caller keeps the object."""
    return ptr_to_int(_bytes_data(data))


def index_argument(value):
    result = _index_value(value)
    if error_pending():
        raise
    return result


def _machine_integer(value, name):
    overflow = stack_alloc(4)
    store_i32(overflow, 0, 0)
    number = _int_to_i64(index_argument(value), overflow)
    if load_i32(overflow, 0):
        raise OverflowError("Python int too large to convert to C " + name)
    return number


def int_argument(value):
    number = _machine_integer(value, "int")
    if number < -2147483648 or number > 2147483647:
        raise OverflowError("Python int too large to convert to C int")
    return number


def size_argument(value):
    return _machine_integer(value, "ssize_t")


def bits_argument(value):
    """The low 32 bits of an integer, for a C unsigned int."""
    number = index_argument(value)
    if number > UINT_MAX or number < -0x80000000:
        warn(DeprecationWarning, "integer value out of range")
    return number & UINT_MAX


class State:
    """Zeroed memory for a library's stream. ``end`` is the library's
    function that frees what the stream refers to, once there is any."""

    __slots__ = ("address", "end")

    def __init__(self, size):
        self.end = 0
        self.address = 0
        self.address = ptr_to_int(calloc(1, size))
        if not self.address:
            raise MemoryError()

    def close(self):
        """Free what the stream refers to; the result of ``end``."""
        end = self.end
        if not end:
            return 0
        self.end = 0
        return signed(call_i32_ptr1(int_to_ptr(end), int_to_ptr(self.address)))

    def __del__(self):
        self.close()
        address = self.address
        self.address = 0
        free(int_to_ptr(address))


class Output:
    """The bytes that a codec writes. ``grow`` makes room at ``position`` when
    the last room is full; the total stays within ``limit``, unless that is
    negative. ``discard`` may follow ``finish``."""

    __slots__ = ("position", "used", "_memory", "_allocated", "_limit", "_blocks")

    def __init__(self, limit, first=-1):
        size = first
        if first < 0:
            size = _BLOCK_SIZES[0]
            if 0 <= limit < size:
                size = limit
        self.position = 0
        self.used = 0
        self._allocated = 0
        self._limit = limit
        self._blocks = 1
        self._memory = ptr_to_int(malloc(size if size else 1))
        if not self._memory:
            raise MemoryError()
        self._allocated = size

    def grow(self):
        """The size of the new room, which fits a C unsigned int."""
        room = self._allocated - self.used
        if not room and self.used:
            room = _BLOCK_SIZES[self._blocks if self._blocks < len(_BLOCK_SIZES) else -1]
            if self._limit >= 0 and room > self._limit - self._allocated:
                room = self._limit - self._allocated
            memory = realloc(int_to_ptr(self._memory), self._allocated + room)
            if ptr_is_null(memory):
                raise MemoryError("Unable to allocate output buffer.")
            self._memory = ptr_to_int(memory)
            self._allocated += room
            self._blocks += 1
        if room > UINT_MAX:
            room = UINT_MAX
        self.position = self._memory + self.used
        self.used += room
        return room

    def finish(self, unused):
        """The output without the unused end of the last room."""
        return _new_bytes(int_to_ptr(self._memory), self.used - unused)

    def discard(self):
        memory = self._memory
        self._memory = 0
        free(int_to_ptr(memory))


def refuse_subclass(name):
    raise TypeError("type '" + name + "' is not an acceptable base type")


class Codec:
    """An object over a library's stream that one thread uses at a time."""

    __slots__ = ("_state", "_lock")

    def __new__(cls, *args, **kwargs):
        raise TypeError("cannot create '" + cls.__module__ + "." + cls.__qualname__ + "' instances")

    def _own(self, state):
        self._state = state
        self._lock = allocate_lock()

    def __reduce_ex__(self, protocol, /):
        cls = type(self)
        raise TypeError("cannot pickle '" + cls.__module__ + "." + cls.__qualname__ + "' object")


class Decompressor(Codec):
    """The part of ``decompress`` that every decompressor has: input that the
    library did not use yet waits for the next call."""

    __slots__ = ("_waiting", "_start", "_eof", "_needs_input", "_unused_data")

    def _own(self, state):
        Codec._own(self, state)
        self._waiting = b""
        self._start = 0
        self._eof = False
        self._needs_input = True
        self._unused_data = b""

    @property
    def eof(self):
        """True if the end-of-stream marker has been reached."""
        return self._eof

    @property
    def needs_input(self):
        """True if more input is needed before more decompressed data can be produced."""
        return self._needs_input

    @property
    def unused_data(self):
        """Data found after the end of the compressed stream."""
        return self._unused_data

    def _feed(self, data, limit):
        """Run the library on the waiting input and ``data``."""
        start = self._start
        if start < len(self._waiting):
            if data:
                data = self._waiting[start:] + data
                start = 0
            else:
                data = self._waiting
        else:
            start = 0
        # After an error the input that waited is gone.
        self._waiting = b""
        self._start = 0
        result, start, full = self._run(data, start, limit)
        if self._eof:
            self._needs_input = False
            if start < len(data):
                self._unused_data = data[start:]
        elif start == len(data):
            self._needs_input = not full
        else:
            self._needs_input = False
            self._waiting = data
            self._start = start
        return result
