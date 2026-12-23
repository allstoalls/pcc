"""No-libpython copy/deepcopy and process-local pickle protocol.

This keeps the intentionally narrow ABI of the removed ``src/py_pickle_copy.c``.
The pickle payload is a process-local registry token, not CPython pickle wire
compatibility.

An object of a C extension type, and one whose class defines a reduction, is
rebuilt as ``copyreg`` and ``copy._reconstruct`` rebuild it: from the callable,
arguments, state and items its ``__reduce_ex__`` or ``__reduce__`` returns.
"""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import C_POINTER_SIZE, PYCLASSOBJECT_N_FIELDS_OFFSET, PYINSTANCEOBJECT_CLS_OFFSET, PYINSTANCEOBJECT_FIELDS_OFFSET, PY_TYPE_BOOL, PY_TYPE_BYTEARRAY, PY_TYPE_BYTES, PY_TYPE_CLASS, PY_TYPE_DICT, PY_TYPE_EXC, PY_TYPE_FLOAT, PY_TYPE_FUNC, PY_TYPE_INSTANCE, PY_TYPE_INT, PY_TYPE_LIST, PY_TYPE_MEMORYVIEW, PY_TYPE_NONE, PY_TYPE_SET, PY_TYPE_STR, PY_TYPE_TUPLE, PY_TYPE_USER_CLASS_START

from pcc.extern import c_abi_export, c_int32, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    call_ptr1,
    call_ptr2,
    call_ptr3,
    call_ptr4,
    cstr,
    define_global_i64,
    define_global_ptr_null,
    global_addr,
    global_load_ptr,
    global_store_ptr,
    is_tagged_int,
    load_i8,
    load_i32,
    load_i64,
    load_ptr,
    malloc,
    memcpy,
    null,
    ptr_add,
    ptr_eq,
    ptr_is_null,
    ptr_to_int,
    stack_alloc,
    store_i8,
    store_i64,
    store_ptr,
    untag_int,
)


py_incref = extern("py_incref", (c_ptr,), c_void)
py_instance_fields_in_dict = extern("py_instance_fields_in_dict", (c_ptr,), c_int64)
py_dict_mark_instance_fields = extern("py_dict_mark_instance_fields", (c_ptr,), c_void)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_raise = extern("py_raise", (c_ptr,), c_void)
# py_raise increfs; a caller that created the exception must release it.
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_runtime_error_if_unset = extern(
    "py_runtime_error_if_unset", (c_ptr, c_ptr), c_ptr
)
py_list_new = extern("py_list_new", (c_int64,), c_ptr)
py_list_append = extern("py_list_append", (c_ptr, c_ptr), c_void)
py_list_len = extern("py_list_len", (c_ptr,), c_int64)
py_list_get = extern("py_list_get", (c_ptr, c_int64), c_ptr)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_tuple_len = extern("py_tuple_len", (c_ptr,), c_int64)
py_tuple_get = extern("py_tuple_get", (c_ptr, c_int64), c_ptr)
py_tuple_set_item = extern("py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void)
py_obj_id = extern("py_obj_id", (c_ptr,), c_int64)
py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
py_dict_get = extern("py_dict_get", (c_ptr, c_ptr), c_ptr)
py_dict_new = extern("py_dict_new", (), c_ptr)
py_dict_set = extern("py_dict_set", (c_ptr, c_ptr, c_ptr), c_void)
py_dict_entries_used = extern("py_dict_entries_used", (c_ptr,), c_int64)
py_dict_entry_key_at = extern("py_dict_entry_key_at", (c_ptr, c_int64), c_ptr)
py_dict_entry_value_at = extern("py_dict_entry_value_at", (c_ptr, c_int64), c_ptr)
py_set_new = extern("py_set_new", (), c_ptr)
py_set_is_frozen = extern("py_set_is_frozen", (c_ptr,), c_int64)
py_frozenset_new = extern("py_frozenset_new", (), c_ptr)
py_set_add = extern("py_set_add", (c_ptr, c_ptr), c_void)
py_set_items = extern("py_set_items", (c_ptr,), c_ptr)
py_class_lookup = extern("py_class_lookup", (c_ptr, c_ptr), c_ptr)
py_instance_new = extern("py_instance_new", (c_ptr,), c_ptr)
py_instance_copy_builtin_payload = extern("py_instance_copy_builtin_payload", (c_ptr, c_ptr), c_void)
py_class_keeps_builtin_items = extern("py_class_keeps_builtin_items", (c_ptr, c_int64), c_int64)
py_dict_payload = extern("py_dict_payload", (c_ptr,), c_ptr)
py_list_payload = extern("py_list_payload", (c_ptr,), c_ptr)
py_set_payload = extern("py_set_payload", (c_ptr,), c_ptr)
py_obj_vars = extern("py_obj_vars", (c_ptr,), c_ptr)
py_instance_load_stored_field = extern(
    "py_instance_load_stored_field", (c_ptr, c_int64, c_ptr), c_int64,
)
py_instance_set_field = extern("py_instance_set_field", (c_ptr, c_int32, c_ptr), c_void)
py_func_call = extern("py_func_call", (c_ptr, c_ptr), c_ptr)
py_obj_call = extern("py_obj_call", (c_ptr, c_ptr, c_ptr), c_ptr)
py_obj_getattr = extern("py_obj_getattr", (c_ptr, c_ptr), c_ptr)
py_isinstance = extern("py_isinstance", (c_ptr, c_ptr), c_int64)
py_exc_builtin_class = extern("py_exc_builtin_class", (c_int64,), c_ptr)
py_dict_update = extern("py_dict_update", (c_ptr, c_ptr), c_void)
py_obj_getattr_maybe = extern("py_obj_getattr_maybe", (c_ptr, c_ptr), c_ptr)
py_obj_generic_setattr = extern("py_obj_generic_setattr", (c_ptr, c_ptr, c_ptr), c_int64)
py_obj_setitem = extern("py_obj_setitem", (c_ptr, c_ptr, c_ptr), c_void)
py_obj_iter = extern("py_obj_iter", (c_ptr,), c_ptr)
py_obj_iter_next = extern("py_obj_iter_next", (c_ptr,), c_ptr)
py_sys_modules_find = extern("py_sys_modules_find", (c_ptr,), c_ptr)
py_type_builtin = extern("py_type_builtin", (c_ptr,), c_ptr)
py_exc_matches = extern("py_exc_matches", (c_ptr, c_ptr), c_int64)
py_current_exception = extern("py_current_exception", (), c_ptr)
py_clear_exception = extern("py_clear_exception", (), c_void)
py_raise_type_named_error = extern("py_raise_type_named_error", (c_ptr, c_ptr, c_ptr), c_ptr)
pcc_capi_is_cext_type_tag = extern("pcc_capi_is_cext_type_tag", (c_int64,), c_int64)
pcc_capi_special_bound = extern("pcc_capi_special_bound", (c_ptr, c_ptr), c_ptr)
py_exc_dict = extern("py_exc_dict", (c_ptr, c_int64), c_ptr)
py_exc_member_family = extern("py_exc_member_family", (c_ptr,), c_int64)
py_exc_state = extern("py_exc_state", (c_ptr,), c_ptr)
py_os_error_get_field = extern("py_os_error_get_field", (c_ptr, c_int64), c_ptr)
py_obj_setattr = extern("py_obj_setattr", (c_ptr, c_ptr, c_ptr), c_int64)
py_exc_member_value = extern("py_exc_member_value", (c_ptr, c_ptr, c_int64), c_ptr)
py_bytes_new = extern("py_bytes_new", (c_ptr, c_int64), c_ptr)
py_bytes_len = extern("py_bytes_len", (c_ptr,), c_int64)
py_bytearray_from_obj = extern("py_bytearray_from_obj", (c_ptr,), c_ptr)
py_value_is_frozendict = extern("py_value_is_frozendict", (c_ptr,), c_int64)
py_str_utf8 = extern("py_str_utf8", (c_ptr,), c_ptr)
py_str_byte_len = extern("py_str_byte_len", (c_ptr,), c_int64)
pcc_gc_retain = extern("pcc_gc_retain", (c_ptr,), c_ptr)
pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
pcc_gc_store_ptr = extern("pcc_gc_store_ptr", (c_ptr, c_ptr, c_ptr), c_void)


define_global_ptr_null("pcc_pickle_entries")
define_global_i64("pcc_pickle_next_id", 1)


def _type_of(obj) -> int:
    if is_tagged_int(obj) != 0:
        return PY_TYPE_INT
    return load_i32(obj, 8)


pcc_gc_pointer_is_managed = extern(
    "pcc_gc_pointer_is_managed", (c_ptr,), c_int64
)


def _ptr_can_have_header(obj) -> int:
    return pcc_gc_pointer_is_managed(obj)


def _is_heap_obj(obj) -> int:
    return _ptr_can_have_header(obj)


def _is_instance(obj) -> int:
    if _is_heap_obj(obj) == 0:
        return 0
    tag: int = _type_of(obj)
    if tag == PY_TYPE_INSTANCE or tag >= PY_TYPE_USER_CLASS_START:
        return 1
    return 0


def _instance_class(obj):
    if _is_instance(obj) == 0:
        return null()
    return pcc_gc_load_ptr(obj, ptr_add(obj, PYINSTANCEOBJECT_CLS_OFFSET))


def _dynamic_attr_slot(instance):
    if ptr_is_null(instance) != 0:
        return null()
    cls = _instance_class(instance)
    if ptr_is_null(cls) != 0:
        return null()
    n_fields: int = load_i32(cls, PYCLASSOBJECT_N_FIELDS_OFFSET)
    if n_fields < 0:
        n_fields = 0
    return ptr_add(
        instance,
        PYINSTANCEOBJECT_FIELDS_OFFSET + n_fields * C_POINTER_SIZE,
    )


def _lookup_method(obj, name):
    cls = _instance_class(obj)
    if ptr_is_null(cls) != 0:
        return null()
    return py_class_lookup(cls, name)


def _copy_require_result(result, helper_name, message):
    if ptr_is_null(result) != 0:
        py_runtime_error_if_unset(helper_name, message)
    return result


def _call_method_with_args(method, self_obj, args):
    if ptr_is_null(method) != 0:
        return null()
    n: int = 0
    if ptr_is_null(args) == 0:
        n = py_tuple_len(args)
    if _is_heap_obj(method) != 0 and _type_of(method) == PY_TYPE_FUNC:
        full_args = py_tuple_new(n + 1)
        if ptr_is_null(full_args) != 0:
            return _copy_require_result(
                null(),
                cstr("py_tuple_new"),
                cstr("copy callback argument tuple allocation failed"),
            )
        py_tuple_set_item(full_args, 0, self_obj)
        i: int = 0
        while i < n:
            item = py_tuple_get(args, i)
            if ptr_is_null(item) != 0:
                _copy_require_result(
                    null(),
                    cstr("py_tuple_get"),
                    cstr("copy callback argument lookup failed"),
                )
                py_decref(full_args)
                return null()
            py_tuple_set_item(full_args, i + 1, item)
            py_decref(item)
            i = i + 1
        result = py_func_call(method, full_args)
        _copy_require_result(
            result,
            cstr("copy_call_method_with_args"),
            cstr("copy callback returned NULL without setting an exception"),
        )
        py_decref(full_args)
        return result
    if n == 0:
        result = call_ptr1(method, self_obj)
        return _copy_require_result(
            result,
            cstr("copy_call_method_with_args"),
            cstr("copy callback returned NULL without setting an exception"),
        )
    a0 = py_tuple_get(args, 0)
    if ptr_is_null(a0) != 0:
        return _copy_require_result(
            null(),
            cstr("py_tuple_get"),
            cstr("copy callback argument lookup failed"),
        )
    if n == 1:
        result = call_ptr2(method, self_obj, a0)
        _copy_require_result(
            result,
            cstr("copy_call_method_with_args"),
            cstr("copy callback returned NULL without setting an exception"),
        )
        py_decref(a0)
        return result
    a1 = py_tuple_get(args, 1)
    if ptr_is_null(a1) != 0:
        _copy_require_result(
            null(),
            cstr("py_tuple_get"),
            cstr("copy callback argument lookup failed"),
        )
        py_decref(a0)
        return null()
    if n == 2:
        result = call_ptr3(method, self_obj, a0, a1)
        _copy_require_result(
            result,
            cstr("copy_call_method_with_args"),
            cstr("copy callback returned NULL without setting an exception"),
        )
        py_decref(a0)
        py_decref(a1)
        return result
    a2 = py_tuple_get(args, 2)
    if ptr_is_null(a2) != 0:
        _copy_require_result(
            null(),
            cstr("py_tuple_get"),
            cstr("copy callback argument lookup failed"),
        )
        py_decref(a0)
        py_decref(a1)
        return null()
    if n == 3:
        result = call_ptr4(method, self_obj, a0, a1, a2)
        _copy_require_result(
            result,
            cstr("copy_call_method_with_args"),
            cstr("copy callback returned NULL without setting an exception"),
        )
        py_decref(a0)
        py_decref(a1)
        py_decref(a2)
        return result
    py_decref(a0)
    py_decref(a1)
    py_decref(a2)
    py_raise_owned(py_exc_new(3, cstr("too many native method args")))
    return null()


def _call_unary(method, self_obj):
    return _call_method_with_args(method, self_obj, null())


def _call_binary(method, self_obj, arg):
    args = py_tuple_new(1)
    if ptr_is_null(args) != 0:
        return _copy_require_result(
            null(),
            cstr("py_tuple_new"),
            cstr("copy callback argument tuple allocation failed"),
        )
    py_tuple_set_item(args, 0, arg)
    result = _call_method_with_args(method, self_obj, args)
    py_decref(args)
    return result


def _memo_get(memo, obj):
    # Python hooks and the native copier must agree on id(obj) and share
    # a single namespace, including entries installed before this call.
    key = py_int_from_i64(py_obj_id(obj))
    if ptr_is_null(key) != 0:
        return null()
    found = py_dict_get(memo, key)
    py_decref(key)
    return found


def _memo_set(memo, obj, value) -> int:
    """Publish the destination before descending and retain the source.

    The caller can reuse its memo across calls. Keep source identities alive
    under id(memo), as copy._keep_alive does, so addresses cannot be reused.
    """
    key = py_int_from_i64(py_obj_id(obj))
    if ptr_is_null(key) != 0:
        return -1
    py_dict_set(memo, key, value)
    py_decref(key)
    if py_err_occurred() != 0:
        return -1
    owner = py_int_from_i64(py_obj_id(memo))
    if ptr_is_null(owner) != 0:
        return -1
    sources = py_dict_get(memo, owner)
    if ptr_is_null(sources) != 0 and py_err_occurred() == 0:
        sources = py_list_new(1)
        if ptr_is_null(sources) == 0:
            py_dict_set(memo, owner, sources)
    py_decref(owner)
    if ptr_is_null(sources) != 0:
        return -1
    if py_err_occurred() == 0:
        if _type_of(sources) == PY_TYPE_LIST:
            py_list_append(sources, obj)
        else:
            py_raise_owned(py_exc_new(3, cstr("deepcopy memo keep-alive entry must be a list")))
    py_decref(sources)
    if py_err_occurred() != 0:
        return -1
    return 0


def _fill_list(out, source, memo, deep: int) -> int:
    """Append the items of list ``source`` to list ``out``; -1 on failure."""
    i: int = 0
    while i < py_list_len(source):
        value = py_list_get(source, i)
        if deep != 0 and ptr_is_null(value) == 0:
            item = value
            value = _copy_object_deep(item, memo)
            py_decref(item)
        if ptr_is_null(value) != 0:
            py_runtime_error_if_unset(cstr("copy"), cstr("list item lookup failed"))
            return -1
        py_list_append(out, value)
        py_decref(value)
        i = i + 1
    return 0


def _copy_list(obj, memo, deep: int):
    out = py_list_new(py_list_len(obj))
    if ptr_is_null(out) != 0:
        return null()
    if (deep != 0 and _memo_set(memo, obj, out) != 0) or _fill_list(out, obj, memo, deep) != 0:
        py_decref(out)
        return null()
    return out


def _copy_shallow_tuple(obj):
    length: int = py_tuple_len(obj)
    out = py_tuple_new(length)
    if ptr_is_null(out) != 0:
        return null()
    i: int = 0
    while i < length:
        item = py_tuple_get(obj, i)
        py_tuple_set_item(out, i, item)
        if ptr_is_null(item) == 0:
            py_decref(item)
        i = i + 1
    return out


def _copy_deep_tuple(obj, memo):
    length: int = py_tuple_len(obj)
    out = py_tuple_new(length)
    if ptr_is_null(out) != 0:
        return null()
    # A Python hook can inspect memo. Do not expose a partially initialized
    # tuple. A recursive path through a mutable child may finish it first.
    changed: int = 0
    i: int = 0
    while i < length:
        item = py_tuple_get(obj, i)
        item_copy = _copy_object_deep(item, memo)
        if ptr_eq(item, item_copy) == 0:
            changed = 1
        if ptr_is_null(item) == 0:
            py_decref(item)
        if ptr_is_null(item_copy) != 0:
            py_decref(out)
            return null()
        py_tuple_set_item(out, i, item_copy)
        py_decref(item_copy)
        i = i + 1
    recursive = _memo_get(memo, obj)
    if ptr_is_null(recursive) == 0 or py_err_occurred() != 0:
        py_decref(out)
        return recursive
    if changed == 0:
        py_decref(out)
        py_incref(obj)
        return obj
    if _memo_set(memo, obj, out) != 0:
        py_decref(out)
        return null()
    return out


def _fill_dict(out, source, memo, deep: int) -> int:
    """Store the entries of dict ``source`` in dict ``out``; -1 on failure."""
    i: int = 0
    while i < py_dict_entries_used(source):
        key = py_dict_entry_key_at(source, i)
        if ptr_is_null(key) == 0:
            value = py_dict_entry_value_at(source, i)
            if deep != 0:
                old_key = key
                old_value = value
                key = _copy_object_deep(old_key, memo)
                value = null()
                if ptr_is_null(key) == 0:
                    value = _copy_object_deep(old_value, memo)
                py_decref(old_key)
                if ptr_is_null(old_value) == 0:
                    py_decref(old_value)
            if ptr_is_null(key) == 0 and ptr_is_null(value) == 0:
                py_dict_set(out, key, value)
            else:
                py_runtime_error_if_unset(cstr("copy"), cstr("dict entry lookup failed"))
            if ptr_is_null(value) == 0:
                py_decref(value)
            if ptr_is_null(key) == 0:
                py_decref(key)
            if py_err_occurred() != 0:
                return -1
        i = i + 1
    return 0


def _copy_dict(obj, memo, deep: int):
    out = py_dict_new()
    if ptr_is_null(out) != 0:
        return null()
    if (deep != 0 and _memo_set(memo, obj, out) != 0) or _fill_dict(out, obj, memo, deep) != 0:
        py_decref(out)
        return null()
    return out


def _copy_set(obj, memo, deep: int):
    frozen: int = py_set_is_frozen(obj)
    if frozen != 0 and deep == 0:
        # copy.copy(frozenset) is the frozenset itself.
        py_incref(obj)
        return obj
    out = null()
    if frozen != 0:
        out = py_frozenset_new()
    else:
        out = py_set_new()
    if ptr_is_null(out) != 0:
        return null()
    if deep != 0 and _memo_set(memo, obj, out) != 0:
        py_decref(out)
        return null()
    items = py_set_items(obj)
    if ptr_is_null(items) != 0:
        py_decref(out)
        return null()
    length: int = py_list_len(items)
    i: int = 0
    while i < length:
        item = py_list_get(items, i)
        value = item
        if deep != 0:
            value = _copy_object_deep(item, memo)
        if ptr_is_null(value) != 0:
            if ptr_is_null(item) == 0:
                py_decref(item)
            py_decref(items)
            py_decref(out)
            return null()
        py_set_add(out, value)
        if deep != 0:
            py_decref(value)
        py_decref(item)
        i = i + 1
    py_decref(items)
    return out


def _is_exception_instance(obj) -> int:
    base = py_exc_builtin_class(0)  # PY_EXC_BASE
    if ptr_is_null(base) != 0:
        return 0
    return 1 if py_isinstance(obj, base) != 0 else 0


def _exception_reduction_args(obj, args):
    """``args`` (consumed) as __reduce__ passes them to the class: OSError
    puts the filenames back that its constructor took out of them."""
    if ptr_is_null(args) != 0 or _is_tuple(args) == 0 or py_tuple_len(args) != 2:
        return args
    state = py_exc_state(obj)
    if ptr_is_null(state) != 0 or py_exc_member_family(obj) != 14:  # PY_EXC_OSERROR
        return args
    filename = py_os_error_get_field(state, 3)
    filename2 = py_os_error_get_field(state, 4)
    result = args
    if ptr_is_null(filename) == 0 and _is_none(filename) == 0:
        count: int = 3 if ptr_is_null(filename2) != 0 or _is_none(filename2) != 0 else 5
        result = py_tuple_new(count)
        if ptr_is_null(result) == 0:
            index: int = 0
            while index < 2:
                item = py_tuple_get(args, index)
                py_tuple_set_item(result, index, item)
                py_decref(item)
                index = index + 1
            py_tuple_set_item(result, 2, filename)
            if count == 5:
                py_tuple_set_item(result, 3, global_load_ptr("py_None"))
                py_tuple_set_item(result, 4, filename2)
        py_decref(args)
    if ptr_is_null(filename) == 0:
        py_decref(filename)
    if ptr_is_null(filename2) == 0:
        py_decref(filename2)
    return result


def _copy_exception_new(obj, cls, memo, deep: int):
    """``cls(*args)``, a NEW reference. CPython copies an exception through
    BaseException's (type, args, __dict__) reduction: __new__ and __init__
    run again on its args, deep-copied for a deep copy, and the copy has no
    cause, context or traceback."""
    args = _exception_reduction_args(obj, py_obj_getattr(obj, cstr("args")))
    if ptr_is_null(args) != 0:
        return null()
    if deep != 0:
        copied = _copy_object_deep(args, memo)
        py_decref(args)
        args = copied
        if ptr_is_null(args) != 0:
            return null()
    out = py_obj_call(cls, args, null())
    py_decref(args)
    return out


def _copy_builtin_exception(obj, memo, deep: int):
    """A builtin exception object's copy: ``type(obj)(*obj.args)`` with
    its instance dict's entries and the members CPython's __reduce__ state
    carries (ImportError's name, path and name_from, AttributeError's
    name), deep-copied for a deep copy."""
    out = _copy_exception_new(obj, pcc_gc_load_ptr(obj, ptr_add(obj, 16)), memo, deep)
    if ptr_is_null(out) == 0 and deep != 0 and _memo_set(memo, obj, out) != 0:
        py_decref(out)
        return null()
    attrs = null()
    if ptr_is_null(out) == 0:
        attrs = py_exc_dict(obj, 0)
    if ptr_is_null(attrs) == 0:
        if deep != 0:
            copied = _copy_object_deep(attrs, memo)
            py_decref(attrs)
            attrs = copied
        target = null()
        if ptr_is_null(attrs) == 0:
            target = py_exc_dict(out, 1)
        if ptr_is_null(target) == 0:
            py_dict_update(target, attrs)
            py_decref(target)
        if ptr_is_null(attrs) == 0:
            py_decref(attrs)
        if py_err_occurred() != 0:
            py_decref(out)
            return null()
    if ptr_is_null(out) == 0 and _copy_exception_members(obj, out, memo, deep) != 0:
        py_decref(out)
        return null()
    return out


def _copy_exception_members(obj, out, memo, deep: int) -> int:
    """Carry the members CPython's __reduce__ state holds from exception
    ``obj`` to its copy ``out``: ImportError's name, path and name_from,
    AttributeError's name. -1 on failure."""
    family: int = py_exc_member_family(obj)
    failed: int = 0
    if family == 20 or family == 6:  # ImportError, AttributeError
        failed = _copy_exception_member(obj, out, cstr("name"), family, memo, deep)
    if family == 20 and failed == 0:
        failed = _copy_exception_member(obj, out, cstr("path"), family, memo, deep)
    if family == 20 and failed == 0:
        failed = _copy_exception_member(obj, out, cstr("name_from"), family, memo, deep)
    return failed


def _copy_exception_member(obj, out, name, family: int, memo, deep: int) -> int:
    """Set member ``name`` of exception copy ``out`` to ``obj``'s, when it
    is set; -1 on failure."""
    value = py_exc_member_value(obj, name, family)
    if ptr_is_null(value) != 0:
        return -1 if py_err_occurred() != 0 else 0
    if deep != 0:
        copied = _copy_object_deep(value, memo)
        py_decref(value)
        value = copied
        if ptr_is_null(value) != 0:
            return -1
    rc: int = py_obj_setattr(out, name, value)
    py_decref(value)
    return rc


# --- rebuilding from a reduction -----------------------------------------


def _is_none(value) -> int:
    return ptr_eq(value, global_load_ptr("py_None"))


def _is_tuple(value) -> int:
    if ptr_is_null(value) != 0 or _is_heap_obj(value) == 0:
        return 0
    return 1 if _type_of(value) == PY_TYPE_TUPLE else 0


def _is_c_object(obj) -> int:
    """Whether ``obj`` is an instance of a C extension type."""
    if _is_heap_obj(obj) == 0:
        return 0
    return pcc_capi_is_cext_type_tag(_type_of(obj))


def _call_with(function, first):
    """``function(first)``, or ``function()`` when ``first`` is NULL."""
    count: int = 1
    if ptr_is_null(first) != 0:
        count = 0
    args = py_tuple_new(count)
    if ptr_is_null(args) != 0:
        return null()
    if count != 0:
        py_tuple_set_item(args, 0, first)
    result = py_obj_call(function, args, null())
    py_decref(args)
    return result


def _call_method_with(obj, name, first) -> int:
    """``obj.name(first)`` with the result dropped; -1 on failure."""
    method = py_obj_getattr(obj, name)
    if ptr_is_null(method) != 0:
        return -1
    result = _call_with(method, first)
    py_decref(method)
    if ptr_is_null(result) != 0:
        return -1
    py_decref(result)
    return 0


def _optional_attribute(obj, name):
    """NEW ``getattr(obj, name, None)`` with NULL for a missing attribute; the
    error state tells a failure apart."""
    found = py_obj_getattr_maybe(obj, name)
    if ptr_is_null(found) != 0 and py_err_occurred() != 0:
        if py_exc_matches(py_current_exception(), py_exc_builtin_class(6)) != 0:  # AttributeError
            py_clear_exception()
    return found


def _registered_reducer(obj):
    """NEW ``copyreg.dispatch_table.get(type(obj))``, or NULL when the program
    registered none. The error state tells a failure apart."""
    module = py_sys_modules_find(cstr("copyreg"))
    if ptr_is_null(module) != 0:
        return null()
    table = null()
    if _is_none(module) == 0:
        table = _optional_attribute(module, cstr("dispatch_table"))
    py_decref(module)
    if ptr_is_null(table) != 0:
        return null()
    found = null()
    if _is_heap_obj(table) != 0 and _type_of(table) == PY_TYPE_DICT:
        cls = py_type_builtin(obj)
        if ptr_is_null(cls) == 0:
            found = py_dict_get(table, cls)
            py_decref(cls)
    py_decref(table)
    return found


def _reduction(obj):
    """NEW result of the object's registered reducer, its ``__reduce_ex__(4)``
    or its ``__reduce__()``; NULL with CPython's TypeError when it has none."""
    reducer = _registered_reducer(obj)
    if ptr_is_null(reducer) == 0:
        result = _call_with(reducer, obj)
        py_decref(reducer)
        return result
    if py_err_occurred() != 0:
        return null()
    first = py_int_from_i64(4)
    if ptr_is_null(first) != 0:
        return null()
    method = _optional_attribute(obj, cstr("__reduce_ex__"))
    if ptr_is_null(method) != 0 and py_err_occurred() == 0:
        py_decref(first)
        first = null()
        method = _optional_attribute(obj, cstr("__reduce__"))
    result = null()
    if ptr_is_null(method) == 0:
        result = _call_with(method, first)
        py_decref(method)
    elif py_err_occurred() == 0:
        py_raise_type_named_error(cstr("cannot pickle '"), obj, cstr("' object"))
    if ptr_is_null(first) == 0:
        py_decref(first)
    return result


def _reduction_item(reduced, index: int, memo, deep: int):
    """NEW item ``index`` of a reduction, copied for a deep copy; the None
    object for one the reduction leaves out."""
    if index >= py_tuple_len(reduced):
        missing = global_load_ptr("py_None")
        py_incref(missing)
        return missing
    item = py_tuple_get(reduced, index)
    if deep == 0 or ptr_is_null(item) != 0:
        return item
    copied = _copy_object_deep(item, memo)
    py_decref(item)
    return copied


def _set_attributes(out, attributes, plain: int) -> int:
    """Store the entries of dict ``attributes`` on ``out``: past the class's
    own ``__setattr__`` for the instance dict (``plain``), else through it."""
    if _is_none(attributes) != 0:
        return 0
    if _is_heap_obj(attributes) == 0 or _type_of(attributes) != PY_TYPE_DICT:
        py_raise_type_named_error(cstr("'"), attributes, cstr("' object is not a mapping"))
        return -1
    used: int = py_dict_entries_used(attributes)
    i: int = 0
    while i < used:
        key = py_dict_entry_key_at(attributes, i)
        if ptr_is_null(key) == 0:
            value = py_dict_entry_value_at(attributes, i)
            text = py_str_utf8(key)
            if ptr_is_null(value) == 0 and ptr_is_null(text) == 0:
                if plain != 0:
                    py_obj_generic_setattr(out, text, value)
                else:
                    py_obj_setattr(out, text, value)
            if ptr_is_null(value) == 0:
                py_decref(value)
            py_decref(key)
            if py_err_occurred() != 0:
                return -1
        i = i + 1
    return 0


def _apply_state(out, state) -> int:
    """``out.__setstate__(state)``, or the instance dict and slots a class
    without it is given; -1 on failure."""
    setter = _optional_attribute(out, cstr("__setstate__"))
    if ptr_is_null(setter) == 0:
        result = _call_with(setter, state)
        py_decref(setter)
        if ptr_is_null(result) != 0:
            return -1
        py_decref(result)
        return 0
    if py_err_occurred() != 0:
        return -1
    if _is_tuple(state) == 0 or py_tuple_len(state) != 2:
        return _set_attributes(out, state, 1)
    attributes = py_tuple_get(state, 0)
    failed: int = _set_attributes(out, attributes, 1)
    py_decref(attributes)
    if failed == 0:
        slots = py_tuple_get(state, 1)
        failed = _set_attributes(out, slots, 0)
        py_decref(slots)
    return failed


def _add_items(out, items, memo, deep: int, pairs: int) -> int:
    """``out.append(item)`` for each item, or ``out[key] = value`` for each
    pair; -1 on failure."""
    if _is_none(items) != 0:
        return 0
    iterator = py_obj_iter(items)
    if ptr_is_null(iterator) != 0:
        return -1
    failed: int = 0
    while failed == 0:
        item = py_obj_iter_next(iterator)
        if ptr_is_null(item) != 0:
            if py_err_occurred() != 0:
                if py_exc_matches(py_current_exception(), py_exc_builtin_class(8)) != 0:  # StopIteration
                    py_clear_exception()
                else:
                    failed = -1
            break
        value = item
        if deep != 0:
            value = _copy_object_deep(item, memo)
            py_decref(item)
        if ptr_is_null(value) != 0:
            failed = -1
        elif pairs == 0:
            failed = _call_method_with(out, cstr("append"), value)
        elif _is_tuple(value) == 0 or py_tuple_len(value) != 2:
            py_raise_owned(py_exc_new(3, cstr("a reduction's dict items must be pairs")))
            failed = -1
        else:
            key = py_tuple_get(value, 0)
            entry = py_tuple_get(value, 1)
            py_obj_setitem(out, key, entry)
            py_decref(key)
            py_decref(entry)
            if py_err_occurred() != 0:
                failed = -1
        if ptr_is_null(value) == 0:
            py_decref(value)
    py_decref(iterator)
    return failed


def _reconstruct(obj, reduced, memo, deep: int, loading: int):
    """The object a reduction tuple describes, as copy._reconstruct builds it;
    ``loading`` stores the items before the state, as pickle.loads does."""
    function = py_tuple_get(reduced, 0)
    if ptr_is_null(function) != 0:
        return null()
    args = _reduction_item(reduced, 1, memo, deep)
    out = null()
    if _is_tuple(args) != 0:
        out = py_obj_call(function, args, null())
    elif py_err_occurred() == 0:
        py_raise_owned(py_exc_new(3, cstr("invalid __reduce__ args")))
    if ptr_is_null(args) == 0:
        py_decref(args)
    py_decref(function)
    if ptr_is_null(out) != 0:
        return null()
    failed: int = 0
    if deep != 0:
        failed = _memo_set(memo, obj, out)
    if failed == 0 and loading == 0:
        failed = _reconstruct_state(out, reduced, memo, deep)
    index: int = 3
    while failed == 0 and index < 5:
        items = _reduction_item(reduced, index, memo, 0)
        if ptr_is_null(items) != 0:
            failed = -1
        else:
            failed = _add_items(out, items, memo, deep, index - 3)
            py_decref(items)
        index = index + 1
    if failed == 0 and loading != 0:
        failed = _reconstruct_state(out, reduced, memo, deep)
    if failed != 0:
        py_decref(out)
        return null()
    return out


def _reconstruct_state(out, reduced, memo, deep: int) -> int:
    """Give ``out`` the state in a reduction; -1 on failure."""
    state = _reduction_item(reduced, 2, memo, deep)
    if ptr_is_null(state) != 0:
        return -1
    failed: int = 0
    if _is_none(state) == 0:
        failed = _apply_state(out, state)
    py_decref(state)
    return failed


def _copy_by_reduction(obj, memo, deep: int):
    """Copy ``obj`` through its reduction. A string names a global, which is
    the object itself."""
    reduced = _reduction(obj)
    if ptr_is_null(reduced) != 0:
        return null()
    if _is_heap_obj(reduced) != 0 and _type_of(reduced) == PY_TYPE_STR:
        py_decref(reduced)
        py_incref(obj)
        return obj
    if _check_reduction(reduced) != 0:
        py_decref(reduced)
        return null()
    out = _reconstruct(obj, reduced, memo, deep, 0)
    py_decref(reduced)
    return out


def _check_reduction(reduced) -> int:
    """0 for a tuple of two to five items, else -1 with TypeError set."""
    if _is_tuple(reduced) != 0 and py_tuple_len(reduced) >= 2 and py_tuple_len(reduced) <= 5:
        return 0
    py_raise_owned(py_exc_new(3, cstr("invalid __reduce__ result")))
    return -1


# --- pickling -------------------------------------------------------------
#
# pickle.dumps makes a deep copy that pickle.loads copies again. What the
# object's own methods say about it is asked for once, by dumps: the state
# __getstate__ returns, or a whole reduction, is kept in a record beside the
# copy and only loads builds the object from it. ``memo[None]`` holds the
# records of the pickle a memo belongs to, by the id of the copy; their None
# entry marks a finished dumps.


def _pickle_records(memo):
    """NEW the records of the pickle ``memo`` belongs to; NULL for copy.deepcopy."""
    return py_dict_get(memo, global_load_ptr("py_None"))


def _pickle_is_loading(records) -> int:
    if ptr_is_null(records) != 0:
        return 0
    done = py_dict_get(records, global_load_ptr("py_None"))
    if ptr_is_null(done) != 0:
        return 0
    py_decref(done)
    return 1


def _pickle_record(records, copy):
    """NEW record of ``copy``, a tuple (copy, reduction or None, state), or
    NULL; the error state tells a failure apart."""
    key = py_int_from_i64(py_obj_id(copy))
    if ptr_is_null(key) != 0:
        return null()
    found = py_dict_get(records, key)
    py_decref(key)
    return found


def _pickle_keep(records, copy, reduction, state) -> int:
    """Store the record of ``copy``; -1 on failure."""
    record = py_tuple_new(3)
    if ptr_is_null(record) != 0:
        return -1
    py_tuple_set_item(record, 0, copy)
    py_tuple_set_item(record, 1, reduction)
    py_tuple_set_item(record, 2, state)
    key = py_int_from_i64(py_obj_id(copy))
    if ptr_is_null(key) == 0:
        py_dict_set(records, key, record)
        py_decref(key)
    py_decref(record)
    return -1 if py_err_occurred() != 0 else 0


def _set_reduction(obj, items, cls):
    """NEW set.__reduce__ result of a set subclass instance: its class, a
    list of the items, and the state."""
    state = _call_without_arguments(obj, cstr("__getstate__"))
    if ptr_is_null(state) != 0:
        return null()
    listed = py_set_items(items)
    args = py_tuple_new(1)
    reduced = py_tuple_new(3)
    if ptr_is_null(listed) == 0 and ptr_is_null(args) == 0 and ptr_is_null(reduced) == 0:
        py_tuple_set_item(args, 0, listed)
        py_tuple_set_item(reduced, 0, cls)
        py_tuple_set_item(reduced, 1, args)
        py_tuple_set_item(reduced, 2, state)
    elif ptr_is_null(reduced) == 0:
        py_decref(reduced)
        reduced = null()
    if ptr_is_null(args) == 0:
        py_decref(args)
    if ptr_is_null(listed) == 0:
        py_decref(listed)
    py_decref(state)
    return reduced


def _pickle_reduction(obj, reduced, cls, memo, records):
    """The copy that stands for ``obj`` in a pickle: an empty instance whose
    record holds a copy of the reduction, the items of its iterators in lists."""
    out = py_instance_new(cls)
    if ptr_is_null(out) != 0:
        return null()
    count: int = py_tuple_len(reduced)
    kept = null()
    if _memo_set(memo, obj, out) == 0:
        kept = py_tuple_new(count)
    failed: int = -1 if ptr_is_null(kept) != 0 else 0
    index: int = 0
    while failed == 0 and index < count:
        item = _reduction_item(reduced, index, memo, 1 if index == 1 or index == 2 else 0)
        if ptr_is_null(item) == 0 and index >= 3 and _is_none(item) == 0:
            source = item
            item = py_list_new(0)
            if ptr_is_null(item) == 0 and _add_items(item, source, memo, 1, 0) != 0:
                failed = -1
            py_decref(source)
        if ptr_is_null(item) != 0:
            failed = -1
        else:
            py_tuple_set_item(kept, index, item)
            py_decref(item)
        index = index + 1
    if failed == 0:
        failed = _pickle_keep(records, out, kept, global_load_ptr("py_None"))
    if ptr_is_null(kept) == 0:
        py_decref(kept)
    if failed != 0:
        py_decref(out)
        return null()
    return out


def _pickle_own_reduction(obj, cls, memo, records):
    """What stands in a pickle for ``obj``, whose class defines a reduction."""
    reduced = _reduction(obj)
    if ptr_is_null(reduced) != 0:
        return null()
    if _is_heap_obj(reduced) != 0 and _type_of(reduced) == PY_TYPE_STR:
        py_decref(reduced)
        py_incref(obj)
        return obj
    out = null()
    if _check_reduction(reduced) == 0:
        out = _pickle_reduction(obj, reduced, cls, memo, records)
    py_decref(reduced)
    return out


def _saved_state(obj):
    """NEW ``obj.__getstate__()``; an exception's state is its ``__dict__``."""
    if _is_exception_instance(obj) != 0:
        return py_obj_vars(obj)
    return _call_without_arguments(obj, cstr("__getstate__"))


def _pickle_state(obj, out, memo, records) -> int:
    """Keep a copy of the state of ``obj`` in the record of ``out``; -1 on
    failure."""
    source = _saved_state(obj)
    if ptr_is_null(source) != 0:
        return -1
    state = _copy_object_deep(source, memo)
    py_decref(source)
    if ptr_is_null(state) != 0:
        return -1
    failed: int = _pickle_keep(records, out, global_load_ptr("py_None"), state)
    py_decref(state)
    return failed


def _unpickle_state(record, out, memo) -> int:
    """Give ``out`` a copy of the state in ``record``; -1 on failure."""
    state = _reduction_item(record, 2, memo, 1)
    if ptr_is_null(state) != 0:
        return -1
    failed: int = 0
    if _is_none(state) == 0:
        failed = _apply_state(out, state)
    py_decref(state)
    return failed


def _defines_reduction(obj) -> int:
    """Whether a pcc instance's class defines a reduction of its own."""
    if ptr_is_null(_lookup_method(obj, cstr("__reduce_ex__"))) == 0:
        return 1
    if ptr_is_null(_lookup_method(obj, cstr("__reduce__"))) == 0:
        return 1
    return 0


def _copy_c_object(obj, memo, deep: int):
    """Copy an instance of a C extension type: its ``__copy__`` or
    ``__deepcopy__``, else its reduction."""
    if deep == 0:
        hook = pcc_capi_special_bound(obj, cstr("__copy__"))
    else:
        hook = pcc_capi_special_bound(obj, cstr("__deepcopy__"))
    if ptr_is_null(hook) != 0:
        if py_err_occurred() != 0:
            return null()
        return _copy_by_reduction(obj, memo, deep)
    copied = _call_with(hook, memo)
    py_decref(hook)
    if deep != 0 and ptr_is_null(copied) == 0 and ptr_eq(copied, obj) == 0:
        if _memo_set(memo, obj, copied) != 0:
            py_decref(copied)
            return null()
    return copied


def _copy_set_instance(obj, items, cls, memo, deep: int):
    """A set subclass instance as set.__reduce__ describes it: its class
    called with a list of the items."""
    listed = py_set_items(items)
    if deep != 0 and ptr_is_null(listed) == 0:
        source = listed
        listed = _copy_list(source, memo, 1)
        py_decref(source)
    if ptr_is_null(listed) != 0:
        return null()
    out = null()
    args = py_tuple_new(1)
    if ptr_is_null(args) == 0:
        py_tuple_set_item(args, 0, listed)
        out = py_obj_call(cls, args, null())
        py_decref(args)
    py_decref(listed)
    return out


def _copy_held_items(obj, out, memo, deep: int, records) -> int:
    """Give ``out`` the items of a dict or list subclass instance ``obj``, as
    copy._reconstruct does: through ``out[key] = value`` or ``out.append``
    where a class of the program defines them. pickle.dumps only asks the
    class for the items; pickle.loads stores them, a list's through
    ``out.extend``. -1 on failure."""
    source = py_dict_payload(obj)
    pairs: int = 1
    if ptr_is_null(source) != 0:
        source = py_list_payload(obj)
        pairs = 0
    if ptr_is_null(source) != 0:
        return 0
    loading: int = _pickle_is_loading(records)
    if loading != 0 and pairs == 0:
        if py_list_len(source) == 0:
            return 0
        listed = _copy_list(source, memo, 1)
        if ptr_is_null(listed) != 0:
            return -1
        failed: int = _call_method_with(out, cstr("extend"), listed)
        py_decref(listed)
        return failed
    target = out
    if ptr_is_null(records) == 0 and loading == 0:
        target = py_list_payload(out) if pairs == 0 else py_dict_payload(out)
    if py_class_keeps_builtin_items(_instance_class(obj), pairs) != 0:
        if pairs != 0:
            return _fill_dict(py_dict_payload(out), source, memo, deep)
        return _fill_list(py_list_payload(out), source, memo, deep)
    if pairs == 0:
        return _add_items(target, obj, memo, deep, 0)
    if loading != 0:
        items = _call_without_arguments(source, cstr("items"))
    else:
        items = _call_without_arguments(obj, cstr("items"))
    if ptr_is_null(items) != 0:
        return -1
    failed = _add_items(target, items, memo, deep, 1)
    py_decref(items)
    return failed


def _call_without_arguments(obj, name):
    """NEW result of ``obj.name()``, or NULL."""
    method = py_obj_getattr(obj, name)
    if ptr_is_null(method) != 0:
        return null()
    result = null()
    empty = py_tuple_new(0)
    if ptr_is_null(empty) == 0:
        result = py_obj_call(method, empty, null())
        py_decref(empty)
    py_decref(method)
    return result


def _copy_saved_state(obj, out, memo, deep: int) -> int:
    """Give ``out`` the state ``obj.__getstate__()`` returns, through its
    ``__setstate__`` if it has one. -1 on failure."""
    state = _saved_state(obj)
    if deep != 0 and ptr_is_null(state) == 0:
        source = state
        state = _copy_object_deep(source, memo)
        py_decref(source)
    if ptr_is_null(state) != 0:
        return -1
    failed: int = 0
    if _is_none(state) == 0:
        failed = _apply_state(out, state)
    py_decref(state)
    return failed


def _copy_instance(obj, memo, deep: int):
    if _is_c_object(obj) != 0:
        return _copy_c_object(obj, memo, deep)
    cls = _instance_class(obj)
    if ptr_is_null(cls) != 0:
        return null()
    if deep == 0:
        copy_method = _lookup_method(obj, cstr("__copy__"))
        if ptr_is_null(copy_method) == 0:
            return _call_unary(copy_method, obj)
        return _copy_instance_parts(obj, cls, memo, 0, null(), null())
    records = _pickle_records(memo)
    if ptr_is_null(records) != 0:
        # pickle asks for the reduction and never for __deepcopy__.
        deepcopy_method = _lookup_method(obj, cstr("__deepcopy__"))
        if ptr_is_null(deepcopy_method) != 0:
            return _copy_instance_parts(obj, cls, memo, 1, null(), null())
        copied = _call_binary(deepcopy_method, obj, memo)
        if ptr_is_null(copied) == 0 and ptr_eq(copied, obj) == 0:
            if _memo_set(memo, obj, copied) != 0:
                py_decref(copied)
                return null()
        return copied
    record = null()
    if _pickle_is_loading(records) != 0:
        record = _pickle_record(records, obj)
    out = null()
    if py_err_occurred() == 0:
        out = _copy_instance_parts(obj, cls, memo, 1, records, record)
    if ptr_is_null(record) == 0:
        py_decref(record)
    py_decref(records)
    return out


def _copy_instance_parts(obj, cls, memo, deep: int, records, record):
    """Copy ``obj``, an instance of ``cls`` without a copy method of its own.
    ``records`` holds the records of a pickle, NULL for a plain copy, and
    ``record`` the one of ``obj`` when pickle.loads meets an object with one."""
    loading: int = _pickle_is_loading(records)
    dumping: int = 0
    if ptr_is_null(records) == 0 and loading == 0:
        dumping = 1
    if ptr_is_null(record) == 0:
        reduced = py_tuple_get(record, 1)
        if _is_tuple(reduced) != 0:
            out = _reconstruct(obj, reduced, memo, 1, 1)
            py_decref(reduced)
            return out
        py_decref(reduced)
    if _defines_reduction(obj) != 0:
        if dumping != 0:
            return _pickle_own_reduction(obj, cls, memo, records)
        return _copy_by_reduction(obj, memo, deep)
    if _is_exception_instance(obj) != 0:
        out = _copy_exception_new(obj, cls, memo, deep)
        if ptr_is_null(out) != 0:
            return null()
        if _copy_exception_members(obj, out, memo, deep) != 0:
            py_decref(out)
            return null()
    elif ptr_is_null(py_set_payload(obj)) == 0:
        if dumping != 0:
            reduced = _set_reduction(obj, py_set_payload(obj), cls)
            if ptr_is_null(reduced) != 0:
                return null()
            out = _pickle_reduction(obj, reduced, cls, memo, records)
            py_decref(reduced)
            return out
        out = _copy_set_instance(obj, py_set_payload(obj), cls, memo, deep)
        if ptr_is_null(out) != 0:
            return null()
    else:
        out = py_instance_new(cls)
        if ptr_is_null(out) != 0:
            return null()
        py_instance_copy_builtin_payload(obj, out)
    failed: int = 0
    if deep != 0:
        failed = _memo_set(memo, obj, out)
    if failed == 0 and loading != 0:
        # pickle.loads stores the items before the state.
        failed = _copy_held_items(obj, out, memo, deep, records)
    if failed == 0:
        if ptr_is_null(record) == 0:
            failed = _unpickle_state(record, out, memo)
        elif _has_own_state(obj) == 0:
            failed = _copy_stored_state(obj, out, cls, memo, deep)
        elif dumping != 0:
            failed = _pickle_state(obj, out, memo, records)
        else:
            failed = _copy_saved_state(obj, out, memo, deep)
    if failed == 0 and loading == 0:
        failed = _copy_held_items(obj, out, memo, deep, records)
    if failed != 0:
        py_decref(out)
        return null()
    return out


def _has_own_state(obj) -> int:
    """Whether a class of the program defines the state of ``obj``, through
    ``__setstate__`` or ``__getstate__``."""
    if ptr_is_null(_lookup_method(obj, cstr("__setstate__"))) == 0:
        return 1
    if ptr_is_null(_lookup_method(obj, cstr("__getstate__"))) == 0 and _is_exception_instance(obj) == 0:
        return 1
    return 0


def _copy_stored_state(obj, out, cls, memo, deep: int) -> int:
    """Copy the fields and the instance dict of ``obj`` to ``out``, another
    instance of ``cls``; -1 on failure."""
    n_fields: int = load_i32(cls, PYCLASSOBJECT_N_FIELDS_OFFSET)
    # A source whose marked dict holds its fields has empty slots, except for
    # the __slots__ of its bases: the copied dict carries the fields, marked
    # the same way.
    fields_in_dict: int = py_instance_fields_in_dict(obj)
    field_out = stack_alloc(C_POINTER_SIZE)
    i: int = 0
    while i < n_fields:
        # An empty slot is absent from the saved state. Ordinary attribute
        # lookup here would synthesize a class default or raise AttributeError.
        if py_instance_load_stored_field(obj, i, field_out) != 0:
            return -1
        value = load_ptr(field_out, 0)
        if ptr_is_null(value) == 0:
            copied = value
            if deep != 0:
                copied = _copy_object_deep(value, memo)
            if ptr_is_null(copied) != 0:
                py_decref(value)
                return -1
            py_instance_set_field(out, i, copied)
            if deep != 0:
                py_decref(copied)
            py_decref(value)
        i = i + 1
    src_slot = _dynamic_attr_slot(obj)
    dst_slot = _dynamic_attr_slot(out)
    if ptr_is_null(src_slot) == 0 and ptr_is_null(dst_slot) == 0:
        dynamic_attrs = pcc_gc_load_ptr(obj, src_slot)
        if ptr_is_null(dynamic_attrs) == 0:
            if deep != 0:
                dynamic_copy = _copy_object_deep(dynamic_attrs, memo)
            else:
                dynamic_copy = _copy_dict(dynamic_attrs, null(), 0)
            if ptr_is_null(dynamic_copy) != 0:
                return -1
            if fields_in_dict != 0:
                py_dict_mark_instance_fields(dynamic_copy)
            pcc_gc_store_ptr(out, dst_slot, dynamic_copy)
            py_decref(dynamic_copy)
    return 0


def _refuse_view_copy():
    py_raise_owned(py_exc_new(3, cstr("cannot pickle memoryview objects")))
    return null()


def _copy_object_shallow(obj):
    if ptr_is_null(obj) != 0:
        return null()
    if _is_heap_obj(obj) == 0:
        py_incref(obj)
        return obj
    tag: int = _type_of(obj)
    if tag == PY_TYPE_LIST:
        return _copy_list(obj, null(), 0)
    if tag == PY_TYPE_TUPLE:
        return _copy_shallow_tuple(obj)
    if tag == PY_TYPE_DICT:
        return _copy_dict(obj, null(), 0)
    if tag == PY_TYPE_SET:
        return _copy_set(obj, null(), 0)
    if tag == PY_TYPE_EXC:
        return _copy_builtin_exception(obj, null(), 0)
    if _is_instance(obj) != 0:
        if py_value_is_frozendict(obj) != 0:
            py_incref(obj)
            return obj
        return _copy_instance(obj, null(), 0)
    if tag == PY_TYPE_BYTEARRAY:
        return py_bytearray_from_obj(obj)
    if tag == PY_TYPE_MEMORYVIEW:
        return _refuse_view_copy()
    py_incref(obj)
    return obj


def _copy_object_deep(obj, memo):
    if ptr_is_null(obj) != 0:
        return null()
    if _is_heap_obj(obj) == 0:
        py_incref(obj)
        return obj
    tag: int = _type_of(obj)
    if tag == PY_TYPE_NONE or tag == PY_TYPE_BOOL or tag == PY_TYPE_INT or tag == PY_TYPE_FLOAT or tag == PY_TYPE_STR or tag == PY_TYPE_BYTES:
        py_incref(obj)
        return obj
    memo_value = _memo_get(memo, obj)
    if ptr_is_null(memo_value) == 0 or py_err_occurred() != 0:
        return memo_value
    if tag == PY_TYPE_LIST:
        return _copy_list(obj, memo, 1)
    if tag == PY_TYPE_TUPLE:
        return _copy_deep_tuple(obj, memo)
    if tag == PY_TYPE_DICT:
        return _copy_dict(obj, memo, 1)
    if tag == PY_TYPE_SET:
        return _copy_set(obj, memo, 1)
    if tag == PY_TYPE_EXC:
        return _copy_builtin_exception(obj, memo, 1)
    if _is_instance(obj) != 0:
        return _copy_instance(obj, memo, 1)
    if tag == PY_TYPE_BYTEARRAY:
        copied = py_bytearray_from_obj(obj)
        if ptr_is_null(copied) == 0 and _memo_set(memo, obj, copied) != 0:
            py_decref(copied)
            return null()
        return copied
    if tag == PY_TYPE_MEMORYVIEW:
        return _refuse_view_copy()
    py_incref(obj)
    return obj


@c_abi_export("py_copy_copy")
def py_copy_copy(obj):
    return _copy_object_shallow(obj)


@c_abi_export("py_copy_deepcopy")
def py_copy_deepcopy(obj):
    memo = py_dict_new()
    if ptr_is_null(memo) != 0:
        return null()
    result = _copy_object_deep(obj, memo)
    py_decref(memo)
    return result


@c_abi_export("py_copy_deepcopy_memo")
def py_copy_deepcopy_memo(obj, memo):
    if ptr_eq(memo, global_load_ptr("py_None")) != 0:
        return py_copy_deepcopy(obj)
    if ptr_is_null(memo) != 0 or _type_of(memo) != PY_TYPE_DICT:
        py_raise_owned(py_exc_new(3, cstr("deepcopy memo must be a dict")))
        return null()
    return _copy_object_deep(obj, memo)


def _pickle_memo(records):
    """NEW memo of the pickle whose records are ``records``, or NULL."""
    memo = py_dict_new()
    if ptr_is_null(memo) != 0:
        return null()
    py_dict_set(memo, global_load_ptr("py_None"), records)
    if py_err_occurred() != 0:
        py_decref(memo)
        return null()
    return memo


def _pickle_clone_payload(obj):
    """NEW tuple of a copy of ``obj`` and the records that go with it."""
    records = py_dict_new()
    if ptr_is_null(records) != 0:
        return null()
    memo = _pickle_memo(records)
    copied = null()
    if ptr_is_null(memo) == 0:
        copied = _copy_object_deep(obj, memo)
        py_decref(memo)
    payload = null()
    if ptr_is_null(copied) == 0:
        none = global_load_ptr("py_None")
        py_dict_set(records, none, none)
        if py_err_occurred() == 0:
            payload = py_tuple_new(2)
        if ptr_is_null(payload) == 0:
            py_tuple_set_item(payload, 0, copied)
            py_tuple_set_item(payload, 1, records)
        py_decref(copied)
    py_decref(records)
    return payload


def _pickle_store_payload(payload) -> int:
    if ptr_is_null(payload) != 0:
        return 0
    node = malloc(24)
    if ptr_is_null(node) != 0:
        return 0
    identifier: int = load_i64(global_addr("pcc_pickle_next_id"), 0)
    store_i64(global_addr("pcc_pickle_next_id"), 0, identifier + 1)
    store_i64(node, 0, identifier)
    store_ptr(node, 8, payload)
    py_incref(payload)
    store_ptr(node, 16, global_load_ptr("pcc_pickle_entries"))
    global_store_ptr("pcc_pickle_entries", node)
    return identifier


def _pickle_find_payload(identifier: int):
    node = global_load_ptr("pcc_pickle_entries")
    while ptr_is_null(node) == 0:
        if load_i64(node, 0) == identifier:
            return node
        node = load_ptr(node, 16)
    return null()


def _write_decimal(buffer, value: int) -> int:
    reverse = stack_alloc(32)
    if value <= 0:
        store_i8(buffer, 0, 48)
        return 1
    n: int = 0
    while value > 0 and n < 32:
        digit: int = value % 10
        store_i8(reverse, n, 48 + digit)
        n = n + 1
        value = value // 10
    i: int = 0
    while i < n:
        store_i8(buffer, i, load_i8(reverse, n - 1 - i))
        i = i + 1
    return n


@c_abi_export("py_pickle_dumps")
def py_pickle_dumps(obj, protocol):
    payload = _pickle_clone_payload(obj)
    if ptr_is_null(payload) != 0:
        return null()
    identifier: int = _pickle_store_payload(payload)
    py_decref(payload)
    if identifier == 0:
        py_raise_owned(py_exc_new(7, cstr("pickle registry allocation failed")))
        return null()
    buffer = stack_alloc(80)
    memcpy(buffer, cstr("PCCPICKLE:"), 10)
    digits: int = _write_decimal(ptr_add(buffer, 10), identifier)
    return py_bytes_new(buffer, 10 + digits)


def _pickle_parse_id(data, id_out) -> int:
    if ptr_is_null(data) != 0 or ptr_is_null(id_out) != 0 or _is_heap_obj(data) == 0:
        return -1
    tag: int = _type_of(data)
    text = null()
    length: int = 0
    if tag == PY_TYPE_BYTES:
        text = ptr_add(data, 24)
        length = py_bytes_len(data)
    elif tag == PY_TYPE_STR:
        text = py_str_utf8(data)
        length = py_str_byte_len(data)
    else:
        return -1
    if length <= 10:
        return -1
    prefix = cstr("PCCPICKLE:")
    i: int = 0
    while i < 10:
        if (load_i8(text, i) & 255) != (load_i8(prefix, i) & 255):
            return -1
        i = i + 1
    identifier: int = 0
    i = 10
    while i < length:
        ch: int = load_i8(text, i) & 255
        if ch < 48 or ch > 57:
            return -1
        identifier = identifier * 10 + ch - 48
        i = i + 1
    store_i64(id_out, 0, identifier)
    return 0


@c_abi_export("py_pickle_loads")
def py_pickle_loads(data):
    id_out = stack_alloc(8)
    store_i64(id_out, 0, 0)
    if _pickle_parse_id(data, id_out) != 0:
        py_raise_owned(py_exc_new(2, cstr("unsupported pickle payload")))
        return null()
    node = _pickle_find_payload(load_i64(id_out, 0))
    if ptr_is_null(node) != 0 or ptr_is_null(load_ptr(node, 8)) != 0:
        py_raise_owned(py_exc_new(2, cstr("unknown pickle payload")))
        return null()
    payload = load_ptr(node, 8)
    records = py_tuple_get(payload, 1)
    memo = _pickle_memo(records)
    py_decref(records)
    if ptr_is_null(memo) != 0:
        return null()
    copied = py_tuple_get(payload, 0)
    result = _copy_object_deep(copied, memo)
    py_decref(copied)
    py_decref(memo)
    return result
