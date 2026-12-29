"""pcc-Python owner for the no-libpython Py_BuildValue surface.

Replaces the Py_BuildValue + pcc_capi_build_many/build_one/build_none/
build_skip block of the removed py_capi_shim.c.  The format engine consumes a va_list via
the pcc.unsafe va_* intrinsics.

Format codes, as CPython's do_mkvalue reads them: ( ) [ ] { } b B h H i
I l k L K n c C p f d s s# z z# U U# y y# u u# O S N O& S& N&, and pcc's
Y (an object, like O). Spaces, tabs, newlines, commas and colons separate
items. Integer codes read the C type CPython reads (int for b B h H i c C
p, unsigned int for I), whatever the rest of the vararg slot holds. Each
code is one item: "ll" is two longs, "L" is a long long.

Owned surface (stable C ABI names):

  Py_BuildValue
"""

__pcc_runtime_port__ = True

from pcc.extern import (
    c_abi_typed_export,
    c_abi_variadic_export,
    c_double,
    c_int32,
    c_int64,
    c_ptr,
    c_void,
    extern,
)
from pcc.unsafe import (
    call_ptr1,
    cstr,
    global_load_ptr,
    load_i8,
    load_ptr,
    null,
    ptr_add,
    ptr_is_null,
    stack_alloc,
    store_i8,
    store_ptr,
    strlen,
    va_arg_f64,
    va_arg_i64,
    va_arg_ptr,
    va_end,
    va_start,
)

pcc_capi_class_to_type_new = extern("pcc_capi_class_to_type_new", (c_ptr,), c_ptr)
pcc_capi_type_to_value = extern("pcc_capi_type_to_value", (c_ptr,), c_ptr)
pcc_capi_type_to_value_new = extern("pcc_capi_type_to_value_new", (c_ptr,), c_ptr)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_raise = extern("py_raise", (c_ptr,), c_void)
# py_raise increfs; a caller that created the exception must release it.
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
PyLong_FromLong = extern("PyLong_FromLong", (c_int64,), c_ptr)
PyLong_FromLongLong = extern("PyLong_FromLongLong", (c_int64,), c_ptr)
PyLong_FromUnsignedLong = extern("PyLong_FromUnsignedLong", (c_int64,), c_ptr)
PyLong_FromUnsignedLongLong = extern("PyLong_FromUnsignedLongLong", (c_int64,), c_ptr)
PyFloat_FromDouble = extern("PyFloat_FromDouble", (c_double,), c_ptr)
PyUnicode_FromString = extern("PyUnicode_FromString", (c_ptr,), c_ptr)
PyUnicode_FromStringAndSize = extern("PyUnicode_FromStringAndSize", (c_ptr, c_int64), c_ptr)
PyBytes_FromStringAndSize = extern("PyBytes_FromStringAndSize", (c_ptr, c_int64), c_ptr)
PySequence_List = extern("PySequence_List", (c_ptr,), c_ptr)
PyDict_New = extern("PyDict_New", (), c_ptr)
PyDict_SetItem = extern("PyDict_SetItem", (c_ptr, c_ptr, c_ptr), c_int64)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_tuple_set_item = extern("py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void)
PyList_Append = extern("PyList_Append", (c_ptr, c_ptr), c_int64)
PyBool_FromLong = extern("PyBool_FromLong", (c_int64,), c_ptr)
PyUnicode_FromOrdinal = extern("PyUnicode_FromOrdinal", (c_int32,), c_ptr)
py_err_occurred = extern("py_err_occurred", (), c_int64)
PyTuple_Check = extern("PyTuple_Check", (c_ptr,), c_int32)
PyErr_GetRaisedException = extern("PyErr_GetRaisedException", (), c_ptr)
PyErr_SetRaisedException = extern("PyErr_SetRaisedException", (c_ptr,), c_void)


def _value_error(message) -> None:
    py_raise_owned(py_exc_new(2, message))  # PY_EXC_VALUEERROR


def _system_error(message) -> None:
    py_raise_owned(py_exc_new(64, message))  # PY_EXC_SYSTEMERROR


def _va_int(cursor) -> int:
    """A C int vararg: the low 32 bits of its slot, sign-extended."""
    v: int = va_arg_i64(cursor) & 0xFFFFFFFF
    if v >= 0x80000000:
        v = v - 0x100000000
    return v


def _is_separator(c: int) -> int:
    # space tab newline comma colon
    if c == 32 or c == 9 or c == 10 or c == 44 or c == 58:
        return 1
    return 0


def _count_items(p, terminator: int) -> int:
    """The items before ``terminator`` at this level (CPython's
    countformat): a bracketed group is one item, '#' and '&' finish the
    code before them, separators count nothing. -1 when a bracket is left
    open."""
    count: int = 0
    level: int = 0
    while True:
        c: int = load_i8(p, 0)
        if level == 0 and c == terminator:
            return count
        if c == 0:
            return -1
        if c == 40 or c == 91 or c == 123:  # ( [ {
            if level == 0:
                count += 1
            level += 1
        elif c == 41 or c == 93 or c == 125:  # ) ] }
            level -= 1
        elif c == 35 or c == 38 or _is_separator(c) != 0:  # # &
            pass
        elif level == 0:
            count += 1
        p = ptr_add(p, 1)


def _build_none() -> c_ptr:
    py_incref(global_load_ptr("py_None"))
    return global_load_ptr("py_None")


def _build_skip(p_ptr) -> None:
    while True:
        p = load_ptr(p_ptr, 0)
        if ptr_is_null(p):
            return
        c: int = load_i8(p, 0)
        if c == 0:
            return
        if _is_separator(c) != 0:
            store_ptr(p_ptr, 0, ptr_add(p, 1))
        else:
            return


def _build_ignore_rest(p_ptr, cursor, terminator: int) -> None:
    """Build and drop the items left before ``terminator`` once one failed,
    as CPython's do_ignore: "N" takes over its reference even then. The
    first error stays the pending one."""
    error = PyErr_GetRaisedException()
    while True:
        _build_skip(p_ptr)
        p = load_ptr(p_ptr, 0)
        if ptr_is_null(p):
            break
        c: int = load_i8(p, 0)
        if c == terminator and terminator != 0:
            store_ptr(p_ptr, 0, ptr_add(p, 1))
            break
        if c == 0:
            break
        item = _build_one(p_ptr, cursor)
        if not ptr_is_null(item):
            py_decref(item)
    PyErr_SetRaisedException(error)


def _build_many(p_ptr, cursor, terminator: int, force_tuple: int) -> c_ptr:
    """The items up to ``terminator`` (NUL for the whole format): a tuple,
    or with ``force_tuple`` 0 the one item alone and None for no item, as
    CPython's Py_BuildValue. The items are counted first, so a tuple holds
    any number of them."""
    count: int = _count_items(load_ptr(p_ptr, 0), terminator)
    if count < 0:
        _system_error(cstr("unmatched paren in format"))
        return null()
    if force_tuple == 0 and count == 0:
        return _build_none()
    if force_tuple == 0 and count == 1:
        return _build_one(p_ptr, cursor)
    out = py_tuple_new(count)
    if ptr_is_null(out):
        return null()
    i: int = 0
    while i < count:
        item = _build_one(p_ptr, cursor)
        if ptr_is_null(item):
            _build_ignore_rest(p_ptr, cursor, terminator)
            # Release what was built: the unfilled slots hold None.
            while i < count:
                py_tuple_set_item(out, i, global_load_ptr("py_None"))
                i += 1
            py_decref(out)
            return null()
        py_tuple_set_item(out, i, item)
        py_decref(item)  # the tuple took its own reference
        i += 1
    if terminator != 0:
        _build_skip(p_ptr)
        p = load_ptr(p_ptr, 0)
        if ptr_is_null(p) or load_i8(p, 0) != terminator:
            py_decref(out)
            _system_error(cstr("unmatched paren in format"))
            return null()
        store_ptr(p_ptr, 0, ptr_add(p, 1))
    return out


def _build_one(p_ptr, cursor) -> c_ptr:
    _build_skip(p_ptr)
    p = load_ptr(p_ptr, 0)
    if ptr_is_null(p):
        return null()
    code: int = load_i8(p, 0)
    if code == 0:
        return _build_none()
    store_ptr(p_ptr, 0, ptr_add(p, 1))
    if code == 40:  # '('
        return _build_many(p_ptr, cursor, 41, 1)  # ')'
    if code == 91:  # '['
        items = _build_many(p_ptr, cursor, 93, 1)  # ']'
        if ptr_is_null(items):
            return null()
        list_obj = PySequence_List(items)
        py_decref(items)
        return list_obj
    if code == 123:  # '{'
        dict_obj = PyDict_New()
        if ptr_is_null(dict_obj):
            return null()
        while True:
            _build_skip(p_ptr)
            p2 = load_ptr(p_ptr, 0)
            if ptr_is_null(p2):
                break
            c2: int = load_i8(p2, 0)
            if c2 == 125:  # '}'
                store_ptr(p_ptr, 0, ptr_add(p2, 1))
                return dict_obj
            if c2 == 0:
                py_decref(dict_obj)
                _system_error(cstr("unmatched paren in format"))
                return null()
            key = _build_one(p_ptr, cursor)
            if ptr_is_null(key):
                _build_ignore_rest(p_ptr, cursor, 125)
                py_decref(dict_obj)
                return null()
            _build_skip(p_ptr)  # the ':' between key and value too
            p4 = load_ptr(p_ptr, 0)
            if ptr_is_null(p4) or load_i8(p4, 0) == 125 or load_i8(p4, 0) == 0:
                # A key with no following value ('}' or NUL) is the error case.
                _system_error(cstr("Bad dict format"))
                _build_ignore_rest(p_ptr, cursor, 125)
                py_decref(key)
                py_decref(dict_obj)
                return null()
            value = _build_one(p_ptr, cursor)
            if ptr_is_null(value):
                _build_ignore_rest(p_ptr, cursor, 125)
                py_decref(key)
                py_decref(dict_obj)
                return null()
            rc = PyDict_SetItem(dict_obj, key, value)
            py_decref(key)
            py_decref(value)
            if rc != 0:
                _build_ignore_rest(p_ptr, cursor, 125)
                py_decref(dict_obj)
                return null()
        py_decref(dict_obj)
        return null()
    if code == 98 or code == 66 or code == 104 or code == 72 or code == 105:  # b B h H i
        return PyLong_FromLong(_va_int(cursor))
    if code == 73:  # 'I'
        return PyLong_FromUnsignedLong(va_arg_i64(cursor) & 0xFFFFFFFF)
    if code == 99:  # 'c': an int, as a bytes object of length 1
        buf = stack_alloc(8)
        store_i8(buf, 0, _va_int(cursor) & 255)
        return PyBytes_FromStringAndSize(buf, 1)
    if code == 67:  # 'C': an int, as a one-character str
        return PyUnicode_FromOrdinal(_va_int(cursor))
    if code == 112:  # 'p': an int, as a bool
        return PyBool_FromLong(_va_int(cursor))
    if code == 108:  # 'l'
        return PyLong_FromLong(va_arg_i64(cursor))
    if code == 76:  # 'L'
        return PyLong_FromLongLong(va_arg_i64(cursor))
    if code == 110:  # 'n'
        return PyLong_FromLongLong(va_arg_i64(cursor))
    if code == 107:  # 'k'
        return PyLong_FromUnsignedLong(va_arg_i64(cursor))
    if code == 75:  # 'K'
        return PyLong_FromUnsignedLongLong(va_arg_i64(cursor))
    if code == 102 or code == 100:  # f d
        return PyFloat_FromDouble(va_arg_f64(cursor))
    if code == 115 or code == 85:  # 's' 'U'
        value = va_arg_ptr(cursor)
        p = load_ptr(p_ptr, 0)
        if not ptr_is_null(p) and load_i8(p, 0) == 35:  # '#'
            store_ptr(p_ptr, 0, ptr_add(p, 1))
            length: int = va_arg_i64(cursor)
            if ptr_is_null(value):
                return _build_none()
            return PyUnicode_FromStringAndSize(value, length)
        if ptr_is_null(value):
            return _build_none()
        return PyUnicode_FromString(value)
    if code == 121:  # 'y'
        value = va_arg_ptr(cursor)
        p = load_ptr(p_ptr, 0)
        if not ptr_is_null(p) and load_i8(p, 0) == 35:  # '#'
            store_ptr(p_ptr, 0, ptr_add(p, 1))
            length = va_arg_i64(cursor)
            if ptr_is_null(value):
                return _build_none()
            return PyBytes_FromStringAndSize(value, length)
        if ptr_is_null(value):
            return _build_none()
        return PyBytes_FromStringAndSize(value, strlen(value))
    if code == 79 or code == 83 or code == 78 or code == 89:  # O S N Y
        p = load_ptr(p_ptr, 0)
        if code != 89 and not ptr_is_null(p) and load_i8(p, 0) == 38:  # O& S& N&
            store_ptr(p_ptr, 0, ptr_add(p, 1))
            converter = va_arg_ptr(cursor)
            return pcc_capi_type_to_value_new(call_ptr1(converter, va_arg_ptr(cursor)))
        obj = va_arg_ptr(cursor)
        if ptr_is_null(obj):
            # A failed call that built this item keeps its own error.
            if py_err_occurred() == 0:
                _system_error(cstr("NULL object passed to Py_BuildValue"))
            return null()
        if code == 78:  # 'N' steals the reference
            return pcc_capi_type_to_value_new(obj)
        kept = pcc_capi_type_to_value(obj)
        py_incref(kept)
        return kept
    if code == 117 or code == 122:  # u z (wchar-ish; treat as utf8)
        value = va_arg_ptr(cursor)
        p = load_ptr(p_ptr, 0)
        if not ptr_is_null(p) and load_i8(p, 0) == 35:  # u# z#
            store_ptr(p_ptr, 0, ptr_add(p, 1))
            length = va_arg_i64(cursor)
            if ptr_is_null(value):
                return _build_none()
            return PyUnicode_FromStringAndSize(value, length)
        if ptr_is_null(value):
            return _build_none()
        return PyUnicode_FromString(value)
    _system_error(cstr("bad format char passed to Py_BuildValue"))
    return null()


@c_abi_typed_export("Py_BuildValue", "ptr", ("ptr",))
@c_abi_variadic_export("Py_BuildValue")
def Py_BuildValue(format) -> c_ptr:
    if ptr_is_null(format):
        _value_error(cstr("NULL Py_BuildValue format"))
        return null()
    p_ptr = stack_alloc(8)
    store_ptr(p_ptr, 0, format)
    cursor = va_start()
    out = _build_many(p_ptr, cursor, 0, 0)
    va_end(cursor)
    # A single "O" is the value itself, which C code reads.
    return pcc_capi_class_to_type_new(out)


@c_abi_typed_export("pcc_capi_build_call_args", "ptr", ("ptr", "ptr"))
def pcc_capi_build_call_args(format, cursor) -> c_ptr:
    """The argument tuple of PyObject_CallFunction and PyObject_CallMethod,
    from the caller's va_start() cursor: the format's items, as CPython's
    _PyObject_CallFunctionVa passes them. One item that is a tuple is the
    argument tuple itself (CPython keeps this for compatibility): "(ii)"
    calls f(1, 2), and "O" with a tuple calls f(*tuple). No format, or an
    empty one, calls with no arguments."""
    if ptr_is_null(format):
        return py_tuple_new(0)
    p_ptr = stack_alloc(8)
    store_ptr(p_ptr, 0, format)
    if _count_items(format, 0) == 1:
        item = _build_one(p_ptr, cursor)
        if ptr_is_null(item):
            return null()
        if PyTuple_Check(item) != 0:
            return item
        out = py_tuple_new(1)
        if ptr_is_null(out):
            py_decref(item)
            return null()
        py_tuple_set_item(out, 0, item)
        py_decref(item)  # the tuple took its own reference
        return out
    return _build_many(p_ptr, cursor, 0, 1)
