"""Incremental SHA-256 and MD5 states of hashlib and SHA-256 of files.

Private hashlib snapshots are immutable GC-owned bytes. SHA-256 uses 144
bytes; MD5 uses 112: state words, count, partial length and 64 block bytes.
freestanding_digest compresses the blocks.
"""

__pcc_runtime_port__ = True

from pcc.extern import c_abi_export, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    cstr, load_i8, load_i32, load_i64,
    logical_shift_left_i64, logical_shift_right_i64, memcpy, memset,
    null, open_readonly, ptr_add, ptr_is_null, stack_alloc, store_i8, store_i32, store_i64,
)

py_str_utf8 = extern("py_str_utf8", (c_ptr,), c_ptr)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
py_bytes_len = extern("py_bytes_len", (c_ptr,), c_int64)
py_bytes_new = extern("py_bytes_new", (c_ptr, c_int64), c_ptr)
py_bytes_data_ptr = extern("py_bytes_data_ptr", (c_ptr,), c_ptr)
pcc_platform_read = extern("pcc_waiting_read", (c_int64, c_ptr, c_int64), c_int64)
pcc_platform_close = extern("pcc_platform_close", (c_int64,), c_int64)
_sha256_transform = extern("pcc_sha256_transform", (c_ptr, c_ptr), c_void)
_md5_transform = extern("pcc_md5_transform", (c_ptr, c_ptr), c_void)


# A context is 144 bytes: eight 32-bit state words, 32 reserved bytes, the bit
# length at 64, the staged byte count at 72 and the staged block at 80.
def _sha256_init(context) -> None:
    # Context snapshots include the partial block; never publish stack bytes.
    memset(context, 0, 144)
    store_i32(context, 0, 0x6A09E667)
    store_i32(context, 4, 0xBB67AE85)
    store_i32(context, 8, 0x3C6EF372)
    store_i32(context, 12, 0xA54FF53A)
    store_i32(context, 16, 0x510E527F)
    store_i32(context, 20, 0x9B05688C)
    store_i32(context, 24, 0x1F83D9AB)
    store_i32(context, 28, 0x5BE0CD19)
    store_i64(context, 64, 0)
    store_i64(context, 72, 0)


def _sha256_update(context, data, length: int) -> None:
    store_i64(context, 64, load_i64(context, 64) + length * 8)
    source_offset: int = 0
    block_length: int = load_i64(context, 72)
    if block_length > 0:
        # Complete the staged partial block first.
        take: int = 64 - block_length
        if take > length:
            take = length
        memcpy(ptr_add(context, 80 + block_length), data, take)
        block_length = block_length + take
        source_offset = take
        if block_length == 64:
            _sha256_transform(context, ptr_add(context, 80))
            block_length = 0
    if block_length == 0:
        # Whole blocks compress straight from the input: the transform does
        # not allocate, so the caller's buffer stays put.
        while length - source_offset >= 64:
            _sha256_transform(context, ptr_add(data, source_offset))
            source_offset = source_offset + 64
        remaining: int = length - source_offset
        if remaining > 0:
            memcpy(ptr_add(context, 80), ptr_add(data, source_offset), remaining)
            block_length = remaining
    store_i64(context, 72, block_length)


def _sha256_final(context, digest) -> None:
    block_length: int = load_i64(context, 72)
    store_i8(context, 80 + block_length, 0x80)
    block_length = block_length + 1
    if block_length > 56:
        while block_length < 64:
            store_i8(context, 80 + block_length, 0)
            block_length = block_length + 1
        _sha256_transform(context, ptr_add(context, 80))
        block_length = 0
    while block_length < 56:
        store_i8(context, 80 + block_length, 0)
        block_length = block_length + 1
    bit_count: int = load_i64(context, 64)
    index: int = 0
    while index < 8:
        store_i8(
            context,
            80 + 63 - index,
            logical_shift_right_i64(bit_count, index * 8) & 255,
        )
        index = index + 1
    _sha256_transform(context, ptr_add(context, 80))
    index = 0
    while index < 8:
        value: int = load_i32(context, index * 4) & 0xFFFFFFFF
        store_i8(digest, index * 4, logical_shift_right_i64(value, 24) & 255)
        store_i8(digest, index * 4 + 1, logical_shift_right_i64(value, 16) & 255)
        store_i8(digest, index * 4 + 2, logical_shift_right_i64(value, 8) & 255)
        store_i8(digest, index * 4 + 3, value & 255)
        index = index + 1


def _sha256_file_hex_bounded(path_object, max_bytes: int):
    if max_bytes <= 0:
        return py_str_new(cstr(""), 0)
    path = py_str_utf8(path_object)
    fd: int = open_readonly(path)
    if fd < 0:
        return py_str_new(cstr(""), 0)
    context = stack_alloc(144)
    buffer = stack_alloc(32768)
    _sha256_init(context)
    failed: int = 0
    total: int = 0
    while True:
        remaining: int = max_bytes - total
        read_limit: int = 32768
        if remaining < read_limit:
            # One sentinel byte distinguishes an exact-bound artifact from an
            # oversized file without hashing or reading an unbounded suffix.
            read_limit = remaining + 1
        count: int = pcc_platform_read(fd, buffer, read_limit)
        if count < 0:
            if count == -4:
                continue
            failed = 1
            break
        if count == 0:
            break
        if count > remaining:
            failed = 1
            break
        total = total + count
        _sha256_update(context, buffer, count)
    pcc_platform_close(fd)
    if failed != 0:
        return py_str_new(cstr(""), 0)
    digest = stack_alloc(32)
    output = stack_alloc(65)
    _sha256_final(context, digest)
    index: int = 0
    while index < 32:
        value: int = load_i8(digest, index) & 255
        high: int = logical_shift_right_i64(value, 4) & 15
        low: int = value & 15
        if high < 10:
            store_i8(output, index * 2, 48 + high)
        else:
            store_i8(output, index * 2, 87 + high)
        if low < 10:
            store_i8(output, index * 2 + 1, 48 + low)
        else:
            store_i8(output, index * 2 + 1, 87 + low)
        index = index + 1
    store_i8(output, 64, 0)
    return py_str_new(output, 64)


@c_abi_export("py_sha256_bytes_digest")
def py_sha256_bytes_digest(data_object):
    """SHA-256 of a bytes-like object, as a 32-byte ``bytes``.

    The file entry points already drive this native transform; code signing
    needs the in-memory form.  Without it `macho_codesign` fell through to the
    pure-Python `pcc.stdlib.hashlib`, whose per-round boxed-integer
    arithmetic turned one 6.6 MiB image signature into ~28 minutes and 5 GiB
    of RSS under self-host.
    """
    if ptr_is_null(data_object):
        return null()
    length: int = py_bytes_len(data_object)
    payload = py_bytes_data_ptr(data_object)
    if ptr_is_null(payload) and length > 0:
        return null()
    context = stack_alloc(160)
    _sha256_init(context)
    if length > 0:
        _sha256_update(context, payload, length)
    digest = stack_alloc(32)
    _sha256_final(context, digest)
    return py_bytes_new(digest, 32)


@c_abi_export("py_sha256_state_new")
def py_sha256_state_new():
    """Return an immutable GC-owned snapshot of the native SHA-256 context."""
    context = stack_alloc(144)
    _sha256_init(context)
    return py_bytes_new(context, 144)


@c_abi_export("py_sha256_state_update")
def py_sha256_state_update(state_object, data_object):
    # Private ABI: hashlib supplies a 144-byte state and normalized bytes.
    # Read borrowed payloads before allocating the returned snapshot. The
    # transform and its machine operations do not allocate Python objects.
    context = stack_alloc(144)
    memcpy(context, py_bytes_data_ptr(state_object), 144)
    _sha256_update(context, py_bytes_data_ptr(data_object), py_bytes_len(data_object))
    return py_bytes_new(context, 144)


@c_abi_export("py_sha256_state_digest")
def py_sha256_state_digest(state_object):
    # Finalization mutates only a stack copy: digest() is repeatable and the
    # original hash object can still be updated or copied independently.
    context = stack_alloc(144)
    memcpy(context, py_bytes_data_ptr(state_object), 144)
    digest = stack_alloc(32)
    _sha256_final(context, digest)
    return py_bytes_new(digest, 32)


@c_abi_export("py_sha256_file_hex")
def py_sha256_file_hex(path_object):
    return _sha256_file_hex_bounded(path_object, 0x7FFFFFFFFFFFFFFF)


@c_abi_export("py_sha256_file_hex_bounded")
def py_sha256_file_hex_bounded(path_object, max_bytes: int):
    return _sha256_file_hex_bounded(path_object, max_bytes)




_MD5_CONTEXT_BYTES = 112


def _md5_init(context) -> None:
    memset(context, 0, _MD5_CONTEXT_BYTES)
    store_i64(context, 0, 0x67452301)
    store_i64(context, 8, 0xEFCDAB89)
    store_i64(context, 16, 0x98BADCFE)
    store_i64(context, 24, 0x10325476)


def _md5_update(context, data, length: int) -> None:
    store_i64(context, 32, load_i64(context, 32) + length)
    source_offset: int = 0
    while source_offset < length:
        block_length: int = load_i64(context, 40)
        room: int = 64 - block_length
        take: int = length - source_offset
        if take > room:
            take = room
        index: int = 0
        while index < take:
            store_i8(
                context,
                48 + block_length + index,
                load_i8(data, source_offset + index),
            )
            index = index + 1
        block_length = block_length + take
        store_i64(context, 40, block_length)
        source_offset = source_offset + take
        if block_length == 64:
            _md5_transform(context, ptr_add(context, 48))
            store_i64(context, 40, 0)


def _md5_final(context, digest) -> None:
    block_length: int = load_i64(context, 40)
    store_i8(context, 48 + block_length, 0x80)
    block_length = block_length + 1
    if block_length > 56:
        while block_length < 64:
            store_i8(context, 48 + block_length, 0)
            block_length = block_length + 1
        _md5_transform(context, ptr_add(context, 48))
        block_length = 0
    while block_length < 56:
        store_i8(context, 48 + block_length, 0)
        block_length = block_length + 1
    bit_count: int = logical_shift_left_i64(load_i64(context, 32), 3)
    index: int = 0
    while index < 8:
        store_i8(
            context,
            48 + 56 + index,
            logical_shift_right_i64(bit_count, index * 8) & 255,
        )
        index = index + 1
    _md5_transform(context, ptr_add(context, 48))
    index = 0
    while index < 4:
        value: int = load_i64(context, index * 8)
        store_i8(digest, index * 4, value & 255)
        store_i8(digest, index * 4 + 1, logical_shift_right_i64(value, 8) & 255)
        store_i8(digest, index * 4 + 2, logical_shift_right_i64(value, 16) & 255)
        store_i8(digest, index * 4 + 3, logical_shift_right_i64(value, 24) & 255)
        index = index + 1


@c_abi_export("py_md5_bytes_digest")
def py_md5_bytes_digest(data_object):
    """MD5 of a bytes-like object, as a 16-byte ``bytes``."""
    if ptr_is_null(data_object):
        return null()
    context = stack_alloc(_MD5_CONTEXT_BYTES)
    _md5_init(context)
    length: int = py_bytes_len(data_object)
    if length > 0:
        _md5_update(context, py_bytes_data_ptr(data_object), length)
    digest = stack_alloc(16)
    _md5_final(context, digest)
    return py_bytes_new(digest, 16)


@c_abi_export("py_md5_state_new")
def py_md5_state_new():
    """Return an immutable GC-owned snapshot of the native MD5 context."""
    context = stack_alloc(_MD5_CONTEXT_BYTES)
    _md5_init(context)
    return py_bytes_new(context, _MD5_CONTEXT_BYTES)


@c_abi_export("py_md5_state_update")
def py_md5_state_update(state_object, data_object):
    context = stack_alloc(_MD5_CONTEXT_BYTES)
    memcpy(context, py_bytes_data_ptr(state_object), _MD5_CONTEXT_BYTES)
    _md5_update(context, py_bytes_data_ptr(data_object), py_bytes_len(data_object))
    return py_bytes_new(context, _MD5_CONTEXT_BYTES)


@c_abi_export("py_md5_state_digest")
def py_md5_state_digest(state_object):
    context = stack_alloc(_MD5_CONTEXT_BYTES)
    memcpy(context, py_bytes_data_ptr(state_object), _MD5_CONTEXT_BYTES)
    digest = stack_alloc(16)
    _md5_final(context, digest)
    return py_bytes_new(digest, 16)
