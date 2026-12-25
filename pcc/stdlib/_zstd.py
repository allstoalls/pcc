"""Implementation module for Zstandard compression."""
# A port of CPython's Modules/_zstd over the system's libzstd.

from _clibrary import (
    c_text as _c_text, int_argument as _int_argument, library_function as _library_function,
    octets as _octets, octets_address as _octets_address, open_library as _open_library,
    size_argument as _size_argument,
)
from _compression_library import (
    Codec as _Codec, Decompressor as _Decompressor, Output as _Output,
    refuse_subclass as _refuse_subclass,
)
from pcc.unsafe import (
    call_c_abi as _call_c_abi, call_i64_ptr1 as _call_i64_ptr1, call_ptr0 as _call_ptr0, free as _free,
    int_to_ptr as _int_to_ptr, load_i32 as _load_i32, load_i64 as _load_i64, malloc as _malloc,
    ptr_to_int as _ptr_to_int, stack_alloc as _stack_alloc, store_i64 as _store_i64,
    store_ptr as _store_ptr,
)

# CPython has these functions in C.
__pcc_builtin_functions__ = True

ZSTD_c_compressionLevel = 100
ZSTD_c_windowLog = 101
ZSTD_c_hashLog = 102
ZSTD_c_chainLog = 103
ZSTD_c_searchLog = 104
ZSTD_c_minMatch = 105
ZSTD_c_targetLength = 106
ZSTD_c_strategy = 107
ZSTD_c_enableLongDistanceMatching = 160
ZSTD_c_ldmHashLog = 161
ZSTD_c_ldmMinMatch = 162
ZSTD_c_ldmBucketSizeLog = 163
ZSTD_c_ldmHashRateLog = 164
ZSTD_c_contentSizeFlag = 200
ZSTD_c_checksumFlag = 201
ZSTD_c_dictIDFlag = 202
ZSTD_c_nbWorkers = 400
ZSTD_c_jobSize = 401
ZSTD_c_overlapLog = 402
ZSTD_d_windowLogMax = 100
ZSTD_fast = 1
ZSTD_dfast = 2
ZSTD_greedy = 3
ZSTD_lazy = 4
ZSTD_lazy2 = 5
ZSTD_btlazy2 = 6
ZSTD_btopt = 7
ZSTD_btultra = 8
ZSTD_btultra2 = 9

_COMPRESSION_NAMES = {
    100: "compression_level", 101: "window_log", 102: "hash_log", 103: "chain_log", 104: "search_log",
    105: "min_match", 106: "target_length", 107: "strategy", 160: "enable_long_distance_matching",
    161: "ldm_hash_log", 162: "ldm_min_match", 163: "ldm_bucket_size_log", 164: "ldm_hash_rate_log",
    200: "content_size_flag", 201: "checksum_flag", 202: "dict_id_flag", 400: "nb_workers",
    401: "job_size", 402: "overlap_log",
}
_DECOMPRESSION_NAMES = {100: "window_log_max"}

_CONTINUE = 0
_FLUSH_BLOCK = 1
_FLUSH_FRAME = 2
_RESET_SESSION_ONLY = 1
_DIGESTED = 0
_UNDIGESTED = 1
_PREFIX = 2

# ZSTD_inBuffer and ZSTD_outBuffer: an address, a size and a position.
_SIZE = 8
_POSITION = 16

_library = _open_library(
    (b"libzstd.1.dylib\0", b"/opt/homebrew/lib/libzstd.1.dylib\0", b"/usr/local/lib/libzstd.1.dylib\0"),
    (b"libzstd.so.1\0",))
if not _library:
    raise ImportError("the zstd library is not available", name="_zstd")
_get_error_name = _library_function(_library, b"ZSTD_getErrorName\0")
_min_level = _library_function(_library, b"ZSTD_minCLevel\0")
_max_level = _library_function(_library, b"ZSTD_maxCLevel\0")
_create_cctx = _library_function(_library, b"ZSTD_createCCtx\0")
_free_cctx = _library_function(_library, b"ZSTD_freeCCtx\0")
_set_c_parameter = _library_function(_library, b"ZSTD_CCtx_setParameter\0")
_get_c_bounds = _library_function(_library, b"ZSTD_cParam_getBounds\0")
_set_pledged_size = _library_function(_library, b"ZSTD_CCtx_setPledgedSrcSize\0")
_reset_cctx = _library_function(_library, b"ZSTD_CCtx_reset\0")
_load_c_dictionary = _library_function(_library, b"ZSTD_CCtx_loadDictionary\0")
_ref_c_prefix = _library_function(_library, b"ZSTD_CCtx_refPrefix\0")
_create_cdict = _library_function(_library, b"ZSTD_createCDict\0")
_free_cdict = _library_function(_library, b"ZSTD_freeCDict\0")
_ref_cdict = _library_function(_library, b"ZSTD_CCtx_refCDict\0")
_compress_bound = _library_function(_library, b"ZSTD_compressBound\0")
_compress_stream = _library_function(_library, b"ZSTD_compressStream2\0")
_create_dctx = _library_function(_library, b"ZSTD_createDCtx\0")
_free_dctx = _library_function(_library, b"ZSTD_freeDCtx\0")
_set_d_parameter = _library_function(_library, b"ZSTD_DCtx_setParameter\0")
_get_d_bounds = _library_function(_library, b"ZSTD_dParam_getBounds\0")
_reset_dctx = _library_function(_library, b"ZSTD_DCtx_reset\0")
_load_d_dictionary = _library_function(_library, b"ZSTD_DCtx_loadDictionary\0")
_ref_d_prefix = _library_function(_library, b"ZSTD_DCtx_refPrefix\0")
_create_ddict = _library_function(_library, b"ZSTD_createDDict\0")
_free_ddict = _library_function(_library, b"ZSTD_freeDDict\0")
_ref_ddict = _library_function(_library, b"ZSTD_DCtx_refDDict\0")
_decompress_stream = _library_function(_library, b"ZSTD_decompressStream\0")
_dictionary_id = _library_function(_library, b"ZSTD_getDictID_fromDict\0")
_frame_dictionary_id = _library_function(_library, b"ZSTD_getDictID_fromFrame\0")
_frame_content_size = _library_function(_library, b"ZSTD_getFrameContentSize\0")
_frame_compressed_size = _library_function(_library, b"ZSTD_findFrameCompressedSize\0")
_train = _library_function(_library, b"ZDICT_trainFromBuffer\0")
_finalize = _library_function(_library, b"ZDICT_finalizeDictionary\0")

_compression_type = None
_decompression_type = None


class ZstdError(Exception):
    """An error occurred in the zstd library."""

    __module__ = "compression.zstd"


def _call_i32(function):
    result = _stack_alloc(8)
    _call_c_abi(_int_to_ptr(function), "i32", (), (), result)
    return _load_i32(result, 0)


zstd_version_number = _call_i32(_library_function(_library, b"ZSTD_versionNumber\0"))
zstd_version = _c_text(_ptr_to_int(_call_ptr0(_int_to_ptr(_library_function(_library, b"ZSTD_versionString\0")))))
ZSTD_CLEVEL_DEFAULT = 3
if zstd_version_number >= 10500:
    ZSTD_CLEVEL_DEFAULT = _call_i32(_library_function(_library, b"ZSTD_defaultCLevel\0"))


def _stream_out_size():
    result = _stack_alloc(8)
    _call_c_abi(_int_to_ptr(_library_function(_library, b"ZSTD_DStreamOutSize\0")), "i64", (), (), result)
    return _load_i64(result, 0)


ZSTD_DStreamOutSize = _stream_out_size()


def _error_name(result):
    name = _stack_alloc(8)
    _call_c_abi(_int_to_ptr(_get_error_name), "ptr", ("i64",), (result,), name)
    return _c_text(_load_i64(name, 0))


def _check(result, action):
    """Raise ZstdError if a size_t result is an error code. Those are the
    negative numbers of a small size, and no size is that large."""
    if result < 0:
        raise ZstdError("Unable to " + action + ": " + _error_name(result))
    return result


def _call_context(function, context, address, size):
    """Call a function with a context, an address and a size."""
    result = _stack_alloc(8)
    _call_c_abi(_int_to_ptr(function), "i64", ("ptr", "ptr", "i64"),
                (_int_to_ptr(context), _int_to_ptr(address), size), result)
    return _load_i64(result, 0)


def _call_number(function, context, number):
    """Call a function with a context and a 64-bit number, or the enum that
    is its low half."""
    result = _stack_alloc(8)
    _call_c_abi(_int_to_ptr(function), "i64", ("ptr", "i64"), (_int_to_ptr(context), number), result)
    return _load_i64(result, 0)


def _set_parameter(function, context, key, value):
    result = _stack_alloc(8)
    _call_c_abi(_int_to_ptr(function), "i64", ("ptr", "i32", "i32"), (_int_to_ptr(context), key, value), result)
    return _load_i64(result, 0)


def _bounds(function, key):
    """The error code, lower bound and upper bound of a parameter."""
    result = _stack_alloc(16)
    _call_c_abi(_int_to_ptr(function), "{i64,i32,i32}", ("i32",), (key,), result)
    return _load_i64(result, 0), _load_i32(result, 8), _load_i32(result, 12)


def _refuse_parameter(kind, names, function, key, value):
    name = names.get(key) or "unknown parameter (key " + str(key) + ")"
    error, lower, upper = _bounds(function, key)
    if error:
        raise ValueError("invalid " + kind + " parameter '" + name + "'")
    raise ValueError(kind + " parameter '" + name + "' received an illegal value " + str(value)
                     + "; the valid range is [" + str(lower) + ", " + str(upper) + "]")


class _Owned:
    """An object of the library that is freed with this one, before what
    ``keep`` refers to."""

    __slots__ = ("address", "keep", "_release")

    def __init__(self, address, release):
        self.address = address
        self.keep = None
        self._release = release

    def __del__(self):
        address = self.address
        if address:
            self.address = 0
            _call_i64_ptr1(_int_to_ptr(self._release), _int_to_ptr(address))


class _CompressionContext(_Owned):

    # Whether worker threads may still compress what they were given.
    __slots__ = ("busy",)

    def __del__(self):
        if self.address and self.busy:
            # ZSTD_freeCCtx() frees the context's copy of a dictionary before
            # it stops the threads that may read it. A new frame waits for the
            # jobs of the previous one, and without input it starts none.
            _call_number(_reset_cctx, self.address, _RESET_SESSION_ONLY)
            source = _stack_alloc(24)
            target = _stack_alloc(24)
            for offset in (0, _SIZE, _POSITION):
                _store_i64(source, offset, 0)
                _store_i64(target, offset, 0)
            result = _stack_alloc(8)
            _call_c_abi(_int_to_ptr(_compress_stream), "i64", ("ptr", "ptr", "ptr", "i32"),
                        (_int_to_ptr(self.address), target, source, _CONTINUE), result)
        _Owned.__del__(self)


class ZstdDict(_Codec):
    """Represents a Zstandard dictionary.

      dict_content
        The content of a Zstandard dictionary as a bytes-like object.
      is_raw
        If true, perform no checks on *dict_content*, useful for some
        advanced cases. Otherwise, check that the content represents
        a Zstandard dictionary created by the zstd library or CLI.

    The dictionary can be used for compression or decompression, and can be
    shared by multiple ZstdCompressor or ZstdDecompressor objects."""

    __module__ = "compression.zstd"
    __slots__ = ("_content", "_dict_id", "_for_compression", "_for_decompression")

    def __new__(cls, dict_content, /, *, is_raw=False):
        content = _octets(dict_content)
        is_raw = bool(is_raw)
        if len(content) < 8:
            raise ValueError("Zstandard dictionary content too short (must have at least eight bytes)")
        result = _stack_alloc(8)
        _call_c_abi(_int_to_ptr(_dictionary_id), "i32", ("ptr", "i64"),
                    (_int_to_ptr(_octets_address(content)), len(content)), result)
        number = _load_i32(result, 0) & 0xFFFFFFFF
        if not is_raw and not number:
            raise ValueError("invalid Zstandard dictionary")
        self = object.__new__(cls)
        self._own(None)
        self._content = content
        self._dict_id = number
        self._for_compression = {}
        self._for_decompression = None
        return self

    def __init_subclass__(cls):
        _refuse_subclass("compression.zstd.ZstdDict")

    def __len__(self):
        return len(self._content)

    def __repr__(self):
        return "<ZstdDict dict_id=" + str(self._dict_id) + " dict_size=" + str(len(self._content)) + ">"

    @property
    def dict_id(self):
        """The Zstandard dictionary, an int between 0 and 2**32.

        A non-zero value represents an ordinary Zstandard dictionary,
        conforming to the standardised format.

        A value of zero indicates a 'raw content' dictionary,
        without any restrictions on format or content."""
        return self._dict_id

    @property
    def dict_content(self):
        """The content of a Zstandard dictionary, as a bytes object."""
        return self._content

    @property
    def as_digested_dict(self):
        """Load as a digested dictionary to compressor.

        Pass this attribute as zstd_dict argument:
        compress(dat, zstd_dict=zd.as_digested_dict)

        1. Some advanced compression parameters of compressor may be
           overridden by parameters of digested dictionary.
        2. ZstdDict has a digested dictionaries cache for each compression
           level.  It's faster when loading again a digested dictionary with
           the same compression level.
        3. No need to use this for decompression."""
        return self, _DIGESTED

    @property
    def as_undigested_dict(self):
        """Load as an undigested dictionary to compressor.

        Pass this attribute as zstd_dict argument:
        compress(dat, zstd_dict=zd.as_undigested_dict)

        1. The advanced compression parameters of compressor will not be
           overridden.
        2. Loading an undigested dictionary is costly. If load an undigested
           dictionary multiple times, consider reusing a compressor object.
        3. No need to use this for decompression."""
        return self, _UNDIGESTED

    @property
    def as_prefix(self):
        """Load as a prefix to compressor/decompressor.

        Pass this attribute as zstd_dict argument:
        compress(dat, zstd_dict=zd.as_prefix)

        1. Prefix is compatible with long distance matching, while
           dictionary is not.
        2. It only works for the first frame, then the
           compressor/decompressor will return to no prefix state.
        3. When decompressing, must use the same prefix as when compressing."""
        return self, _PREFIX

    def _compression_dictionary(self, level):
        """The address of the dictionary prepared for a compression level."""
        with self._lock:
            prepared = self._for_compression.get(level)
            if prepared is None:
                result = _stack_alloc(8)
                _call_c_abi(_int_to_ptr(_create_cdict), "ptr", ("ptr", "i64", "i32"),
                            (_int_to_ptr(_octets_address(self._content)), len(self._content), level), result)
                address = _load_i64(result, 0)
                if not address:
                    raise ZstdError("Failed to create a ZSTD_CDict instance from Zstandard dictionary content.")
                prepared = _Owned(address, _free_cdict)
                self._for_compression[level] = prepared
            return prepared.address

    def _decompression_dictionary(self):
        with self._lock:
            if self._for_decompression is None:
                result = _stack_alloc(8)
                _call_c_abi(_int_to_ptr(_create_ddict), "ptr", ("ptr", "i64"),
                            (_int_to_ptr(_octets_address(self._content)), len(self._content)), result)
                address = _load_i64(result, 0)
                if not address:
                    raise ZstdError("Failed to create a ZSTD_DDict instance from Zstandard dictionary content.")
                self._for_decompression = _Owned(address, _free_ddict)
            return self._for_decompression.address


def _parse_dictionary(value, use):
    """A ZstdDict and how to load it, from an argument that may say how."""
    if isinstance(value, ZstdDict):
        return value, use
    if (type(value) is tuple and len(value) == 2 and isinstance(value[0], ZstdDict)
            and isinstance(value[1], int)):
        use = _int_argument(value[1])
        if use in (_DIGESTED, _UNDIGESTED, _PREFIX):
            return value[0], use
    raise TypeError("zstd_dict argument should be a ZstdDict object.")


def _checked_options(options, name, refused, message):
    """The items of an options dictionary as C integers, one at a time."""
    if not isinstance(options, dict):
        raise TypeError(name + "() argument 'options' must be dict, not " + type(options).__name__)
    for key, value in options.items():
        if type(key) is refused:
            raise TypeError(message)
        yield _int_argument(key), _int_argument(value)


class ZstdCompressor(_Codec):
    """Create a compressor object for compressing data incrementally.

      level
        The compression level to use. Defaults to COMPRESSION_LEVEL_DEFAULT.
      options
        A dict object that contains advanced compression parameters.
      zstd_dict
        A ZstdDict object, a pre-trained Zstandard dictionary.

    Thread-safe at method level.  For one-shot compression, use the
    compress() function instead."""

    __module__ = "compression.zstd"
    __slots__ = ("_level", "_last_mode", "_threads")

    CONTINUE = _CONTINUE
    FLUSH_BLOCK = _FLUSH_BLOCK
    FLUSH_FRAME = _FLUSH_FRAME

    def __new__(cls, level=None, options=None, zstd_dict=None):
        address = _ptr_to_int(_call_ptr0(_int_to_ptr(_create_cctx)))
        if not address:
            raise ZstdError("Unable to create ZSTD_CCtx instance.")
        state = _CompressionContext(address, _free_cctx)
        state.busy = False
        self = object.__new__(cls)
        self._own(state)
        self._level = ZSTD_CLEVEL_DEFAULT
        self._last_mode = _FLUSH_FRAME
        self._threads = False
        if level is not None and options is not None:
            raise TypeError("Only one of level or options should be used.")
        if level is not None:
            if not isinstance(level, int):
                raise TypeError("invalid type for level, expected int")
            try:
                level = _int_argument(level)
            except OverflowError:
                raise ValueError("illegal compression level; the valid range is [" + str(_call_i32(_min_level))
                                 + ", " + str(_call_i32(_max_level)) + "]") from None
            self._set_level(level)
        if options is not None:
            for key, value in _checked_options(
                    options, "ZstdCompressor", _decompression_type,
                    "compression options dictionary key must not be a DecompressionParameter attribute"):
                if key == ZSTD_c_compressionLevel:
                    self._set_level(value)
                    continue
                if key == ZSTD_c_nbWorkers and value:
                    self._threads = True
                if _set_parameter(_set_c_parameter, address, key, value) < 0:
                    _refuse_parameter("compression", _COMPRESSION_NAMES, _get_c_bounds, key, value)
        if zstd_dict is not None:
            self._load(zstd_dict)
        return self

    def __init_subclass__(cls):
        _refuse_subclass("compression.zstd.ZstdCompressor")

    def _set_level(self, level):
        lower = _call_i32(_min_level)
        upper = _call_i32(_max_level)
        if level < lower or level > upper:
            raise ValueError("illegal compression level " + str(level) + "; the valid range is ["
                             + str(lower) + ", " + str(upper) + "]")
        self._level = level
        _check(_set_parameter(_set_c_parameter, self._state.address, ZSTD_c_compressionLevel, level),
               "set zstd compression level")

    def _load(self, zstd_dict):
        dictionary, use = _parse_dictionary(zstd_dict, _UNDIGESTED)
        state = self._state
        state.keep = dictionary
        content = dictionary._content
        if use == _DIGESTED:
            result = _call_number(_ref_cdict, state.address, dictionary._compression_dictionary(self._level))
        elif use == _UNDIGESTED:
            result = _call_context(_load_c_dictionary, state.address, _octets_address(content), len(content))
        else:
            result = _call_context(_ref_c_prefix, state.address, _octets_address(content), len(content))
        _check(result, "load Zstandard dictionary or prefix for compression")

    @property
    def last_mode(self):
        """The last mode used to this compressor object, its value can be .CONTINUE,
        .FLUSH_BLOCK, .FLUSH_FRAME. Initialized to .FLUSH_FRAME.

        It can be used to get the current state of a compressor, such as, data
        flushed, or a frame ended."""
        return self._last_mode

    def _stream(self, data, mode):
        """Run the library on ``data`` until ``mode`` is done."""
        address = self._state.address
        size = len(data)
        source = _stack_alloc(24)
        _store_ptr(source, 0, _int_to_ptr(_octets_address(data)))
        _store_i64(source, _SIZE, size)
        _store_i64(source, _POSITION, 0)
        target = _stack_alloc(24)
        result = _stack_alloc(8)
        # Worker threads take input without giving all of the output.
        waits = mode != _CONTINUE or not self._threads
        first = -1
        if waits:
            _call_c_abi(_int_to_ptr(_compress_bound), "i64", ("i64",), (size,), result)
            first = _load_i64(result, 0)
            if first < 0:
                raise MemoryError()
        output = _Output(-1, first)
        try:
            room = output.grow()
            used = 0
            while True:
                _store_ptr(target, 0, _int_to_ptr(output.position))
                _store_i64(target, _SIZE, room)
                _store_i64(target, _POSITION, used)
                _call_c_abi(_int_to_ptr(_compress_stream), "i64", ("ptr", "ptr", "ptr", "i32"),
                            (_int_to_ptr(address), target, source, mode), result)
                left = _check(_load_i64(result, 0), "compress Zstandard data")
                used = _load_i64(target, _POSITION)
                if waits and not left:
                    break
                if used == room:
                    room = output.grow()
                    used = 0
                elif not waits and _load_i64(source, _POSITION) == size:
                    break
            return output.finish(room - used)
        finally:
            output.discard()

    def _run(self, data, mode):
        with self._lock:
            state = self._state
            last = _FLUSH_FRAME
            state.busy = self._threads
            try:
                output = self._stream(data, mode)
                last = mode
                state.busy = self._threads and mode != _FLUSH_FRAME
                return output
            except BaseException:
                _call_number(_reset_cctx, state.address, _RESET_SESSION_ONLY)
                raise
            finally:
                self._last_mode = last

    def compress(self, data, mode=_CONTINUE):
        """Provide data to the compressor object.

          mode
            Can be these 3 values ZstdCompressor.CONTINUE,
            ZstdCompressor.FLUSH_BLOCK, ZstdCompressor.FLUSH_FRAME

        Return a chunk of compressed data if possible, or b'' otherwise.
        When you have finished providing data to the compressor, call the
        flush() method to finish the compression process."""
        data = _octets(data)
        mode = _int_argument(mode)
        if mode not in (_CONTINUE, _FLUSH_BLOCK, _FLUSH_FRAME):
            raise ValueError("mode argument wrong value, it should be one of ZstdCompressor.CONTINUE, "
                             "ZstdCompressor.FLUSH_BLOCK, ZstdCompressor.FLUSH_FRAME.")
        return self._run(data, mode)

    def flush(self, mode=_FLUSH_FRAME):
        """Finish the compression process.

          mode
            Can be these 2 values ZstdCompressor.FLUSH_FRAME,
            ZstdCompressor.FLUSH_BLOCK

        Flush any remaining data left in internal buffers.  Since Zstandard
        data consists of one or more independent frames, the compressor
        object can still be used after this method is called."""
        mode = _int_argument(mode)
        if mode not in (_FLUSH_FRAME, _FLUSH_BLOCK):
            raise ValueError("mode argument wrong value, it should be ZstdCompressor.FLUSH_FRAME or "
                             "ZstdCompressor.FLUSH_BLOCK.")
        return self._run(b"", mode)

    def set_pledged_input_size(self, size, /):
        """Set the uncompressed content size to be written into the frame header.

          size
            The size of the uncompressed data to be provided to the compressor.

        This method can be used to ensure the header of the frame about to
        be written includes the size of the data, unless the
        CompressionParameter.content_size_flag is set to False.
        If last_mode != FLUSH_FRAME, then a RuntimeError is raised.

        It is important to ensure that the pledged data size matches the
        actual data size.  If they do not match the compressed output data
        may be corrupted and the final chunk written may be lost."""
        if size is None:
            size = -1  # ZSTD_CONTENTSIZE_UNKNOWN
        elif not isinstance(size, int):
            raise TypeError("an integer is required")
        elif size < 0 or size >= 0xFFFFFFFFFFFFFFFE:
            raise ValueError("size argument should be a positive int less than 18446744073709551614")
        elif size >> 63:
            size -= 1 << 64
        with self._lock:
            if self._last_mode != _FLUSH_FRAME:
                raise ValueError("set_pledged_input_size() method must be called when last_mode == FLUSH_FRAME")
            _check(_call_number(_set_pledged_size, self._state.address, size),
                   "set pledged uncompressed content size")


class ZstdDecompressor(_Decompressor):
    """Create a decompressor object for decompressing data incrementally.

      zstd_dict
        A ZstdDict object, a pre-trained Zstandard dictionary.
      options
        A dict object that contains advanced decompression parameters.

    Thread-safe at method level.  For one-shot decompression, use the
    decompress() function instead."""

    __module__ = "compression.zstd"
    __slots__ = ()

    def __new__(cls, zstd_dict=None, options=None):
        address = _ptr_to_int(_call_ptr0(_int_to_ptr(_create_dctx)))
        if not address:
            raise ZstdError("Unable to create ZSTD_DCtx instance.")
        state = _Owned(address, _free_dctx)
        self = object.__new__(cls)
        self._own(state)
        if zstd_dict is not None:
            dictionary, use = _parse_dictionary(zstd_dict, _DIGESTED)
            state.keep = dictionary
            content = dictionary._content
            if use == _DIGESTED:
                result = _call_number(_ref_ddict, address, dictionary._decompression_dictionary())
            elif use == _UNDIGESTED:
                result = _call_context(_load_d_dictionary, address, _octets_address(content), len(content))
            else:
                result = _call_context(_ref_d_prefix, address, _octets_address(content), len(content))
            _check(result, "load Zstandard dictionary or prefix for decompression")
        if options is not None:
            for key, value in _checked_options(
                    options, "ZstdDecompressor", _compression_type,
                    "decompression options dictionary key must not be a CompressionParameter attribute"):
                if _set_parameter(_set_d_parameter, address, key, value) < 0:
                    _refuse_parameter("decompression", _DECOMPRESSION_NAMES, _get_d_bounds, key, value)
        return self

    def __init_subclass__(cls):
        _refuse_subclass("compression.zstd.ZstdDecompressor")

    def _run(self, data, start, limit):
        address = self._state.address
        size = len(data)
        source = _stack_alloc(24)
        _store_ptr(source, 0, _int_to_ptr(_octets_address(data) + start))
        _store_i64(source, _SIZE, size - start)
        _store_i64(source, _POSITION, 0)
        target = _stack_alloc(24)
        result = _stack_alloc(8)
        output = _Output(limit)
        try:
            room = output.grow()
            used = 0
            while True:
                _store_ptr(target, 0, _int_to_ptr(output.position))
                _store_i64(target, _SIZE, room)
                _store_i64(target, _POSITION, used)
                _call_c_abi(_int_to_ptr(_decompress_stream), "i64", ("ptr", "ptr", "ptr"),
                            (_int_to_ptr(address), target, source), result)
                left = _check(_load_i64(result, 0), "decompress Zstandard data")
                used = _load_i64(target, _POSITION)
                if not left:
                    self._eof = True
                    break
                # The library may hold more output without more input.
                if used == room:
                    if output.used == limit:
                        break
                    room = output.grow()
                    used = 0
                elif _load_i64(source, _POSITION) == size - start:
                    break
            content = output.finish(room - used)
            return content, start + _load_i64(source, _POSITION), len(content) == limit
        except BaseException:
            self._eof = False
            self._needs_input = True
            _call_number(_reset_dctx, address, _RESET_SESSION_ONLY)
            raise
        finally:
            output.discard()

    def decompress(self, data, max_length=-1):
        """Decompress *data*, returning uncompressed bytes if possible, or b'' otherwise.

          data
            A bytes-like object, Zstandard data to be decompressed.
          max_length
            Maximum size of returned data. When it is negative, the size of
            output buffer is unlimited. When it is nonnegative, returns at
            most max_length bytes of decompressed data.

        If *max_length* is nonnegative, returns at most *max_length* bytes
        of decompressed data.  If this limit is reached and further output
        can be produced, *self.needs_input* will be set to ``False``.  In
        this case, the next call to *decompress()* may provide *data* as b''
        to obtain more of the output.

        If all of the input data was decompressed and returned (either
        because this was less than *max_length* bytes, or because
        *max_length* was negative), *self.needs_input* will be set to True.

        Attempting to decompress data after the end of a frame is reached
        raises an EOFError.  Any data found after the end of the frame is
        ignored and saved in the self.unused_data attribute."""
        data = _octets(data)
        limit = _size_argument(max_length)
        with self._lock:
            if self._eof:
                raise EOFError("Already at the end of a Zstandard frame.")
            return self._feed(data, limit)


def _check_type(value, kind, function, position):
    if not isinstance(value, kind):
        raise TypeError(function + "() argument " + position + " must be " + kind.__name__ + ", not "
                        + type(value).__name__)


def _build_dictionary(function, content, samples, sizes, dict_size, level):
    """Train a dictionary, or finish the one with the given content."""
    if dict_size <= 0:
        raise ValueError("dict_size argument should be positive number.")
    count = len(sizes)
    if count > 0xFFFFFFFF:
        raise ValueError("The number of samples should be <= 4294967295.")
    lengths = _malloc(8 * count + 1)
    output = None
    try:
        if not _ptr_to_int(lengths):
            raise MemoryError()
        left = len(samples)
        for index in range(count):
            size = sizes[index]
            if not isinstance(size, int):
                raise TypeError("an integer is required")
            if not 0 <= size <= left:
                left = -1
                break
            _store_i64(lengths, 8 * index, size)
            left -= size
        if left:
            raise ValueError("The samples size tuple doesn't match the concatenation's size.")
        output = _Output(-1, dict_size)
        room = output.grow()
        result = _stack_alloc(8)
        target = _int_to_ptr(output.position)
        source = _int_to_ptr(_octets_address(samples))
        if content is None:
            _call_c_abi(_int_to_ptr(function), "i64", ("ptr", "i64", "ptr", "ptr", "i32"),
                        (target, room, source, lengths, count), result)
            action = "train the Zstandard dictionary"
        else:
            _call_c_abi(_int_to_ptr(function), "i64",
                        ("ptr", "i64", "ptr", "i64", "ptr", "ptr", "i32", "{i32,i32,i32}"),
                        (target, room, _int_to_ptr(_octets_address(content)), len(content), source, lengths,
                         count, (level, 0, 0)), result)
            action = "finalize the Zstandard dictionary"
        return output.finish(room - _check(_load_i64(result, 0), action))
    finally:
        _free(lengths)
        if output is not None:
            output.discard()


def train_dict(samples_bytes, samples_sizes, dict_size, /):
    """Train a Zstandard dictionary on sample data.

      samples_bytes
        Concatenation of samples.
      samples_sizes
        Tuple of samples' sizes.
      dict_size
        The size of the dictionary."""
    _check_type(samples_bytes, bytes, "train_dict", "1")
    _check_type(samples_sizes, tuple, "train_dict", "2")
    return _build_dictionary(_train, None, samples_bytes, samples_sizes, _size_argument(dict_size), 0)


def finalize_dict(custom_dict_bytes, samples_bytes, samples_sizes, dict_size, compression_level, /):
    """Finalize a Zstandard dictionary.

      custom_dict_bytes
        Custom dictionary content.
      samples_bytes
        Concatenation of samples.
      samples_sizes
        Tuple of samples' sizes.
      dict_size
        The size of the dictionary.
      compression_level
        Optimize for a specific Zstandard compression level, 0 means default."""
    _check_type(custom_dict_bytes, bytes, "finalize_dict", "1")
    _check_type(samples_bytes, bytes, "finalize_dict", "2")
    _check_type(samples_sizes, tuple, "finalize_dict", "3")
    return _build_dictionary(_finalize, custom_dict_bytes, samples_bytes, samples_sizes,
                             _size_argument(dict_size), _int_argument(compression_level))


def get_param_bounds(parameter, is_compress):
    """Get CompressionParameter/DecompressionParameter bounds.

      parameter
        The parameter to get bounds.
      is_compress
        True for CompressionParameter, False for DecompressionParameter."""
    parameter = _int_argument(parameter)
    if is_compress:
        error, lower, upper = _bounds(_get_c_bounds, parameter)
        _check(error, "get zstd compression parameter bounds")
    else:
        error, lower, upper = _bounds(_get_d_bounds, parameter)
        _check(error, "get zstd decompression parameter bounds")
    return lower, upper


def get_frame_size(frame_buffer):
    """Get the size of a Zstandard frame, including the header and optional checksum.

      frame_buffer
        A bytes-like object, it should start from the beginning of a frame,
        and contains at least one complete frame."""
    data = _octets(frame_buffer)
    size = _call_number(_frame_compressed_size, _octets_address(data), len(data))
    if size < 0:
        raise ZstdError("Error when finding the compressed size of a Zstandard frame. Ensure the frame_buffer "
                        "argument starts from the beginning of a frame, and its length is not less than this "
                        "complete frame. Zstd error message: " + _error_name(size) + ".")
    return size


def get_frame_info(frame_buffer):
    """Get Zstandard frame information from a frame header.

      frame_buffer
        A bytes-like object, containing the header of a Zstandard frame."""
    data = _octets(frame_buffer)
    size = _call_number(_frame_content_size, _octets_address(data), len(data))
    if size == -2:  # ZSTD_CONTENTSIZE_ERROR
        raise ZstdError("Error when getting information from the header of a Zstandard frame. Ensure the "
                        "frame_buffer argument starts from the beginning of a frame, and its length is not less "
                        "than the frame header (6~18 bytes).")
    result = _stack_alloc(8)
    _call_c_abi(_int_to_ptr(_frame_dictionary_id), "i32", ("ptr", "i64"),
                (_int_to_ptr(_octets_address(data)), len(data)), result)
    dictionary = _load_i32(result, 0) & 0xFFFFFFFF
    if size == -1:  # ZSTD_CONTENTSIZE_UNKNOWN
        return None, dictionary
    return size & 0xFFFFFFFFFFFFFFFF, dictionary


def set_parameter_types(c_parameter_type, d_parameter_type):
    """Set CompressionParameter and DecompressionParameter types for validity check.

      c_parameter_type
        CompressionParameter IntEnum type object
      d_parameter_type
        DecompressionParameter IntEnum type object"""
    global _compression_type, _decompression_type
    _check_type(c_parameter_type, type, "set_parameter_types", "'c_parameter_type'")
    _check_type(d_parameter_type, type, "set_parameter_types", "'d_parameter_type'")
    _compression_type = c_parameter_type
    _decompression_type = d_parameter_type
