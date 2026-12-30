"""Create an owned str with a known or deferred character count."""

__pcc_runtime_port__ = True

from pcc.extern import extern, c_abi_export, c_int32, c_int64, c_ptr, c_void
from pcc.runtime.py.py_abi_constants import (
    PYOBJECTHEADER_REFCOUNT_OFFSET,
    PYOBJECTHEADER_TYPE_TAG_OFFSET,
    PYSTROBJECT_BYTE_LEN_OFFSET,
    PYSTROBJECT_CP_LEN_OFFSET,
    PYSTROBJECT_DATA_OFFSET,
    PYSTROBJECT_HASH_OFFSET,
    PYSTROBJECT_SIZE,
    PY_TYPE_STR,
)
from pcc.unsafe import (
    memmove,
    null,
    ptr_add,
    ptr_is_null,
    store_i8,
    store_i32,
    store_i64,
)

pcc_gc_alloc = extern("pcc_gc_alloc", (c_int64, c_int32, c_int32), c_ptr)
pcc_ascii_image_text = extern("pcc_ascii_image_text", (c_ptr, c_int64), c_ptr)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)


def _str_new(utf8, byte_len: int, characters: int):
    """NEW str, or NULL with MemoryError."""
    s = null()
    if 0 <= byte_len and byte_len <= 9223372036854775807 - PYSTROBJECT_SIZE - 1:
        s = pcc_gc_alloc(PYSTROBJECT_SIZE + byte_len + 1, PY_TYPE_STR, 0)
    if ptr_is_null(s) != 0:
        py_raise_owned(py_exc_new(19, null()))  # PY_EXC_MEMORYERROR
        return null()
    store_i64(s, PYOBJECTHEADER_REFCOUNT_OFFSET, 1)
    store_i32(s, PYOBJECTHEADER_TYPE_TAG_OFFSET, PY_TYPE_STR)
    store_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET, byte_len)
    store_i64(s, PYSTROBJECT_CP_LEN_OFFSET, characters)
    store_i64(s, PYSTROBJECT_HASH_OFFSET, -1)
    store_i8(s, PYSTROBJECT_DATA_OFFSET + byte_len, 0)
    if ptr_is_null(utf8) == 0 and byte_len > 0:
        memmove(ptr_add(s, PYSTROBJECT_DATA_OFFSET), utf8, byte_len)
    return s


@c_abi_export("py_str_new")
def py_str_new(utf8, byte_len: int):
    if byte_len < 0:
        byte_len = 0
    if byte_len == 0 or (byte_len == 1 and ptr_is_null(utf8) == 0):
        # Without data the caller writes the byte, so it needs its own str.
        shared = pcc_ascii_image_text(utf8, byte_len)
        if ptr_is_null(shared) == 0:
            return shared
    return _str_new(utf8, byte_len, -1)


@c_abi_export("py_str_new_ascii")
def py_str_new_ascii(data, byte_len: int):
    """The producer guarantees ASCII. With NULL it fills the data before publication."""
    return _str_new(data, byte_len, byte_len)
