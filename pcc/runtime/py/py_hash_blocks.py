"""Block compression for the standard library's hash modules.

``_sha1``, ``_sha2`` (SHA-384 and SHA-512), ``_sha3`` and ``_blake2`` keep
their buffering, padding and parameters in Python and hand whole blocks to
this port. A state is an immutable bytes object of little-endian words.
freestanding_digest has the blocks of MD5, SHA-1 and SHA-2.
"""

__pcc_runtime_port__ = True

from pcc.extern import c_abi_export, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    define_global_i64_array, free, global_addr, load_i8, load_i32, load_i64,
    logical_shift_left_i64, logical_shift_right_i64, malloc, memcpy, memset, null, ptr_add,
    ptr_is_null, stack_alloc, store_i8, store_i32, store_i64, unsigned_greater_i64,
)

py_bytes_len = extern("py_bytes_len", (c_ptr,), c_int64)
py_bytes_new = extern("py_bytes_new", (c_ptr, c_int64), c_ptr)
py_bytes_data_ptr = extern("py_bytes_data_ptr", (c_ptr,), c_ptr)
pcc_sha256_transform = extern("pcc_sha256_transform", (c_ptr, c_ptr), c_void)
pcc_md5_transform = extern("pcc_md5_transform", (c_ptr, c_ptr), c_void)
_sha1_block = extern("pcc_sha1_transform", (c_ptr, c_ptr), c_void)
_sha512_block = extern("pcc_sha512_transform", (c_ptr, c_ptr), c_void)
pcc_thread_safepoint = extern("pcc_thread_safepoint", (), c_void)

# FIPS 202 round constants, then for each step of the rho and pi cycle the
# destination lane and the rotation.
define_global_i64_array(
    "pcc_keccak_round_constants",
    0x1, 0x8082, -0x7fffffffffff7f76,
    -0x7fffffff7fff8000, 0x808b, 0x80000001,
    -0x7fffffff7fff7f7f, -0x7fffffffffff7ff7, 0x8a,
    0x88, 0x80008009, 0x8000000a,
    0x8000808b, -0x7fffffffffffff75, -0x7fffffffffff7f77,
    -0x7fffffffffff7ffd, -0x7fffffffffff7ffe, -0x7fffffffffffff80,
    0x800a, -0x7fffffff7ffffff6, -0x7fffffff7fff7f7f,
    -0x7fffffffffff7f80, 0x80000001, -0x7fffffff7fff7ff8,
)
define_global_i64_array(
    "pcc_keccak_cycle",
    0xa, 0x1, 0x7, 0x3, 0xb, 0x6, 0x11, 0xa, 0x12, 0xf, 0x3, 0x15,
    0x5, 0x1c, 0x10, 0x24, 0x8, 0x2d, 0x15, 0x37, 0x18, 0x2, 0x4, 0xe,
    0xf, 0x1b, 0x17, 0x29, 0x13, 0x38, 0xd, 0x8, 0xc, 0x19, 0x2, 0x2b,
    0x14, 0x3e, 0xe, 0x12, 0x16, 0x27, 0x9, 0x3d, 0x6, 0x14, 0x1, 0x2c,
)

# RFC 7693: the initial values of both functions and the message schedule.
define_global_i64_array(
    "pcc_blake2b_iv",
    0x6a09e667f3bcc908, -0x4498517a7b3558c5, 0x3c6ef372fe94f82b,
    -0x5ab00ac5a0e2c90f, 0x510e527fade682d1, -0x64fa9773d4c193e1,
    0x1f83d9abfb41bd6b, 0x5be0cd19137e2179,
)
define_global_i64_array(
    "pcc_blake2s_iv",
    0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a,
    0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19,
)
define_global_i64_array(
    "pcc_blake2_schedule",
    0x0, 0x1, 0x2, 0x3, 0x4, 0x5, 0x6, 0x7, 0x8, 0x9, 0xa, 0xb, 0xc, 0xd, 0xe, 0xf,
    0xe, 0xa, 0x4, 0x8, 0x9, 0xf, 0xd, 0x6, 0x1, 0xc, 0x0, 0x2, 0xb, 0x7, 0x5, 0x3,
    0xb, 0x8, 0xc, 0x0, 0x5, 0x2, 0xf, 0xd, 0xa, 0xe, 0x3, 0x6, 0x7, 0x1, 0x9, 0x4,
    0x7, 0x9, 0x3, 0x1, 0xd, 0xc, 0xb, 0xe, 0x2, 0x6, 0x5, 0xa, 0x4, 0x0, 0xf, 0x8,
    0x9, 0x0, 0x5, 0x7, 0x2, 0x4, 0xa, 0xf, 0xe, 0x1, 0xb, 0xc, 0x6, 0x8, 0x3, 0xd,
    0x2, 0xc, 0x6, 0xa, 0x0, 0xb, 0x8, 0x3, 0x4, 0xd, 0x7, 0x5, 0xf, 0xe, 0x1, 0x9,
    0xc, 0x5, 0x1, 0xf, 0xe, 0xd, 0x4, 0xa, 0x0, 0x7, 0x6, 0x3, 0x9, 0x2, 0x8, 0xb,
    0xd, 0xb, 0x7, 0xe, 0xc, 0x1, 0x3, 0x9, 0x5, 0x0, 0xf, 0x4, 0x8, 0x6, 0x2, 0xa,
    0x6, 0xf, 0xe, 0x9, 0xb, 0x3, 0x0, 0x8, 0xc, 0x2, 0xd, 0x7, 0x1, 0x4, 0xa, 0x5,
    0xa, 0x2, 0x8, 0x4, 0x7, 0x6, 0x1, 0x5, 0xf, 0xb, 0x9, 0xe, 0x3, 0xc, 0xd, 0x0,
)


def _rotr64(value: int, count: int) -> int:
    return logical_shift_right_i64(value, count) | logical_shift_left_i64(value, 64 - count)


def _rotr32(value: int, count: int) -> int:
    value = value & 0xFFFFFFFF
    return logical_shift_right_i64(value, count) | (logical_shift_left_i64(value, 32 - count) & 0xFFFFFFFF)


def _big_word(data, offset: int, size: int) -> int:
    word: int = 0
    index: int = 0
    while index < size:
        word = logical_shift_left_i64(word, 8) | (load_i8(data, offset + index) & 255)
        index = index + 1
    return word


def _keccak_permute(state, columns) -> None:
    constants = global_addr("pcc_keccak_round_constants")
    cycle = global_addr("pcc_keccak_cycle")
    turn: int = 0
    while turn < 24:
        # theta
        x: int = 0
        while x < 5:
            store_i64(columns, x * 8,
                      load_i64(state, x * 8) ^ load_i64(state, x * 8 + 40) ^ load_i64(state, x * 8 + 80)
                      ^ load_i64(state, x * 8 + 120) ^ load_i64(state, x * 8 + 160))
            x = x + 1
        x = 0
        while x < 5:
            before: int = x + 4
            if before > 4:
                before = before - 5
            after: int = x + 1
            if after > 4:
                after = 0
            change: int = load_i64(columns, before * 8) ^ _rotr64(load_i64(columns, after * 8), 63)
            lane: int = x * 8
            while lane < 200:
                store_i64(state, lane, load_i64(state, lane) ^ change)
                lane = lane + 40
            x = x + 1
        # rho and pi
        moving: int = load_i64(state, 8)
        step: int = 0
        while step < 24:
            lane = load_i64(cycle, step * 16) * 8
            count: int = load_i64(cycle, step * 16 + 8)
            kept: int = load_i64(state, lane)
            store_i64(state, lane, _rotr64(moving, 64 - count))
            moving = kept
            step = step + 1
        # chi
        row: int = 0
        while row < 200:
            a: int = load_i64(state, row)
            b: int = load_i64(state, row + 8)
            c: int = load_i64(state, row + 16)
            d: int = load_i64(state, row + 24)
            e: int = load_i64(state, row + 32)
            store_i64(state, row, a ^ ((~b) & c))
            store_i64(state, row + 8, b ^ ((~c) & d))
            store_i64(state, row + 16, c ^ ((~d) & e))
            store_i64(state, row + 24, d ^ ((~e) & a))
            store_i64(state, row + 32, e ^ ((~a) & b))
            row = row + 40
        # iota
        store_i64(state, 0, load_i64(state, 0) ^ load_i64(constants, turn * 8))
        turn = turn + 1


def _keccak_block(state, block, rate: int, columns) -> None:
    offset: int = 0
    while offset < rate:
        store_i64(state, offset, load_i64(state, offset) ^ load_i64(block, offset))
        offset = offset + 8
    _keccak_permute(state, columns)


def _mix_64(work, a: int, b: int, c: int, d: int, x: int, y: int) -> None:
    va: int = load_i64(work, a) + load_i64(work, b) + x
    vd: int = _rotr64(load_i64(work, d) ^ va, 32)
    vc: int = load_i64(work, c) + vd
    vb: int = _rotr64(load_i64(work, b) ^ vc, 24)
    va = va + vb + y
    vd = _rotr64(vd ^ va, 16)
    vc = vc + vd
    store_i64(work, a, va)
    store_i64(work, b, _rotr64(vb ^ vc, 63))
    store_i64(work, c, vc)
    store_i64(work, d, vd)


def _mix_32(work, a: int, b: int, c: int, d: int, x: int, y: int) -> None:
    va: int = (load_i64(work, a) + load_i64(work, b) + x) & 0xFFFFFFFF
    vd: int = _rotr32(load_i64(work, d) ^ va, 16)
    vc: int = (load_i64(work, c) + vd) & 0xFFFFFFFF
    vb: int = _rotr32(load_i64(work, b) ^ vc, 12)
    va = (va + vb + y) & 0xFFFFFFFF
    vd = _rotr32(vd ^ va, 8)
    vc = (vc + vd) & 0xFFFFFFFF
    store_i64(work, a, va)
    store_i64(work, b, _rotr32(vb ^ vc, 7))
    store_i64(work, c, vc)
    store_i64(work, d, vd)


def _blake2_rounds(work, words, rounds: int, wide: int) -> None:
    schedule = global_addr("pcc_blake2_schedule")
    turn: int = 0
    row: int = 0
    while turn < rounds:
        part: int = 0
        while part < 8:
            x: int = load_i64(words, load_i64(schedule, row * 128 + part * 16) * 8)
            y: int = load_i64(words, load_i64(schedule, row * 128 + part * 16 + 8) * 8)
            a: int = (part & 3) * 8
            shift: int = 0
            if part > 3:
                shift = 8
            b: int = 32 + ((a + shift) & 31)
            c: int = 64 + ((a + shift * 2) & 31)
            d: int = 96 + ((a + shift * 3) & 31)
            if wide != 0:
                _mix_64(work, a, b, c, d, x, y)
            else:
                _mix_32(work, a, b, c, d, x, y)
            part = part + 1
        turn = turn + 1
        row = row + 1
        if row == 10:
            row = 0


def _blake2b_block(state, block, count: int, work) -> None:
    # state: eight chain words, the 128-bit counter, two finalisation words.
    low: int = load_i64(state, 64) + count
    if unsigned_greater_i64(count, low):
        store_i64(state, 72, load_i64(state, 72) + 1)
    store_i64(state, 64, low)
    iv = global_addr("pcc_blake2b_iv")
    memcpy(work, state, 64)
    memcpy(ptr_add(work, 64), iv, 64)
    index: int = 0
    while index < 4:
        store_i64(work, 96 + index * 8, load_i64(iv, 32 + index * 8) ^ load_i64(state, 64 + index * 8))
        index = index + 1
    _blake2_rounds(work, block, 12, 1)
    index = 0
    while index < 64:
        store_i64(state, index, load_i64(state, index) ^ load_i64(work, index) ^ load_i64(work, index + 64))
        index = index + 8


def _blake2s_block(state, block, count: int, work, words) -> None:
    # state: eight chain words, the 64-bit counter, two finalisation words.
    low: int = (load_i32(state, 32) & 0xFFFFFFFF) + count
    if low > 0xFFFFFFFF:
        store_i32(state, 36, (load_i32(state, 36) + 1) & 0xFFFFFFFF)
        low = low & 0xFFFFFFFF
    store_i32(state, 32, low)
    iv = global_addr("pcc_blake2s_iv")
    index: int = 0
    while index < 8:
        store_i64(work, index * 8, load_i32(state, index * 4) & 0xFFFFFFFF)
        store_i64(work, index * 8 + 64, load_i64(iv, index * 8))
        index = index + 1
    index = 0
    while index < 4:
        store_i64(work, 96 + index * 8,
                  load_i64(iv, 32 + index * 8) ^ (load_i32(state, 32 + index * 4) & 0xFFFFFFFF))
        index = index + 1
    index = 0
    while index < 16:
        store_i64(words, index * 8, load_i32(block, index * 4) & 0xFFFFFFFF)
        index = index + 1
    _blake2_rounds(work, words, 10, 0)
    index = 0
    while index < 8:
        store_i32(state, index * 4,
                  (load_i32(state, index * 4) ^ load_i64(work, index * 8) ^ load_i64(work, index * 8 + 64))
                  & 0xFFFFFFFF)
        index = index + 1


@c_abi_export("py_hash_blocks")
def py_hash_blocks(kind: int, state_object, data_object, detail: int):
    """The state after the whole blocks of ``data``.

    kind      function     state bytes   detail
    1         SHA-1        20            -
    2         SHA-512      64            -
    3         Keccak       200           the rate in bytes
    4         BLAKE2b      96            0, or 1 + the bytes a last block holds
    5         BLAKE2s      48            the same
    """
    size: int = py_bytes_len(state_object)
    length: int = py_bytes_len(data_object)
    block_size: int = 128
    if kind == 1 or kind == 5:
        block_size = 64
    elif kind == 3:
        block_size = detail
    if size > 200 or block_size < 8 or block_size > 200:
        return null()
    state = stack_alloc(200)
    memcpy(state, py_bytes_data_ptr(state_object), size)
    work = stack_alloc(640)
    words = stack_alloc(128)
    # The compression never allocates, so the input stays where it is.
    data = py_bytes_data_ptr(data_object)
    count: int = block_size
    if kind > 3 and detail != 0:
        count = detail - 1
    offset: int = 0
    while length - offset >= block_size:
        block = ptr_add(data, offset)
        if kind == 1:
            _sha1_block(state, block)
        elif kind == 2:
            _sha512_block(state, block)
        elif kind == 3:
            _keccak_block(state, block, block_size, work)
        elif kind == 4:
            _blake2b_block(state, block, count, work)
        else:
            _blake2s_block(state, block, count, work, words)
        offset = offset + block_size
    return py_bytes_new(state, size)


def _hmac_link(kind: int, start, value, size: int, state, block, work) -> None:
    """Overwrite ``value`` with the digest of the keyed block and ``value``."""
    block_size: int = 64
    if kind == 2:
        block_size = 128
    memcpy(state, start, 64)
    memset(block, 0, block_size)
    memcpy(block, value, size)
    store_i8(block, size, 0x80)
    bits: int = (block_size + size) * 8
    if kind == 7:
        store_i64(block, 56, bits)
        pcc_md5_transform(state, block)
        store_i32(value, 0, load_i64(state, 0))
        store_i32(value, 4, load_i64(state, 8))
        store_i32(value, 8, load_i64(state, 16))
        store_i32(value, 12, load_i64(state, 24))
        return
    store_i8(block, block_size - 1, bits & 255)
    store_i8(block, block_size - 2, logical_shift_right_i64(bits, 8) & 255)
    word: int = 4
    if kind == 1:
        _sha1_block(state, block)
    elif kind == 6:
        pcc_sha256_transform(state, block)
    else:
        _sha512_block(state, block)
        word = 8
    index: int = 0
    while index < size:
        store_i8(value, index, load_i8(state, index ^ (word - 1)))
        index = index + 1


@c_abi_export("py_hash_hmac_iterations")
def py_hash_hmac_iterations(kind: int, inner_object, outer_object, value_object, count: int):
    """PBKDF2's xor of ``value`` and the ``count`` HMACs that follow it.

    The states have absorbed the inner and the outer key block. ``kind`` is
    1 or 2 as for py_hash_blocks, 6 for SHA-256 and 7 for MD5.
    """
    size: int = py_bytes_len(value_object)
    if size > 64:
        return null()
    inner = stack_alloc(64)
    outer = stack_alloc(64)
    value = stack_alloc(64)
    total = stack_alloc(64)
    state = stack_alloc(144)
    block = stack_alloc(128)
    work = stack_alloc(640)
    start: int = 64
    if kind == 1:
        start = 20
    elif kind == 6 or kind == 7:
        start = 32
    memset(inner, 0, 64)
    memset(outer, 0, 64)
    memset(total, 0, 64)
    memcpy(inner, py_bytes_data_ptr(inner_object), start)
    memcpy(outer, py_bytes_data_ptr(outer_object), start)
    memset(value, 0, 64)
    memcpy(value, py_bytes_data_ptr(value_object), size)
    memcpy(total, value, 64)
    done: int = 0
    while done < count:
        _hmac_link(kind, inner, value, size, state, block, work)
        _hmac_link(kind, outer, value, size, state, block, work)
        index: int = 0
        while index < 64:
            store_i64(total, index, load_i64(total, index) ^ load_i64(value, index))
            index = index + 8
        done = done + 1
        if (done & 1023) == 0:
            # Only raw copies are live here; let a collection stop the thread.
            pcc_thread_safepoint()
    return py_bytes_new(total, size)


def _salsa20_8(block, work) -> None:
    """RFC 7914 section 3 over sixteen 32-bit words."""
    memcpy(work, block, 64)
    turn: int = 0
    while turn < 4:
        part: int = 0
        while part < 8:
            # Columns step by 16 bytes from the diagonal, rows by 4.
            line: int = part & 3
            a: int = line * 20
            b: int = 0
            c: int = 0
            d: int = 0
            if part < 4:
                b = (a + 16) & 63
                c = (a + 32) & 63
                d = (a + 48) & 63
            else:
                base: int = line * 16
                b = base + ((a + 4) & 15)
                c = base + ((a + 8) & 15)
                d = base + ((a + 12) & 15)
            va: int = load_i32(work, a) & 0xFFFFFFFF
            vb: int = load_i32(work, b) & 0xFFFFFFFF
            vc: int = load_i32(work, c) & 0xFFFFFFFF
            vd: int = load_i32(work, d) & 0xFFFFFFFF
            vb = vb ^ _rotr32(va + vd, 25)
            vc = vc ^ _rotr32(vb + va, 23)
            vd = vd ^ _rotr32(vc + vb, 19)
            va = va ^ _rotr32(vd + vc, 14)
            store_i32(work, a, va)
            store_i32(work, b, vb)
            store_i32(work, c, vc)
            store_i32(work, d, vd)
            part = part + 1
        turn = turn + 1
    index: int = 0
    while index < 64:
        store_i32(block, index, (load_i32(block, index) + load_i32(work, index)) & 0xFFFFFFFF)
        index = index + 4


def _scrypt_block_mix(source, target, r: int, carry, work) -> None:
    memcpy(carry, ptr_add(source, 128 * r - 64), 64)
    index: int = 0
    while index < 2 * r:
        word: int = 0
        while word < 64:
            store_i64(carry, word, load_i64(carry, word) ^ load_i64(source, index * 64 + word))
            word = word + 8
        _salsa20_8(carry, work)
        place: int = logical_shift_right_i64(index, 1)
        if (index & 1) != 0:
            place = place + r
        memcpy(ptr_add(target, place * 64), carry, 64)
        index = index + 1


@c_abi_export("py_hash_scrypt_mix")
def py_hash_scrypt_mix(block_object, n: int, r: int):
    """scryptROMix over 128 * r bytes with n table rows, or NULL without memory."""
    size: int = 128 * r
    if py_bytes_len(block_object) != size:
        return null()
    table = malloc(size * (n + 2))
    if ptr_is_null(table):
        return null()
    first = ptr_add(table, size * n)
    second = ptr_add(first, size)
    carry = stack_alloc(64)
    work = stack_alloc(64)
    memcpy(first, py_bytes_data_ptr(block_object), size)
    row: int = 0
    while row < n:
        memcpy(ptr_add(table, row * size), first, size)
        _scrypt_block_mix(first, second, r, carry, work)
        memcpy(first, second, size)
        row = row + 1
        if (row & 63) == 0:
            pcc_thread_safepoint()
    row = 0
    while row < n:
        chosen = ptr_add(table, (load_i64(first, size - 64) & (n - 1)) * size)
        word: int = 0
        while word < size:
            store_i64(first, word, load_i64(first, word) ^ load_i64(chosen, word))
            word = word + 8
        _scrypt_block_mix(first, second, r, carry, work)
        memcpy(first, second, size)
        row = row + 1
        if (row & 63) == 0:
            pcc_thread_safepoint()
    result = py_bytes_new(first, size)
    free(table)
    return result
