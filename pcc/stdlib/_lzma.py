# A port of CPython's Modules/_lzmamodule.c over the system's liblzma.

from _clibrary import (
    index_argument as _index_argument, int_argument as _int_argument,
    library_function as _library_function, octets as _octets, octets_address as _octets_address,
    open_library as _open_library, size_argument as _size_argument,
)
from _compression_library import (
    Codec as _Codec, Decompressor as _Decompressor, Output as _Output, State as _State,
    refuse_subclass as _refuse_subclass,
)
from pcc.unsafe import (
    call_c_abi as _call_c_abi, call_i32_ptr1 as _call_i32_ptr1, call_i32_ptr_i32 as _call_i32_ptr_i32,
    call_void_ptr1 as _call_void_ptr1, free as _own_free, int_to_ptr as _int_to_ptr, load_i32 as _load_i32,
    load_i64 as _load_i64, load_ptr as _load_ptr, ptr_is_null as _ptr_is_null, ptr_to_int as _ptr_to_int,
    stack_alloc as _stack_alloc, store_i32 as _store_i32, store_i64 as _store_i64,
    store_ptr as _store_ptr,
)

# CPython has these functions in C.
__pcc_builtin_functions__ = True

FORMAT_AUTO = 0
FORMAT_XZ = 1
FORMAT_ALONE = 2
FORMAT_RAW = 3
CHECK_NONE = 0
CHECK_CRC32 = 1
CHECK_CRC64 = 4
CHECK_SHA256 = 10
CHECK_ID_MAX = 15
CHECK_UNKNOWN = 16
FILTER_LZMA1 = 0x4000000000000001
FILTER_LZMA2 = 0x21
FILTER_DELTA = 3
FILTER_X86 = 4
FILTER_POWERPC = 5
FILTER_IA64 = 6
FILTER_ARM = 7
FILTER_ARMTHUMB = 8
FILTER_SPARC = 9
MF_HC3 = 3
MF_HC4 = 4
MF_BT2 = 18
MF_BT3 = 19
MF_BT4 = 20
MODE_FAST = 1
MODE_NORMAL = 2
PRESET_DEFAULT = 6
PRESET_EXTREME = 1 << 31

_LZMA_OK = 0
_LZMA_STREAM_END = 1
_LZMA_NO_CHECK = 2
_LZMA_GET_CHECK = 4
_LZMA_BUF_ERROR = 10
_LZMA_PROG_ERROR = 11
_LZMA_RUN = 0
_LZMA_FINISH = 3
_LZMA_TELL_NO_CHECK = 1
_LZMA_TELL_ANY_CHECK = 4
_LZMA_FILTERS_MAX = 4

# The lzma_stream of 64-bit systems.
_NEXT_IN = 0
_AVAIL_IN = 8
_NEXT_OUT = 24
_AVAIL_OUT = 32
_LZMA_STREAM_SIZE = 136
# An lzma_filter is an ID and the address of its options.
_FILTER_SIZE = 16
# Members of lzma_options_lzma, which has 112 bytes, and lzma_options_delta.
_LZMA_OPTIONS = {
    "dict_size": 0, "lc": 20, "lp": 24, "pb": 28, "mode": 32, "nice_len": 36, "mf": 40, "depth": 44,
}
_DELTA_DISTANCE = 4
_OPTIONS_SIZE = 112

_library = _open_library(
    (b"/usr/lib/liblzma.5.dylib\0", b"/opt/homebrew/lib/liblzma.5.dylib\0", b"/usr/local/lib/liblzma.5.dylib\0"),
    (b"liblzma.so.5\0",))
if not _library:
    raise ImportError("the lzma library is not available", name="_lzma")
_easy_encoder = _library_function(_library, b"lzma_easy_encoder\0")
_stream_encoder = _library_function(_library, b"lzma_stream_encoder\0")
_alone_encoder = _library_function(_library, b"lzma_alone_encoder\0")
_raw_encoder = _library_function(_library, b"lzma_raw_encoder\0")
_auto_decoder = _library_function(_library, b"lzma_auto_decoder\0")
_stream_decoder = _library_function(_library, b"lzma_stream_decoder\0")
_alone_decoder = _library_function(_library, b"lzma_alone_decoder\0")
_raw_decoder = _library_function(_library, b"lzma_raw_decoder\0")
_code = _library_function(_library, b"lzma_code\0")
_end = _library_function(_library, b"lzma_end\0")
_get_check = _library_function(_library, b"lzma_get_check\0")
_check_is_supported = _library_function(_library, b"lzma_check_is_supported\0")
_lzma_preset = _library_function(_library, b"lzma_lzma_preset\0")
_properties_size = _library_function(_library, b"lzma_properties_size\0")
_properties_encode = _library_function(_library, b"lzma_properties_encode\0")
_properties_decode = _library_function(_library, b"lzma_properties_decode\0")
# What lzma_properties_decode() allocates is for the free of liblzma's C library:
# the system's on macOS. In a static Linux program that is the program's own,
# which a search from liblzma does not find.
_free = _library_function(_library, b"free\0")

_ERRORS = {
    3: "Unsupported integrity check",
    6: "Memory usage limit exceeded",
    7: "Input format not supported by decoder",
    8: "Invalid or unsupported options",
    9: "Corrupt input data",
    10: "Insufficient buffer space",
    11: "Internal error",
}


class LZMAError(Exception):
    """Call to liblzma failed."""


def _check(result):
    """Raise the exception of a result that is an error."""
    if result in (_LZMA_OK, _LZMA_STREAM_END, _LZMA_NO_CHECK, _LZMA_GET_CHECK):
        return
    if result == 5:  # LZMA_MEM_ERROR
        raise MemoryError()
    raise LZMAError(_ERRORS.get(result) or "Unrecognized error from liblzma: " + str(result))


def _unsigned(value, bits, name):
    number = _index_argument(value)
    if number < 0:
        raise ValueError("Cannot convert negative int")
    if number >> bits:
        raise OverflowError("Python int too large for C " + name)
    return number


def _word(number):
    """An unsigned 64-bit number as the signed one with the same bits."""
    return number - (1 << 64) if number >> 63 else number


def _set_options(options, members, spec, kind):
    """Store the entries of a filter specifier, except its ID and preset."""
    if not isinstance(spec, dict):
        raise ValueError("Invalid filter specifier for " + kind + " filter")
    for name, value in spec.items():
        if name == "id" or name == "preset" and kind == "LZMA":
            continue
        offset = members.get(name) if isinstance(name, str) else None
        if offset is not None:
            try:
                _store_i32(_int_to_ptr(options.address), offset, _unsigned(value, 32, "uint32_t"))
                continue
            except Exception:
                pass
        raise ValueError("Invalid filter specifier for " + kind + " filter")


def _preset_options(preset):
    """The options of LZMA1 and LZMA2 for a preset."""
    options = _State(_OPTIONS_SIZE)
    if _call_i32_ptr_i32(_int_to_ptr(_lzma_preset), _int_to_ptr(options.address), preset) & 0xFF:
        raise LZMAError("Invalid compression preset: " + str(preset))
    return options


class _Filters:
    """A chain of lzma_filter and the options that it refers to."""

    __slots__ = ("chain", "ids", "_options")

    def __init__(self):
        self.chain = _State(_FILTER_SIZE * (_LZMA_FILTERS_MAX + 1))
        self.ids = []
        self._options = []
        _store_i64(_int_to_ptr(self.chain.address), 0, -1)

    def add(self, spec):
        if not hasattr(type(spec), "__getitem__"):
            raise TypeError("Filter specifier must be a dict or dict-like object")
        try:
            number = spec["id"]
        except KeyError:
            raise ValueError('Filter specifier must have an "id" entry') from None
        number = _unsigned(number, 64, "lzma_vli")
        if number == FILTER_LZMA1 or number == FILTER_LZMA2:
            try:
                preset = _unsigned(spec["preset"], 32, "uint32_t")
            except KeyError:
                preset = PRESET_DEFAULT
            options = _preset_options(preset)
            _set_options(options, _LZMA_OPTIONS, spec, "LZMA")
        elif number == FILTER_DELTA:
            options = _State(_OPTIONS_SIZE)
            _store_i32(_int_to_ptr(options.address), _DELTA_DISTANCE, 1)
            _set_options(options, {"dist": _DELTA_DISTANCE}, spec, "delta")
        elif FILTER_X86 <= number <= FILTER_SPARC:
            options = _State(_OPTIONS_SIZE)
            _set_options(options, {"start_offset": 0}, spec, "BCJ")
        else:
            raise ValueError("Invalid filter ID: " + str(number))
        chain = _int_to_ptr(self.chain.address)
        offset = _FILTER_SIZE * len(self.ids)
        _store_i64(chain, offset, number)
        _store_ptr(chain, offset + 8, _int_to_ptr(options.address))
        _store_i64(chain, offset + _FILTER_SIZE, -1)  # LZMA_VLI_UNKNOWN ends the chain
        self.ids.append(number)
        self._options.append(options)


def _filter_chain(specs):
    if isinstance(specs, dict):
        raise TypeError(type(specs).__name__ + " is not a sequence")
    count = len(specs)
    if count > _LZMA_FILTERS_MAX:
        raise ValueError("Too many filters - liblzma supports a maximum of " + str(_LZMA_FILTERS_MAX))
    filters = _Filters()
    for index in range(count):
        filters.add(specs[index])
    return filters


def _new_stream():
    # A call that starts a coder can fail and leave memory for lzma_end().
    state = _State(_LZMA_STREAM_SIZE)
    state.end = _end
    return state


def _start(function, state, options, check=0):
    """Call a function that starts a coder with an address and perhaps a check."""
    result = _stack_alloc(8)
    _call_c_abi(_int_to_ptr(function), "i32", ("ptr", "ptr", "i32"),
                (_int_to_ptr(state.address), _int_to_ptr(options), check), result)
    _check(_load_i32(result, 0))


def _start_decoder(function, state, limit, flags):
    result = _stack_alloc(8)
    _call_c_abi(_int_to_ptr(function), "i32", ("ptr", "i64", "i32"),
                (_int_to_ptr(state.address), limit, flags), result)
    _check(_load_i32(result, 0))


def _give_room(state, output):
    room = output.grow()
    stream = _int_to_ptr(state.address)
    _store_ptr(stream, _NEXT_OUT, _int_to_ptr(output.position))
    _store_i64(stream, _AVAIL_OUT, room)


def _unused_input(state):
    return _load_i64(_int_to_ptr(state.address), _AVAIL_IN)


def _unused_room(state):
    return _load_i64(_int_to_ptr(state.address), _AVAIL_OUT)


def _format_integer(value):
    """An argument of the "i" format."""
    number = _index_argument(value)
    if number >> 63 not in (0, -1):
        raise OverflowError("Python int too large to convert to C long")
    if number > 2147483647:
        raise OverflowError("signed integer is greater than maximum")
    if number < -2147483648:
        raise OverflowError("signed integer is less than minimum")
    return number


class LZMACompressor(_Codec):
    """LZMACompressor(format=FORMAT_XZ, check=-1, preset=None, filters=None)

    Create a compressor object for compressing data incrementally.

    format specifies the container format to use for the output. This can
    be FORMAT_XZ (default), FORMAT_ALONE, or FORMAT_RAW.

    check specifies the integrity check to use. For FORMAT_XZ, the default
    is CHECK_CRC64. FORMAT_ALONE and FORMAT_RAW do not support integrity
    checks; for these formats, check must be omitted, or be CHECK_NONE.

    The settings used by the compressor can be specified either as a
    preset compression level (with the 'preset' argument), or in detail
    as a custom filter chain (with the 'filters' argument). For FORMAT_XZ
    and FORMAT_ALONE, the default is to use the PRESET_DEFAULT preset
    level. For FORMAT_RAW, the caller must always specify a filter chain;
    the raw compressor does not support preset compression levels.

    preset (if provided) should be an integer in the range 0-9, optionally
    OR-ed with the constant PRESET_EXTREME.

    filters (if provided) should be a sequence of dicts. Each dict should
    have an entry for "id" indicating the ID of the filter, plus
    additional entries for options to the filter.

    For one-shot compression, use the compress() function instead.
    """

    __slots__ = ("_flushed",)

    def __new__(cls, format=FORMAT_XZ, check=-1, preset=None, filters=None):
        kind = _format_integer(format)
        check = _format_integer(check)
        if kind != FORMAT_XZ and check != -1 and check != CHECK_NONE:
            raise ValueError("Integrity checks are only supported by FORMAT_XZ")
        if preset is not None and filters is not None:
            raise ValueError("Cannot specify both preset and filter chain")
        level = PRESET_DEFAULT if preset is None else _unsigned(preset, 32, "uint32_t")
        state = _new_stream()
        if kind == FORMAT_XZ:
            if check == -1:
                check = CHECK_CRC64
            if filters is None:
                result = _stack_alloc(8)
                _call_c_abi(_int_to_ptr(_easy_encoder), "i32", ("ptr", "i32", "i32"),
                            (_int_to_ptr(state.address), level, check), result)
                _check(_load_i32(result, 0))
            else:
                chain = _filter_chain(filters)
                _start(_stream_encoder, state, chain.chain.address, check)
        elif kind == FORMAT_ALONE:
            if filters is None:
                options = _preset_options(level)
                _start(_alone_encoder, state, options.address)
            else:
                chain = _filter_chain(filters)
                if chain.ids != [FILTER_LZMA1]:
                    raise ValueError("Invalid filter chain for FORMAT_ALONE - must be a single LZMA1 filter")
                _start(_alone_encoder, state, _load_i64(_int_to_ptr(chain.chain.address), 8))
        elif kind == FORMAT_RAW:
            if filters is None:
                raise ValueError("Must specify filters for FORMAT_RAW")
            chain = _filter_chain(filters)
            _start(_raw_encoder, state, chain.chain.address)
        else:
            raise ValueError("Invalid container format: " + str(kind))
        self = object.__new__(cls)
        self._own(state)
        self._flushed = False
        return self

    def __init_subclass__(cls):
        _refuse_subclass("_lzma.LZMACompressor")

    def _run(self, data, action):
        state = self._state
        stream = _int_to_ptr(state.address)
        _store_ptr(stream, _NEXT_IN, _int_to_ptr(_octets_address(data)))
        _store_i64(stream, _AVAIL_IN, len(data))
        output = _Output(-1)
        try:
            _give_room(state, output)
            while True:
                result = _call_i32_ptr_i32(_int_to_ptr(_code), _int_to_ptr(state.address), action)
                if result == _LZMA_BUF_ERROR and not data and _unused_room(state):
                    result = _LZMA_OK  # no error without input
                _check(result)
                if action == _LZMA_RUN and not _unused_input(state):
                    break
                if action == _LZMA_FINISH and result == _LZMA_STREAM_END:
                    break
                if not _unused_room(state):
                    _give_room(state, output)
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
            return self._run(data, _LZMA_RUN)

    def flush(self):
        """Finish the compression process.

        Returns the compressed data left in internal buffers.

        The compressor object may not be used after this method is called."""
        with self._lock:
            if self._flushed:
                raise ValueError("Repeated call to flush()")
            self._flushed = True
            return self._run(b"", _LZMA_FINISH)


class LZMADecompressor(_Decompressor):
    """Create a decompressor object for decompressing data incrementally.

      format
        Specifies the container format of the input stream.  If this is
        FORMAT_AUTO (the default), the decompressor will automatically detect
        whether the input is FORMAT_XZ or FORMAT_ALONE.  Streams created with
        FORMAT_RAW cannot be autodetected.
      memlimit
        Limit the amount of memory used by the decompressor.  This will cause
        decompression to fail if the input cannot be decompressed within the
        given limit.
      filters
        A custom filter chain.  This argument is required for FORMAT_RAW, and
        not accepted with any other format.  When provided, this should be a
        sequence of dicts, each indicating the ID and options for a single
        filter.

    For one-shot decompression, use the decompress() function instead."""

    __slots__ = ("_check_id",)

    def __new__(cls, format=FORMAT_AUTO, memlimit=None, filters=None):
        kind = _int_argument(format)
        limit = -1
        if memlimit is not None:
            if kind == FORMAT_RAW:
                raise ValueError("Cannot specify memory limit with FORMAT_RAW")
            limit = _word(_unsigned(memlimit, 64, "uint64_t"))
        if kind == FORMAT_RAW and filters is None:
            raise ValueError("Must specify filters for FORMAT_RAW")
        if kind != FORMAT_RAW and filters is not None:
            raise ValueError("Cannot specify filters except with FORMAT_RAW")
        state = _new_stream()
        check = CHECK_UNKNOWN
        flags = _LZMA_TELL_ANY_CHECK | _LZMA_TELL_NO_CHECK
        if kind == FORMAT_AUTO:
            _start_decoder(_auto_decoder, state, limit, flags)
        elif kind == FORMAT_XZ:
            _start_decoder(_stream_decoder, state, limit, flags)
        elif kind == FORMAT_ALONE:
            check = CHECK_NONE
            _start_decoder(_alone_decoder, state, limit, 0)
        elif kind == FORMAT_RAW:
            check = CHECK_NONE
            chain = _filter_chain(filters)
            _start(_raw_decoder, state, chain.chain.address)
        else:
            raise ValueError("Invalid container format: " + str(kind))
        self = object.__new__(cls)
        self._own(state)
        self._check_id = check
        return self

    def __init_subclass__(cls):
        _refuse_subclass("_lzma.LZMADecompressor")

    @property
    def check(self):
        """ID of the integrity check used by the input stream."""
        return self._check_id

    def _run(self, data, start, limit):
        state = self._state
        stream = _int_to_ptr(state.address)
        size = len(data)
        _store_ptr(stream, _NEXT_IN, _int_to_ptr(_octets_address(data) + start))
        _store_i64(stream, _AVAIL_IN, size - start)
        output = _Output(limit)
        try:
            _give_room(state, output)
            while True:
                result = _call_i32_ptr_i32(_int_to_ptr(_code), _int_to_ptr(state.address), _LZMA_RUN)
                if result == _LZMA_BUF_ERROR and not _unused_input(state) and _unused_room(state):
                    result = _LZMA_OK  # no error without input
                _check(result)
                if result == _LZMA_GET_CHECK or result == _LZMA_NO_CHECK:
                    self._check_id = _call_i32_ptr1(_int_to_ptr(_get_check), _int_to_ptr(state.address))
                if result == _LZMA_STREAM_END:
                    self._eof = True
                    break
                if not _unused_room(state):
                    # The library may hold more output without more input.
                    if output.used == limit:
                        break
                    _give_room(state, output)
                elif not _unused_input(state):
                    break
            unused = _unused_room(state)
            return output.finish(unused), size - _unused_input(state), not unused
        finally:
            output.discard()

    def decompress(self, data, max_length=-1):
        """Decompress *data*, returning uncompressed data as bytes.

        If *max_length* is nonnegative, returns at most *max_length* bytes
        of decompressed data. If this limit is reached and further output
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
                raise EOFError("Already at end of stream")
            return self._feed(data, limit)


def is_check_supported(check_id, /):
    """Test whether the given integrity check is supported.

    Always returns True for CHECK_NONE and CHECK_CRC32."""
    result = _stack_alloc(8)
    _call_c_abi(_int_to_ptr(_check_is_supported), "i32", ("i32",), (_int_argument(check_id),), result)
    return _load_i32(result, 0) & 0xFF != 0


def _encode_filter_properties(filter, /):
    """Return a bytes object encoding the options (properties) of the filter specified by *filter* (a dict).

    The result does not include the filter ID itself, only the options."""
    chain = _Filters()
    chain.add(filter)
    result = _stack_alloc(8)
    size = _stack_alloc(8)
    address = _int_to_ptr(chain.chain.address)
    _call_c_abi(_int_to_ptr(_properties_size), "i32", ("ptr", "ptr"), (size, address), result)
    _check(_load_i32(result, 0))
    count = _load_i32(size, 0)
    output = _Output(-1, count)
    try:
        room = output.grow()
        _call_c_abi(_int_to_ptr(_properties_encode), "i32", ("ptr", "ptr"),
                    (address, _int_to_ptr(output.position)), result)
        _check(_load_i32(result, 0))
        return output.finish(room - count)
    finally:
        output.discard()


def _decode_filter_properties(filter_id, encoded_props, /):
    """Return a bytes object encoding the options (properties) of the filter specified by *filter* (a dict).

    The result does not include the filter ID itself, only the options."""
    number = _unsigned(filter_id, 64, "lzma_vli")
    data = _octets(encoded_props)
    result = _stack_alloc(8)
    chain = _stack_alloc(16)
    _store_i64(chain, 0, _word(number))
    _call_c_abi(_int_to_ptr(_properties_decode), "i32", ("ptr", "ptr", "ptr", "i64"),
                (chain, _int_to_ptr(0), _int_to_ptr(_octets_address(data)), len(data)), result)
    _check(_load_i32(result, 0))
    options = _ptr_to_int(_load_ptr(chain, 8))
    spec = {"id": number}
    if options:
        if number == FILTER_LZMA1:
            names = ("lc", "lp", "pb", "dict_size")
        elif number == FILTER_LZMA2:
            names = ("dict_size",)
        else:
            names = ()
        members = _int_to_ptr(options)
        for name in names:
            spec[name] = _load_i32(members, _LZMA_OPTIONS[name]) & 0xFFFFFFFF
        if number == FILTER_DELTA:
            spec["dist"] = _load_i32(members, _DELTA_DISTANCE) & 0xFFFFFFFF
        elif FILTER_X86 <= number <= FILTER_SPARC:
            spec["start_offset"] = _load_i32(members, 0) & 0xFFFFFFFF
        if _free:
            _call_void_ptr1(_int_to_ptr(_free), members)
        else:
            _own_free(members)
    return spec
