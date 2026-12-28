"""List set-slice support split out from py_list.

The common list object member is pulled into most executables for
``py_list_new``/``py_list_get``/``py_list_append``. Keep set-slice in its own
archive member so that ordinary list users do not pay for it.
"""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import PY_TYPE_INT, PY_TYPE_LIST, PY_TYPE_TUPLE

from pcc.extern import c_abi_export, c_int32, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    cstr,
    is_tagged_int,
    load_i32,
    load_i64,
    load_i8,
    null,
    ptr_eq,
    ptr_is_null,
    stack_alloc,
    store_i8,
)


py_incref = extern("py_incref", (c_ptr,), c_void)
py_decref = extern("py_decref", (c_ptr,), c_void)
pcc_slice_numbers = extern("pcc_slice_numbers", (c_ptr, c_ptr, c_ptr, c_ptr), c_int64)
pcc_list_replace_slice = extern("pcc_list_replace_slice", (c_ptr, c_ptr, c_ptr, c_ptr), c_int64)
# What a receiver that is not an exact list gets.
py_obj_set_slice = extern("py_obj_set_slice", (c_ptr, c_ptr, c_ptr, c_ptr, c_ptr), c_int64)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_exc_matches = extern("py_exc_matches", (c_ptr, c_ptr), c_int64)
py_exc_builtin_class = extern("py_exc_builtin_class", (c_int64,), c_ptr)
py_current_exception = extern("py_current_exception", (), c_ptr)
py_clear_exception = extern("py_clear_exception", (), c_void)
py_obj_iter = extern("py_obj_iter", (c_ptr,), c_ptr)
py_list_extend = extern("py_list_extend", (c_ptr, c_ptr), c_void)
py_list_new = extern("py_list_new", (c_int64,), c_ptr)
py_list_copy = extern("py_list_copy", (c_ptr,), c_ptr)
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


def _ptr_is_list(o) -> bool:
    if not _ptr_can_have_header(o):
        return False
    return load_i32(o, 8) == PY_TYPE_LIST


def _type_of(obj) -> int:
    if not _ptr_can_have_header(obj):
        if is_tagged_int(obj):
            return PY_TYPE_INT
        return -1
    return load_i32(obj, 8)


def _iterable_items(iterable):
    """A list of the items of ``iterable``, NEW; NULL with an exception."""
    iterator = py_obj_iter(iterable)
    if ptr_is_null(iterator) != 0:
        if py_exc_matches(py_current_exception(), py_exc_builtin_class(3)) != 0:
            py_clear_exception()
            py_raise_owned(py_exc_new(3, cstr("must assign iterable to extended slice")))
        return null()
    items = py_list_new(0)
    if ptr_is_null(items) == 0:
        py_list_extend(items, iterator)
        if py_err_occurred() != 0:
            py_decref(items)
            items = null()
    py_decref(iterator)
    return items


def _copy_cstr(message, at: int, text) -> int:
    k: int = 0
    while load_i8(text, k) != 0:
        store_i8(message, at, load_i8(text, k))
        at = at + 1
        k = k + 1
    return at


def _copy_decimal(message, at: int, value: int) -> int:
    digits = stack_alloc(24)
    count: int = 0
    if value == 0:
        store_i8(digits, 0, 48)
        count = 1
    while value > 0:
        store_i8(digits, count, 48 + value % 10)
        value = value // 10
        count = count + 1
    while count > 0:
        count = count - 1
        store_i8(message, at, load_i8(digits, count))
        at = at + 1
    return at


def _raise_extended_slice_size(size: int, slice_size: int) -> None:
    """CPython's ValueError for a replacement of another length."""
    message = stack_alloc(128)
    at: int = _copy_cstr(message, 0, cstr("attempt to assign sequence of size "))
    at = _copy_decimal(message, at, size)
    at = _copy_cstr(message, at, cstr(" to extended slice of size "))
    at = _copy_decimal(message, at, slice_size)
    store_i8(message, at, 0)
    py_raise_owned(py_exc_new(2, message))  # PY_EXC_VALUEERROR


@c_abi_export("py_list_set_slice")
def py_list_set_slice(lst, lo, hi, step, replacement) -> int:
    if not _ptr_is_list(lst):
        _debug_bad_container(lst, -111)
        return py_obj_set_slice(lst, lo, hi, step, replacement)
    if ptr_is_null(replacement) != 0:
        return -1
    numbers = stack_alloc(40)  # pcc_slice_numbers: five words
    if pcc_slice_numbers(lo, hi, step, numbers) != 0:
        return -1
    # Another list or a tuple gives its items in the transaction; the list
    # itself and what is iterated are listed first.
    listed = null()
    tag: int = _type_of(replacement)
    if tag == PY_TYPE_LIST and ptr_eq(replacement, lst) != 0:
        listed = py_list_copy(replacement)
    elif tag != PY_TYPE_LIST and tag != PY_TYPE_TUPLE:
        listed = _iterable_items(replacement)
    else:
        listed = replacement
        py_incref(listed)
    if ptr_is_null(listed) != 0:
        return -1
    sizes = stack_alloc(16)
    status: int = pcc_list_replace_slice(lst, numbers, listed, sizes)
    if status == -2:
        _raise_extended_slice_size(load_i64(sizes, 0), load_i64(sizes, 8))
    elif status != 0 and py_err_occurred() == 0:
        py_raise_owned(py_exc_new(19, cstr("list slice assignment: out of memory")))  # PY_EXC_MEMORYERROR
    py_decref(listed)
    return 0 if status == 0 else -1
