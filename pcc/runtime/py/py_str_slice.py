"""String slicing split out from py_str_accessors.

Common string indexing and length helpers stay in ``py_str_accessors.py``.
``py_str_slice`` is separated so generic getitem dispatch does not pull the
slicing implementation into executables that only index strings.
"""

__pcc_runtime_port__ = True

from pcc.extern import c_abi_export, c_int32, c_int64, c_ptr, c_void, extern
from pcc.runtime.py.py_abi_constants import PYOBJECTHEADER_TYPE_TAG_OFFSET, PYSTROBJECT_BYTE_LEN_OFFSET, PYSTROBJECT_CP_LEN_OFFSET, PYSTROBJECT_DATA_OFFSET, PYSTROBJECT_HASH_OFFSET, PYSTROBJECT_SIZE, PY_TYPE_INT, PY_TYPE_STR
from pcc.unsafe import (
    free,
    global_load_ptr,
    is_tagged_int,
    load_i8,
    load_i32,
    load_i64,
    malloc,
    memmove,
    null,
    ptr_add,
    ptr_eq,
    ptr_is_null,
    store_i8,
    store_i64,
)


pcc_ascii_image_text = extern("pcc_ascii_image_text", (c_ptr, c_int64), c_ptr)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
py_str_unchanged = extern("py_str_unchanged", (c_ptr,), c_ptr)
py_str_len = extern("py_str_len", (c_ptr,), c_int64)
py_str_byte_offset = extern("py_str_byte_offset", (c_ptr, c_int64), c_int64)
py_obj_slice = extern("py_obj_slice", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
py_raise_zero_slice_step = extern("py_raise_zero_slice_step", (), c_void)
py_method_bound_i64 = extern("py_method_bound_i64", (c_ptr, c_int64), c_int64)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
pcc_gc_alloc = extern("pcc_gc_alloc", (c_int64, c_int32, c_int32), c_ptr)


def _str_alloc(byte_len: int):
    """NEW str of ``byte_len`` bytes still to be filled, or NULL with MemoryError."""
    s = null()
    if 0 <= byte_len and byte_len <= 9223372036854775807 - 41:
        s = pcc_gc_alloc(PYSTROBJECT_SIZE + byte_len + 1, PY_TYPE_STR, 0)
    if ptr_is_null(s) != 0:
        py_raise_owned(py_exc_new(19, null()))  # PY_EXC_MEMORYERROR
        return null()
    store_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET, byte_len)
    store_i64(s, PYSTROBJECT_CP_LEN_OFFSET, -1)
    store_i64(s, PYSTROBJECT_HASH_OFFSET, -1)
    store_i8(s, PYSTROBJECT_DATA_OFFSET + byte_len, 0)
    return s


def _utf8_codepoint_byte_len(s, byte_off: int) -> int:
    byte_len: int = load_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET)
    if byte_off < 0:
        return 0
    if byte_off >= byte_len:
        return 0
    b: int = load_i8(ptr_add(s, PYSTROBJECT_DATA_OFFSET), byte_off) & 255
    if (b & 128) == 0:
        return 1
    if (b & 224) == 192:
        return 2
    if (b & 240) == 224:
        return 3
    if (b & 248) == 240:
        return 4
    return 1


def _clamp_slice_index(i: int, cp_len: int) -> int:
    if i < 0:
        i = i + cp_len
        if i < 0:
            i = 0
    elif i > cp_len:
        i = cp_len
    return i


def _is_none_or_null(obj) -> int:
    if ptr_is_null(obj) != 0:
        return 1
    if ptr_eq(obj, global_load_ptr("py_None")) != 0:
        return 1
    return 0


def _str_from_range(data, n: int):
    if n <= 1:
        shared = pcc_ascii_image_text(data, n)
        if ptr_is_null(shared) == 0:
            return shared
    out = _str_alloc(n)
    if ptr_is_null(out) != 0:
        return null()
    if n > 0:
        memmove(ptr_add(out, PYSTROBJECT_DATA_OFFSET), data, n)
    return out


def _type_of(obj) -> int:
    if is_tagged_int(obj) != 0:
        return PY_TYPE_INT
    return load_i32(obj, PYOBJECTHEADER_TYPE_TAG_OFFSET)


@c_abi_export("py_str_slice")
def py_str_slice(s, lo, hi, step):
    if ptr_is_null(s) != 0:
        return null()
    if _type_of(s) != PY_TYPE_STR:
        # A subclass instance slices through its class's __getitem__.
        return py_obj_slice(s, lo, hi, step)
    cp_len: int = py_str_len(s)
    step_v: int = 1
    if _is_none_or_null(step) == 0:
        step_v = py_method_bound_i64(step, 1)
        if py_err_occurred() != 0:
            return null()
    if step_v == 0:
        py_raise_zero_slice_step()
        return null()

    if step_v > 0:
        lo_v: int = 0
        hi_v: int = cp_len
        if _is_none_or_null(lo) == 0:
            lo_v = py_method_bound_i64(lo, 0)
            if py_err_occurred() != 0:
                return null()
        if _is_none_or_null(hi) == 0:
            hi_v = py_method_bound_i64(hi, cp_len)
            if py_err_occurred() != 0:
                return null()
        lo_v = _clamp_slice_index(lo_v, cp_len)
        hi_v = _clamp_slice_index(hi_v, cp_len)
        if lo_v >= hi_v:
            return py_str_new(null(), 0)

        if step_v == 1:
            if lo_v == 0 and hi_v == cp_len:
                return py_str_unchanged(s)
            bo_lo: int = py_str_byte_offset(s, lo_v)
            bo_hi: int = py_str_byte_offset(s, hi_v)
            part = _str_from_range(ptr_add(ptr_add(s, PYSTROBJECT_DATA_OFFSET), bo_lo), bo_hi - bo_lo)
            if ptr_is_null(part) == 0:
                store_i64(part, PYSTROBJECT_CP_LEN_OFFSET, hi_v - lo_v)
            return part

        bo_lo2: int = py_str_byte_offset(s, lo_v)
        bo_hi2: int = py_str_byte_offset(s, hi_v)
        cap: int = bo_hi2 - bo_lo2
        out = _str_alloc(cap)
        if ptr_is_null(out) != 0:
            return null()
        src = ptr_add(s, PYSTROBJECT_DATA_OFFSET)
        dst = ptr_add(out, PYSTROBJECT_DATA_OFFSET)
        out_bytes: int = 0
        out_cps: int = 0
        cp_index: int = lo_v
        bpos: int = bo_lo2
        next_target: int = lo_v
        while bpos < bo_hi2:
            w: int = _utf8_codepoint_byte_len(s, bpos)
            if cp_index == next_target:
                memmove(ptr_add(dst, out_bytes), ptr_add(src, bpos), w)
                out_bytes = out_bytes + w
                out_cps = out_cps + 1
                next_target = next_target + step_v
            bpos = bpos + w
            cp_index = cp_index + 1
        store_i64(out, PYSTROBJECT_BYTE_LEN_OFFSET, out_bytes)
        store_i8(dst, out_bytes, 0)
        store_i64(out, PYSTROBJECT_CP_LEN_OFFSET, out_cps)
        return out

    default_lo: int = cp_len - 1
    default_hi: int = -1
    lo_v2: int = default_lo
    hi_v2: int = default_hi
    if _is_none_or_null(lo) == 0:
        lo_v2 = py_method_bound_i64(lo, default_lo)
        if py_err_occurred() != 0:
            return null()
    if _is_none_or_null(hi) == 0:
        hi_v2 = py_method_bound_i64(hi, default_hi)
        if py_err_occurred() != 0:
            return null()

    if lo_v2 < 0:
        lo_v2 = lo_v2 + cp_len
    if lo_v2 >= cp_len:
        lo_v2 = cp_len - 1
    if lo_v2 < 0:
        return py_str_new(null(), 0)

    if _is_none_or_null(hi) == 0:
        if hi_v2 < 0:
            hi_v2 = hi_v2 + cp_len
        if hi_v2 < -1:
            hi_v2 = -1
        if hi_v2 > cp_len:
            hi_v2 = cp_len

    if lo_v2 <= hi_v2:
        return py_str_new(null(), 0)

    span: int = lo_v2 - hi_v2
    pos_step: int = -step_v
    out_n: int = (span + pos_step - 1) // pos_step
    cp_off = malloc((cp_len + 1) * 8)
    if ptr_is_null(cp_off) != 0:
        return null()

    src2 = ptr_add(s, PYSTROBJECT_DATA_OFFSET)
    byte_len: int = load_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET)
    cp: int = 0
    i: int = 0
    while i < byte_len:
        b: int = load_i8(src2, i) & 255
        if (b & 192) != 128:
            store_i64(cp_off, cp * 8, i)
            cp = cp + 1
        i = i + 1
    store_i64(cp_off, cp_len * 8, byte_len)

    out2 = _str_alloc(byte_len)
    if ptr_is_null(out2) != 0:
        free(cp_off)
        return null()
    dst2 = ptr_add(out2, PYSTROBJECT_DATA_OFFSET)
    out_bytes2: int = 0
    k: int = 0
    while k < out_n:
        cp_idx: int = lo_v2 + step_v * k
        start: int = load_i64(cp_off, cp_idx * 8)
        end: int = load_i64(cp_off, (cp_idx + 1) * 8)
        width: int = end - start
        memmove(ptr_add(dst2, out_bytes2), ptr_add(src2, start), width)
        out_bytes2 = out_bytes2 + width
        k = k + 1
    store_i64(out2, PYSTROBJECT_BYTE_LEN_OFFSET, out_bytes2)
    store_i8(dst2, out_bytes2, 0)
    store_i64(out2, PYSTROBJECT_CP_LEN_OFFSET, out_n)
    free(cp_off)
    return out2
