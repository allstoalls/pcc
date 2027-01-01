"""Slots and special methods of C types, in both directions.

A slot a C type defines is readable as its special method: ``PyType_Ready``
puts a slot wrapper for it in the type's dictionary
(``pcc_capi_type_add_operators``).  A special method a Python class over a C type
defines takes the slot: ``pcc_capi_type_fix_slots`` installs a function
here that looks the method up and calls it (CPython's slotdefs and
``fixup_slot_dispatchers``).  The type object C code sees for a pcc class has its
slots from ``pcc_capi_class_fill_slots`` by the same rule.

Every row of the slot table is six words: name, offset of the method table in
the type (0 for a slot of the type itself), offset of the slot, wrapper kind,
the function a Python method puts in the slot, docstring.  Wrapper kinds:

  1 unary, 2 binary, 3 reflected binary, 4 ternary, 5 reflected ternary,
  6 truth, 7 length, 8 hash, 9 finalizer, 10-15 rich comparison 0-5, 16 call,
  17 init, 18 next, 19 contains, 20 sequence item, 21 its store, 22 its
  deletion, 23 mapping store, 24 mapping deletion, 25 repeat, 26 descriptor
  get, 27 descriptor set, 28 descriptor delete, 29 setattr, 30 delattr;
  0 for a name that has no wrapper.

The buffer slots have no row: ``__buffer__`` of a Python class over a C type
does not reach C code.

Owned surface (stable C ABI names):

  pcc_capi_type_add_operators, pcc_capi_type_fix_slots,
  pcc_capi_type_special_changed, pcc_capi_class_fill_slots, pcc_capi_wrapper_call, pcc_capi_wrapper_doc,
  pcc_capi_method_wrapper_new, pcc_capi_new_checked, pcc_capi_slot_*
"""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import PY_TYPE_BOOL, PY_TYPE_FUNC

from pcc.extern import c_abi_typed_export, c_double, c_int32, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    atomic_load_i32,
    call_i64_ptr1,
    call_i64_ptr2,
    cstr,
    define_global_i32,
    define_global_null_ptr_array,
    function_addr,
    global_addr,
    global_load_ptr,
    is_tagged_int,
    load_i32,
    load_i64,
    load_i8,
    load_ptr,
    memcpy,
    null,
    ptr_add,
    ptr_eq,
    ptr_is_null,
    ptr_to_int,
    stack_alloc,
    store_i32,
    store_i64,
    store_ptr,
    strlen,
)

pcc_extension_call_i32_ptr1 = extern("pcc_extension_call_i32_ptr1", (c_ptr, c_ptr), c_int64)
pcc_extension_call_i64_ptr1 = extern("pcc_extension_call_i64_ptr1", (c_ptr, c_ptr), c_int64)
pcc_extension_call_i64_ptr2 = extern("pcc_extension_call_i64_ptr2", (c_ptr, c_ptr, c_ptr), c_int64)
pcc_extension_call_i64_ptr3 = extern("pcc_extension_call_i64_ptr3", (c_ptr, c_ptr, c_ptr, c_ptr), c_int64)
pcc_extension_call_i64_ptr_i64_ptr = extern("pcc_extension_call_i64_ptr_i64_ptr", (c_ptr, c_ptr, c_int64, c_ptr), c_int64)
pcc_extension_call_ptr1 = extern("pcc_extension_call_ptr1", (c_ptr, c_ptr), c_ptr)
pcc_extension_call_ptr2 = extern("pcc_extension_call_ptr2", (c_ptr, c_ptr, c_ptr), c_ptr)
pcc_extension_call_ptr3 = extern("pcc_extension_call_ptr3", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
pcc_extension_call_ptr_ptr_i64 = extern("pcc_extension_call_ptr_ptr_i64", (c_ptr, c_ptr, c_int64), c_ptr)
pcc_extension_call_ptr_ptr_ptr_i32 = extern("pcc_extension_call_ptr_ptr_ptr_i32", (c_ptr, c_ptr, c_ptr, c_int64), c_ptr)
pcc_extension_call_void_ptr1 = extern("pcc_extension_call_void_ptr1", (c_ptr, c_ptr), c_void)

pcc_capi_class_to_type_new = extern("pcc_capi_class_to_type_new", (c_ptr,), c_ptr)
pcc_capi_type_to_value = extern("pcc_capi_type_to_value", (c_ptr,), c_ptr)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
pcc_capi_exception_slots_ready = extern("pcc_capi_exception_slots_ready", (c_ptr,), c_void)
py_clear_exception = extern("py_clear_exception", (), c_void)
py_current_exception = extern("py_current_exception", (), c_ptr)
py_exc_matches = extern("py_exc_matches", (c_ptr, c_ptr), c_int64)
py_exc_builtin_class = extern("py_exc_builtin_class", (c_int64,), c_ptr)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
py_str_utf8 = extern("py_str_utf8", (c_ptr,), c_ptr)
py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_tuple_len = extern("py_tuple_len", (c_ptr,), c_int64)
py_tuple_set_item = extern("py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void)
PyTuple_GetItem = extern("PyTuple_GetItem", (c_ptr, c_int64), c_ptr)
py_tuple_get = extern("py_tuple_get", (c_ptr, c_int64), c_ptr)
py_dict_len = extern("py_dict_len", (c_ptr,), c_int64)
py_dict_set = extern("py_dict_set", (c_ptr, c_ptr, c_ptr), c_void)
py_dict_contains = extern("py_dict_contains", (c_ptr, c_ptr), c_int64)
py_obj_call = extern("py_obj_call", (c_ptr, c_ptr, c_ptr), c_ptr)
py_obj_hash = extern("py_obj_hash", (c_ptr,), c_int64)
py_obj_truthy = extern("py_obj_truthy", (c_ptr,), c_int64)
py_obj_repr = extern("py_obj_repr", (c_ptr,), c_ptr)
py_obj_type_name = extern("py_obj_type_name", (c_ptr,), c_ptr)
py_obj_default_repr = extern("py_obj_default_repr", (c_ptr,), c_ptr)
py_obj_getattr = extern("py_obj_getattr", (c_ptr, c_ptr), c_ptr)
py_func_kind = extern("py_func_kind", (c_ptr,), c_int64)
pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
pcc_gc_store_ptr = extern("pcc_gc_store_ptr", (c_ptr, c_ptr, c_ptr), c_void)
strcmp = extern("strcmp", (c_ptr, c_ptr), c_int32)
PyBool_FromLong = extern("PyBool_FromLong", (c_int64,), c_ptr)
PyNumber_AsSsize_t = extern("PyNumber_AsSsize_t", (c_ptr, c_ptr), c_int64)
PyNumber_Index = extern("PyNumber_Index", (c_ptr,), c_ptr)
PyLong_AsLongLong = extern("PyLong_AsLongLong", (c_ptr,), c_int64)
PyErr_WriteUnraisable = extern("PyErr_WriteUnraisable", (c_ptr,), c_void)
PyErr_SetNone = extern("PyErr_SetNone", (c_ptr,), c_void)
PySeqIter_New = extern("PySeqIter_New", (c_ptr,), c_ptr)
PyObject_GenericGetAttr = extern("PyObject_GenericGetAttr", (c_ptr, c_ptr), c_ptr)
PyType_GenericAlloc = extern("PyType_GenericAlloc", (c_ptr, c_int64), c_ptr)
PyType_IsSubtype = extern("PyType_IsSubtype", (c_ptr, c_ptr), c_int32)
PyType_Ready = extern("PyType_Ready", (c_ptr,), c_int32)
pcc_capi_type = extern("pcc_capi_type", (c_ptr,), c_ptr)
pcc_capi_raise_parts = extern("pcc_capi_raise_parts", (c_int64, c_ptr, c_int64), c_void)
pcc_capi_is_type_object = extern("pcc_capi_is_type_object", (c_ptr,), c_int64)
pcc_capi_cext_type_at = extern("pcc_capi_cext_type_at", (c_int64,), c_ptr)
pcc_capi_cext_type_for_object = extern("pcc_capi_cext_type_for_object", (c_ptr,), c_ptr)
pcc_capi_class_to_type = extern("pcc_capi_class_to_type", (c_ptr,), c_ptr)
pcc_capi_class_type_owner = extern("pcc_capi_class_type_owner", (c_ptr,), c_ptr)
pcc_capi_type_has_class = extern("pcc_capi_type_has_class", (c_ptr,), c_int64)
pcc_capi_type_derives = extern("pcc_capi_type_derives", (c_ptr, c_ptr), c_int64)
pcc_capi_type_mro_at = extern("pcc_capi_type_mro_at", (c_ptr, c_int64), c_ptr)
pcc_capi_type_is_python_class = extern("pcc_capi_type_is_python_class", (c_ptr,), c_int64)
pcc_capi_type_own_lookup = extern("pcc_capi_type_own_lookup", (c_ptr, c_ptr, c_ptr), c_ptr)
py_class_own_attribute = extern("py_class_own_attribute", (c_ptr, c_ptr), c_ptr)
py_iter_adapter_class_kind = extern("py_iter_adapter_class_kind", (c_ptr,), c_int64)
PyErr_GetRaisedException = extern("PyErr_GetRaisedException", (), c_ptr)
PyErr_SetRaisedException = extern("PyErr_SetRaisedException", (c_ptr,), c_void)
pcc_capi_type_lookup = extern("pcc_capi_type_lookup", (c_ptr, c_ptr, c_int64, c_ptr), c_ptr)
pcc_capi_value_descr_get = extern("pcc_capi_value_descr_get", (c_ptr, c_ptr, c_ptr), c_ptr)
pcc_capi_value_type_getattr = extern("pcc_capi_value_type_getattr", (c_ptr, c_ptr, c_ptr), c_ptr)
pcc_capi_type_descriptor_new = extern(
    "pcc_capi_type_descriptor_new", (c_ptr, c_ptr, c_ptr, c_ptr, c_ptr), c_ptr
)
pcc_capi_method_func_new = extern("pcc_capi_method_func_new", (c_ptr, c_ptr), c_ptr)
pcc_capi_raise_joined = extern(
    "pcc_capi_raise_joined", (c_int64, c_ptr, c_ptr, c_ptr, c_ptr, c_ptr), c_void
)

define_global_null_ptr_array("pcc_capi_slot_rows", 528)
define_global_i32("pcc_capi_slot_row_count", 0)
define_global_null_ptr_array("pcc_capi_new_method", 4)  # a PyMethodDef
define_global_null_ptr_array("pcc_capi_method_wrapper_type", 52)  # a PyTypeObject


def _type_error(message) -> None:
    py_raise_owned(py_exc_new(3, message))  # PY_EXC_TYPEERROR


def _none() -> c_ptr:
    none = global_load_ptr("py_None")
    py_incref(none)
    return none


def _not_implemented() -> c_ptr:
    value = global_load_ptr("py_NotImplemented")
    py_incref(value)
    return value


def _signed_i32(value: int) -> int:
    low: int = value & 4294967295
    if low >= 2147483648:
        return low - 4294967296
    return low


def _drop(value) -> None:
    if not ptr_is_null(value) and not is_tagged_int(value):
        py_decref(value)


def _is_none(value) -> int:
    if ptr_eq(value, global_load_ptr("py_None")):
        return 1
    return 0


def _slot_at(type_obj, table: int, offset: int) -> c_ptr:
    """The slot of a type, or NULL when it has no such method table."""
    if ptr_is_null(type_obj):
        return null()
    base = type_obj
    if table != 0:
        base = load_ptr(type_obj, table)
        if ptr_is_null(base):
            return null()
    return load_ptr(base, offset)


def _type_name(type_obj) -> c_ptr:
    name = load_ptr(type_obj, 32)  # tp_name
    if ptr_is_null(name):
        return cstr("object")
    return name


# --- looking a special method up ---------------------------------------


def _special(o, name) -> c_ptr:
    """NEW ``type(o).name`` bound to ``o``; NULL without an exception when the
    type has no such method."""
    type_obj = pcc_capi_type(o)
    key = py_str_new(name, strlen(name))
    if ptr_is_null(key):
        return null()
    value_type = stack_alloc(8)
    found = pcc_capi_type_lookup(type_obj, key, 0, value_type)
    py_decref(key)
    if ptr_is_null(found):
        if ptr_is_null(load_ptr(value_type, 0)):
            return null()
        return pcc_capi_value_type_getattr(load_ptr(value_type, 0), o, name)
    bound = pcc_capi_value_descr_get(found, o, type_obj)
    _drop(found)
    return bound


def _call(callable, first, second) -> c_ptr:
    """Call with the arguments that are not NULL; releases ``callable``."""
    count: int = 0
    if not ptr_is_null(first):
        count = 1
    if not ptr_is_null(second):
        count = 2
    args = py_tuple_new(count)
    result = null()
    if not ptr_is_null(args):
        if count > 0:
            py_tuple_set_item(args, 0, pcc_capi_type_to_value(first))
        if count > 1:
            py_tuple_set_item(args, 1, pcc_capi_type_to_value(second))
        result = py_obj_call(callable, args, global_load_ptr("py_None"))
        py_decref(args)
    _drop(callable)
    return pcc_capi_class_to_type_new(result)


def _raise_missing(name) -> None:
    if py_err_occurred() == 0:
        py_raise_owned(py_exc_new(6, name))  # PY_EXC_ATTRIBUTEERROR


def _call_special(o, name, first, second) -> c_ptr:
    """vectorcall_method: ``o.name(first, second)``, the method looked up on
    the type; AttributeError when there is none."""
    method = _special(o, name)
    if ptr_is_null(method):
        _raise_missing(name)
        return null()
    return _call(method, first, second)


def _call_or_decline(o, name, other) -> c_ptr:
    """vectorcall_maybe: NotImplemented when the type has no such method."""
    method = _special(o, name)
    if ptr_is_null(method):
        if py_err_occurred() != 0:
            return null()
        return _not_implemented()
    return _call(method, other, null())


def _is_declined(result) -> int:
    if ptr_eq(result, global_load_ptr("py_NotImplemented")):
        return 1
    return 0


def _same_method(left_type, right_type, name) -> int:
    """Whether both types find the same ``name``, or the right one none."""
    key = py_str_new(name, strlen(name))
    if ptr_is_null(key):
        return 1
    value_type = stack_alloc(8)
    theirs = pcc_capi_type_lookup(right_type, key, 0, value_type)
    ours = pcc_capi_type_lookup(left_type, key, 0, value_type)
    py_decref(key)
    same: int = 0
    if ptr_is_null(theirs) or ptr_eq(theirs, ours):
        same = 1
    _drop(theirs)
    _drop(ours)
    return same


def _binary(left, right, name, reflected, offset: int, mine) -> c_ptr:
    """CPython's SLOT1BINFULL: the left method, and the reflected one of the
    right operand, first when its class overrides it below the left class."""
    left_type = pcc_capi_type(left)
    right_type = pcc_capi_type(right)
    try_right: int = 0
    if not ptr_eq(left_type, right_type) and ptr_eq(_slot_at(right_type, 104, offset), mine):
        try_right = 1
    if ptr_eq(_slot_at(left_type, 104, offset), mine):
        if try_right != 0 and PyType_IsSubtype(right_type, left_type) != 0:
            if _same_method(left_type, right_type, reflected) == 0:
                result = _call_or_decline(right, reflected, left)
                if _is_declined(result) == 0:
                    return result
                py_decref(result)
                try_right = 0
        result = _call_or_decline(left, name, right)
        if _is_declined(result) == 0 or ptr_eq(left_type, right_type):
            return result
        py_decref(result)
    if try_right != 0:
        return _call_or_decline(right, reflected, left)
    return _not_implemented()


# --- the functions a Python method puts in a slot ----------------------


@c_abi_typed_export("pcc_capi_slot_repr", "ptr", ("ptr",))
def pcc_capi_slot_repr(o) -> c_ptr:
    return _call_special(o, cstr("__repr__"), null(), null())


@c_abi_typed_export("pcc_capi_slot_str", "ptr", ("ptr",))
def pcc_capi_slot_str(o) -> c_ptr:
    return _call_special(o, cstr("__str__"), null(), null())


@c_abi_typed_export("pcc_capi_slot_next", "ptr", ("ptr",))
def pcc_capi_slot_next(o) -> c_ptr:
    return _call_special(o, cstr("__next__"), null(), null())


@c_abi_typed_export("pcc_capi_slot_await", "ptr", ("ptr",))
def pcc_capi_slot_await(o) -> c_ptr:
    return _call_special(o, cstr("__await__"), null(), null())


@c_abi_typed_export("pcc_capi_slot_aiter", "ptr", ("ptr",))
def pcc_capi_slot_aiter(o) -> c_ptr:
    return _call_special(o, cstr("__aiter__"), null(), null())


@c_abi_typed_export("pcc_capi_slot_anext", "ptr", ("ptr",))
def pcc_capi_slot_anext(o) -> c_ptr:
    return _call_special(o, cstr("__anext__"), null(), null())


@c_abi_typed_export("pcc_capi_slot_add", "ptr", ("ptr", "ptr"))
def pcc_capi_slot_add(left, right) -> c_ptr:
    return _binary(left, right, cstr("__add__"), cstr("__radd__"), 0, function_addr("pcc_capi_slot_add"))


@c_abi_typed_export("pcc_capi_slot_sub", "ptr", ("ptr", "ptr"))
def pcc_capi_slot_sub(left, right) -> c_ptr:
    return _binary(left, right, cstr("__sub__"), cstr("__rsub__"), 8, function_addr("pcc_capi_slot_sub"))


@c_abi_typed_export("pcc_capi_slot_mul", "ptr", ("ptr", "ptr"))
def pcc_capi_slot_mul(left, right) -> c_ptr:
    return _binary(left, right, cstr("__mul__"), cstr("__rmul__"), 16, function_addr("pcc_capi_slot_mul"))


@c_abi_typed_export("pcc_capi_slot_mod", "ptr", ("ptr", "ptr"))
def pcc_capi_slot_mod(left, right) -> c_ptr:
    return _binary(left, right, cstr("__mod__"), cstr("__rmod__"), 24, function_addr("pcc_capi_slot_mod"))


@c_abi_typed_export("pcc_capi_slot_divmod", "ptr", ("ptr", "ptr"))
def pcc_capi_slot_divmod(left, right) -> c_ptr:
    return _binary(left, right, cstr("__divmod__"), cstr("__rdivmod__"), 32, function_addr("pcc_capi_slot_divmod"))


@c_abi_typed_export("pcc_capi_slot_neg", "ptr", ("ptr",))
def pcc_capi_slot_neg(o) -> c_ptr:
    return _call_special(o, cstr("__neg__"), null(), null())


@c_abi_typed_export("pcc_capi_slot_pos", "ptr", ("ptr",))
def pcc_capi_slot_pos(o) -> c_ptr:
    return _call_special(o, cstr("__pos__"), null(), null())


@c_abi_typed_export("pcc_capi_slot_abs", "ptr", ("ptr",))
def pcc_capi_slot_abs(o) -> c_ptr:
    return _call_special(o, cstr("__abs__"), null(), null())


@c_abi_typed_export("pcc_capi_slot_invert", "ptr", ("ptr",))
def pcc_capi_slot_invert(o) -> c_ptr:
    return _call_special(o, cstr("__invert__"), null(), null())


@c_abi_typed_export("pcc_capi_slot_lshift", "ptr", ("ptr", "ptr"))
def pcc_capi_slot_lshift(left, right) -> c_ptr:
    return _binary(left, right, cstr("__lshift__"), cstr("__rlshift__"), 88, function_addr("pcc_capi_slot_lshift"))


@c_abi_typed_export("pcc_capi_slot_rshift", "ptr", ("ptr", "ptr"))
def pcc_capi_slot_rshift(left, right) -> c_ptr:
    return _binary(left, right, cstr("__rshift__"), cstr("__rrshift__"), 96, function_addr("pcc_capi_slot_rshift"))


@c_abi_typed_export("pcc_capi_slot_and", "ptr", ("ptr", "ptr"))
def pcc_capi_slot_and(left, right) -> c_ptr:
    return _binary(left, right, cstr("__and__"), cstr("__rand__"), 104, function_addr("pcc_capi_slot_and"))


@c_abi_typed_export("pcc_capi_slot_xor", "ptr", ("ptr", "ptr"))
def pcc_capi_slot_xor(left, right) -> c_ptr:
    return _binary(left, right, cstr("__xor__"), cstr("__rxor__"), 112, function_addr("pcc_capi_slot_xor"))


@c_abi_typed_export("pcc_capi_slot_or", "ptr", ("ptr", "ptr"))
def pcc_capi_slot_or(left, right) -> c_ptr:
    return _binary(left, right, cstr("__or__"), cstr("__ror__"), 120, function_addr("pcc_capi_slot_or"))


@c_abi_typed_export("pcc_capi_slot_int", "ptr", ("ptr",))
def pcc_capi_slot_int(o) -> c_ptr:
    return _call_special(o, cstr("__int__"), null(), null())


@c_abi_typed_export("pcc_capi_slot_float", "ptr", ("ptr",))
def pcc_capi_slot_float(o) -> c_ptr:
    return _call_special(o, cstr("__float__"), null(), null())


@c_abi_typed_export("pcc_capi_slot_inplace_add", "ptr", ("ptr", "ptr"))
def pcc_capi_slot_inplace_add(left, right) -> c_ptr:
    return _call_special(left, cstr("__iadd__"), right, null())


@c_abi_typed_export("pcc_capi_slot_inplace_sub", "ptr", ("ptr", "ptr"))
def pcc_capi_slot_inplace_sub(left, right) -> c_ptr:
    return _call_special(left, cstr("__isub__"), right, null())


@c_abi_typed_export("pcc_capi_slot_inplace_mul", "ptr", ("ptr", "ptr"))
def pcc_capi_slot_inplace_mul(left, right) -> c_ptr:
    return _call_special(left, cstr("__imul__"), right, null())


@c_abi_typed_export("pcc_capi_slot_inplace_mod", "ptr", ("ptr", "ptr"))
def pcc_capi_slot_inplace_mod(left, right) -> c_ptr:
    return _call_special(left, cstr("__imod__"), right, null())


@c_abi_typed_export("pcc_capi_slot_inplace_lshift", "ptr", ("ptr", "ptr"))
def pcc_capi_slot_inplace_lshift(left, right) -> c_ptr:
    return _call_special(left, cstr("__ilshift__"), right, null())


@c_abi_typed_export("pcc_capi_slot_inplace_rshift", "ptr", ("ptr", "ptr"))
def pcc_capi_slot_inplace_rshift(left, right) -> c_ptr:
    return _call_special(left, cstr("__irshift__"), right, null())


@c_abi_typed_export("pcc_capi_slot_inplace_and", "ptr", ("ptr", "ptr"))
def pcc_capi_slot_inplace_and(left, right) -> c_ptr:
    return _call_special(left, cstr("__iand__"), right, null())


@c_abi_typed_export("pcc_capi_slot_inplace_xor", "ptr", ("ptr", "ptr"))
def pcc_capi_slot_inplace_xor(left, right) -> c_ptr:
    return _call_special(left, cstr("__ixor__"), right, null())


@c_abi_typed_export("pcc_capi_slot_inplace_or", "ptr", ("ptr", "ptr"))
def pcc_capi_slot_inplace_or(left, right) -> c_ptr:
    return _call_special(left, cstr("__ior__"), right, null())


@c_abi_typed_export("pcc_capi_slot_floordiv", "ptr", ("ptr", "ptr"))
def pcc_capi_slot_floordiv(left, right) -> c_ptr:
    return _binary(left, right, cstr("__floordiv__"), cstr("__rfloordiv__"), 232, function_addr("pcc_capi_slot_floordiv"))


@c_abi_typed_export("pcc_capi_slot_truediv", "ptr", ("ptr", "ptr"))
def pcc_capi_slot_truediv(left, right) -> c_ptr:
    return _binary(left, right, cstr("__truediv__"), cstr("__rtruediv__"), 240, function_addr("pcc_capi_slot_truediv"))


@c_abi_typed_export("pcc_capi_slot_inplace_floordiv", "ptr", ("ptr", "ptr"))
def pcc_capi_slot_inplace_floordiv(left, right) -> c_ptr:
    return _call_special(left, cstr("__ifloordiv__"), right, null())


@c_abi_typed_export("pcc_capi_slot_inplace_truediv", "ptr", ("ptr", "ptr"))
def pcc_capi_slot_inplace_truediv(left, right) -> c_ptr:
    return _call_special(left, cstr("__itruediv__"), right, null())


@c_abi_typed_export("pcc_capi_slot_index", "ptr", ("ptr",))
def pcc_capi_slot_index(o) -> c_ptr:
    return _call_special(o, cstr("__index__"), null(), null())


@c_abi_typed_export("pcc_capi_slot_matmul", "ptr", ("ptr", "ptr"))
def pcc_capi_slot_matmul(left, right) -> c_ptr:
    return _binary(left, right, cstr("__matmul__"), cstr("__rmatmul__"), 272, function_addr("pcc_capi_slot_matmul"))


@c_abi_typed_export("pcc_capi_slot_inplace_matmul", "ptr", ("ptr", "ptr"))
def pcc_capi_slot_inplace_matmul(left, right) -> c_ptr:
    return _call_special(left, cstr("__imatmul__"), right, null())


@c_abi_typed_export("pcc_capi_slot_power", "ptr", ("ptr", "ptr", "ptr"))
def pcc_capi_slot_power(base, exponent, modulus) -> c_ptr:
    mine = function_addr("pcc_capi_slot_power")
    if ptr_is_null(modulus) or _is_none(modulus) != 0:
        return _binary(base, exponent, cstr("__pow__"), cstr("__rpow__"), 40, mine)
    if ptr_eq(_slot_at(pcc_capi_type(base), 104, 40), mine):
        result = _call_special(base, cstr("__pow__"), exponent, modulus)
        if _is_declined(result) == 0:
            return result
        py_decref(result)
    if ptr_eq(_slot_at(pcc_capi_type(exponent), 104, 40), mine):
        return _call_special(exponent, cstr("__rpow__"), base, modulus)
    return _not_implemented()


@c_abi_typed_export("pcc_capi_slot_inplace_power", "ptr", ("ptr", "ptr", "ptr"))
def pcc_capi_slot_inplace_power(left, right, modulus) -> c_ptr:
    return _call_special(left, cstr("__ipow__"), right, null())


def _wrong_result(name, wanted, value) -> None:
    """TypeError ``name wanted type(value)``; releases ``value``."""
    shown = py_obj_type_name(value)
    pcc_capi_raise_joined(3, name, wanted, py_str_utf8(shown), cstr("'"), null())
    py_decref(shown)
    _drop(value)


@c_abi_typed_export("pcc_capi_slot_bool", "i32", ("ptr",))
def pcc_capi_slot_bool(o) -> int:
    method = _special(o, cstr("__bool__"))
    if ptr_is_null(method):
        if py_err_occurred() != 0:
            # An AttributeError from the lookup counts as no __bool__.
            if py_exc_matches(py_current_exception(), global_load_ptr("PyExc_AttributeError")) == 0:
                return -1
            py_clear_exception()
        method = _special(o, cstr("__len__"))
        if ptr_is_null(method):
            if py_err_occurred() != 0:
                return -1
            return 1
        value = _call(method, null(), null())
        if ptr_is_null(value):
            return -1
        length: int = _length_result(value)
        if length < 0:
            return -1
        if length != 0:
            return 1
        return 0
    value = _call(method, null(), null())
    if ptr_is_null(value):
        return -1
    if is_tagged_int(value) or load_i32(value, 8) != PY_TYPE_BOOL:
        shown = py_obj_type_name(value)
        pcc_capi_raise_joined(3, cstr("__bool__ should return bool, returned "), py_str_utf8(shown), null(), null(), null())
        py_decref(shown)
        _drop(value)
        return -1
    truth: int = py_obj_truthy(value)
    py_decref(value)
    return truth


def _length_result(value) -> int:
    """The length a ``__len__`` returned, or -1 with an exception; releases
    ``value``."""
    index = PyNumber_Index(value)
    _drop(value)
    if ptr_is_null(index):
        return -1
    length: int = PyNumber_AsSsize_t(index, global_load_ptr("PyExc_OverflowError"))
    _drop(index)
    if length < 0 and py_err_occurred() == 0:
        py_raise_owned(py_exc_new(2, cstr("__len__() should return >= 0")))  # ValueError
    if length < 0:
        return -1
    return length


@c_abi_typed_export("pcc_capi_slot_length", "i64", ("ptr",))
def pcc_capi_slot_length(o) -> int:
    value = _call_special(o, cstr("__len__"), null(), null())
    if ptr_is_null(value):
        return -1
    return _length_result(value)


@c_abi_typed_export("pcc_capi_slot_item", "ptr", ("ptr", "i64"))
def pcc_capi_slot_item(o, index: int) -> c_ptr:
    key = py_int_from_i64(index)
    if ptr_is_null(key):
        return null()
    result = _call_special(o, cstr("__getitem__"), key, null())
    _drop(key)
    return result


@c_abi_typed_export("pcc_capi_slot_subscript", "ptr", ("ptr", "ptr"))
def pcc_capi_slot_subscript(o, key) -> c_ptr:
    return _call_special(o, cstr("__getitem__"), key, null())


def _status(result) -> int:
    if ptr_is_null(result):
        return -1
    _drop(result)
    return 0


@c_abi_typed_export("pcc_capi_slot_set_subscript", "i32", ("ptr", "ptr", "ptr"))
def pcc_capi_slot_set_subscript(o, key, value) -> int:
    if ptr_is_null(value):
        return _status(_call_special(o, cstr("__delitem__"), key, null()))
    return _status(_call_special(o, cstr("__setitem__"), key, value))


@c_abi_typed_export("pcc_capi_slot_set_item", "i32", ("ptr", "i64", "ptr"))
def pcc_capi_slot_set_item(o, index: int, value) -> int:
    key = py_int_from_i64(index)
    if ptr_is_null(key):
        return -1
    status: int = pcc_capi_slot_set_subscript(o, key, value)
    _drop(key)
    return status


@c_abi_typed_export("pcc_capi_slot_contains", "i32", ("ptr", "ptr"))
def pcc_capi_slot_contains(o, value) -> int:
    method = _special(o, cstr("__contains__"))
    if ptr_is_null(method):
        _raise_missing(cstr("__contains__"))
        return -1
    if _is_none(method) != 0:
        py_decref(method)
        pcc_capi_raise_joined(3, cstr("'"), _type_name(pcc_capi_type(o)), cstr("' object is not a container"), null(), null())
        return -1
    result = _call(method, value, null())
    if ptr_is_null(result):
        return -1
    truth: int = py_obj_truthy(result)
    _drop(result)
    return truth


@c_abi_typed_export("pcc_capi_slot_hash", "i64", ("ptr",))
def pcc_capi_slot_hash(o) -> int:
    method = _special(o, cstr("__hash__"))
    if ptr_is_null(method):
        if py_err_occurred() != 0:
            return -1
        return call_i64_ptr1(global_addr("PyObject_HashNotImplemented"), o)
    if _is_none(method) != 0:
        py_decref(method)
        return call_i64_ptr1(global_addr("PyObject_HashNotImplemented"), o)
    value = _call(method, null(), null())
    if ptr_is_null(value):
        return -1
    index = null()
    if is_tagged_int(value) or not ptr_is_null(_slot_at(pcc_capi_type(value), 104, 264)):
        index = PyNumber_Index(value)
    if ptr_is_null(index):
        _drop(value)
        if py_err_occurred() == 0:
            _type_error(cstr("__hash__ method should return an integer"))
        return -1
    _drop(value)
    result: int = PyLong_AsLongLong(index)
    if result == -1 and py_err_occurred() != 0:
        # The hash of an int that does not fit is the hash of the int.
        py_clear_exception()
        result = py_obj_hash(index)
    _drop(index)
    if result == -1:
        return -2
    return result


def _comparison_name(op: int) -> c_ptr:
    if op == 0:
        return cstr("__lt__")
    if op == 1:
        return cstr("__le__")
    if op == 2:
        return cstr("__eq__")
    if op == 3:
        return cstr("__ne__")
    if op == 4:
        return cstr("__gt__")
    return cstr("__ge__")


@c_abi_typed_export("pcc_capi_slot_richcompare", "ptr", ("ptr", "ptr", "i32"))
def pcc_capi_slot_richcompare(left, right, op: int) -> c_ptr:
    return _call_or_decline(left, _comparison_name(op), right)


def _call_with(callable, args, kwds) -> c_ptr:
    """Call with a whole argument list; releases ``callable``."""
    given = kwds
    if ptr_is_null(kwds):
        given = global_load_ptr("py_None")
    result = py_obj_call(callable, args, given)
    _drop(callable)
    return pcc_capi_class_to_type_new(result)


@c_abi_typed_export("pcc_capi_slot_call", "ptr", ("ptr", "ptr", "ptr"))
def pcc_capi_slot_call(o, args, kwds) -> c_ptr:
    method = _special(o, cstr("__call__"))
    if ptr_is_null(method):
        _raise_missing(cstr("__call__"))
        return null()
    return _call_with(method, args, kwds)


@c_abi_typed_export("pcc_capi_slot_iter", "ptr", ("ptr",))
def pcc_capi_slot_iter(o) -> c_ptr:
    method = _special(o, cstr("__iter__"))
    refused: int = _is_none(method)
    if ptr_is_null(method) and py_err_occurred() == 0:
        item = _special(o, cstr("__getitem__"))
        if not ptr_is_null(item):
            _drop(item)
            return PySeqIter_New(o)
        refused = 1
    if refused != 0:
        _drop(method)
        pcc_capi_raise_joined(3, cstr("'"), _type_name(pcc_capi_type(o)), cstr("' object is not iterable"), null(), null())
        return null()
    if ptr_is_null(method):
        return null()
    return _call(method, null(), null())


@c_abi_typed_export("pcc_capi_slot_descr_get", "ptr", ("ptr", "ptr", "ptr"))
def pcc_capi_slot_descr_get(o, instance, owner) -> c_ptr:
    method = _special(o, cstr("__get__"))
    if ptr_is_null(method):
        if py_err_occurred() != 0:
            return null()
        py_incref(o)
        return o
    first = instance
    if ptr_is_null(first):
        first = global_load_ptr("py_None")
    second = owner
    if ptr_is_null(second):
        second = global_load_ptr("py_None")
    return _call(method, first, second)


@c_abi_typed_export("pcc_capi_slot_descr_set", "i32", ("ptr", "ptr", "ptr"))
def pcc_capi_slot_descr_set(o, instance, value) -> int:
    if ptr_is_null(value):
        return _status(_call_special(o, cstr("__delete__"), instance, null()))
    return _status(_call_special(o, cstr("__set__"), instance, value))


@c_abi_typed_export("pcc_capi_slot_init", "i32", ("ptr", "ptr", "ptr"))
def pcc_capi_slot_init(o, args, kwds) -> int:
    method = _special(o, cstr("__init__"))
    if ptr_is_null(method):
        _raise_missing(cstr("__init__"))
        return -1
    result = _call_with(method, args, kwds)
    if ptr_is_null(result):
        return -1
    if _is_none(result) == 0:
        _wrong_result(cstr("__init__()"), cstr(" should return None, not '"), result)
        return -1
    py_decref(result)
    return 0


@c_abi_typed_export("pcc_capi_slot_new", "ptr", ("ptr", "ptr", "ptr"))
def pcc_capi_slot_new(type_obj, args, kwds) -> c_ptr:
    return _new_by(type_obj, type_obj, args, kwds)


@c_abi_typed_export("pcc_capi_class_new", "ptr", ("ptr", "ptr", "ptr"))
def pcc_capi_class_new(type_obj, args, kwds) -> c_ptr:
    """tp_new in the type object of a pcc class. A C type below the class
    calls it for itself: the class then makes the instance, not the C type,
    whose own tp_new this call comes from."""
    maker = type_obj
    while not ptr_is_null(maker) and pcc_capi_type_has_class(maker) == 0:
        maker = load_ptr(maker, 264)  # tp_base
    if ptr_is_null(maker):
        maker = type_obj
    if not ptr_eq(maker, type_obj) and _new_is_objects(maker) != 0:
        return pcc_extension_call_ptr3(load_ptr(global_addr("PyBaseObject_Type"), 320), type_obj, args, kwds)
    return _new_by(maker, type_obj, args, kwds)


def _new_is_objects(type_obj) -> int:
    """Whether a pcc class has no ``__new__`` but the one of ``object``."""
    index: int = 0
    while index < 512:
        entry = pcc_capi_type_mro_at(type_obj, index)
        if ptr_is_null(entry):
            return 0
        cls = pcc_capi_class_type_owner(entry)
        if ptr_is_null(cls):
            return 1 if ptr_eq(entry, global_addr("PyBaseObject_Type")) else 0
        found = py_class_own_attribute(cls, cstr("__new__"))
        if not ptr_is_null(found):
            _drop(found)
            return 0
        index += 1
    return 0


def _new_by(maker, type_obj, args, kwds) -> c_ptr:
    """``maker.__new__(type_obj, *args, **kwds)``"""
    allocate = py_obj_getattr(pcc_capi_type_to_value(maker), cstr("__new__"))
    if ptr_is_null(allocate):
        return null()
    given = _with_first(type_obj, args)
    if ptr_is_null(given):
        _drop(allocate)
        return null()
    result = _call_with(allocate, given, kwds)
    py_decref(given)
    return result


def _with_first(first, args) -> c_ptr:
    """NEW tuple ``(first, *args)``."""
    count: int = 0
    if not ptr_is_null(args):
        count = py_tuple_len(args)
    result = py_tuple_new(count + 1)
    if ptr_is_null(result):
        return null()
    py_tuple_set_item(result, 0, pcc_capi_type_to_value(first))
    index: int = 0
    while index < count:
        item = py_tuple_get(args, index)
        py_tuple_set_item(result, index + 1, item)
        _drop(item)
        index += 1
    return result


def _without_first(args) -> c_ptr:
    count: int = py_tuple_len(args)
    result = py_tuple_new(count - 1)
    if ptr_is_null(result):
        return null()
    index: int = 1
    while index < count:
        item = py_tuple_get(args, index)
        py_tuple_set_item(result, index - 1, item)
        _drop(item)
        index += 1
    return result


def _attribute_error_pending() -> int:
    current = py_current_exception()
    if ptr_is_null(current):
        return 0
    return py_exc_matches(current, py_exc_builtin_class(6))


@c_abi_typed_export("pcc_capi_slot_getattro", "ptr", ("ptr", "ptr"))
def pcc_capi_slot_getattro(o, name) -> c_ptr:
    """slot_tp_getattr_hook: __getattribute__, then __getattr__ after an
    AttributeError."""
    result = _call_special(o, cstr("__getattribute__"), name, null())
    if not ptr_is_null(result) or _attribute_error_pending() == 0:
        return result
    error = py_current_exception()
    py_incref(error)
    py_clear_exception()
    hook = _special(o, cstr("__getattr__"))
    if ptr_is_null(hook):
        if py_err_occurred() == 0:
            py_raise_owned(error)
        else:
            py_decref(error)
        return null()
    py_decref(error)
    return _call(hook, name, null())


@c_abi_typed_export("pcc_capi_slot_setattro", "i32", ("ptr", "ptr", "ptr"))
def pcc_capi_slot_setattro(o, name, value) -> int:
    if ptr_is_null(value):
        return _status(_call_special(o, cstr("__delattr__"), name, null()))
    return _status(_call_special(o, cstr("__setattr__"), name, value))


@c_abi_typed_export("pcc_capi_slot_finalize", "void", ("ptr",))
def pcc_capi_slot_finalize(o) -> None:
    method = _special(o, cstr("__del__"))
    if ptr_is_null(method):
        if py_err_occurred() != 0:
            PyErr_WriteUnraisable(o)
        return
    result = _call(method, null(), null())
    if ptr_is_null(result):
        PyErr_WriteUnraisable(o)
        return
    _drop(result)


# --- the slot table ----------------------------------------------------


def _row(at: int, name, table: int, offset: int, kind: int, function, doc) -> int:
    row = ptr_add(global_addr("pcc_capi_slot_rows"), at * 48)
    store_ptr(row, 0, name)
    store_i64(row, 8, table)
    store_i64(row, 16, offset)
    store_i64(row, 24, kind)
    store_ptr(row, 32, function)
    store_ptr(row, 40, doc)
    return at + 1


def _fill_rows() -> None:
    # CPython's slotdefs: name, method table, slot, wrapper kind, the
    # function a Python method puts in the slot, docstring. Number and
    # mapping slots come before sequence slots of the same name.
    at: int = 0
    at = _row(at, cstr("__getattribute__"), 0, 152, 2, function_addr("pcc_capi_slot_getattro"), cstr("Return getattr(self, name)."))
    at = _row(at, cstr("__getattr__"), 0, 152, 0, function_addr("pcc_capi_slot_getattro"), cstr(""))
    at = _row(at, cstr("__setattr__"), 0, 160, 29, function_addr("pcc_capi_slot_setattro"), cstr("Implement setattr(self, name, value)."))
    at = _row(at, cstr("__delattr__"), 0, 160, 30, function_addr("pcc_capi_slot_setattro"), cstr("Implement delattr(self, name)."))
    at = _row(at, cstr("__repr__"), 0, 96, 1, function_addr("pcc_capi_slot_repr"), cstr("Return repr(self)."))
    at = _row(at, cstr("__hash__"), 0, 128, 8, function_addr("pcc_capi_slot_hash"), cstr("Return hash(self)."))
    at = _row(at, cstr("__call__"), 0, 136, 16, function_addr("pcc_capi_slot_call"), cstr("Call self as a function."))
    at = _row(at, cstr("__str__"), 0, 144, 1, function_addr("pcc_capi_slot_str"), cstr("Return str(self)."))
    at = _row(at, cstr("__lt__"), 0, 208, 10, function_addr("pcc_capi_slot_richcompare"), cstr("Return self<value."))
    at = _row(at, cstr("__le__"), 0, 208, 11, function_addr("pcc_capi_slot_richcompare"), cstr("Return self<=value."))
    at = _row(at, cstr("__eq__"), 0, 208, 12, function_addr("pcc_capi_slot_richcompare"), cstr("Return self==value."))
    at = _row(at, cstr("__ne__"), 0, 208, 13, function_addr("pcc_capi_slot_richcompare"), cstr("Return self!=value."))
    at = _row(at, cstr("__gt__"), 0, 208, 14, function_addr("pcc_capi_slot_richcompare"), cstr("Return self>value."))
    at = _row(at, cstr("__ge__"), 0, 208, 15, function_addr("pcc_capi_slot_richcompare"), cstr("Return self>=value."))
    at = _row(at, cstr("__iter__"), 0, 224, 1, function_addr("pcc_capi_slot_iter"), cstr("Implement iter(self)."))
    at = _row(at, cstr("__next__"), 0, 232, 18, function_addr("pcc_capi_slot_next"), cstr("Implement next(self)."))
    at = _row(at, cstr("__get__"), 0, 280, 26, function_addr("pcc_capi_slot_descr_get"), cstr("Return an attribute of instance, which is of type owner."))
    at = _row(at, cstr("__set__"), 0, 288, 27, function_addr("pcc_capi_slot_descr_set"), cstr("Set an attribute of instance to value."))
    at = _row(at, cstr("__delete__"), 0, 288, 28, function_addr("pcc_capi_slot_descr_set"), cstr("Delete an attribute of instance."))
    at = _row(at, cstr("__init__"), 0, 304, 17, function_addr("pcc_capi_slot_init"), cstr("Initialize self.  See help(type(self)) for accurate signature."))
    at = _row(at, cstr("__new__"), 0, 320, 0, function_addr("pcc_capi_slot_new"), cstr(""))
    at = _row(at, cstr("__del__"), 0, 400, 9, function_addr("pcc_capi_slot_finalize"), cstr("Called when the instance is about to be destroyed."))
    at = _row(at, cstr("__await__"), 88, 0, 1, function_addr("pcc_capi_slot_await"), cstr("Return an iterator to be used in await expression."))
    at = _row(at, cstr("__aiter__"), 88, 8, 1, function_addr("pcc_capi_slot_aiter"), cstr("Return an awaitable, that resolves in asynchronous iterator."))
    at = _row(at, cstr("__anext__"), 88, 16, 1, function_addr("pcc_capi_slot_anext"), cstr("Return a value or raise StopAsyncIteration."))
    at = _row(at, cstr("__add__"), 104, 0, 2, function_addr("pcc_capi_slot_add"), cstr("Return self+value."))
    at = _row(at, cstr("__radd__"), 104, 0, 3, function_addr("pcc_capi_slot_add"), cstr("Return value+self."))
    at = _row(at, cstr("__sub__"), 104, 8, 2, function_addr("pcc_capi_slot_sub"), cstr("Return self-value."))
    at = _row(at, cstr("__rsub__"), 104, 8, 3, function_addr("pcc_capi_slot_sub"), cstr("Return value-self."))
    at = _row(at, cstr("__mul__"), 104, 16, 2, function_addr("pcc_capi_slot_mul"), cstr("Return self*value."))
    at = _row(at, cstr("__rmul__"), 104, 16, 3, function_addr("pcc_capi_slot_mul"), cstr("Return value*self."))
    at = _row(at, cstr("__mod__"), 104, 24, 2, function_addr("pcc_capi_slot_mod"), cstr("Return self%value."))
    at = _row(at, cstr("__rmod__"), 104, 24, 3, function_addr("pcc_capi_slot_mod"), cstr("Return value%self."))
    at = _row(at, cstr("__divmod__"), 104, 32, 2, function_addr("pcc_capi_slot_divmod"), cstr("Return divmod(self, value)."))
    at = _row(at, cstr("__rdivmod__"), 104, 32, 3, function_addr("pcc_capi_slot_divmod"), cstr("Return divmod(value, self)."))
    at = _row(at, cstr("__pow__"), 104, 40, 4, function_addr("pcc_capi_slot_power"), cstr("Return pow(self, value, mod)."))
    at = _row(at, cstr("__rpow__"), 104, 40, 5, function_addr("pcc_capi_slot_power"), cstr("Return pow(value, self, mod)."))
    at = _row(at, cstr("__neg__"), 104, 48, 1, function_addr("pcc_capi_slot_neg"), cstr("-self"))
    at = _row(at, cstr("__pos__"), 104, 56, 1, function_addr("pcc_capi_slot_pos"), cstr("+self"))
    at = _row(at, cstr("__abs__"), 104, 64, 1, function_addr("pcc_capi_slot_abs"), cstr("abs(self)"))
    at = _row(at, cstr("__bool__"), 104, 72, 6, function_addr("pcc_capi_slot_bool"), cstr("True if self else False"))
    at = _row(at, cstr("__invert__"), 104, 80, 1, function_addr("pcc_capi_slot_invert"), cstr("~self"))
    at = _row(at, cstr("__lshift__"), 104, 88, 2, function_addr("pcc_capi_slot_lshift"), cstr("Return self<<value."))
    at = _row(at, cstr("__rlshift__"), 104, 88, 3, function_addr("pcc_capi_slot_lshift"), cstr("Return value<<self."))
    at = _row(at, cstr("__rshift__"), 104, 96, 2, function_addr("pcc_capi_slot_rshift"), cstr("Return self>>value."))
    at = _row(at, cstr("__rrshift__"), 104, 96, 3, function_addr("pcc_capi_slot_rshift"), cstr("Return value>>self."))
    at = _row(at, cstr("__and__"), 104, 104, 2, function_addr("pcc_capi_slot_and"), cstr("Return self&value."))
    at = _row(at, cstr("__rand__"), 104, 104, 3, function_addr("pcc_capi_slot_and"), cstr("Return value&self."))
    at = _row(at, cstr("__xor__"), 104, 112, 2, function_addr("pcc_capi_slot_xor"), cstr("Return self^value."))
    at = _row(at, cstr("__rxor__"), 104, 112, 3, function_addr("pcc_capi_slot_xor"), cstr("Return value^self."))
    at = _row(at, cstr("__or__"), 104, 120, 2, function_addr("pcc_capi_slot_or"), cstr("Return self|value."))
    at = _row(at, cstr("__ror__"), 104, 120, 3, function_addr("pcc_capi_slot_or"), cstr("Return value|self."))
    at = _row(at, cstr("__int__"), 104, 128, 1, function_addr("pcc_capi_slot_int"), cstr("int(self)"))
    at = _row(at, cstr("__float__"), 104, 144, 1, function_addr("pcc_capi_slot_float"), cstr("float(self)"))
    at = _row(at, cstr("__iadd__"), 104, 152, 2, function_addr("pcc_capi_slot_inplace_add"), cstr("Return self+=value."))
    at = _row(at, cstr("__isub__"), 104, 160, 2, function_addr("pcc_capi_slot_inplace_sub"), cstr("Return self-=value."))
    at = _row(at, cstr("__imul__"), 104, 168, 2, function_addr("pcc_capi_slot_inplace_mul"), cstr("Return self*=value."))
    at = _row(at, cstr("__imod__"), 104, 176, 2, function_addr("pcc_capi_slot_inplace_mod"), cstr("Return self%=value."))
    at = _row(at, cstr("__ipow__"), 104, 184, 2, function_addr("pcc_capi_slot_inplace_power"), cstr("Return self**=value."))
    at = _row(at, cstr("__ilshift__"), 104, 192, 2, function_addr("pcc_capi_slot_inplace_lshift"), cstr("Return self<<=value."))
    at = _row(at, cstr("__irshift__"), 104, 200, 2, function_addr("pcc_capi_slot_inplace_rshift"), cstr("Return self>>=value."))
    at = _row(at, cstr("__iand__"), 104, 208, 2, function_addr("pcc_capi_slot_inplace_and"), cstr("Return self&=value."))
    at = _row(at, cstr("__ixor__"), 104, 216, 2, function_addr("pcc_capi_slot_inplace_xor"), cstr("Return self^=value."))
    at = _row(at, cstr("__ior__"), 104, 224, 2, function_addr("pcc_capi_slot_inplace_or"), cstr("Return self|=value."))
    at = _row(at, cstr("__floordiv__"), 104, 232, 2, function_addr("pcc_capi_slot_floordiv"), cstr("Return self//value."))
    at = _row(at, cstr("__rfloordiv__"), 104, 232, 3, function_addr("pcc_capi_slot_floordiv"), cstr("Return value//self."))
    at = _row(at, cstr("__truediv__"), 104, 240, 2, function_addr("pcc_capi_slot_truediv"), cstr("Return self/value."))
    at = _row(at, cstr("__rtruediv__"), 104, 240, 3, function_addr("pcc_capi_slot_truediv"), cstr("Return value/self."))
    at = _row(at, cstr("__ifloordiv__"), 104, 248, 2, function_addr("pcc_capi_slot_inplace_floordiv"), cstr("Return self//=value."))
    at = _row(at, cstr("__itruediv__"), 104, 256, 2, function_addr("pcc_capi_slot_inplace_truediv"), cstr("Return self/=value."))
    at = _row(at, cstr("__index__"), 104, 264, 1, function_addr("pcc_capi_slot_index"), cstr("Return self converted to an integer, if self is suitable for use as an index into a list."))
    at = _row(at, cstr("__matmul__"), 104, 272, 2, function_addr("pcc_capi_slot_matmul"), cstr("Return self@value."))
    at = _row(at, cstr("__rmatmul__"), 104, 272, 3, function_addr("pcc_capi_slot_matmul"), cstr("Return value@self."))
    at = _row(at, cstr("__imatmul__"), 104, 280, 2, function_addr("pcc_capi_slot_inplace_matmul"), cstr("Return self@=value."))
    at = _row(at, cstr("__len__"), 120, 0, 7, function_addr("pcc_capi_slot_length"), cstr("Return len(self)."))
    at = _row(at, cstr("__getitem__"), 120, 8, 2, function_addr("pcc_capi_slot_subscript"), cstr("Return self[key]."))
    at = _row(at, cstr("__setitem__"), 120, 16, 23, function_addr("pcc_capi_slot_set_subscript"), cstr("Set self[key] to value."))
    at = _row(at, cstr("__delitem__"), 120, 16, 24, function_addr("pcc_capi_slot_set_subscript"), cstr("Delete self[key]."))
    at = _row(at, cstr("__len__"), 112, 0, 7, function_addr("pcc_capi_slot_length"), cstr("Return len(self)."))
    at = _row(at, cstr("__add__"), 112, 8, 2, null(), cstr("Return self+value."))
    at = _row(at, cstr("__mul__"), 112, 16, 25, null(), cstr("Return self*value."))
    at = _row(at, cstr("__rmul__"), 112, 16, 25, null(), cstr("Return value*self."))
    at = _row(at, cstr("__getitem__"), 112, 24, 20, function_addr("pcc_capi_slot_item"), cstr("Return self[key]."))
    at = _row(at, cstr("__setitem__"), 112, 40, 21, function_addr("pcc_capi_slot_set_item"), cstr("Set self[key] to value."))
    at = _row(at, cstr("__delitem__"), 112, 40, 22, function_addr("pcc_capi_slot_set_item"), cstr("Delete self[key]."))
    at = _row(at, cstr("__contains__"), 112, 56, 19, function_addr("pcc_capi_slot_contains"), cstr("Return bool(key in self)."))
    at = _row(at, cstr("__iadd__"), 112, 64, 2, null(), cstr("Implement self+=value."))
    at = _row(at, cstr("__imul__"), 112, 72, 25, null(), cstr("Implement self*=value."))
    store_i32(global_addr("pcc_capi_slot_row_count"), 0, at)


def _row_count() -> int:
    count: int = load_i32(global_addr("pcc_capi_slot_row_count"), 0)
    if count == 0:
        _fill_rows()
        count = load_i32(global_addr("pcc_capi_slot_row_count"), 0)
    return count


def _row_at(index: int) -> c_ptr:
    return ptr_add(global_addr("pcc_capi_slot_rows"), index * 48)


# --- slot wrappers -----------------------------------------------------


@c_abi_typed_export("pcc_capi_wrapper_doc", "ptr", ("ptr",))
def pcc_capi_wrapper_doc(row) -> c_ptr:
    return load_ptr(row, 40)


def _is_one_of(name, first, second, third) -> int:
    if strcmp(name, first) == 0 or strcmp(name, second) == 0 or strcmp(name, third) == 0:
        return 1
    return 0


@c_abi_typed_export("pcc_capi_wrapper_signature", "ptr", ("ptr",))
def pcc_capi_wrapper_signature(name) -> c_ptr:
    """The ``__text_signature__`` of the slot wrapper called ``name``."""
    if _is_one_of(name, cstr("__call__"), cstr("__init__"), cstr("__call__")) != 0:
        return cstr("($self, /, *args, **kwargs)")
    if _is_one_of(name, cstr("__getattribute__"), cstr("__getattr__"), cstr("__delattr__")) != 0:
        return cstr("($self, name, /)")
    if strcmp(name, cstr("__setattr__")) == 0:
        return cstr("($self, name, value, /)")
    if strcmp(name, cstr("__get__")) == 0:
        return cstr("($self, instance, owner=None, /)")
    if strcmp(name, cstr("__set__")) == 0:
        return cstr("($self, instance, value, /)")
    if strcmp(name, cstr("__delete__")) == 0:
        return cstr("($self, instance, /)")
    if _is_one_of(name, cstr("__getitem__"), cstr("__delitem__"), cstr("__contains__")) != 0:
        return cstr("($self, key, /)")
    if strcmp(name, cstr("__setitem__")) == 0:
        return cstr("($self, key, value, /)")
    if _is_one_of(name, cstr("__pow__"), cstr("__rpow__"), cstr("__pow__")) != 0:
        return cstr("($self, value, mod=None, /)")
    if strcmp(name, cstr("__buffer__")) == 0:
        return cstr("($self, flags, /)")
    if strcmp(name, cstr("__release_buffer__")) == 0:
        return cstr("($self, buffer, /)")
    if (
        _is_one_of(name, cstr("__repr__"), cstr("__str__"), cstr("__hash__")) != 0
        or _is_one_of(name, cstr("__iter__"), cstr("__next__"), cstr("__len__")) != 0
        or _is_one_of(name, cstr("__neg__"), cstr("__pos__"), cstr("__abs__")) != 0
        or _is_one_of(name, cstr("__bool__"), cstr("__invert__"), cstr("__int__")) != 0
        or _is_one_of(name, cstr("__float__"), cstr("__index__"), cstr("__del__")) != 0
        or _is_one_of(name, cstr("__await__"), cstr("__aiter__"), cstr("__anext__")) != 0
    ):
        return cstr("($self, /)")
    return cstr("($self, value, /)")


@c_abi_typed_export("pcc_capi_type_add_operators", "i32", ("ptr", "ptr"))
def pcc_capi_type_add_operators(type_obj, type_dict) -> int:
    """CPython's type_add_operators: a wrapper in the type's dictionary for
    every slot the type defines itself, and ``__new__`` for its tp_new."""
    count: int = _row_count()
    index: int = 0
    while index < count:
        row = _row_at(index)
        slot = _slot_at(type_obj, load_i64(row, 8), load_i64(row, 16))
        if load_i64(row, 24) != 0 and not ptr_is_null(slot):
            if _add_wrapper(type_obj, type_dict, row, slot) != 0:
                return -1
        index += 1
    if ptr_is_null(load_ptr(type_obj, 320)):  # tp_new
        return 0
    return _add_new(type_obj, type_dict)


def _add_wrapper(type_obj, type_dict, row, slot) -> int:
    name = load_ptr(row, 0)
    key = py_str_new(name, strlen(name))
    if ptr_is_null(key):
        return -1
    if py_dict_contains(type_dict, key) == 0:
        if load_i64(row, 24) == 8 and ptr_eq(slot, global_addr("PyObject_HashNotImplemented")):
            value = _none()
        else:
            value = pcc_capi_type_descriptor_new(
                global_addr("PyWrapperDescr_Type"), type_obj, name, row, slot
            )
        if ptr_is_null(value):
            py_decref(key)
            return -1
        py_dict_set(type_dict, key, value)
        py_decref(value)
    py_decref(key)
    return 0


def _add_new(type_obj, type_dict) -> int:
    definition = global_addr("pcc_capi_new_method")
    if ptr_is_null(load_ptr(definition, 0)):
        store_ptr(definition, 8, function_addr("pcc_capi_new_entry"))
        store_i32(definition, 16, 3)  # METH_VARARGS | METH_KEYWORDS
        store_ptr(definition, 24, cstr("Create and return a new object.  See help(type) for accurate signature."))
        store_ptr(definition, 0, cstr("__new__"))
    key = py_str_new(cstr("__new__"), 7)
    if ptr_is_null(key):
        return -1
    if py_dict_contains(type_dict, key) == 0:
        value = pcc_capi_method_func_new(type_obj, definition)
        if ptr_is_null(value):
            py_decref(key)
            return -1
        py_dict_set(type_dict, key, value)
        py_decref(value)
    py_decref(key)
    return 0


@c_abi_typed_export("pcc_capi_new_entry", "ptr", ("ptr", "ptr", "ptr"))
def pcc_capi_new_entry(type_obj, args, kwds) -> c_ptr:
    """tp_new_wrapper: ``Base.__new__(cls, ...)`` runs the C tp_new of Base."""
    name = _type_name(type_obj)
    count: int = py_tuple_len(args)
    if count < 1:
        pcc_capi_raise_joined(3, name, cstr(".__new__(): not enough arguments"), null(), null(), null())
        return null()
    requested = PyTuple_GetItem(args, 0)
    subtype = null()
    if not is_tagged_int(requested):
        subtype = pcc_capi_class_to_type(requested)
    if pcc_capi_is_type_object(subtype) == 0:
        shown = py_obj_type_name(requested)
        pcc_capi_raise_joined(3, name, cstr(".__new__(X): X is not a type object ("), py_str_utf8(shown), cstr(")"), null())
        py_decref(shown)
        return null()
    rest = _without_first(args)
    if ptr_is_null(rest):
        return null()
    result = pcc_capi_new_checked(type_obj, subtype, rest, kwds)
    py_decref(rest)
    return result


@c_abi_typed_export("pcc_capi_new_checked", "ptr", ("ptr", "ptr", "ptr", "ptr"))
def pcc_capi_new_checked(type_obj, subtype, args, kwds) -> c_ptr:
    """Run the tp_new of ``type_obj`` for ``subtype``, which must lie below it
    with no other C allocator between them."""
    name = _type_name(type_obj)
    shown_name = _type_name(subtype)
    if PyType_IsSubtype(subtype, type_obj) == 0:
        parts = stack_alloc(56)
        store_ptr(parts, 0, name)
        store_ptr(parts, 8, cstr(".__new__("))
        store_ptr(parts, 16, shown_name)
        store_ptr(parts, 24, cstr("): "))
        store_ptr(parts, 32, shown_name)
        store_ptr(parts, 40, cstr(" is not a subtype of "))
        store_ptr(parts, 48, name)
        pcc_capi_raise_parts(3, parts, 7)
        return null()
    owner = subtype
    while not ptr_is_null(owner) and _makes_by_name(load_ptr(owner, 320)) != 0:
        owner = load_ptr(owner, 264)  # tp_base
    if not ptr_is_null(owner) and not ptr_eq(load_ptr(owner, 320), load_ptr(type_obj, 320)):
        parts = stack_alloc(48)
        store_ptr(parts, 0, name)
        store_ptr(parts, 8, cstr(".__new__("))
        store_ptr(parts, 16, shown_name)
        store_ptr(parts, 24, cstr(") is not safe, use "))
        store_ptr(parts, 32, _type_name(owner))
        store_ptr(parts, 40, cstr(".__new__()"))
        pcc_capi_raise_parts(3, parts, 6)
        return null()
    given = kwds
    if not ptr_is_null(kwds) and (_is_none(kwds) != 0 or py_dict_len(kwds) == 0):
        given = null()
    result = pcc_extension_call_ptr3(load_ptr(type_obj, 320), subtype, args, given)
    if ptr_is_null(result) and py_err_occurred() == 0:
        py_raise_owned(py_exc_new(64, cstr("tp_new returned NULL without setting an exception")))  # SystemError
    return result


def _makes_by_name(function) -> int:
    """Whether a tp_new calls the ``__new__`` it finds, as CPython's slot_tp_new."""
    if ptr_eq(function, function_addr("pcc_capi_slot_new")) or ptr_eq(function, function_addr("pcc_capi_class_new")):
        return 1
    return 0


def _raise_count(wanted: int, given: int) -> None:
    text = py_int_from_i64(wanted)
    shown_wanted = py_obj_repr(text)
    text = py_int_from_i64(given)
    shown_given = py_obj_repr(text)
    middle = cstr(" arguments, got ")
    if wanted == 1:
        middle = cstr(" argument, got ")
    pcc_capi_raise_joined(3, cstr("expected "), py_str_utf8(shown_wanted), middle, py_str_utf8(shown_given), null())
    py_decref(shown_wanted)
    py_decref(shown_given)


def _argument_range(kind: int, given: int) -> int:
    """Check how many arguments a wrapper got; -1 with TypeError."""
    if kind == 16 or kind == 17:
        return 0
    if kind == 4 or kind == 5 or kind == 26:
        if given == 0:
            _type_error(cstr("expected at least 1 argument, got 0"))
            return -1
        if given > 2:
            text = py_int_from_i64(given)
            shown = py_obj_repr(text)
            pcc_capi_raise_joined(3, cstr("expected at most 2 arguments, got "), py_str_utf8(shown), null(), null(), null())
            py_decref(shown)
            return -1
        return 0
    wanted: int = 1
    if kind == 1 or (kind >= 6 and kind <= 9) or kind == 18:
        wanted = 0
    elif kind == 21 or kind == 23 or kind == 27 or kind == 29:
        wanted = 2
    if given != wanted:
        _raise_count(wanted, given)
        return -1
    return 0


def _none_unless_failed(status: int) -> c_ptr:
    if _signed_i32(status) == -1 and py_err_occurred() != 0:
        return null()
    return _none()


def _sequence_index(o, value, index_slot) -> int:
    """getindex: a wrapped sequence slot takes a non-negative index; -1 with
    an exception."""
    index: int = PyNumber_AsSsize_t(value, global_load_ptr("PyExc_OverflowError"))
    if index == -1 and py_err_occurred() != 0:
        return -1
    if index < 0:
        length_slot = _slot_at(pcc_capi_type(o), 112, 0)
        if not ptr_is_null(length_slot):
            length: int = pcc_extension_call_i64_ptr1(length_slot, o)
            if length < 0:
                return -1
            index += length
    store_i64(index_slot, 0, index)
    return 0


@c_abi_typed_export("pcc_capi_wrapper_call", "ptr", ("ptr", "ptr", "ptr", "ptr"))
def pcc_capi_wrapper_call(descriptor, o, args, kwds) -> c_ptr:
    """Run the slot a wrapper descriptor holds on ``o``."""
    row = load_ptr(descriptor, 40)
    slot = load_ptr(descriptor, 48)
    kind: int = load_i64(row, 24)
    keywords = kwds
    if not ptr_is_null(kwds) and (_is_none(kwds) != 0 or py_dict_len(kwds) == 0):
        keywords = null()
    if kind == 16:
        return pcc_extension_call_ptr3(slot, o, args, keywords)
    if kind == 17:
        return _none_unless_failed(pcc_extension_call_i64_ptr3(slot, o, args, keywords))
    if not ptr_is_null(keywords):
        pcc_capi_raise_joined(3, cstr("wrapper "), load_ptr(row, 0), cstr("() takes no keyword arguments"), null(), null())
        return null()
    count: int = py_tuple_len(args)
    if _argument_range(kind, count) != 0:
        return null()
    first = null()
    second = null()
    if count > 0:
        first = PyTuple_GetItem(args, 0)
    if count > 1:
        second = PyTuple_GetItem(args, 1)
    if kind >= 10 and kind <= 15:
        return pcc_extension_call_ptr_ptr_ptr_i32(slot, o, first, kind - 10)
    if kind <= 9:
        return _call_number(kind, slot, o, first, second)
    return _call_container(kind, slot, o, first, second)


def _call_number(kind: int, slot, o, first, second) -> c_ptr:
    if kind == 1:
        return pcc_extension_call_ptr1(slot, o)
    if kind == 2:
        return pcc_extension_call_ptr2(slot, o, first)
    if kind == 3:
        return pcc_extension_call_ptr2(slot, first, o)
    if kind == 4 or kind == 5:
        third = second
        if ptr_is_null(third):
            third = global_load_ptr("py_None")
        if kind == 4:
            return pcc_extension_call_ptr3(slot, o, first, third)
        return pcc_extension_call_ptr3(slot, first, o, third)
    if kind == 6:
        truth: int = pcc_extension_call_i32_ptr1(slot, o)
        if truth == -1 and py_err_occurred() != 0:
            return null()
        return PyBool_FromLong(truth)
    if kind == 9:
        pcc_extension_call_void_ptr1(slot, o)
        return _none()
    value: int = pcc_extension_call_i64_ptr1(slot, o)  # 7 length, 8 hash
    if value == -1 and py_err_occurred() != 0:
        return null()
    return py_int_from_i64(value)


def _call_container(kind: int, slot, o, first, second) -> c_ptr:
    if kind == 18:
        result = pcc_extension_call_ptr1(slot, o)
        if ptr_is_null(result) and py_err_occurred() == 0:
            PyErr_SetNone(global_load_ptr("PyExc_StopIteration"))
        return result
    if kind == 19:
        found: int = _signed_i32(pcc_extension_call_i64_ptr2(slot, o, first))
        if found == -1 and py_err_occurred() != 0:
            return null()
        return PyBool_FromLong(found)
    if kind == 20 or kind == 21 or kind == 22:
        place = stack_alloc(8)
        if _sequence_index(o, first, place) != 0:
            return null()
        if kind == 20:
            return pcc_extension_call_ptr_ptr_i64(slot, o, load_i64(place, 0))
        return _none_unless_failed(pcc_extension_call_i64_ptr_i64_ptr(slot, o, load_i64(place, 0), second))
    if kind == 25:
        times: int = PyNumber_AsSsize_t(first, global_load_ptr("PyExc_OverflowError"))
        if times == -1 and py_err_occurred() != 0:
            return null()
        return pcc_extension_call_ptr_ptr_i64(slot, o, times)
    if kind == 26:
        instance = first
        owner = second
        if _is_none(instance) != 0:
            instance = null()
        if not ptr_is_null(owner) and _is_none(owner) != 0:
            owner = null()
        if ptr_is_null(instance) and ptr_is_null(owner):
            _type_error(cstr("__get__(None, None) is invalid"))
            return null()
        return pcc_extension_call_ptr3(slot, o, instance, owner)
    # 23 and 24 mapping, 27 and 28 descriptor, 29 and 30 attribute: a deletion
    # has no second argument, which the slot takes as NULL.
    return _none_unless_failed(pcc_extension_call_i64_ptr3(slot, o, first, second))


# --- a wrapper bound to an object (CPython's method-wrapper) ------------


@c_abi_typed_export("pcc_capi_method_wrapper_new", "ptr", ("ptr", "ptr"))
def pcc_capi_method_wrapper_new(descriptor, o) -> c_ptr:
    """``o.__add__``: descriptor@24, object@32."""
    kind = global_addr("pcc_capi_method_wrapper_type")
    if ptr_is_null(load_ptr(kind, 32)) and _ready_method_wrapper(kind) != 0:
        return null()
    wrapper = PyType_GenericAlloc(kind, 0)
    if ptr_is_null(wrapper):
        return null()
    pcc_gc_store_ptr(wrapper, ptr_add(wrapper, 24), descriptor)
    pcc_gc_store_ptr(wrapper, ptr_add(wrapper, 32), o)
    return wrapper


def _ready_method_wrapper(kind) -> int:
    store_i64(kind, 0, 1)
    store_i64(kind, 40, 40)  # tp_basicsize
    store_ptr(kind, 56, function_addr("pcc_capi_method_wrapper_dealloc"))
    store_ptr(kind, 96, function_addr("pcc_capi_method_wrapper_repr"))
    store_ptr(kind, 128, function_addr("pcc_capi_method_wrapper_hash"))
    store_ptr(kind, 136, function_addr("pcc_capi_method_wrapper_call"))
    store_ptr(kind, 152, function_addr("pcc_capi_method_wrapper_getattro"))
    store_i64(kind, 176, 0x4000)  # Py_TPFLAGS_HAVE_GC
    store_ptr(kind, 192, function_addr("pcc_capi_method_wrapper_traverse"))
    store_ptr(kind, 208, function_addr("pcc_capi_method_wrapper_richcompare"))
    store_ptr(kind, 32, cstr("method-wrapper"))
    return PyType_Ready(kind)


@c_abi_typed_export("pcc_capi_method_wrapper_dealloc", "void", ("ptr",))
def pcc_capi_method_wrapper_dealloc(wrapper) -> None:
    pcc_gc_store_ptr(wrapper, ptr_add(wrapper, 24), null())
    pcc_gc_store_ptr(wrapper, ptr_add(wrapper, 32), null())


@c_abi_typed_export("pcc_capi_method_wrapper_traverse", "i32", ("ptr", "ptr", "ptr"))
def pcc_capi_method_wrapper_traverse(wrapper, visit, arg) -> int:
    offset: int = 24
    while offset <= 32:
        held = load_ptr(wrapper, offset)
        if not ptr_is_null(held) and not is_tagged_int(held):
            status: int = _signed_i32(call_i64_ptr2(visit, held, arg))
            if status != 0:
                return status
        offset += 8
    return 0


@c_abi_typed_export("pcc_capi_method_wrapper_call", "ptr", ("ptr", "ptr", "ptr"))
def pcc_capi_method_wrapper_call(wrapper, args, kwds) -> c_ptr:
    descriptor = pcc_gc_load_ptr(wrapper, ptr_add(wrapper, 24))
    o = pcc_gc_load_ptr(wrapper, ptr_add(wrapper, 32))
    return pcc_capi_wrapper_call(descriptor, o, args, kwds)


@c_abi_typed_export("pcc_capi_method_wrapper_repr", "ptr", ("ptr",))
def pcc_capi_method_wrapper_repr(wrapper) -> c_ptr:
    # "<method-wrapper '__add__' of T object at 0x...>": the tail of the
    # default repr of the object, "<T object at 0x...>".
    descriptor = pcc_gc_load_ptr(wrapper, ptr_add(wrapper, 24))
    shown = py_obj_default_repr(pcc_gc_load_ptr(wrapper, ptr_add(wrapper, 32)))
    if ptr_is_null(shown):
        return null()
    text = py_str_utf8(shown)
    name = load_ptr(load_ptr(descriptor, 40), 0)
    head = cstr("<method-wrapper '")
    size: int = strlen(head) + strlen(name) + strlen(text) + 8
    buffer = stack_alloc(1024)
    if size > 1024:
        return shown
    at: int = _put(buffer, 0, head)
    at = _put(buffer, at, name)
    at = _put(buffer, at, cstr("' of "))
    at = _put(buffer, at, ptr_add(text, 1))
    py_decref(shown)
    return py_str_new(buffer, at)


def _put(buffer, at: int, text) -> int:
    length: int = strlen(text)
    memcpy(ptr_add(buffer, at), text, length)
    return at + length


@c_abi_typed_export("pcc_capi_method_wrapper_getattro", "ptr", ("ptr", "ptr"))
def pcc_capi_method_wrapper_getattro(wrapper, key) -> c_ptr:
    name = py_str_utf8(key)
    if strcmp(name, cstr("__self__")) == 0:
        o = pcc_gc_load_ptr(wrapper, ptr_add(wrapper, 32))
        py_incref(o)
        return o
    if (
        strcmp(name, cstr("__name__")) == 0
        or strcmp(name, cstr("__qualname__")) == 0
        or strcmp(name, cstr("__doc__")) == 0
        or strcmp(name, cstr("__objclass__")) == 0
        or strcmp(name, cstr("__text_signature__")) == 0
    ):
        return pcc_capi_class_to_type_new(py_obj_getattr(pcc_gc_load_ptr(wrapper, ptr_add(wrapper, 24)), name))
    return PyObject_GenericGetAttr(wrapper, key)


@c_abi_typed_export("pcc_capi_method_wrapper_hash", "i64", ("ptr",))
def pcc_capi_method_wrapper_hash(wrapper) -> int:
    held = load_ptr(wrapper, 24)
    o = load_ptr(wrapper, 32)
    return (ptr_to_int(held) >> 4) ^ (ptr_to_int(o) >> 5)


@c_abi_typed_export("pcc_capi_method_wrapper_richcompare", "ptr", ("ptr", "ptr", "i32"))
def pcc_capi_method_wrapper_richcompare(left, right, op: int) -> c_ptr:
    kind = global_addr("pcc_capi_method_wrapper_type")
    if (op != 2 and op != 3) or not ptr_eq(pcc_capi_type(right), kind):
        return _not_implemented()
    same: int = 0
    if ptr_eq(load_ptr(left, 24), load_ptr(right, 24)) and ptr_eq(load_ptr(left, 32), load_ptr(right, 32)):
        same = 1
    if op == 3:
        same = 1 - same
    return PyBool_FromLong(same)


# --- special methods of a Python class ---------------------------------


def _is_overridden(type_obj, name) -> int:
    """1 when the class of the MRO that has ``name`` first gives a value C code
    did not put there, 2 when that value is None, 0 otherwise."""
    key = py_str_new(name, strlen(name))
    if ptr_is_null(key):
        return 0
    answer: int = 0
    index: int = 0
    while index < 512:
        entry = pcc_capi_type_mro_at(type_obj, index)
        if ptr_is_null(entry):
            break
        native: int = 0
        if pcc_capi_type_has_class(entry) != 0 and ptr_is_null(pcc_capi_class_type_owner(entry)):
            native = 1  # object, or another builtin class
        value = pcc_capi_type_own_lookup(entry, name, key)
        if not ptr_is_null(value):
            if _is_none(value) != 0:
                answer = 2
            elif native == 0 and _is_native_special(value) == 0:
                answer = 1
            _drop(value)
            break
        index += 1
    py_decref(key)
    return answer


def _is_native_special(value) -> int:
    """Whether a value is a slot wrapper, or the ``__new__`` of a C type."""
    if is_tagged_int(value):
        return 0
    if ptr_eq(pcc_capi_cext_type_for_object(value), global_addr("PyWrapperDescr_Type")):
        return 1
    if load_i32(value, 8) == PY_TYPE_FUNC and ptr_eq(load_ptr(value, 16), global_addr("pcc_capi_new_method")):
        return 1
    return 0


def _own_table(type_obj, table: int) -> c_ptr:
    """The method table inside a heap type, filled from an inherited one."""
    offset: int = 416  # as_async
    size: int = 32
    if table == 104:
        offset = 448
        size = 288
    elif table == 120:
        offset = 736
        size = 24
    elif table == 112:
        offset = 760
        size = 80
    own = ptr_add(type_obj, offset)
    current = load_ptr(type_obj, table)
    if not ptr_eq(current, own):
        if not ptr_is_null(current):
            memcpy(own, current, size)
        store_ptr(type_obj, table, own)
    return own


def _inherited_slot(type_obj, table: int, offset: int, mine) -> c_ptr:
    """The slot the first base in the MRO gives, once no Python method is left."""
    index: int = 1
    while index < 512:
        entry = pcc_capi_type_mro_at(type_obj, index)
        if ptr_is_null(entry):
            return null()
        value = _slot_at(entry, table, offset)
        if not ptr_is_null(value) and not ptr_eq(value, mine):
            return value
        index += 1
    return null()


def _fix_slot(type_obj, first: int, count: int) -> None:
    """Choose the function of one slot from every special method it serves."""
    row = _row_at(first)
    table: int = load_i64(row, 8)
    offset: int = load_i64(row, 16)
    overridden: int = 0
    index: int = first
    while index < count and overridden == 0:
        other = _row_at(index)
        if load_i64(other, 8) == table and load_i64(other, 16) == offset:
            overridden = _is_overridden(type_obj, load_ptr(other, 0))
            if overridden == 2 and (table != 0 or offset != 128):
                overridden = 1
        index += 1
    generic = load_ptr(row, 32)
    value = generic
    if overridden == 2:
        value = global_addr("PyObject_HashNotImplemented")
    elif overridden == 0:
        current = _slot_at(type_obj, table, offset)
        if ptr_is_null(generic) or not ptr_eq(current, generic):
            return
        value = _inherited_slot(type_obj, table, offset, generic)
    if table != 0:
        store_ptr(_own_table(type_obj, table), offset, value)
        return
    store_ptr(type_obj, offset, value)
    if offset == 136 and overridden != 0:
        # A Python __call__ is not reached through tp_vectorcall_offset.
        flags: int = load_i64(type_obj, 176)
        store_i64(type_obj, 176, flags & ~0x800)


def _slot_seen(first: int) -> int:
    row = _row_at(first)
    index: int = 0
    while index < first:
        other = _row_at(index)
        if load_i64(other, 8) == load_i64(row, 8) and load_i64(other, 16) == load_i64(row, 16):
            return 1
        index += 1
    return 0


@c_abi_typed_export("pcc_capi_type_fix_slots", "i32", ("ptr",))
def pcc_capi_type_fix_slots(type_obj) -> int:
    """CPython's fixup_slot_dispatchers for a class type_new made."""
    count: int = _row_count()
    index: int = 0
    while index < count:
        if _slot_seen(index) == 0:
            _fix_slot(type_obj, index, count)
        index += 1
    if py_err_occurred() != 0:
        return -1
    return 0


def _is_iterator_class(cls) -> int:
    """Whether the runtime made ``cls`` for its iterators or generators: its
    instances step through py_obj_next, not through a method of the class."""
    kind: int = py_iter_adapter_class_kind(cls)
    if kind >= 0:
        return 1 if kind != 8 else 0  # range is iterable, not an iterator
    classes = global_addr("pcc_type_cls_iterators")
    index: int = 0
    while index < 12:
        if ptr_eq(load_ptr(classes, index * 8), cls):
            return 1
        index += 1
    return 0


def _class_defines(cls, first: int, count: int) -> int:
    """1 when the body of ``cls`` defines a special method of the slot, 2 when
    it sets it to None, 0 otherwise."""
    row = _row_at(first)
    index: int = first
    while index < count:
        other = _row_at(index)
        if load_i64(other, 8) == load_i64(row, 8) and load_i64(other, 16) == load_i64(row, 16):
            value = py_class_own_attribute(cls, load_ptr(other, 0))
            if not ptr_is_null(value):
                hidden: int = _is_none(value)
                _drop(value)
                return 1 + hidden
        index += 1
    return 0


def _class_slot(type_obj, first: int, count: int) -> c_ptr:
    """The function of one slot of a pcc class: ours when a class of its MRO
    defines the special method, else the one the builtin type found first
    there has."""
    row = _row_at(first)
    table: int = load_i64(row, 8)
    offset: int = load_i64(row, 16)
    index: int = 0
    while index < 512:
        entry = pcc_capi_type_mro_at(type_obj, index)
        if ptr_is_null(entry):
            break
        cls = pcc_capi_class_type_owner(entry)
        if ptr_is_null(cls):
            value = _slot_at(entry, table, offset)
            if not ptr_is_null(value):
                return value
        else:
            defined: int = _class_defines(cls, first, count)
            if defined == 2 and table == 0 and offset == 128:
                return global_addr("PyObject_HashNotImplemented")
            if defined != 0:
                return load_ptr(row, 32)
        index += 1
    return null()


def _class_new(type_obj) -> c_ptr:
    """tp_new of a pcc class: what makes an instance is its ``__new__``, and
    only a C type found before one has a function of its own. ``type`` keeps
    its own, by which C code knows a metaclass without a ``__new__``."""
    index: int = 0
    while index < 512:
        entry = pcc_capi_type_mro_at(type_obj, index)
        if ptr_is_null(entry):
            break
        cls = pcc_capi_class_type_owner(entry)
        if ptr_is_null(cls):
            if ptr_eq(entry, global_addr("PyType_Type")) or pcc_capi_type_has_class(entry) == 0:
                value = load_ptr(entry, 320)
                if not ptr_is_null(value) and not ptr_eq(value, load_ptr(global_addr("PyBaseObject_Type"), 320)):
                    return value
        else:
            value = py_class_own_attribute(cls, cstr("__new__"))
            if not ptr_is_null(value):
                _drop(value)
                break
        index += 1
    return function_addr("pcc_capi_class_new")


def _class_buffer_slots(type_obj) -> c_ptr:
    index: int = 1
    while index < 512:
        entry = pcc_capi_type_mro_at(type_obj, index)
        if ptr_is_null(entry):
            break
        value = load_ptr(entry, 168)  # tp_as_buffer
        if not ptr_is_null(value):
            return value
        index += 1
    return null()


@c_abi_typed_export("pcc_capi_class_fill_slots", "void", ("ptr", "ptr"))
def pcc_capi_class_fill_slots(type_obj, cls) -> None:
    """Fill the slots C code reads from the type object of a pcc class. The
    caller repeats this once a class has changed."""
    pending = null()
    if py_err_occurred() != 0:
        pending = PyErr_GetRaisedException()
    store_ptr(type_obj, 88, ptr_add(type_obj, 416))  # tp_as_async
    store_ptr(type_obj, 104, ptr_add(type_obj, 448))  # tp_as_number
    store_ptr(type_obj, 120, ptr_add(type_obj, 736))  # tp_as_mapping
    store_ptr(type_obj, 112, ptr_add(type_obj, 760))  # tp_as_sequence
    store_ptr(type_obj, 168, _class_buffer_slots(type_obj))
    iterates: int = _is_iterator_class(cls)
    exception: int = load_i64(type_obj, 176) & 0x40000000  # Py_TPFLAGS_BASE_EXC_SUBCLASS
    count: int = _row_count()
    index: int = 0
    while index < count:
        row = _row_at(index)
        table: int = load_i64(row, 8)
        offset: int = load_i64(row, 16)
        if _slot_seen(index) == 0:
            value = null()
            if table == 0 and offset == 320:
                # An exception class has the one of pcc_capi_exception_type_ready.
                value = load_ptr(type_obj, 320) if exception != 0 else _class_new(type_obj)
            elif iterates != 0 and table == 0 and offset == 224:
                value = global_addr("PyObject_SelfIter")
            elif iterates != 0 and table == 0 and offset == 232:
                value = global_addr("pcc_capi_iter_next_slot")
            else:
                value = _class_slot(type_obj, index, count)
            store_ptr(_table_of(type_obj, table), offset, value)
        index += 1
    if exception != 0:
        pcc_capi_exception_slots_ready(type_obj)
    if py_err_occurred() != 0:
        py_clear_exception()
    if not ptr_is_null(pending):
        PyErr_SetRaisedException(pending)


def _table_of(type_obj, table: int) -> c_ptr:
    if table == 0:
        return type_obj
    return load_ptr(type_obj, table)


@c_abi_typed_export("pcc_capi_type_special_changed", "i32", ("ptr", "ptr"))
def pcc_capi_type_special_changed(type_obj, name) -> int:
    """A name of a heap type was set or deleted: choose the slot again, in the
    classes below it as well (CPython's update_slot)."""
    count: int = _row_count()
    index: int = 0
    known: int = 0
    while index < count and known == 0:
        if strcmp(load_ptr(_row_at(index), 0), name) == 0:
            known = 1
        index += 1
    if known == 0:
        return 0
    status: int = pcc_capi_type_fix_slots(type_obj)
    registered: int = atomic_load_i32(global_addr("pcc_capi_cext_type_count"), 0, "acquire")
    index = 0
    while index < registered and status == 0:
        other = pcc_capi_cext_type_at(index)
        if (
            not ptr_is_null(other)
            and not ptr_eq(other, type_obj)
            and pcc_capi_type_has_class(other) == 0
            and pcc_capi_type_is_python_class(other) != 0
            and pcc_capi_type_derives(other, type_obj) != 0
        ):
            status = pcc_capi_type_fix_slots(other)
        index += 1
    return status
