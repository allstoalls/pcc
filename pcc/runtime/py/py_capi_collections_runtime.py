"""pcc-Python owners for the tuple, list, and bytes C-API facades.

Container semantics stay in ``py_tuple``, ``py_list``, and ``py_obj_stubs``.
This module only adapts their owned-reference ABI to CPython's borrowed/stolen
reference contracts and exposes the exact scalar C signatures extensions use.
"""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import (
    PYBYTEARRAYOBJECT_BYTE_LEN_OFFSET,
    PYTUPLEOBJECT_ITEMS_OFFSET,
    PY_TYPE_BYTEARRAY,
    PY_TYPE_BYTES,
    PY_TYPE_LIST,
    PY_TYPE_TUPLE,
)

from pcc.extern import (
    c_abi_typed_export,
    c_abi_variadic_export,
    c_int32,
    c_int64,
    c_ptr,
    c_void,
    extern,
)
from pcc.unsafe import (
    cstr,
    global_addr,
    is_tagged_int,
    load_i32,
    load_i64,
    load_i8,
    load_ptr,
    memcpy,
    null,
    ptr_add,
    ptr_is_null,
    store_i64,
    store_ptr,
    strlen,
    va_arg_ptr,
    va_end,
    va_start,
)


pcc_capi_class_to_type = extern("pcc_capi_class_to_type", (c_ptr,), c_ptr)
pcc_capi_class_to_type_new = extern("pcc_capi_class_to_type_new", (c_ptr,), c_ptr)
pcc_capi_type_to_value = extern("pcc_capi_type_to_value", (c_ptr,), c_ptr)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_raise = extern("py_raise", (c_ptr,), c_void)
# py_raise increfs; a caller that created the exception must release it.
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_err_occurred = extern("py_err_occurred", (), c_int64)
pcc_capi_refcnt = extern("pcc_capi_refcnt", (c_ptr,), c_int64)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_tuple_get = extern("py_tuple_get", (c_ptr, c_int64), c_ptr)
py_tuple_set_item = extern(
    "py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void
)
py_tuple_len = extern("py_tuple_len", (c_ptr,), c_int64)
# A tuple subclass instance is a native instance that holds its tuple in a
# payload slot: py_tuple_check accepts it, and py_tuple_payload borrows the
# exact tuple behind it (the tuple itself for an exact one).
py_tuple_check = extern("py_tuple_check", (c_ptr,), c_int64)
py_tuple_payload = extern("py_tuple_payload", (c_ptr,), c_ptr)
# A list subclass instance holds its items in a list of its own:
# py_list_check accepts it, and py_list_payload borrows that list (the list
# itself for an exact one), which every PyList_* call below acts on.
py_list_check = extern("py_list_check", (c_ptr,), c_int64)
py_list_payload = extern("py_list_payload", (c_ptr,), c_ptr)
py_list_reverse = extern("py_list_reverse", (c_ptr,), c_void)
py_list_sort_keyed = extern("py_list_sort_keyed", (c_ptr, c_ptr, c_int64), c_int64)
py_list_new = extern("py_list_new", (c_int64,), c_ptr)
py_list_insert = extern("py_list_insert", (c_ptr, c_int64, c_ptr), c_void)
py_list_append = extern("py_list_append", (c_ptr, c_ptr), c_void)
py_list_get = extern("py_list_get", (c_ptr, c_int64), c_ptr)
py_list_len = extern("py_list_len", (c_ptr,), c_int64)
py_bytes_new = extern("py_bytes_new", (c_ptr, c_int64), c_ptr)
py_bytes_from_obj = extern("py_bytes_from_obj", (c_ptr,), c_ptr)
py_bytes_data_ptr = extern("py_bytes_data_ptr", (c_ptr,), c_ptr)
py_current_exception = extern("py_current_exception", (), c_ptr)
py_exc_matches = extern("py_exc_matches", (c_ptr, c_ptr), c_int64)
py_exc_builtin_class = extern("py_exc_builtin_class", (c_int64,), c_ptr)
py_clear_exception = extern("py_clear_exception", (), c_void)
PyErr_BadInternalCall = extern("PyErr_BadInternalCall", (), c_void)
py_bytearray_resize = extern("py_bytearray_resize", (c_ptr, c_int64), c_ptr)
PyObject_CheckBuffer = extern("PyObject_CheckBuffer", (c_ptr,), c_int32)
pcc_capi_exporter_bytes = extern("pcc_capi_exporter_bytes", (c_ptr,), c_ptr)
PyObject_GetIter = extern("PyObject_GetIter", (c_ptr,), c_ptr)
PyIter_Next = extern("PyIter_Next", (c_ptr,), c_ptr)
PyUnicode_Check = extern("PyUnicode_Check", (c_ptr,), c_int32)
pcc_capi_raise_type_named = extern(
    "pcc_capi_raise_type_named", (c_int64, c_ptr, c_ptr, c_ptr), c_void
)
pcc_gc_store_ptr = extern(
    "pcc_gc_store_ptr", (c_ptr, c_ptr, c_ptr), c_void
)


def _raise_collection(kind: int, message) -> None:
    py_raise_owned(py_exc_new(kind, message))


def _is_exact_type(obj, expected_tag: int) -> int:
    if ptr_is_null(obj) or is_tagged_int(obj):
        return 0
    if load_i32(obj, 8) == expected_tag:
        return 1
    return 0


@c_abi_typed_export("PyTuple_Size", "i64", ("ptr",))
def PyTuple_Size(obj) -> int:
    # A tuple subclass instance answers with its tuple, as in CPython.
    items = py_tuple_payload(obj)
    if ptr_is_null(items):
        _raise_collection(3, cstr("expected tuple"))
        return -1
    return py_tuple_len(items)


@c_abi_typed_export("_PyTuple_Items", "ptr", ("ptr",))
def _PyTuple_Items(obj) -> c_ptr:
    payload = py_tuple_payload(obj)
    if ptr_is_null(payload):
        _raise_collection(3, cstr("expected tuple"))
        return null()
    return ptr_add(payload, PYTUPLEOBJECT_ITEMS_OFFSET)


@c_abi_typed_export("PyTuple_GetItem", "ptr", ("ptr", "i64"))
def PyTuple_GetItem(obj, index: int):
    # The item is borrowed from the tuple obj holds, which outlives it.
    items = py_tuple_payload(obj)
    if ptr_is_null(items):
        _raise_collection(3, cstr("expected tuple"))
        return null()
    item = py_tuple_get(items, index)
    if ptr_is_null(item):
        _raise_collection(7, cstr("tuple index out of range"))
        return null()
    # py_tuple_get returns owned; PyTuple_GetItem returns borrowed.
    py_decref(item)
    return pcc_capi_class_to_type(item)


@c_abi_typed_export("PyTuple_New", "ptr", ("i64",))
def PyTuple_New(size: int):
    if size < 0:
        _raise_collection(2, cstr("negative tuple size"))
        return null()
    return py_tuple_new(size)


@c_abi_typed_export("PyTuple_SetItem", "i32", ("ptr", "i64", "ptr"))
def PyTuple_SetItem(obj, index: int, value) -> int:
    # Exact tuples only: a subclass instance's tuple may be shared with
    # other objects, so filling it in place could change them too.
    if _is_exact_type(obj, 7) == 0 or ptr_is_null(value) or pcc_capi_refcnt(obj) != 1:
        py_decref(value)
        PyErr_BadInternalCall()
        return -1
    size: int = py_tuple_len(obj)
    if index < 0 or index >= size:
        py_decref(value)
        _raise_collection(7, cstr("tuple index out of range"))
        return -1
    py_tuple_set_item(obj, index, pcc_capi_type_to_value(value))
    # PyTuple_SetItem steals the caller's reference on every outcome.
    py_decref(value)
    return 0


@c_abi_typed_export("pcc_capi_tuple_set_slot", "void", ("ptr", "i64", "ptr"))
def pcc_capi_tuple_set_slot(obj, index: int, value) -> None:
    """PyTuple_SET_ITEM. It takes the caller's reference to ``value``. Unlike
    PyTuple_SetItem it also changes a tuple with other owners, and it does not
    release the reference to the item that was there."""
    items = py_tuple_payload(obj)
    py_tuple_get(items, index)
    py_tuple_set_item(items, index, pcc_capi_type_to_value(value))
    py_decref(value)


@c_abi_typed_export("PyTuple_Pack", "ptr", ("i64",))
@c_abi_variadic_export("PyTuple_Pack")
def PyTuple_Pack(size: int):
    if size < 0:
        _raise_collection(2, cstr("negative tuple size"))
        return null()
    result = py_tuple_new(size)
    if ptr_is_null(result):
        return null()
    cursor = va_start()
    index: int = 0
    while index < size:
        item = va_arg_ptr(cursor)
        if ptr_is_null(item):
            va_end(cursor)
            py_decref(result)
            _raise_collection(3, cstr("NULL item in PyTuple_Pack"))
            return null()
        # Pack borrows its variadic inputs; py_tuple_set_item retains them.
        py_tuple_set_item(result, index, pcc_capi_type_to_value(item))
        index = index + 1
    va_end(cursor)
    return result


@c_abi_typed_export("PyTuple_Check", "i32", ("ptr",))
def PyTuple_Check(obj) -> int:
    # Tuple subclass instances too, as CPython's Py_TPFLAGS_TUPLE_SUBCLASS
    # test; PyTuple_CheckExact below takes tuple itself only.
    if py_tuple_check(obj) != 0:
        return 1
    return 0


@c_abi_typed_export("PyTuple_CheckExact", "i32", ("ptr",))
def PyTuple_CheckExact(obj) -> int:
    return _is_exact_type(obj, 7)


@c_abi_typed_export("PyList_New", "ptr", ("i64",))
def PyList_New(size: int):
    if size < 0:
        _raise_collection(2, cstr("negative list size"))
        return null()
    result = py_list_new(size)
    if ptr_is_null(result):
        return null()
    items = load_ptr(result, 32)
    index: int = 0
    while index < size:
        store_ptr(items, index * 8, null())
        index = index + 1
    store_i64(result, 16, size)
    return result


@c_abi_typed_export("PyList_SetItem", "i32", ("ptr", "i64", "ptr"))
def PyList_SetItem(obj, index: int, value) -> int:
    obj = py_list_payload(obj)
    if ptr_is_null(obj) or ptr_is_null(value):
        _raise_collection(3, cstr("invalid PyList_SetItem call"))
        return -1
    size: int = load_i64(obj, 16)
    if index < 0 or index >= size:
        _raise_collection(7, cstr("list index out of range"))
        return -1
    items = load_ptr(obj, 32)
    pcc_gc_store_ptr(obj, ptr_add(items, index * 8), pcc_capi_type_to_value(value))
    # PyList_SetItem steals the caller's reference on success.
    py_decref(value)
    return 0


@c_abi_typed_export("PyList_GetItem", "ptr", ("ptr", "i64"))
def PyList_GetItem(obj, index: int):
    obj = py_list_payload(obj)
    if ptr_is_null(obj):
        _raise_collection(3, cstr("expected list"))
        return null()
    item = py_list_get(obj, index)
    if ptr_is_null(item):
        _raise_collection(7, cstr("list index out of range"))
        return null()
    # py_list_get returns owned; PyList_GetItem returns borrowed.
    py_decref(item)
    return pcc_capi_class_to_type(item)


@c_abi_typed_export("PyList_GetItemRef", "ptr", ("ptr", "i64"))
def PyList_GetItemRef(obj, index: int):
    obj = py_list_payload(obj)
    if ptr_is_null(obj):
        _raise_collection(3, cstr("expected list"))
        return null()
    item = py_list_get(obj, index)
    if ptr_is_null(item):
        _raise_collection(7, cstr("list index out of range"))
    return pcc_capi_class_to_type_new(item)


@c_abi_typed_export("PyList_Size", "i64", ("ptr",))
def PyList_Size(obj) -> int:
    obj = py_list_payload(obj)
    if ptr_is_null(obj):
        _raise_collection(3, cstr("expected list"))
        return -1
    return py_list_len(obj)


@c_abi_typed_export("PyList_Append", "i32", ("ptr", "ptr"))
def PyList_Append(obj, value) -> int:
    obj = py_list_payload(obj)
    if ptr_is_null(obj) or ptr_is_null(value):
        _raise_collection(3, cstr("invalid PyList_Append call"))
        return -1
    py_list_append(obj, pcc_capi_type_to_value(value))
    if py_err_occurred() != 0:
        return -1
    return 0


@c_abi_typed_export("PyList_Insert", "i32", ("ptr", "i64", "ptr"))
def PyList_Insert(obj, index: int, value) -> int:
    obj = py_list_payload(obj)
    if ptr_is_null(obj) or ptr_is_null(value):
        _raise_collection(3, cstr("invalid PyList_Insert call"))
        return -1
    py_list_insert(obj, index, pcc_capi_type_to_value(value))
    if py_err_occurred() != 0:
        return -1
    return 0


@c_abi_typed_export("PyList_AsTuple", "ptr", ("ptr",))
def PyList_AsTuple(obj):
    obj = py_list_payload(obj)
    if ptr_is_null(obj):
        _raise_collection(3, cstr("expected list"))
        return null()
    size: int = py_list_len(obj)
    result = py_tuple_new(size)
    if ptr_is_null(result):
        return null()
    index: int = 0
    while index < size:
        item = py_list_get(obj, index)
        if ptr_is_null(item):
            py_decref(result)
            _raise_collection(7, cstr("list item missing"))
            return null()
        py_tuple_set_item(result, index, item)
        py_decref(item)
        index = index + 1
    return result


def _list_or_null(obj) -> c_ptr:
    """The list of ``obj``, or NULL with SystemError."""
    values = null()
    if not ptr_is_null(obj):
        values = py_list_payload(obj)
    if ptr_is_null(values):
        py_raise_owned(py_exc_new(64, cstr("bad argument to internal function")))
    return values


@c_abi_typed_export("PyList_Sort", "i32", ("ptr",))
def PyList_Sort(obj) -> int:
    """obj.sort(): 0, or -1 with an exception."""
    values = _list_or_null(obj)
    if ptr_is_null(values):
        return -1
    return py_list_sort_keyed(values, null(), 0)


@c_abi_typed_export("PyList_Reverse", "i32", ("ptr",))
def PyList_Reverse(obj) -> int:
    values = _list_or_null(obj)
    if ptr_is_null(values):
        return -1
    py_list_reverse(values)
    return 0


@c_abi_typed_export("PyList_Check", "i32", ("ptr",))
def PyList_Check(obj) -> int:
    if py_list_check(obj) != 0:
        return 1
    return 0


@c_abi_typed_export("PyList_CheckExact", "i32", ("ptr",))
def PyList_CheckExact(obj) -> int:
    return _is_exact_type(obj, 5)


@c_abi_typed_export("PyBytes_FromStringAndSize", "ptr", ("ptr", "i64"))
def PyBytes_FromStringAndSize(value, size: int):
    if size < 0:
        _raise_collection(2, cstr("negative bytes size"))
        return null()
    return py_bytes_new(value, size)


@c_abi_typed_export("_PyBytes_Resize", "i32", ("ptr", "i64"))
def _PyBytes_Resize(slot, size: int) -> int:
    """Replace the bytes object in ``*slot`` by one of ``size`` bytes.

    The call takes over the reference in the slot. An object cannot change
    its size in place here, so the kept bytes move to a new object and other
    holders of the old one do not notice. Bytes past the old length are
    unset, as after PyBytes_FromStringAndSize(NULL, size). A failure leaves
    NULL in the slot.
    """
    old = load_ptr(slot, 0)
    if _is_exact_type(old, PY_TYPE_BYTES) == 0 or size < 0:
        store_ptr(slot, 0, null())
        py_decref(old)
        PyErr_BadInternalCall()
        return -1
    kept: int = load_i64(old, 16)
    if kept == size:
        return 0
    resized = null()
    if size > 9223372036854775807 - 25:  # the header and the trailing NUL
        _raise_collection(19, cstr("bytes: out of memory"))
    else:
        resized = py_bytes_new(null(), size)
    if not ptr_is_null(resized):
        if kept > size:
            kept = size
        memcpy(ptr_add(resized, 24), ptr_add(old, 24), kept)
    store_ptr(slot, 0, resized)
    py_decref(old)
    if ptr_is_null(resized):
        return -1
    return 0


@c_abi_typed_export("PyBytes_FromString", "ptr", ("ptr",))
def PyBytes_FromString(value):
    if ptr_is_null(value):
        _raise_collection(3, cstr("NULL bytes string"))
        return null()
    return py_bytes_new(value, strlen(value))


py_bytes_payload = extern("py_bytes_payload", (c_ptr,), c_ptr)


def _bytes_view(obj) -> c_ptr:
    """BORROW ``obj``, or the bytes an instance of a bytes subclass holds; NULL
    with TypeError for anything else."""
    if _is_exact_type(obj, PY_TYPE_BYTES) != 0:
        return obj
    held = py_bytes_payload(obj)
    if ptr_is_null(held):
        if ptr_is_null(obj):
            _raise_collection(3, cstr("expected bytes, NULL found"))
        else:
            pcc_capi_raise_type_named(3, cstr("expected bytes, "), obj, cstr(" found"))
    return held


@c_abi_typed_export("PyBytes_AsString", "ptr", ("ptr",))
def PyBytes_AsString(obj):
    view = _bytes_view(obj)
    if ptr_is_null(view):
        return null()
    return ptr_add(view, 24)


@c_abi_typed_export(
    "PyBytes_AsStringAndSize", "i32", ("ptr", "ptr", "ptr")
)
def PyBytes_AsStringAndSize(obj, buffer, length) -> int:
    if ptr_is_null(buffer):
        _raise_collection(64, cstr("bad argument to internal function"))  # SystemError
        return -1
    view = _bytes_view(obj)
    if ptr_is_null(view):
        return -1
    size: int = load_i64(view, 16)
    data = ptr_add(view, 24)
    if ptr_is_null(length):
        index: int = 0
        while index < size:
            if load_i8(data, index) == 0:
                _raise_collection(2, cstr("embedded null byte"))
                return -1
            index = index + 1
    store_ptr(buffer, 0, data)
    if not ptr_is_null(length):
        store_i64(length, 0, size)
    return 0


@c_abi_typed_export("PyBytes_Size", "i64", ("ptr",))
def PyBytes_Size(obj) -> int:
    view = _bytes_view(obj)
    if ptr_is_null(view):
        return -1
    return load_i64(view, 16)


@c_abi_typed_export("PyBytes_Check", "i32", ("ptr",))
def PyBytes_Check(obj) -> int:
    if _is_exact_type(obj, PY_TYPE_BYTES) != 0 or not ptr_is_null(py_bytes_payload(obj)):
        return 1
    return 0


@c_abi_typed_export("PyBytes_CheckExact", "i32", ("ptr",))
def PyBytes_CheckExact(obj) -> int:
    return _is_exact_type(obj, 17)


@c_abi_typed_export("PyBytes_FromObject", "ptr", ("ptr",))
def PyBytes_FromObject(obj):
    # CPython: bytes itself, then a buffer, a list, a tuple or any iterable
    # of ints; str and non-iterables are refused, unlike bytes(n).
    if ptr_is_null(obj):
        _raise_collection(64, cstr("bad argument to internal function"))  # SystemError
        return null()
    if _is_exact_type(obj, PY_TYPE_BYTES) != 0:
        py_incref(obj)
        return obj
    exported = pcc_capi_exporter_bytes(obj)
    if not ptr_is_null(exported) or py_err_occurred() != 0:
        return exported
    if (
        PyObject_CheckBuffer(obj) != 0
        or _is_exact_type(obj, PY_TYPE_LIST) != 0
        or _is_exact_type(obj, PY_TYPE_TUPLE) != 0
    ):
        return py_bytes_from_obj(obj)
    if PyUnicode_Check(obj) == 0:
        iterator = PyObject_GetIter(obj)
        if not ptr_is_null(iterator):
            # py_bytes_from_obj reads lists and tuples, not iterators.
            items = py_list_new(0)
            if ptr_is_null(items):
                py_decref(iterator)
                return null()
            item = PyIter_Next(iterator)
            while not ptr_is_null(item):
                py_list_append(items, item)
                py_decref(item)
                item = PyIter_Next(iterator)
            py_decref(iterator)
            if py_err_occurred() != 0:
                py_decref(items)
                return null()
            out = py_bytes_from_obj(items)
            py_decref(items)
            return out
        if py_exc_matches(py_current_exception(), py_exc_builtin_class(3)) == 0:
            return null()  # not a TypeError: keep it
        py_clear_exception()
    pcc_capi_raise_type_named(3, cstr("cannot convert '"), obj, cstr("' object to bytes"))
    return null()


@c_abi_typed_export("PyByteArray_Check", "i32", ("ptr",))
def PyByteArray_Check(obj) -> int:
    return _is_exact_type(obj, PY_TYPE_BYTEARRAY)


@c_abi_typed_export("PyByteArray_CheckExact", "i32", ("ptr",))
def PyByteArray_CheckExact(obj) -> int:
    return _is_exact_type(obj, PY_TYPE_BYTEARRAY)


@c_abi_typed_export("PyByteArray_AsString", "ptr", ("ptr",))
def PyByteArray_AsString(obj):
    # The live, NUL-terminated payload, writable as CPython's ob_start is.
    if _is_exact_type(obj, PY_TYPE_BYTEARRAY) == 0:
        _raise_collection(3, cstr("expected bytearray"))
        return null()
    return py_bytes_data_ptr(obj)


@c_abi_typed_export("PyByteArray_Resize", "i32", ("ptr", "i64"))
def PyByteArray_Resize(obj, size: int) -> int:
    if _is_exact_type(obj, PY_TYPE_BYTEARRAY) == 0:
        _raise_collection(3, cstr("expected bytearray"))
        return -1
    done = py_bytearray_resize(obj, size)
    if ptr_is_null(done):
        return -1
    py_decref(done)
    return 0


@c_abi_typed_export("PyByteArray_Size", "i64", ("ptr",))
def PyByteArray_Size(obj) -> int:
    if _is_exact_type(obj, PY_TYPE_BYTEARRAY) == 0:
        _raise_collection(3, cstr("expected bytearray"))
        return -1
    return load_i64(obj, PYBYTEARRAYOBJECT_BYTE_LEN_OFFSET)
