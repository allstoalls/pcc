"""``__annotations__`` and ``__annotate__`` of a class (PEP 649).

A class statement keeps the function that evaluates its annotations under
``__annotate_func__``. The first read of ``C.__annotations__`` calls it and
keeps the dictionary, as CPython does, under ``__annotations_cache__``.
"""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import (
    PY_TYPE_DICT, PY_TYPE_STATICMETHOD, PY_TYPE_TUPLE, PYOBJECTHEADER_TYPE_TAG_OFFSET,
    PYSTATICMETHODOBJECT_FUNC_OFFSET,
)

from pcc.extern import c_abi_export, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    cstr, global_load_ptr, is_tagged_int, load_i8, load_i32, null, ptr_add, ptr_eq,
    ptr_is_null, stack_alloc, store_i8, strlen,
)

pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
pcc_class_own_member = extern("pcc_class_own_member", (c_ptr, c_ptr), c_int64)
py_builtin_callable = extern("py_builtin_callable", (c_ptr,), c_ptr)
py_class_attrs_dict = extern("py_class_attrs_dict", (c_ptr, c_int64), c_ptr)
py_class_delattr = extern("py_class_delattr", (c_ptr, c_ptr), c_int64)
py_class_setattr_raw = extern("py_class_setattr_raw", (c_ptr, c_ptr, c_ptr), c_int64)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_dict_get = extern("py_dict_get", (c_ptr, c_ptr), c_ptr)
py_dict_new = extern("py_dict_new", (), c_ptr)
py_dict_set = extern("py_dict_set", (c_ptr, c_ptr, c_ptr), c_void)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
py_obj_call = extern("py_obj_call", (c_ptr, c_ptr, c_ptr), c_ptr)
py_obj_type_name = extern("py_obj_type_name", (c_ptr,), c_ptr)
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
py_str_utf8 = extern("py_str_utf8", (c_ptr,), c_ptr)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_tuple_set_item = extern("py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void)


def _own(cls, name):
    """The NEW value that ``cls``'s own namespace has for ``name``, or NULL."""
    attrs = py_class_attrs_dict(cls, 0)
    if ptr_is_null(attrs) != 0:
        return null()
    key = py_str_new(name, strlen(name))
    if ptr_is_null(key) != 0:
        return null()
    value = py_dict_get(attrs, key)
    py_decref(key)
    return value


def _keep(cls, name, value) -> None:
    key = py_str_new(name, strlen(name))
    if ptr_is_null(key) == 0:
        py_dict_set(py_class_attrs_dict(cls, 1), key, value)
        py_decref(key)


def _must_return_a_dict(value) -> None:
    """The TypeError for an annotate function's ``value``, released."""
    message = stack_alloc(160)
    at: int = _append(message, 0, cstr("__annotate__() must return a dict, not "))
    name = py_obj_type_name(value)
    if ptr_is_null(name) == 0:
        at = _append(message, at, py_str_utf8(name))
        py_decref(name)
    store_i8(message, at, 0)
    py_decref(value)
    py_raise_owned(py_exc_new(3, message))


def _append(message, at: int, text) -> int:
    index: int = 0
    while load_i8(text, index) != 0 and at < 159:
        store_i8(message, at, load_i8(text, index))
        at = at + 1
        index = index + 1
    return at


def _is_tuple(value) -> int:
    return 1 if is_tagged_int(value) == 0 and load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_TUPLE else 0


@c_abi_export("py_class_annotate")
def py_class_annotate(cls):
    """``cls.__annotate__``: the function, or None for a class without
    annotations. NEW, or NULL with an exception."""
    value = _own(cls, cstr("__annotate__"))
    if ptr_is_null(value) != 0:
        value = _own(cls, cstr("__annotate_func__"))
    if ptr_is_null(value) != 0:
        value = global_load_ptr("py_None")
        _keep(cls, cstr("__annotate_func__"), value)
        if py_err_occurred() != 0:
            return null()
        py_incref(value)
    elif ptr_eq(value, global_load_ptr("py_NotImplemented")) != 0 or _is_tuple(value) != 0:
        py_decref(value)
        py_raise_owned(py_exc_new(11, cstr("the annotations of this class were not compiled: its module names no reader of annotations")))
        return null()
    elif is_tagged_int(value) == 0 and load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_STATICMETHOD:
        function = pcc_gc_load_ptr(value, ptr_add(value, PYSTATICMETHODOBJECT_FUNC_OFFSET))
        py_incref(function)
        py_decref(value)
        value = function
    return value


@c_abi_export("py_class_annotations")
def py_class_annotations(cls):
    """``cls.__annotations__``. NEW, or NULL with an exception."""
    value = _own(cls, cstr("__annotations__"))
    if ptr_is_null(value) != 0:
        value = _own(cls, cstr("__annotations_cache__"))
    if ptr_is_null(value) == 0:
        return value
    function = py_class_annotate(cls)
    if ptr_is_null(function) != 0:
        return null()
    if ptr_eq(function, global_load_ptr("py_None")) != 0:
        value = py_dict_new()
    else:
        arguments = py_tuple_new(1)
        if ptr_is_null(arguments) == 0:
            one = py_int_from_i64(1)
            py_tuple_set_item(arguments, 0, one)
            py_decref(one)
            value = py_obj_call(function, arguments, null())
            py_decref(arguments)
        if (ptr_is_null(value) == 0 and (is_tagged_int(value) != 0
                or load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_DICT)):
            _must_return_a_dict(value)
            value = null()
    py_decref(function)
    if ptr_is_null(value) == 0:
        _keep(cls, cstr("__annotations_cache__"), value)
        if py_err_occurred() != 0:
            py_decref(value)
            return null()
    return value


def _forget(cls, name) -> int:
    if pcc_class_own_member(cls, name) == 0:
        return 0
    return py_class_delattr(cls, name)


def _is_callable(value) -> int:
    answer = py_builtin_callable(value)
    result: int = ptr_eq(answer, global_load_ptr("py_True"))
    py_decref(answer)
    return result


@c_abi_export("py_class_annotations_store")
def py_class_annotations_store(cls, annotate: int, value) -> int:
    """``cls.__annotations__ = value``, or ``cls.__annotate__ = value``; each
    drops what the other one kept. -1 with an exception."""
    if annotate != 0:
        absent: int = ptr_eq(value, global_load_ptr("py_None"))
        if absent == 0 and _is_callable(value) == 0:
            py_raise_owned(py_exc_new(3, cstr("__annotate__ must be callable or None")))
            return -1
        if py_class_setattr_raw(cls, cstr("__annotate_func__"), value) != 0:
            return -1
        if absent != 0:
            return 0
        return _forget(cls, cstr("__annotations_cache__"))
    name = cstr("__annotations_cache__")
    if pcc_class_own_member(cls, cstr("__annotations__")) != 0:
        name = cstr("__annotations__")
    if py_class_setattr_raw(cls, name, value) != 0:
        return -1
    return _forget(cls, cstr("__annotate_func__"))


@c_abi_export("py_class_annotations_key")
def py_class_annotations_key(cls, annotate: int):
    """The name that ``del cls.__annotations__`` removes from the namespace;
    NULL with an exception if there is none."""
    if annotate != 0:
        py_raise_owned(py_exc_new(3, cstr("cannot delete __annotate__ attribute")))
        return null()
    name = cstr("__annotations__")
    if pcc_class_own_member(cls, name) == 0:
        name = cstr("__annotations_cache__")
        if pcc_class_own_member(cls, name) == 0:
            py_raise_owned(py_exc_new(6, cstr("__annotations__")))
            return null()
    if _forget(cls, cstr("__annotate_func__")) != 0:
        return null()
    return name
