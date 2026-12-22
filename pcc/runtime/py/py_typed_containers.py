"""A value a program types ``list`` or ``dict`` that is not an exact one.

``def f(t: list)`` and ``isinstance(t, list)`` also admit an instance of a
subclass, which holds its items in a container of its own and may override any
method. The compiled code calls the list and dict entries directly; those
answer an exact container and hand every other receiver to the entries here.
They apply the ordinary object protocol, so an override is honoured, and any
other value raises what CPython raises.
"""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import (
    PY_TYPE_DICT, PY_TYPE_INSTANCE, PY_TYPE_LIST, PY_TYPE_USER_CLASS_START,
    PYINSTANCEOBJECT_CLS_OFFSET, PYOBJECTHEADER_TYPE_TAG_OFFSET,
)

from pcc.extern import c_abi_export, c_int32, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    cstr, is_tagged_int, load_i32, load_ptr, null, ptr_add, ptr_is_null, stack_alloc, store_i64,
)

pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
py_class_lookup = extern("py_class_lookup", (c_ptr, c_ptr), c_ptr)
py_clear_exception = extern("py_clear_exception", (), c_void)
py_current_exception = extern("py_current_exception", (), c_ptr)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_dict_keys = extern("py_dict_keys", (c_ptr,), c_ptr)
py_dict_payload = extern("py_dict_payload", (c_ptr,), c_ptr)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_exc_builtin_class = extern("py_exc_builtin_class", (c_int64,), c_ptr)
py_exc_matches = extern("py_exc_matches", (c_ptr, c_ptr), c_int64)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
py_list_get = extern("py_list_get", (c_ptr, c_int64), c_ptr)
py_list_get_i64_nonnegative = extern("py_list_get_i64_nonnegative", (c_ptr, c_int64), c_int64)
py_list_len = extern("py_list_len", (c_ptr,), c_int64)
py_list_new = extern("py_list_new", (c_int64,), c_ptr)
py_list_append = extern("py_list_append", (c_ptr, c_ptr), c_void)
py_list_payload = extern("py_list_payload", (c_ptr,), c_ptr)
py_obj_assign_subscript = extern("py_obj_assign_subscript", (c_ptr, c_ptr, c_ptr), c_int64)
py_obj_call_method = extern("py_obj_call_method", (c_ptr, c_ptr, c_ptr), c_ptr)
py_obj_index_i64 = extern("py_obj_index_i64", (c_ptr,), c_int64)
py_obj_iter = extern("py_obj_iter", (c_ptr,), c_ptr)
py_obj_iter_next = extern("py_obj_iter_next", (c_ptr,), c_ptr)
py_obj_load_method = extern("py_obj_load_method", (c_ptr, c_ptr, c_ptr), c_ptr)
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_tuple_set_item = extern("py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void)

_STOP_ITERATION = 8  # PY_EXC_STOPITERATION
_NO_END = 4611686018427387904  # list_method_lowering's _LIST_INDEX_END_SENTINEL


def _type_tag(o) -> int:
    if is_tagged_int(o) != 0:
        return -1
    return load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET)


def _own_iter(o) -> int:
    """Whether ``o``'s class replaces the builtin container's __iter__."""
    tag: int = _type_tag(o)
    if tag != PY_TYPE_INSTANCE and tag < PY_TYPE_USER_CLASS_START:
        return 0
    cls = pcc_gc_load_ptr(o, ptr_add(o, PYINSTANCEOBJECT_CLS_OFFSET))
    if ptr_is_null(cls) != 0 or ptr_is_null(py_class_lookup(cls, cstr("__iter__"))) != 0:
        return 0
    return 1


@c_abi_export("py_typed_method_call")
def py_typed_method_call(receiver, name, count: int, first, second):
    """``receiver.name(...)`` with ``count`` borrowed arguments: NEW result,
    or NULL with the exception set."""
    out_self = stack_alloc(8)
    method = py_obj_load_method(receiver, name, out_self)
    if ptr_is_null(method) != 0:
        return null()
    args = py_tuple_new(count)
    if ptr_is_null(args) != 0:
        py_decref(method)
        return null()
    if count > 0:
        py_tuple_set_item(args, 0, first)
    if count > 1:
        py_tuple_set_item(args, 1, second)
    result = py_obj_call_method(method, load_ptr(out_self, 0), args)
    py_decref(args)
    py_decref(method)
    return result


@c_abi_export("py_typed_method_run")
def py_typed_method_run(receiver, name, count: int, first, second) -> None:
    """py_typed_method_call for a method called for its effect."""
    if ptr_is_null(receiver) != 0:
        return
    result = py_typed_method_call(receiver, name, count, first, second)
    if ptr_is_null(result) == 0:
        py_decref(result)


@c_abi_export("py_typed_method_i64")
def py_typed_method_i64(receiver, name, count: int, first, second) -> int:
    """py_typed_method_call for index() and count(), whose compiled result is
    a machine integer: -1 with the exception set on failure."""
    if ptr_is_null(receiver) != 0:
        return -1
    result = py_typed_method_call(receiver, name, count, first, second)
    if ptr_is_null(result) != 0:
        return -1
    number: int = py_obj_index_i64(result)
    py_decref(result)
    return number


@c_abi_export("py_typed_index_range")
def py_typed_index_range(receiver, item, start: int, end: int) -> int:
    """``receiver.index(item, start[, end])``: -1 with the exception set on
    failure. The compiler passes _NO_END where the call has no end."""
    if ptr_is_null(receiver) != 0:
        return -1
    out_self = stack_alloc(8)
    method = py_obj_load_method(receiver, cstr("index"), out_self)
    if ptr_is_null(method) != 0:
        return -1
    count: int = 2 if end == _NO_END else 3
    args = py_tuple_new(count)
    number: int = -1
    if ptr_is_null(args) == 0:
        py_tuple_set_item(args, 0, item)
        bound: int = 1
        while bound < count:
            boxed = py_int_from_i64(start if bound == 1 else end)
            py_tuple_set_item(args, bound, boxed)
            py_decref(boxed)
            bound = bound + 1
        result = py_obj_call_method(method, load_ptr(out_self, 0), args)
        if ptr_is_null(result) == 0:
            number = py_obj_index_i64(result)
            py_decref(result)
        py_decref(args)
    py_decref(method)
    return number


@c_abi_export("py_typed_index_store")
def py_typed_index_store(receiver, index: int, value) -> int:
    """``receiver[index] = value``: 0, or -1 with the exception set."""
    if ptr_is_null(receiver) != 0:
        return -1
    key = py_int_from_i64(index)
    if ptr_is_null(key) != 0:
        return -1
    py_obj_assign_subscript(receiver, key, value)
    py_decref(key)
    return -1 if py_err_occurred() != 0 else 0


@c_abi_export("py_typed_index_insert")
def py_typed_index_insert(receiver, index: int, value) -> None:
    """``receiver.insert(index, value)``."""
    key = py_int_from_i64(index)
    if ptr_is_null(key) == 0:
        py_typed_method_run(receiver, cstr("insert"), 2, key, value)
        py_decref(key)


@c_abi_export("py_list_loop_source")
def py_list_loop_source(value):
    """NEW source of a loop over a value typed ``list``, for py_list_loop_item.

    An exact list stands for itself. An instance of a subclass stands for the
    list it holds, so the loop sees items added meanwhile. If its class has an
    __iter__ of its own, or the value is no list, the source is its iterator.
    """
    if ptr_is_null(value) != 0:
        return null()
    if _type_tag(value) == PY_TYPE_LIST:
        py_incref(value)
        return value
    if _own_iter(value) == 0:
        held = py_list_payload(value)
        if ptr_is_null(held) == 0:
            py_incref(held)
            return held
        if py_err_occurred() != 0:
            return null()
    return py_obj_iter(value)


@c_abi_export("py_dict_loop_source")
def py_dict_loop_source(value):
    """NEW dict whose keys a loop over a value typed ``dict`` visits, or the
    value's iterator, as in py_list_loop_source."""
    if ptr_is_null(value) != 0:
        return null()
    if _type_tag(value) == PY_TYPE_DICT:
        py_incref(value)
        return value
    if _own_iter(value) == 0:
        held = py_dict_payload(value)
        if ptr_is_null(held) == 0:
            py_incref(held)
            return held
        if py_err_occurred() != 0:
            return null()
    return py_obj_iter(value)


@c_abi_export("py_dict_loop_keys")
def py_dict_loop_keys(source):
    """NEW source, for py_list_loop_item, of what py_dict_loop_source gave:
    a dict's keys, or the iterator itself."""
    if ptr_is_null(source) != 0:
        return null()
    if _type_tag(source) == PY_TYPE_DICT:
        return py_dict_keys(source)
    py_incref(source)
    return source


@c_abi_export("py_typed_loop_next")
def py_typed_loop_next(iterator):
    """The iterator's NEW next item; NULL at the end, or with an exception."""
    if ptr_is_null(iterator) != 0:
        return null()
    item = py_obj_iter_next(iterator)
    if ptr_is_null(item) == 0 or py_err_occurred() == 0:
        return item
    if py_exc_matches(py_current_exception(), py_exc_builtin_class(_STOP_ITERATION)) != 0:
        py_clear_exception()
    return null()


@c_abi_export("py_list_loop_i64")
def py_list_loop_i64(source, index: int, output) -> int:
    """Store the integer a loop step reads in ``output``: 1, or 0 at the end
    or with an exception."""
    if ptr_is_null(source) != 0:
        return 0
    if _type_tag(source) == PY_TYPE_LIST:
        if index >= py_list_len(source):
            return 0
        store_i64(output, 0, py_list_get_i64_nonnegative(source, index))
        return 1
    item = py_typed_loop_next(source)
    if ptr_is_null(item) != 0:
        return 0
    store_i64(output, 0, py_obj_index_i64(item))
    py_decref(item)
    return 0 if py_err_occurred() != 0 else 1


@c_abi_export("py_list_items_source")
def py_list_items_source(value):
    """NEW exact list of the items of a value typed ``list``: an exact list
    itself, and otherwise what iterating the value gives."""
    source = py_list_loop_source(value)
    if ptr_is_null(source) != 0 or _type_tag(source) == PY_TYPE_LIST:
        return source
    items = py_list_new(0)
    done: int = 1 if ptr_is_null(items) != 0 else 0
    while done == 0:
        item = py_typed_loop_next(source)
        if ptr_is_null(item) != 0:
            done = 1
        else:
            py_list_append(items, item)
            py_decref(item)
    py_decref(source)
    if ptr_is_null(items) == 0 and py_err_occurred() != 0:
        py_decref(items)
        return null()
    return items


@c_abi_export("py_dict_typed_keys")
def py_dict_typed_keys(value):
    """NEW exact list of what ``value.keys()`` gives for a value typed ``dict``."""
    if ptr_is_null(value) != 0:
        return null()
    if _type_tag(value) == PY_TYPE_DICT:
        return py_dict_keys(value)
    view = py_typed_method_call(value, cstr("keys"), 0, null(), null())
    if ptr_is_null(view) != 0:
        return null()
    keys = py_list_items_source(view)
    py_decref(view)
    return keys
