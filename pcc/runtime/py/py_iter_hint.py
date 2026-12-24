"""``__length_hint__`` of the builtin iterators: how many items are left.

The iterators of py_iter have it as a member of their classes, except those
over a memoryview or a callable, as in CPython.
"""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import (
    C_POINTER_SIZE, PY_FLAG_ITER_DICT, PY_FLAG_ITER_SET, PY_TYPE_ITER, PY_TYPE_MEMORYVIEW,
    PYOBJECTHEADER_FLAGS_OFFSET, PYOBJECTHEADER_TYPE_TAG_OFFSET,
)

from pcc.extern import c_abi_export, c_int32, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    cstr, global_load_ptr, is_tagged_int, load_i32, load_i64, load_ptr, null, ptr_add, ptr_eq, ptr_is_null,
    stack_alloc,
)

pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
py_builtin_member_begin = extern(
    "py_builtin_member_begin", (c_ptr, c_ptr, c_ptr, c_ptr, c_int64, c_int64), c_int64)
py_builtin_member_captures = extern("py_builtin_member_captures", (), c_ptr)
py_builtin_member_end = extern("py_builtin_member_end", (c_ptr,), c_void)
py_builtin_member_receiver_error = extern(
    "py_builtin_member_receiver_error", (c_int64, c_ptr, c_ptr, c_ptr), c_void)
py_class_setattr_raw = extern("py_class_setattr_raw", (c_ptr, c_ptr, c_ptr), c_int64)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_dict_len = extern("py_dict_len", (c_ptr,), c_int64)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_func_new_bound = extern("py_func_new_bound", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
py_iter_adapter_kind = extern("py_iter_adapter_kind", (c_ptr,), c_int64)
py_obj_getattr = extern("py_obj_getattr", (c_ptr, c_ptr), c_ptr)
py_obj_index_i64 = extern("py_obj_index_i64", (c_ptr,), c_int64)
py_obj_len = extern("py_obj_len", (c_ptr,), c_int64)
py_set_len = extern("py_set_len", (c_ptr,), c_int64)

# Kinds of py_iter's adapters.
_REVERSED = 4
_DICT_REVERSE = 6
_RANGE_ITER = 7
_LONGRANGE_ITER = 9


def _sequence_left(iterator) -> int:
    """For a PY_TYPE_ITER object; -1 when it has no hint."""
    if load_i64(iterator, 24) < 0:  # iter(callable, sentinel)
        return -1
    flags: int = load_i32(iterator, PYOBJECTHEADER_FLAGS_OFFSET)
    source = pcc_gc_load_ptr(iterator, ptr_add(iterator, 16))
    if ptr_is_null(source) != 0:
        return 0
    if (flags & PY_FLAG_ITER_DICT) != 0:
        return load_i64(iterator, 48) if py_dict_len(source) == load_i64(iterator, 40) else 0
    if (flags & PY_FLAG_ITER_SET) != 0:
        if py_set_len(pcc_gc_load_ptr(iterator, ptr_add(iterator, 32))) != load_i64(iterator, 40):
            return 0
    if is_tagged_int(source) == 0 and load_i32(source, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_MEMORYVIEW:
        return -1
    left: int = py_obj_len(source) - load_i64(iterator, 24)
    return left if left > 0 else 0


def _reverse_left(iterator, kind: int):
    """NEW int for reversed(), a reversed list or dict, or a range iterator."""
    if kind == _RANGE_ITER or kind == _LONGRANGE_ITER:
        return py_obj_getattr(iterator, cstr("__pcc_left__"))
    sequence = py_obj_getattr(iterator, cstr("__pcc_source__"))
    if ptr_is_null(sequence) != 0:
        return null()
    left: int = 0
    if ptr_eq(sequence, global_load_ptr("py_None")) == 0:
        at = py_obj_getattr(iterator, cstr("__pcc_at__"))
        if ptr_is_null(at) == 0:
            left = py_obj_index_i64(at) + 1
            py_decref(at)
        if kind != _DICT_REVERSE and py_err_occurred() == 0 and left > py_obj_len(sequence):
            left = 0
    py_decref(sequence)
    if py_err_occurred() != 0:
        return null()
    return py_int_from_i64(left)


def _length_hint_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    slots = stack_alloc(3 * C_POINTER_SIZE)
    result = null()
    owner = cstr("iterator")
    if py_builtin_member_begin(args, slots, owner, cstr("__length_hint__"), 1, 0) == 0:
        receiver = load_ptr(slots, 0)
        left: int = -1
        kind: int = -1
        if is_tagged_int(receiver) == 0:
            if load_i32(receiver, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_ITER:
                left = _sequence_left(receiver)
            else:
                kind = py_iter_adapter_kind(receiver)
        if left >= 0:
            result = py_int_from_i64(left)
        elif kind >= _REVERSED:
            result = _reverse_left(receiver, kind)
        elif py_err_occurred() == 0:
            py_builtin_member_receiver_error(1, owner, cstr("__length_hint__"), receiver)
    py_builtin_member_end(slots)
    return result


@c_abi_export("py_iter_class_add_hint")
def py_iter_class_add_hint(cls) -> int:
    """Give the class of a builtin iterator its ``__length_hint__``; -1 with
    an exception."""
    captures = py_builtin_member_captures()
    if ptr_is_null(captures) != 0:
        return -1
    function = py_func_new_bound(_length_hint_entry, captures, cstr("__length_hint__"), null())
    py_decref(captures)
    if ptr_is_null(function) != 0:
        return -1
    status: int = py_class_setattr_raw(cls, cstr("__length_hint__"), function)
    py_decref(function)
    return status
