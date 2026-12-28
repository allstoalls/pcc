"""Tuple slice split out from py_tuple.

Keep ``py_tuple_slice`` in its own archive member so ordinary tuple
construction, indexing, len, concat, and compare paths do not force tuple
slicing into user-runtime executables.
"""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import C_POINTER_SIZE, PYTUPLEOBJECT_ITEMS_OFFSET, PY_TYPE_TUPLE

from pcc.extern import c_abi_export, c_int32, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    cstr,
    global_load_ptr,
    is_tagged_int,
    load_i32,
    load_i64,
    malloc,
    null,
    ptr_add,
    ptr_eq,
    ptr_is_null,
    ptr_to_int,
    untag_int,
)


py_method_bound_i64 = extern("py_method_bound_i64", (c_ptr, c_int64), c_int64)
py_obj_slice = extern("py_obj_slice", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_raise_zero_slice_step = extern("py_raise_zero_slice_step", (), c_void)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_incref = extern("py_incref", (c_ptr,), c_void)
pcc_gc_share_run = extern("pcc_gc_share_run", (c_ptr, c_int64, c_int64, c_ptr), c_void)
pcc_slice_count = extern("pcc_slice_count", (c_int64, c_int64, c_int64), c_int64)
pcc_tuple_track_if_needed = extern("pcc_tuple_track_if_needed", (c_ptr, c_int64), c_void)
_pcc_debug_bad_incref = extern("pcc_debug_bad_incref", (c_ptr, c_int32), c_void)
getenv = extern("pcc_platform_getenv", (c_ptr,), c_ptr)


def _debug_bad_container(o, code: int) -> None:
    if ptr_is_null(getenv(cstr("PCC_DEBUG_RUNTIME"))) == 0:
        _pcc_debug_bad_incref(o, code)


pcc_gc_pointer_is_managed = extern(
    "pcc_gc_pointer_is_managed", (c_ptr,), c_int64
)


def _ptr_can_have_header(o) -> bool:
    return pcc_gc_pointer_is_managed(o) != 0


def _ptr_is_tuple(o) -> bool:
    if not _ptr_can_have_header(o):
        return False
    return load_i32(o, 8) == PY_TYPE_TUPLE


def _tuple_is_sane(tuple_ptr, code: int) -> bool:
    if ptr_is_null(tuple_ptr) != 0:
        return False
    if not _ptr_is_tuple(tuple_ptr):
        _debug_bad_container(tuple_ptr, code)
        return False
    length: int = load_i64(tuple_ptr, 16)
    if length < 0:
        _debug_bad_container(tuple_ptr, code)
        return False
    if length > 134217728:
        _debug_bad_container(tuple_ptr, code)
        return False
    return True


def _is_none_or_null(o) -> int:
    if ptr_is_null(o):
        return 1
    if ptr_eq(o, global_load_ptr("py_None")):
        return 1
    return 0


@c_abi_export("py_tuple_slice")
def py_tuple_slice(tuple_ptr, lo, hi, step):
    if ptr_is_null(tuple_ptr) == 0 and _ptr_can_have_header(tuple_ptr) and not _ptr_is_tuple(tuple_ptr):
        # The static type tuple also covers a namedtuple or another subclass.
        return py_obj_slice(tuple_ptr, lo, hi, step)
    if not _tuple_is_sane(tuple_ptr, -134):
        return null()
    length: int = load_i64(tuple_ptr, 16)

    step_v: int = 1
    if _is_none_or_null(step) == 0:
        step_v = py_method_bound_i64(step, 0)
        if py_err_occurred() != 0:
            return null()
        if step_v == 0:
            py_raise_zero_slice_step()
            return null()

    lo_v: int = 0
    hi_v: int = length
    if step_v > 0:
        if _is_none_or_null(lo) != 0:
            lo_v = 0
        else:
            lo_v = py_method_bound_i64(lo, 0)
            if py_err_occurred() != 0:
                return null()
        if _is_none_or_null(hi) != 0:
            hi_v = length
        else:
            hi_v = py_method_bound_i64(hi, 0)
            if py_err_occurred() != 0:
                return null()
    else:
        if _is_none_or_null(lo) != 0:
            lo_v = length - 1
        else:
            lo_v = py_method_bound_i64(lo, 0)
            if py_err_occurred() != 0:
                return null()
        if _is_none_or_null(hi) != 0:
            hi_v = -1
        else:
            hi_v = py_method_bound_i64(hi, 0)
            if py_err_occurred() != 0:
                return null()

    if step_v > 0:
        if lo_v < 0:
            lo_v = lo_v + length
            if lo_v < 0:
                lo_v = 0
        if lo_v > length:
            lo_v = length
        if hi_v < 0:
            hi_v = hi_v + length
            if hi_v < 0:
                hi_v = 0
        if hi_v > length:
            hi_v = length
    else:
        if lo_v < 0:
            lo_v = lo_v + length
            if lo_v < 0:
                lo_v = -1
        if lo_v >= length:
            lo_v = length - 1
        if hi_v < 0:
            if _is_none_or_null(hi) != 0:
                hi_v = -1
            else:
                hi_v = hi_v + length
                if hi_v < 0:
                    hi_v = -1
        if hi_v >= length:
            hi_v = length - 1

    count: int = pcc_slice_count(lo_v, hi_v, step_v)
    if step_v == 1 and count == length:
        # The whole of a tuple is the tuple, as in CPython.
        py_incref(tuple_ptr)
        return tuple_ptr
    out = py_tuple_new(count)
    if ptr_is_null(out):
        return null()
    # The items of a tuple do not change, so no lock keeps them.
    source = ptr_add(tuple_ptr, PYTUPLEOBJECT_ITEMS_OFFSET + lo_v * C_POINTER_SIZE)
    items = ptr_add(out, PYTUPLEOBJECT_ITEMS_OFFSET)
    if step_v == 1:
        pcc_gc_share_run(source, count, 1, items)
    else:
        index: int = 0
        while index < count:
            pcc_gc_share_run(ptr_add(source, index * step_v * C_POINTER_SIZE), 1, 1, ptr_add(items, index * C_POINTER_SIZE))
            index = index + 1
    pcc_tuple_track_if_needed(out, count)
    return out
