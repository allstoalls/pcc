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
    load_i32,
    load_i64,
    null,
    ptr_add,
    ptr_is_null,
    stack_alloc,
)


py_obj_slice = extern("py_obj_slice", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_incref = extern("py_incref", (c_ptr,), c_void)
pcc_gc_share_run = extern("pcc_gc_share_run", (c_ptr, c_int64, c_int64, c_ptr), c_void)
pcc_gc_share_steps = extern("pcc_gc_share_steps", (c_ptr, c_int64, c_int64, c_ptr, c_int64), c_void)
pcc_slice_numbers = extern("pcc_slice_numbers", (c_ptr, c_ptr, c_ptr, c_ptr), c_int64)
pcc_slice_places = extern("pcc_slice_places", (c_ptr, c_int64, c_ptr), c_int64)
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


@c_abi_export("py_tuple_slice")
def py_tuple_slice(tuple_ptr, lo, hi, step):
    if ptr_is_null(tuple_ptr) == 0 and _ptr_can_have_header(tuple_ptr) and not _ptr_is_tuple(tuple_ptr):
        # The static type tuple also covers a namedtuple or another subclass.
        return py_obj_slice(tuple_ptr, lo, hi, step)
    if not _tuple_is_sane(tuple_ptr, -134):
        return null()
    length: int = load_i64(tuple_ptr, 16)

    numbers = stack_alloc(40)  # pcc_slice_numbers: five words
    first = stack_alloc(16)
    if pcc_slice_numbers(lo, hi, step, numbers) != 0:
        return null()
    count: int = pcc_slice_places(numbers, length, first)
    step_v: int = load_i64(first, 8)
    if step_v == 1 and count == length:
        # The whole of a tuple is the tuple, as in CPython.
        py_incref(tuple_ptr)
        return tuple_ptr
    out = py_tuple_new(count)
    if ptr_is_null(out):
        return null()
    # The items of a tuple do not change, so no lock keeps them.
    source = ptr_add(tuple_ptr, PYTUPLEOBJECT_ITEMS_OFFSET + load_i64(first, 0) * C_POINTER_SIZE)
    items = ptr_add(out, PYTUPLEOBJECT_ITEMS_OFFSET)
    if step_v == 1:
        pcc_gc_share_run(source, count, 1, items)
    else:
        pcc_gc_share_steps(source, step_v, count, items, 1)
    pcc_tuple_track_if_needed(out, count)
    return out
