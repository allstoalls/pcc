"""One-shot Zstandard frame compression using the public libzstd 1.x ABI.

The calling program supplies the target library. Each operation owns its
handle, result scratch and compression context, including on errors.
"""

from enum import IntEnum
from operator import index

from pcc.extern import c_int64, c_obj, c_rawptr, extern
from pcc.unsafe import (
    call_c_abi, call_i64_ptr1, call_ptr0, cstr, dynamic_library_close,
    dynamic_library_open, dynamic_library_symbol, free, load_i32, load_i64,
    malloc, null, ptr_is_null,
)


_bytes_new: "extern" = extern("py_bytes_new", (c_rawptr, c_int64), c_obj)
_bytes_data: "extern" = extern("py_bytes_data_ptr", (c_obj,), c_rawptr)
COMPRESSION_LEVEL_DEFAULT = 3


class ZstdError(Exception):
    pass


class CompressionParameter(IntEnum):
    compression_level = 100
    window_log = 101
    hash_log = 102
    chain_log = 103
    search_log = 104
    min_match = 105
    target_length = 106
    strategy = 107
    enable_long_distance_matching = 160
    ldm_hash_log = 161
    ldm_min_match = 162
    ldm_bucket_size_log = 163
    ldm_hash_rate_log = 164
    content_size_flag = 200
    checksum_flag = 201
    dict_id_flag = 202
    nb_workers = 400
    job_size = 401
    overlap_log = 402

    def bounds(self):
        return _bounds(int(self))


class Strategy(IntEnum):
    fast = 1
    dfast = 2
    greedy = 3
    lazy = 4
    lazy2 = 5
    btlazy2 = 6
    btopt = 7
    btultra = 8
    btultra2 = 9


def _open_zstd() -> int:
    handle = dynamic_library_open(cstr("libzstd.1.dylib"), "darwin")
    if ptr_is_null(handle):
        handle = dynamic_library_open(cstr("libzstd.so.1"), "linux")
    if ptr_is_null(handle):
        raise ImportError("compression.zstd requires a target libzstd 1.x library")
    return handle


def _bounds(key):
    handle = _open_zstd()
    result = null()
    try:
        query = dynamic_library_symbol(handle, cstr("ZSTD_cParam_getBounds"))
        if ptr_is_null(query):
            raise ImportError("libzstd is missing ZSTD_cParam_getBounds")
        result = malloc(16)
        if ptr_is_null(result):
            raise MemoryError("unable to allocate Zstandard bounds")
        # ZSTD_bounds has a size_t error followed by two signed int fields.
        call_c_abi(query, "{i64,i32,i32}", ("i32",), (key,), result)
        if load_i64(result, 0) != 0:
            raise ValueError("invalid compression parameter 'unknown parameter (key " + str(key) + ")'")
        return load_i32(result, 8), load_i32(result, 12)
    finally:
        free(result)
        dynamic_library_close(handle)


def _checked_options(level, options):
    if options is not None and not isinstance(options, dict):
        raise TypeError("ZstdCompressor() argument 'options' must be dict, not " + type(options).__name__)
    if level is not None:
        if not isinstance(level, int):
            raise TypeError("invalid type for level, expected int")
        if options is not None:
            raise TypeError("Only one of level or options should be used.")
        options = {100: level}
    entries = []
    if options is not None:
        for option, argument in options.items():
            key = index(option)
            value = index(argument)
            if key < -2147483648 or key > 2147483647:
                raise OverflowError("Python int too large to convert to C int")
            if key == 100:
                low, high = _bounds(key)
                if value < low or value > high:
                    detail = ""
                    if -2147483648 <= value <= 2147483647:
                        detail = " " + str(value)
                    raise ValueError("illegal compression level" + detail
                                     + "; the valid range is [" + str(low) + ", " + str(high) + "]")
            elif value < -2147483648 or value > 2147483647:
                raise OverflowError("Python int too large to convert to C int")
            entries.append((key, value))
    return entries


def compress(data, level=None, options=None, zstd_dict=None):
    """Compress a bytes-like input into a single frame with ordered parameters."""
    if zstd_dict is not None:
        raise NotImplementedError("Zstandard dictionaries are not supported")
    entries = _checked_options(level, options)
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise TypeError("a bytes-like object is required, not '" + type(data).__name__ + "'")
    # Never expose a mutable payload to the codec while it runs.
    content = bytes(data)
    length = len(content)
    handle = _open_zstd()
    context = null()
    destroy = null()
    result = null()
    output = null()
    try:
        create = dynamic_library_symbol(handle, cstr("ZSTD_createCCtx"))
        destroy = dynamic_library_symbol(handle, cstr("ZSTD_freeCCtx"))
        configure = dynamic_library_symbol(handle, cstr("ZSTD_CCtx_setParameter"))
        limit = dynamic_library_symbol(handle, cstr("ZSTD_compressBound"))
        encode = dynamic_library_symbol(handle, cstr("ZSTD_compress2"))
        failed = dynamic_library_symbol(handle, cstr("ZSTD_isError"))
        if (ptr_is_null(create) or ptr_is_null(destroy) or ptr_is_null(configure)
                or ptr_is_null(limit) or ptr_is_null(encode) or ptr_is_null(failed)):
            raise ImportError("libzstd lacks the ZSTD_compress2 API")
        result = malloc(8)
        if ptr_is_null(result):
            raise MemoryError("unable to allocate Zstandard result")
        context = call_ptr0(create)
        if ptr_is_null(context):
            raise MemoryError("unable to allocate Zstandard context")
        for key, value in entries:
            call_c_abi(configure, "i64", ("ptr", "i32", "i32"), (context, key, value), result)
            status = load_i64(result, 0)
            call_c_abi(failed, "i32", ("i64",), (status,), result)
            if load_i32(result, 0):
                low, high = _bounds(key)
                name = CompressionParameter(key).name
                raise ValueError("compression parameter '" + name + "' received an illegal value "
                                 + str(value) + "; the valid range is [" + str(low) + ", " + str(high) + "]")
        call_c_abi(limit, "i64", ("i64",), (length,), result)
        capacity = load_i64(result, 0)
        if capacity <= 0:
            raise ZstdError("invalid Zstandard compression bound")
        output = malloc(capacity)
        if ptr_is_null(output):
            raise MemoryError("unable to allocate Zstandard output")
        source = _bytes_data(content)
        call_c_abi(encode, "i64", ("ptr", "ptr", "i64", "ptr", "i64"),
                   (context, output, capacity, source, length), result)
        used = load_i64(result, 0)
        call_c_abi(failed, "i32", ("i64",), (used,), result)
        if load_i32(result, 0) or used <= 0 or used > capacity:
            raise ZstdError("ZSTD_compress2 failed")
        return _bytes_new(output, used)
    finally:
        if not ptr_is_null(context):
            call_i64_ptr1(destroy, context)
        free(output)
        free(result)
        dynamic_library_close(handle)
