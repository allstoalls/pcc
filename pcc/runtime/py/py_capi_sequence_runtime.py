"""pcc-Python owners for the no-libpython C-API sequence surface.

A C type answers through its own sequence slots, as CPython's abstract object
layer does; builtin values and classes go to the object ABIs of the Python
statements (py_obj_getitem/setitem/delitem/len/contains/add).

Owned surface (stable C ABI names):

  PyRange_Check, PySequence_Check, PySequence_Size, PySequence_GetItem, PySequence_SetItem,
  PySequence_DelItem, PySequence_GetSlice, PySequence_SetSlice, PySequence_DelSlice,
  PySequence_Contains, PySequence_Concat, PySequence_InPlaceConcat,
  PySequence_Repeat, PySequence_InPlaceRepeat, PySequence_Fast,
  PySequence_Fast_GET_SIZE, PySequence_Fast_ITEMS, PySequence_List,
  PySequence_Tuple, PySequence_Length

Public object type tags come from the generated ``py_abi_constants`` module.
Private exception codes and sequence-layout details remain owned here:
  PY_EXC_TYPEERROR = 3
  PyTupleObject items@24, PyListObject items@24
"""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import PY_TYPE_BYTEARRAY, PY_TYPE_BYTES, PY_TYPE_CLASS, PY_TYPE_DICT, PY_TYPE_LIST, PY_TYPE_MEMORYVIEW, PY_TYPE_STR, PY_TYPE_TUPLE

from pcc.extern import c_abi_typed_export, c_int32, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    cstr,
    is_tagged_int,
    load_i32,
    load_i64,
    load_ptr,
    null,
    ptr_add,
    ptr_eq,
    ptr_is_null,
    store_i64,
)

pcc_extension_call_i64_ptr1 = extern("pcc_extension_call_i64_ptr1", (c_ptr, c_ptr), c_int64)
pcc_extension_call_i64_ptr_i64_ptr = extern("pcc_extension_call_i64_ptr_i64_ptr", (c_ptr, c_ptr, c_int64, c_ptr), c_int64)
pcc_extension_call_ptr2 = extern("pcc_extension_call_ptr2", (c_ptr, c_ptr, c_ptr), c_ptr)
pcc_extension_call_ptr_ptr_i64 = extern("pcc_extension_call_ptr_ptr_i64", (c_ptr, c_ptr, c_int64), c_ptr)
pcc_capi_class_to_type = extern("pcc_capi_class_to_type", (c_ptr,), c_ptr)
pcc_capi_class_to_type_new = extern("pcc_capi_class_to_type_new", (c_ptr,), c_ptr)
pcc_capi_type_to_value = extern("pcc_capi_type_to_value", (c_ptr,), c_ptr)
py_obj_getitem = extern("py_obj_getitem", (c_ptr, c_ptr), c_ptr)
py_obj_setitem = extern("py_obj_setitem", (c_ptr, c_ptr, c_ptr), c_int64)
py_obj_delitem = extern("py_obj_delitem", (c_ptr, c_ptr), c_int64)
py_obj_mul = extern("py_obj_mul", (c_ptr, c_ptr), c_ptr)
py_obj_inplace_op = extern("py_obj_inplace_op", (c_ptr, c_ptr, c_int64), c_ptr)
py_builtin_len = extern("py_builtin_len", (c_ptr,), c_int64)
py_obj_contains = extern("py_obj_contains", (c_ptr, c_ptr), c_int64)
py_obj_add = extern("py_obj_add", (c_ptr, c_ptr), c_ptr)
py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
py_slice_new = extern("py_slice_new", (c_ptr, c_ptr, c_ptr), c_ptr)
PyObject_GetItem = extern("PyObject_GetItem", (c_ptr, c_ptr), c_ptr)
PyObject_SetItem = extern("PyObject_SetItem", (c_ptr, c_ptr, c_ptr), c_int32)
PyObject_DelItem = extern("PyObject_DelItem", (c_ptr, c_ptr), c_int32)
PyMapping_Check = extern("PyMapping_Check", (c_ptr,), c_int32)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_err_occurred = extern("py_err_occurred", (), c_int64)
pcc_capi_cext_type_tag = extern("pcc_capi_is_cext_type_tag", (c_int64,), c_int64)
py_raise_type_named_error = extern("py_raise_type_named_error", (c_ptr, c_ptr, c_ptr), c_ptr)
pcc_capi_type = extern("pcc_capi_type", (c_ptr,), c_ptr)
pcc_capi_cext_type_for_object = extern("pcc_capi_cext_type_for_object", (c_ptr,), c_ptr)
PyList_New = extern("PyList_New", (c_int64,), c_ptr)
PyList_Append = extern("PyList_Append", (c_ptr, c_ptr), c_int64)
PyObject_GetIter = extern("PyObject_GetIter", (c_ptr,), c_ptr)
PyIter_Next = extern("PyIter_Next", (c_ptr,), c_ptr)
py_current_exception = extern("py_current_exception", (), c_ptr)
py_exc_matches = extern("py_exc_matches", (c_ptr, c_ptr), c_int64)
py_exc_builtin_class = extern("py_exc_builtin_class", (c_int64,), c_ptr)
py_clear_exception = extern("py_clear_exception", (), c_void)
py_tuple_from_list = extern("py_tuple_from_list", (c_ptr,), c_ptr)
PyTuple_CheckExact = extern("PyTuple_CheckExact", (c_ptr,), c_int32)
PyList_CheckExact = extern("PyList_CheckExact", (c_ptr,), c_int32)
py_tuple_len = extern("py_tuple_len", (c_ptr,), c_int64)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_tuple_set_item = extern("py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void)
py_list_len = extern("py_list_len", (c_ptr,), c_int64)


def _type_error(message) -> None:
    py_raise_owned(py_exc_new(3, message))  # PY_EXC_TYPEERROR


def _is_sequence_tag(tag: int) -> int:
    if (
        tag == PY_TYPE_TUPLE
        or tag == PY_TYPE_LIST
        or tag == PY_TYPE_STR
        or tag == PY_TYPE_BYTES
        or tag == PY_TYPE_BYTEARRAY
        or tag == PY_TYPE_MEMORYVIEW
    ):
        return 1
    return 0


py_range_is = extern("py_range_is", (c_ptr,), c_int64)


@c_abi_typed_export("PyRange_Check", "i32", ("ptr",))
def PyRange_Check(obj) -> int:
    return py_range_is(obj)


def _missing_argument() -> None:
    if py_err_occurred() == 0:
        py_raise_owned(py_exc_new(64, cstr("null argument to internal routine")))  # SystemError


def _c_type(obj) -> c_ptr:
    """obj's type when a C extension defined it, else NULL."""
    if is_tagged_int(obj) or pcc_capi_cext_type_tag(load_i32(obj, 8)) == 0:
        return null()
    return pcc_capi_cext_type_for_object(obj)


def _slot(type_obj, offset: int) -> c_ptr:
    """A tp_as_sequence slot of type_obj, NULL when there is none."""
    if ptr_is_null(type_obj):
        return null()
    methods = load_ptr(type_obj, 112)  # tp_as_sequence
    if ptr_is_null(methods):
        return null()
    return load_ptr(methods, offset)


@c_abi_typed_export("PySequence_Check", "i32", ("ptr",))
def PySequence_Check(obj) -> int:
    if ptr_is_null(obj) or is_tagged_int(obj):
        return 0
    tag: int = load_i32(obj, 8)
    if _is_sequence_tag(tag) != 0:
        return 1
    if tag == PY_TYPE_DICT:
        return 0
    type_obj = pcc_capi_type(obj)
    if ptr_is_null(type_obj) or (load_i64(type_obj, 176) & 0x20000000) != 0:  # DICT_SUBCLASS
        return 0
    return 0 if ptr_is_null(_slot(type_obj, 24)) else 1  # sq_item


@c_abi_typed_export("PySequence_Size", "i64", ("ptr",))
def PySequence_Size(obj) -> int:
    if ptr_is_null(obj):
        _missing_argument()
        return -1
    type_obj = _c_type(obj)
    if not ptr_is_null(type_obj):
        length = _slot(type_obj, 0)  # sq_length
        if not ptr_is_null(length):
            return pcc_extension_call_i64_ptr1(length, obj)
        mapping = load_ptr(type_obj, 120)  # tp_as_mapping
        if not ptr_is_null(mapping) and not ptr_is_null(load_ptr(mapping, 0)):
            py_raise_type_named_error(cstr(""), obj, cstr(" is not a sequence"))
            return -1
        py_raise_type_named_error(cstr("object of type '"), obj, cstr("' has no len()"))
        return -1
    if not is_tagged_int(obj) and load_i32(obj, 8) == PY_TYPE_DICT:
        _type_error(cstr("dict is not a sequence"))
        return -1
    return py_builtin_len(obj)


@c_abi_typed_export("PySequence_Length", "i64", ("ptr",))
def PySequence_Length(obj) -> int:
    return PySequence_Size(obj)


def _slot_index(type_obj, obj, index: int) -> int:
    """The index an item slot gets: from the end for a negative one when the
    type has sq_length.  An error leaves its exception."""
    if index >= 0:
        return index
    length = _slot(type_obj, 0)
    if ptr_is_null(length):
        return index
    count: int = pcc_extension_call_i64_ptr1(length, obj)
    if count < 0:
        return -1
    return index + count


def _not_indexed(obj, type_obj, otherwise) -> None:
    """The TypeError for an object without the item slot."""
    mapping = load_ptr(type_obj, 120)
    if not ptr_is_null(mapping) and not ptr_is_null(load_ptr(mapping, 8)):
        py_raise_type_named_error(cstr(""), obj, cstr(" is not a sequence"))
        return
    py_raise_type_named_error(cstr("'"), obj, otherwise)


@c_abi_typed_export("PySequence_GetItem", "ptr", ("ptr", "i64"))
def PySequence_GetItem(obj, index: int) -> c_ptr:
    if ptr_is_null(obj):
        _missing_argument()
        return null()
    type_obj = _c_type(obj)
    if not ptr_is_null(type_obj):
        item = _slot(type_obj, 24)  # sq_item
        if ptr_is_null(item):
            _not_indexed(obj, type_obj, cstr("' object does not support indexing"))
            return null()
        index = _slot_index(type_obj, obj, index)
        if py_err_occurred() != 0:
            return null()
        return pcc_extension_call_ptr_ptr_i64(item, obj, index)
    if PySequence_Check(obj) == 0:
        py_raise_type_named_error(cstr("'"), obj, cstr("' object does not support indexing"))
        return null()
    key = py_int_from_i64(index)
    if ptr_is_null(key):
        return null()
    value = py_obj_getitem(obj, key)
    py_decref(key)
    return pcc_capi_class_to_type_new(value)


def _store_item(obj, index: int, value) -> int:
    """obj[index] = value, or del obj[index] when value is NULL."""
    unsupported = cstr("' object does not support item assignment")
    if ptr_is_null(value):
        unsupported = cstr("' object doesn't support item deletion")
    type_obj = _c_type(obj)
    if not ptr_is_null(type_obj):
        store = _slot(type_obj, 40)  # sq_ass_item
        if ptr_is_null(store):
            _not_indexed(obj, type_obj, unsupported)
            return -1
        index = _slot_index(type_obj, obj, index)
        if py_err_occurred() != 0:
            return -1
        stored: int = pcc_extension_call_i64_ptr_i64_ptr(store, obj, index, value) & 0xFFFFFFFF
        return 0 if stored == 0 else -1
    if PySequence_Check(obj) == 0:
        py_raise_type_named_error(cstr("'"), obj, unsupported)
        return -1
    key = py_int_from_i64(index)
    if ptr_is_null(key):
        return -1
    rc: int = 0
    if ptr_is_null(value):
        rc = py_obj_delitem(obj, key)
    else:
        rc = py_obj_setitem(obj, key, pcc_capi_type_to_value(value))
    py_decref(key)
    if rc == 0 and py_err_occurred() == 0:
        return 0
    if py_err_occurred() == 0:
        py_raise_type_named_error(cstr("'"), obj, unsupported)
    return -1


@c_abi_typed_export("PySequence_SetItem", "i32", ("ptr", "i64", "ptr"))
def PySequence_SetItem(obj, index: int, value) -> int:
    if ptr_is_null(obj):
        _missing_argument()
        return -1
    return _store_item(obj, index, value)


@c_abi_typed_export("PySequence_DelItem", "i32", ("ptr", "i64"))
def PySequence_DelItem(obj, index: int) -> int:
    if ptr_is_null(obj):
        _missing_argument()
        return -1
    return _store_item(obj, index, null())


def _slice_from_indices(low: int, high: int) -> c_ptr:
    """slice(low, high), NEW. As in CPython a negative index counts from the end."""
    result = null()
    start = py_int_from_i64(low)
    stop = py_int_from_i64(high)
    if not ptr_is_null(start) and not ptr_is_null(stop):
        result = py_slice_new(start, stop, null())
    if not ptr_is_null(start):
        py_decref(start)
    if not ptr_is_null(stop):
        py_decref(stop)
    return result


@c_abi_typed_export("PySequence_GetSlice", "ptr", ("ptr", "i64", "i64"))
def PySequence_GetSlice(obj, low: int, high: int) -> c_ptr:
    if ptr_is_null(obj):
        _missing_argument()
        return null()
    if PyMapping_Check(obj) == 0:
        py_raise_type_named_error(cstr("'"), obj, cstr("' object is unsliceable"))
        return null()
    key = _slice_from_indices(low, high)
    if ptr_is_null(key):
        return null()
    value = PyObject_GetItem(obj, key)
    py_decref(key)
    return value


def _sliceable(obj) -> int:
    """Whether ``obj[a:b] = value`` reaches the object: it has the mapping slot for it."""
    mapping = load_ptr(pcc_capi_type(obj), 120)  # tp_as_mapping
    if ptr_is_null(mapping) or ptr_is_null(load_ptr(mapping, 16)):  # mp_ass_subscript
        return 0
    return 1


@c_abi_typed_export("PySequence_SetSlice", "i32", ("ptr", "i64", "i64", "ptr"))
def PySequence_SetSlice(obj, low: int, high: int, value) -> int:
    if ptr_is_null(obj):
        _missing_argument()
        return -1
    if _sliceable(obj) == 0:
        py_raise_type_named_error(cstr("'"), obj, cstr("' object doesn't support slice assignment"))
        return -1
    key = _slice_from_indices(low, high)
    if ptr_is_null(key):
        return -1
    status: int = 0
    if ptr_is_null(value):
        status = PyObject_DelItem(obj, key)
    else:
        status = PyObject_SetItem(obj, key, value)
    py_decref(key)
    return status


@c_abi_typed_export("PySequence_DelSlice", "i32", ("ptr", "i64", "i64"))
def PySequence_DelSlice(obj, low: int, high: int) -> int:
    if ptr_is_null(obj):
        _missing_argument()
        return -1
    if _sliceable(obj) == 0:
        py_raise_type_named_error(cstr("'"), obj, cstr("' object doesn't support slice deletion"))
        return -1
    return PySequence_SetSlice(obj, low, high, null())


@c_abi_typed_export("PySequence_Contains", "i32", ("ptr", "ptr"))
def PySequence_Contains(obj, value) -> int:
    if ptr_is_null(obj) or ptr_is_null(value):
        _missing_argument()
        return -1
    contains = py_obj_contains(obj, pcc_capi_type_to_value(value))
    if py_err_occurred() != 0:
        return -1
    if contains != 0:
        return 1
    return 0


@c_abi_typed_export("PySequence_Concat", "ptr", ("ptr", "ptr"))
def PySequence_Concat(left, right) -> c_ptr:
    if ptr_is_null(left) or ptr_is_null(right):
        _missing_argument()
        return null()
    concat = _slot(pcc_capi_type(left), 8)  # sq_concat
    if not ptr_is_null(concat):
        return pcc_extension_call_ptr2(concat, left, right)
    # Instances of classes defining both __getitem__ and __add__.
    if PySequence_Check(left) != 0 and PySequence_Check(right) != 0:
        return py_obj_add(left, right)
    return py_raise_type_named_error(cstr("'"), left, cstr("' object can't be concatenated"))


@c_abi_typed_export("PySequence_InPlaceConcat", "ptr", ("ptr", "ptr"))
def PySequence_InPlaceConcat(left, right) -> c_ptr:
    if ptr_is_null(left) or ptr_is_null(right):
        _missing_argument()
        return null()
    concat = _slot(pcc_capi_type(left), 64)  # sq_inplace_concat
    if not ptr_is_null(concat):
        return pcc_extension_call_ptr2(concat, left, right)
    if ptr_is_null(_slot(pcc_capi_type(left), 8)):
        if PySequence_Check(left) != 0 and PySequence_Check(right) != 0:
            return py_obj_inplace_op(left, right, 0)
    return PySequence_Concat(left, right)


@c_abi_typed_export("PySequence_Repeat", "ptr", ("ptr", "i64"))
def PySequence_Repeat(obj, count: int) -> c_ptr:
    if ptr_is_null(obj):
        _missing_argument()
        return null()
    repeat = _slot(pcc_capi_type(obj), 16)  # sq_repeat
    if not ptr_is_null(repeat):
        return pcc_extension_call_ptr_ptr_i64(repeat, obj, count)
    return _repeat_by_operator(obj, count, 0)


@c_abi_typed_export("PySequence_InPlaceRepeat", "ptr", ("ptr", "i64"))
def PySequence_InPlaceRepeat(obj, count: int) -> c_ptr:
    if ptr_is_null(obj):
        _missing_argument()
        return null()
    repeat = _slot(pcc_capi_type(obj), 72)  # sq_inplace_repeat
    if not ptr_is_null(repeat):
        return pcc_extension_call_ptr_ptr_i64(repeat, obj, count)
    if ptr_is_null(_slot(pcc_capi_type(obj), 16)):
        return _repeat_by_operator(obj, count, 1)
    return PySequence_Repeat(obj, count)


def _repeat_by_operator(obj, count: int, inplace: int) -> c_ptr:
    """An instance of a class defining both __getitem__ and __mul__."""
    if PySequence_Check(obj) == 0:
        return py_raise_type_named_error(cstr("'"), obj, cstr("' object can't be repeated"))
    count_obj = py_int_from_i64(count)
    if ptr_is_null(count_obj):
        return null()
    result = null()
    if inplace != 0:
        result = py_obj_inplace_op(obj, count_obj, 2)
    else:
        result = py_obj_mul(obj, count_obj)
    py_decref(count_obj)
    return result


def _collected(obj) -> c_ptr:
    """A new list of the items iter(obj) gives, or NULL with an exception."""
    iterator = PyObject_GetIter(obj)
    if ptr_is_null(iterator):
        return null()
    out = PyList_New(0)
    if ptr_is_null(out):
        py_decref(iterator)
        return null()
    item = PyIter_Next(iterator)
    while not ptr_is_null(item):
        appended: int = PyList_Append(out, item)
        py_decref(item)
        if appended != 0:
            py_decref(iterator)
            py_decref(out)
            return null()
        item = PyIter_Next(iterator)
    py_decref(iterator)
    if py_err_occurred() != 0:
        py_decref(out)
        return null()
    return out


def _readable(sequence) -> c_ptr:
    """PySequence_Fast's result for an exact tuple or list the caller hands
    over. PySequence_Fast_ITEMS gives C code the item storage itself, so a
    sequence that holds a class is replaced by a tuple of what C code reads for
    each item."""
    if ptr_is_null(sequence):
        return sequence
    items = PySequence_Fast_ITEMS(sequence)
    count: int = PySequence_Fast_GET_SIZE(sequence)
    index: int = 0
    while index < count:
        item = load_ptr(items, index * 8)
        if not ptr_is_null(item) and not is_tagged_int(item) and load_i32(item, 8) == PY_TYPE_CLASS:
            break
        index += 1
    if index == count:
        return sequence
    shown = py_tuple_new(count)
    index = 0
    while index < count and not ptr_is_null(shown):
        py_tuple_set_item(shown, index, pcc_capi_class_to_type(load_ptr(PySequence_Fast_ITEMS(sequence), index * 8)))
        index += 1
    py_decref(sequence)
    return shown


@c_abi_typed_export("PySequence_Fast", "ptr", ("ptr", "ptr"))
def PySequence_Fast(obj, message) -> c_ptr:
    # Exact tuples and lists only, as in CPython: PySequence_Fast_ITEMS
    # reads the result's own item storage, which a subclass instance lacks.
    if PyTuple_CheckExact(obj) != 0 or PyList_CheckExact(obj) != 0:
        py_incref(obj)
        return _readable(obj)
    if ptr_is_null(message):
        message = cstr("expected sequence")
    iterator = PyObject_GetIter(obj)
    if ptr_is_null(iterator):
        if py_err_occurred() == 0 or py_exc_matches(
            py_current_exception(), py_exc_builtin_class(3)
        ) != 0:
            py_clear_exception()
            _type_error(message)
        return null()
    out = _collected(iterator)
    py_decref(iterator)
    return _readable(out)


@c_abi_typed_export("PySequence_Fast_GET_SIZE", "i64", ("ptr",))
def PySequence_Fast_GET_SIZE(obj) -> int:
    # CPython's macro order: a list, else the tuple PySequence_Fast made.
    # PySequence_Fast returns exact lists and tuples only.
    if PyList_CheckExact(obj) != 0:
        return py_list_len(obj)
    return py_tuple_len(obj)


@c_abi_typed_export("PySequence_Fast_ITEMS", "ptr", ("ptr",))
def PySequence_Fast_ITEMS(obj) -> c_ptr:
    # PyTupleObject stores its items inline at offset 24; PyListObject stores
    # a pointer at offset 32 (length@16, capacity@24, items-pointer@32).
    if PyList_CheckExact(obj) != 0:
        return load_ptr(obj, 32)
    return ptr_add(obj, 24)


@c_abi_typed_export("PySequence_List", "ptr", ("ptr",))
def PySequence_List(obj) -> c_ptr:
    if ptr_is_null(obj):
        _missing_argument()
        return null()
    return _collected(obj)


@c_abi_typed_export("PySequence_Tuple", "ptr", ("ptr",))
def PySequence_Tuple(obj) -> c_ptr:
    if ptr_is_null(obj):
        _missing_argument()
        return null()
    if PyTuple_CheckExact(obj) != 0:
        py_incref(obj)
        return obj
    items = obj
    if PyList_CheckExact(obj) == 0:
        items = _collected(obj)
        if ptr_is_null(items):
            return null()
    out = py_tuple_from_list(items)
    if not ptr_eq(items, obj):
        py_decref(items)
    return out


@c_abi_typed_export("PySlice_AdjustIndices", "i64", ("i64", "ptr", "ptr", "i64"))
def PySlice_AdjustIndices(length: int, start_ptr, stop_ptr, step: int) -> int:
    start: int = load_i64(start_ptr, 0)
    stop: int = load_i64(stop_ptr, 0)
    if start < 0:
        start += length
        if start < 0:
            if step < 0:
                start = -1
            else:
                start = 0
    elif start >= length:
        if step < 0:
            start = length - 1
        else:
            start = length
    if stop < 0:
        stop += length
        if stop < 0:
            if step < 0:
                stop = -1
            else:
                stop = 0
    elif stop >= length:
        if step < 0:
            stop = length - 1
        else:
            stop = length
    store_i64(start_ptr, 0, start)
    store_i64(stop_ptr, 0, stop)
    if step < 0:
        if stop < start:
            return _c_trunc_div(start - stop - 1, -step) + 1
    else:
        if start < stop:
            return _c_trunc_div(stop - start - 1, step) + 1
    return 0


def _c_trunc_div(a: int, b: int) -> int:
    # C-style truncated division: a / b toward zero.
    if a >= 0:
        return a // b
    return -((-a) // b)
