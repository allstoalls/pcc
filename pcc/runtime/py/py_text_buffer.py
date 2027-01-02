"""UTF-8 transforms and explicitly owned text buffers for source languages.

Replacement borrows all spans for the duration of one call. The three storage
operations below it may allocate or free and have a separate ownership ABI.
"""

__pcc_runtime_port__ = True

from pcc.extern import c_abi_typed_export, c_int64, c_ptr, extern
from pcc.unsafe import (
    free, load_i64, load_ptr, malloc, memcpy, null, ptr_add, ptr_is_null,
    realloc, store_i64, store_ptr,
)

_capacity = extern("pcc_buffer_capacity", (c_int64, c_int64, c_int64, c_int64), c_int64)
_advance = extern("pcc_utf8_advance", (c_ptr, c_int64, c_int64, c_int64), c_int64)
_replace_bytes = extern("pcc_buffer_replace", (c_ptr, c_int64, c_ptr, c_int64, c_ptr, c_int64,
                                              c_ptr, c_int64, c_int64, c_int64), c_int64)


@c_abi_typed_export("pcc_utf8_replace", "i64",
                    ("ptr", "i64", "ptr", "i64", "ptr", "i64", "ptr", "i64", "i64"))
def utf8_replace(dst: c_ptr, room: int, data: c_ptr, n: int, old: c_ptr, m: int,
                 new: c_ptr, k: int, limit: int) -> int:
    """A zero-length match inserts at rune boundaries, including both ends."""
    if m != 0:
        return _replace_bytes(dst, room, data, n, old, m, new, k, limit, 1)
    if n < 0 or room < n or k < 0 or limit < 0:
        return -1
    source: int = 0
    used: int = 0
    spare: int = room - n
    while limit > 0:
        if k > spare:
            return -1
        if k > 0 and not ptr_is_null(dst):
            memcpy(ptr_add(dst, used), new, k)
        used += k
        spare -= k
        limit -= 1
        if source == n:
            return used
        end: int = _advance(data, n, source, 1)
        if not ptr_is_null(dst):
            memcpy(ptr_add(dst, used), ptr_add(data, source), end - source)
        used += end - source
        source = end
    if source < n and not ptr_is_null(dst):
        memcpy(ptr_add(dst, used), ptr_add(data, source), n - source)
    return used + (n - source)


# Owned UTF-8 local. The caller initializes the three words to zero, passes
# disjoint input slices and drops the allocation on every normal return.
@c_abi_typed_export("pcc_string_reserve", "i64", ("ptr", "i64"))
def string_reserve(slot: c_ptr, extra: int) -> int:
    length: int = load_i64(slot, 8)
    room: int = load_i64(slot, 16)
    if extra < 0 or extra > 9223372036854775807 - length:
        return -1
    needed: int = length + extra
    if needed <= room:
        return 0
    grown: int = _capacity(room, needed, 0, 9223372036854775807)
    if grown < 8:
        grown = 8
    before = load_ptr(slot, 0)
    after = malloc(grown) if ptr_is_null(before) else realloc(before, grown)
    if ptr_is_null(after):
        return -1
    store_ptr(slot, 0, after)
    store_i64(slot, 16, grown)
    return 0


@c_abi_typed_export("pcc_string_append", "i64", ("ptr", "ptr", "i64"))
def string_append(slot: c_ptr, data: c_ptr, n: int) -> int:
    if string_reserve(slot, n) < 0:
        return -1
    if n > 0:
        length: int = load_i64(slot, 8)
        memcpy(ptr_add(load_ptr(slot, 0), length), data, n)
        store_i64(slot, 8, length + n)
    return 0


@c_abi_typed_export("pcc_string_drop", "void", ("ptr",))
def string_drop(slot: c_ptr) -> None:
    data = load_ptr(slot, 0)
    if not ptr_is_null(data):
        store_ptr(slot, 0, null())
        store_i64(slot, 8, 0)
        store_i64(slot, 16, 0)
        free(data)
