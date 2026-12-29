"""pcc-Python owners for the no-libpython PyArg_* surface.

The variadic forms consume a va_list through the pcc.unsafe va_* intrinsics.
Every destination is a pointer, read with va_arg_ptr.

Owned surface (stable C ABI names):

  PyArg_Parse, PyArg_VaParse, PyArg_ParseTuple, PyArg_ParseTupleAndKeywords,
  PyArg_VaParseTupleAndKeywords, PyArg_UnpackTuple,
  PyArg_ValidateKeywordArguments, PyBuffer_FillInfo

Public object type tags come from the generated ``py_abi_constants`` module.
Private exception codes remain owned by the C-API argument contract:
  PY_EXC_VALUEERROR = 2, PY_EXC_TYPEERROR = 3, PY_EXC_OVERFLOWERROR = 15,
  PY_EXC_SYSTEMERROR = 64

One call shares a parse state, a block in the frame of its entry point:

    0  cleanups: (kind, address, converter) for each argument that owns
       something, in 24-byte entries, made on first use
    8  count of cleanups
   16  length of the format, which bounds that count
   24  where the failing argument sits in nested tuples: 32 int64 values,
       each one more than an index, ended by 0
  280  what is wrong with it, in 256 bytes; "" when an exception is set
"""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import PY_TYPE_BYTEARRAY, PY_TYPE_DICT, PY_TYPE_MEMORYVIEW, PY_TYPE_TUPLE

from pcc.extern import (
    c_abi_typed_export,
    c_abi_variadic_export,
    c_double,
    c_int32,
    c_int64,
    c_long,
    c_ptr,
    c_void,
    extern,
)
from pcc.unsafe import (
    call_i64_ptr2,
    cstr,
    f32_narrow,
    global_load_ptr,
    is_tagged_int,
    load_i32,
    load_i64,
    load_i8,
    load_ptr,
    memcpy,
    memset,
    null,
    ptr_add,
    ptr_eq,
    ptr_is_null,
    stack_alloc,
    store_f32,
    store_f64,
    store_i32,
    store_i64,
    store_i8,
    store_ptr,
    strlen,
    target_sys_platform,
    va_arg_ptr,
    va_cursor,
    va_end,
    va_start,
)

pcc_capi_class_to_type = extern("pcc_capi_class_to_type", (c_ptr,), c_ptr)
pcc_capi_type = extern("pcc_capi_type", (c_ptr,), c_ptr)
pcc_capi_typecheck = extern("pcc_capi_typecheck", (c_ptr, c_ptr), c_int64)
py_tuple_len = extern("py_tuple_len", (c_ptr,), c_int64)
py_tuple_get = extern("py_tuple_get", (c_ptr, c_int64), c_ptr)
py_dict_check = extern("py_dict_check", (c_ptr,), c_int64)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_decref = extern("py_decref", (c_ptr,), c_void)
# A str subclass instance holds its exact value in a payload slot:
# py_str_payload borrows it, NULL for anything but a str.
py_str_payload = extern("py_str_payload", (c_ptr,), c_ptr)
py_str_utf8 = extern("py_str_utf8", (c_ptr,), c_ptr)
py_str_byte_len = extern("py_str_byte_len", (c_ptr,), c_int64)
py_err_occurred = extern("py_err_occurred", (), c_int64)
# py_raise increfs; a caller that created the exception must release it.
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
PyBuffer_Release = extern("PyBuffer_Release", (c_ptr,), c_void)
PyByteArray_AsString = extern("PyByteArray_AsString", (c_ptr,), c_ptr)
PyByteArray_Check = extern("PyByteArray_Check", (c_ptr,), c_int32)
PyByteArray_Size = extern("PyByteArray_Size", (c_ptr,), c_int64)
PyBytes_AsString = extern("PyBytes_AsString", (c_ptr,), c_ptr)
PyBytes_Check = extern("PyBytes_Check", (c_ptr,), c_int32)
PyBytes_Size = extern("PyBytes_Size", (c_ptr,), c_int64)
PyComplex_ImagAsDouble = extern("PyComplex_ImagAsDouble", (c_ptr,), c_double)
PyComplex_RealAsDouble = extern("PyComplex_RealAsDouble", (c_ptr,), c_double)
PyDict_GetItemString = extern("PyDict_GetItemString", (c_ptr, c_ptr), c_ptr)
PyDict_Next = extern("PyDict_Next", (c_ptr, c_ptr, c_ptr, c_ptr), c_int32)
PyDict_Size = extern("PyDict_Size", (c_ptr,), c_int64)
PyErr_BadInternalCall = extern("PyErr_BadInternalCall", (), c_void)
PyErr_Clear = extern("PyErr_Clear", (), c_void)
PyErr_NoMemory = extern("PyErr_NoMemory", (), c_ptr)
PyErr_WarnEx = extern("PyErr_WarnEx", (c_ptr, c_ptr, c_int64), c_int32)
PyFloat_AsDouble = extern("PyFloat_AsDouble", (c_ptr,), c_double)
PyIndex_Check = extern("PyIndex_Check", (c_ptr,), c_int32)
PyLong_AsLong = extern("PyLong_AsLong", (c_ptr,), c_long)
PyLong_AsLongLongAndOverflow = extern("PyLong_AsLongLongAndOverflow", (c_ptr, c_ptr), c_int64)
PyLong_AsLongLong = extern("PyLong_AsLongLong", (c_ptr,), c_int64)
PyLong_AsSsize_t = extern("PyLong_AsSsize_t", (c_ptr,), c_int64)
PyLong_AsUnsignedLongLong = extern("PyLong_AsUnsignedLongLong", (c_ptr,), c_int64)
PyLong_AsUnsignedLongLongMask = extern("PyLong_AsUnsignedLongLongMask", (c_ptr,), c_int64)
PyMem_Free = extern("PyMem_Free", (c_ptr,), c_void)
PyMem_Malloc = extern("PyMem_Malloc", (c_int64,), c_ptr)
PyNumber_Index = extern("PyNumber_Index", (c_ptr,), c_ptr)
PyObject_GetBuffer = extern("PyObject_GetBuffer", (c_ptr, c_ptr, c_int32), c_int32)
PyObject_IsTrue = extern("PyObject_IsTrue", (c_ptr,), c_int32)
PySequence_Check = extern("PySequence_Check", (c_ptr,), c_int32)
PySequence_Size = extern("PySequence_Size", (c_ptr,), c_int64)
PySequence_Tuple = extern("PySequence_Tuple", (c_ptr,), c_ptr)
PyUnicode_AsEncodedString = extern("PyUnicode_AsEncodedString", (c_ptr, c_ptr, c_ptr), c_ptr)
PyUnicode_AsUTF8AndSize = extern("PyUnicode_AsUTF8AndSize", (c_ptr, c_ptr), c_ptr)
PyUnicode_GetLength = extern("PyUnicode_GetLength", (c_ptr,), c_int64)
PyUnicode_ReadChar = extern("PyUnicode_ReadChar", (c_ptr, c_int64), c_int64)


# --- Messages --------------------------------------------------------------


def _put(out, at: int, cap: int, text) -> int:
    """Append ``text`` to the C string of length ``at`` in ``out``."""
    index: int = 0
    while at + 1 < cap:
        c: int = load_i8(text, index)
        if c == 0:
            break
        store_i8(out, at, c)
        at += 1
        index += 1
    store_i8(out, at, 0)
    return at


def _put_int(out, at: int, cap: int, value: int) -> int:
    digits = stack_alloc(24)
    where: int = 23
    store_i8(digits, where, 0)
    rest: int = value
    if rest < 0:
        rest = 0 - rest
    while True:
        where -= 1
        store_i8(digits, where, 48 + rest % 10)
        rest = rest // 10
        if rest == 0:
            break
    if value < 0:
        where -= 1
        store_i8(digits, where, 45)  # '-'
    return _put(out, at, cap, ptr_add(digits, where))


def _raise(kind: int, message) -> None:
    py_raise_owned(py_exc_new(kind, message))


def _wrong(state, message) -> int:
    """Record what is wrong with the current argument. Always 0."""
    _put(ptr_add(state, 280), 0, 256, message)
    return 0


def _pending(state) -> int:
    """The current argument failed with an exception set. Always 0."""
    store_i8(state, 280, 0)
    return 0


def _type_name(arg) -> c_ptr:
    if ptr_eq(arg, global_load_ptr("py_None")):
        return cstr("None")
    kind = pcc_capi_type(arg)
    if ptr_is_null(kind):
        return cstr("object")
    return load_ptr(kind, 32)  # tp_name


def _must_be(state, expected, arg) -> int:
    out = ptr_add(state, 280)
    at: int = _put(out, 0, 256, cstr("must be "))
    at = _put(out, at, 256, expected)
    at = _put(out, at, 256, cstr(", not "))
    _put(out, at, 256, _type_name(arg))
    return 0


def _function_part(out, name) -> int:
    """Start a message with ``name()``, or "function" without a name."""
    if ptr_is_null(name):
        return _put(out, 0, 512, cstr("function"))
    at: int = _put(out, 0, 200, name)
    return _put(out, at, 512, cstr("()"))


def _raise_count(name, bound, limit: int, noun, given: int) -> None:
    """name() takes BOUND limit NOUN[s] (given given)"""
    out = stack_alloc(512)
    at: int = _function_part(out, name)
    at = _put(out, at, 512, cstr(" takes "))
    at = _put(out, at, 512, bound)
    at = _put_int(out, _put(out, at, 512, cstr(" ")), 512, limit)
    at = _put(out, _put(out, at, 512, cstr(" ")), 512, noun)
    if limit != 1:
        at = _put(out, at, 512, cstr("s"))
    at = _put_int(out, _put(out, at, 512, cstr(" (")), 512, given)
    _put(out, at, 512, cstr(" given)"))
    _raise(3, out)


def _raise_argument(state, position: int, name, message) -> None:
    """Report the argument the parse state describes; ``position`` is its
    1-based place, 0 for the only object of PyArg_Parse."""
    if py_err_occurred() != 0:
        return
    problem = ptr_add(state, 280)
    kind: int = 3
    if load_i8(problem, 0) == 40:  # '(': the format itself is wrong
        kind = 64
    if not ptr_is_null(message):
        _raise(kind, message)
        return
    out = stack_alloc(512)
    at: int = 0
    if not ptr_is_null(name):
        at = _put(out, _put(out, 0, 200, name), 512, cstr("() "))
    at = _put(out, at, 512, cstr("argument"))
    if position != 0:
        at = _put_int(out, _put(out, at, 512, cstr(" ")), 512, position)
        level: int = 0
        while level < 32 and at < 220:
            index: int = load_i64(state, 24 + level * 8)
            if index <= 0:
                break
            at = _put_int(out, _put(out, at, 512, cstr(", item ")), 512, index - 1)
            level += 1
    _put(out, _put(out, at, 512, cstr(" ")), 512, problem)
    _raise(kind, out)


# --- Cleanups --------------------------------------------------------------
# What a call allocated for its arguments is released when a later argument
# fails: 1 memory whose address ``address`` holds, 2 the Py_buffer at
# ``address``, 3 an object ``converter`` built there.


def _clean_later(state, kind: int, address, converter) -> int:
    entries = load_ptr(state, 0)
    if ptr_is_null(entries):
        entries = PyMem_Malloc((load_i64(state, 16) + 1) * 24)
        if ptr_is_null(entries):
            PyErr_NoMemory()
            return 0
        store_ptr(state, 0, entries)
    count: int = load_i64(state, 8)
    store_i64(entries, count * 24, kind)
    store_ptr(entries, count * 24 + 8, address)
    store_ptr(entries, count * 24 + 16, converter)
    store_i64(state, 8, count + 1)
    return 1


def _finish(state, ok: int) -> int:
    entries = load_ptr(state, 0)
    if ptr_is_null(entries):
        return ok
    index: int = 0
    while ok == 0 and index < load_i64(state, 8):
        kind: int = load_i64(entries, index * 24)
        address = load_ptr(entries, index * 24 + 8)
        if kind == 1:
            PyMem_Free(load_ptr(address, 0))
            store_ptr(address, 0, null())
        elif kind == 2:
            PyBuffer_Release(address)
        else:
            call_i64_ptr2(load_ptr(entries, index * 24 + 16), null(), address)
        index += 1
    PyMem_Free(entries)
    return ok


# --- One argument ----------------------------------------------------------


def _peek(p_format) -> int:
    return load_i8(load_ptr(p_format, 0), 0)


def _advance(p_format) -> None:
    store_ptr(p_format, 0, ptr_add(load_ptr(p_format, 0), 1))


def _take(p_format, c: int) -> int:
    """Step over ``c`` when it comes next."""
    if _peek(p_format) != c:
        return 0
    _advance(p_format)
    return 1


def _is_letter(c: int) -> int:
    if (c >= 97 and c <= 122) or (c >= 65 and c <= 90):
        return 1
    return 0


def _at_end(c: int) -> int:
    if c == 0 or c == 58 or c == 59:  # ':' ';'
        return 1
    return 0


def _out_of_range(kind, bound) -> int:
    out = stack_alloc(128)
    at: int = _put(out, 0, 128, kind)
    at = _put(out, at, 128, cstr(" integer is "))
    _put(out, at, 128, bound)
    _raise(15, out)
    return 0


def _masked(arg, code: int, out, state) -> int:
    """B H I k K keep the low bits of any int, with a warning when more than
    the sign is lost."""
    bits: int = 64
    if code == 66:
        bits = 8
    elif code == 72:
        bits = 16
    elif code == 73 or (code == 107 and load_i8(target_sys_platform(), 0) == 119):
        bits = 32  # an unsigned long, too, on Windows
    overflow = stack_alloc(4)
    store_i32(overflow, 0, 0)
    value: int = PyLong_AsLongLongAndOverflow(arg, overflow)
    if value == -1 and py_err_occurred() != 0:
        return _pending(state)
    side: int = load_i32(overflow, 0)
    lost: int = 0
    if side < 0 or (side > 0 and bits < 64):
        lost = 1
    elif side > 0:
        PyLong_AsUnsignedLongLong(arg)
        if py_err_occurred() != 0:
            PyErr_Clear()
            lost = 1
    elif bits < 64 and (value >= (1 << bits) or value < 0 - (1 << (bits - 1))):
        lost = 1
    if side != 0:
        value = PyLong_AsUnsignedLongLongMask(arg)
    if lost != 0:
        if PyErr_WarnEx(global_load_ptr("PyExc_DeprecationWarning"), cstr("integer value out of range"), 1) != 0:
            return _pending(state)
    index: int = 0
    while index < bits:
        store_i8(out, index >> 3, (value >> index) & 255)
        index += 8
    return 1


def _convert_int(arg, code: int, out, state) -> int:
    """b h i l L n, each with a range check, and B H I k K"""
    if (code == 107 or code == 75) and PyIndex_Check(arg) == 0:  # k K
        return _must_be(state, cstr("int"), arg)
    if code == 66 or code == 72 or code == 73 or code == 107 or code == 75:
        return _masked(arg, code, out, state)
    value: int = 0
    if code == 110:  # 'n'
        number = PyNumber_Index(arg)
        if ptr_is_null(number):
            return _pending(state)
        value = PyLong_AsSsize_t(number)
        py_decref(number)
    elif code == 76:  # 'L'
        value = PyLong_AsLongLong(arg)
    else:
        value = PyLong_AsLong(arg)
    if value == -1 and py_err_occurred() != 0:
        return _pending(state)
    if code == 98:
        if value < 0:
            _out_of_range(cstr("unsigned byte"), cstr("less than minimum"))
            return _pending(state)
        if value > 255:
            _out_of_range(cstr("unsigned byte"), cstr("greater than maximum"))
            return _pending(state)
    elif code == 104:
        if value < -32768:
            _out_of_range(cstr("signed short"), cstr("less than minimum"))
            return _pending(state)
        if value > 32767:
            _out_of_range(cstr("signed short"), cstr("greater than maximum"))
            return _pending(state)
    elif code == 105:
        if value < -2147483648:
            _out_of_range(cstr("signed"), cstr("less than minimum"))
            return _pending(state)
        if value > 2147483647:
            _out_of_range(cstr("signed"), cstr("greater than maximum"))
            return _pending(state)
    if code == 98:
        store_i8(out, 0, value & 255)
    elif code == 104:
        store_i8(out, 0, value & 255)  # little-endian
        store_i8(out, 1, (value >> 8) & 255)
    elif code == 105 or (code == 108 and load_i8(target_sys_platform(), 0) == 119):
        store_i32(out, 0, value)
    else:
        store_i64(out, 0, value)
    return 1


def _convert_float(arg, code: int, out, state) -> int:
    """f d D"""
    if code == 68:
        real: float = PyComplex_RealAsDouble(arg)
        if py_err_occurred() != 0:
            return _pending(state)
        imag: float = PyComplex_ImagAsDouble(arg)
        if py_err_occurred() != 0:
            return _pending(state)
        store_f64(out, 0, real)
        store_f64(out, 8, imag)
        return 1
    value: float = PyFloat_AsDouble(arg)
    if py_err_occurred() != 0:
        return _pending(state)
    if code == 102:
        store_f32(out, f32_narrow(value))
    else:
        store_f64(out, 0, value)
    return 1


def _length_problem(state, expected, arg_name, length: int) -> int:
    out = ptr_add(state, 280)
    at: int = _put(out, 0, 256, expected)
    at = _put(out, at, 256, arg_name)
    _put_int(out, at, 256, length)
    return 0


def _convert_char(arg, code: int, out, state) -> int:
    """c: a bytes object of length 1; C: a str of length 1"""
    if code == 67:
        text = py_str_payload(arg)
        if ptr_is_null(text):
            return _must_be(state, cstr("a unicode character"), arg)
        length: int = PyUnicode_GetLength(text)
        if length != 1:
            return _length_problem(
                state, cstr("must be a unicode character, not "), cstr("a string of length "), length)
        store_i32(out, 0, PyUnicode_ReadChar(text, 0))
        return 1
    data = null()
    count: int = 0
    if PyBytes_Check(arg) != 0:
        data = PyBytes_AsString(arg)
        count = PyBytes_Size(arg)
        if count != 1:
            return _length_problem(
                state, cstr("must be a byte string of length 1, not "), cstr("a bytes object of length "), count)
    elif PyByteArray_Check(arg) != 0:
        data = PyByteArray_AsString(arg)
        count = PyByteArray_Size(arg)
        if count != 1:
            return _length_problem(
                state, cstr("must be a byte string of length 1, not "), cstr("a bytearray object of length "), count)
    else:
        return _must_be(state, cstr("a byte string of length 1"), arg)
    store_i8(out, 0, load_i8(data, 0))
    return 1


def _releases_buffers(arg) -> int:
    """1 when the storage ``arg`` exports may move after the view's release."""
    if is_tagged_int(arg):
        return 0
    if PyBytes_Check(arg) != 0:
        return 0
    if load_i32(arg, 8) == PY_TYPE_BYTEARRAY or load_i32(arg, 8) == PY_TYPE_MEMORYVIEW:
        return 1
    kind = pcc_capi_type(arg)
    if ptr_is_null(kind):
        return 0
    procs = load_ptr(kind, 168)  # tp_as_buffer
    if ptr_is_null(procs):
        return 0
    if ptr_is_null(load_ptr(procs, 8)):  # bf_releasebuffer
        return 0
    return 1


def _borrow_bytes(arg, data, length, state) -> int:
    """The storage of a read-only bytes-like object, without keeping a view."""
    if _releases_buffers(arg) != 0:
        return _must_be(state, cstr("read-only bytes-like object"), arg)
    if PyBytes_Check(arg) != 0:
        store_ptr(data, 0, PyBytes_AsString(arg))
        store_i64(length, 0, PyBytes_Size(arg))
        return 1
    view = stack_alloc(80)
    if PyObject_GetBuffer(arg, view, 0) != 0:
        return _pending(state)
    store_ptr(data, 0, load_ptr(view, 0))
    store_i64(length, 0, load_i64(view, 16))
    PyBuffer_Release(view)
    return 1


def _has_null(data, length: int) -> int:
    if strlen(data) != length:
        return 1
    return 0


@c_abi_typed_export("PyBuffer_FillInfo", "i32", ("ptr", "ptr", "ptr", "i64", "i32", "i32"))
def PyBuffer_FillInfo(view, obj, data, length: int, readonly: int, flags: int) -> int:
    """Describe ``length`` bytes at ``data`` as a view that ``obj`` exports."""
    if ptr_is_null(view):
        _raise(64, cstr("PyBuffer_FillInfo: view==NULL argument is obsolete"))
        return -1
    if (flags & 1) != 0 and readonly == 1:  # PyBUF_WRITABLE
        _raise(62, cstr("Object is not writable."))
        return -1
    memset(view, 0, 80)
    if not ptr_is_null(obj):
        py_incref(obj)
    store_ptr(view, 0, data)
    store_ptr(view, 8, obj)
    store_i64(view, 16, length)
    store_i64(view, 24, 1)  # itemsize
    store_i32(view, 32, readonly)
    store_i32(view, 36, 1)  # ndim
    if (flags & 4) != 0:  # PyBUF_FORMAT
        store_ptr(view, 40, cstr("B"))
    if (flags & 8) != 0:  # PyBUF_ND
        store_ptr(view, 48, ptr_add(view, 16))
    if (flags & 24) == 24:  # PyBUF_STRIDES
        store_ptr(view, 56, ptr_add(view, 24))
    return 0


def _convert_view(arg, code: int, out, state) -> int:
    """s* z* y* w*: a Py_buffer the caller releases"""
    if code == 122 and ptr_eq(arg, global_load_ptr("py_None")):  # 'z'
        PyBuffer_FillInfo(out, null(), null(), 0, 1, 0)
        return 1
    if code == 115 or code == 122:
        text = py_str_payload(arg)
        if not ptr_is_null(text):
            size = stack_alloc(8)
            data = PyUnicode_AsUTF8AndSize(text, size)
            if ptr_is_null(data):
                return _pending(state)
            if PyBuffer_FillInfo(out, arg, data, load_i64(size, 0), 1, 0) != 0:
                return _pending(state)
            return _clean_later(state, 2, out, null())
    if code == 119:  # 'w'
        if PyObject_GetBuffer(arg, out, 1) != 0:  # PyBUF_WRITABLE
            PyErr_Clear()
            return _must_be(state, cstr("read-write bytes-like object"), arg)
    elif PyObject_GetBuffer(arg, out, 0) != 0:
        return _pending(state)
    return _clean_later(state, 2, out, null())


def _convert_text(arg, code: int, p_format, cursor, state) -> int:
    """s z y w, each alone, with '#' for a length or with '*' for a view"""
    out = va_arg_ptr(cursor)
    if _take(p_format, 42) != 0:  # '*'
        return _convert_view(arg, code, out, state)
    if code == 119:  # 'w' has only the view form
        return _wrong(state, cstr("(invalid use of 'w' format character)"))
    length_out = null()
    if _take(p_format, 35) != 0:  # '#'
        length_out = va_arg_ptr(cursor)
    if code == 122 and ptr_eq(arg, global_load_ptr("py_None")):
        store_ptr(out, 0, null())
        if not ptr_is_null(length_out):
            store_i64(length_out, 0, 0)
        return 1
    data = stack_alloc(8)
    length = stack_alloc(8)
    if code != 121:
        text = py_str_payload(arg)
        if not ptr_is_null(text):
            encoded = PyUnicode_AsUTF8AndSize(text, length)
            if ptr_is_null(encoded):
                return _pending(state)
            store_ptr(data, 0, encoded)
        elif ptr_is_null(length_out):
            if code == 122:
                return _must_be(state, cstr("str or None"), arg)
            return _must_be(state, cstr("str"), arg)
        elif _borrow_bytes(arg, data, length, state) == 0:
            return 0
    elif _borrow_bytes(arg, data, length, state) == 0:
        return 0
    if not ptr_is_null(length_out):
        store_i64(length_out, 0, load_i64(length, 0))
    elif _has_null(load_ptr(data, 0), load_i64(length, 0)) != 0:
        if code == 121:
            _raise(2, cstr("embedded null byte"))
        else:
            _raise(2, cstr("embedded null character"))
        return _pending(state)
    store_ptr(out, 0, load_ptr(data, 0))
    return 1


def _store_encoded(arg, source, count: int, out, length_out, state) -> int:
    """Copy ``count`` encoded bytes to the caller's buffer, or to a new one
    the caller frees with PyMem_Free when it passed NULL."""
    buffer = load_ptr(out, 0)
    if ptr_is_null(length_out) and _has_null(source, count) != 0:
        return _must_be(state, cstr("encoded string without null bytes"), arg)
    if ptr_is_null(length_out) or ptr_is_null(buffer):
        buffer = PyMem_Malloc(count + 1)
        if ptr_is_null(buffer):
            PyErr_NoMemory()
            return _pending(state)
        store_ptr(out, 0, buffer)
        if _clean_later(state, 1, out, null()) == 0:
            return _pending(state)
    elif count + 1 > load_i64(length_out, 0):
        detail = stack_alloc(128)
        at: int = _put(detail, 0, 128, cstr("encoded string too long ("))
        at = _put_int(detail, at, 128, count)
        at = _put(detail, at, 128, cstr(", maximum length "))
        at = _put_int(detail, at, 128, load_i64(length_out, 0) - 1)
        _put(detail, at, 128, cstr(")"))
        _raise(2, detail)
        return _pending(state)
    memcpy(buffer, source, count)
    store_i8(buffer, count, 0)
    if not ptr_is_null(length_out):
        store_i64(length_out, 0, count)
    return 1


def _convert_encoded(arg, p_format, cursor, state) -> int:
    """es et es# et#: a str in a given encoding; et takes bytes as they are"""
    encoding = va_arg_ptr(cursor)
    if ptr_is_null(encoding):
        encoding = cstr("utf-8")
    keeps_bytes: int = _take(p_format, 116)  # 't'
    if keeps_bytes == 0 and _take(p_format, 115) == 0:
        return _wrong(state, cstr("(unknown parser marker combination)"))
    out = va_arg_ptr(cursor)
    length_out = null()
    if _take(p_format, 35) != 0:
        length_out = va_arg_ptr(cursor)
    if ptr_is_null(out):
        return _wrong(state, cstr("(buffer is NULL)"))
    if keeps_bytes != 0 and PyBytes_Check(arg) != 0:
        return _store_encoded(arg, PyBytes_AsString(arg), PyBytes_Size(arg), out, length_out, state)
    if keeps_bytes != 0 and PyByteArray_Check(arg) != 0:
        return _store_encoded(arg, PyByteArray_AsString(arg), PyByteArray_Size(arg), out, length_out, state)
    if ptr_is_null(py_str_payload(arg)):
        if keeps_bytes != 0:
            return _must_be(state, cstr("str, bytes or bytearray"), arg)
        return _must_be(state, cstr("str"), arg)
    encoded = PyUnicode_AsEncodedString(arg, encoding, null())
    if ptr_is_null(encoded):
        return _pending(state)
    stored: int = _store_encoded(arg, PyBytes_AsString(encoded), PyBytes_Size(encoded), out, length_out, state)
    py_decref(encoded)
    return stored


def _convert_object(arg, p_format, cursor, state) -> int:
    """O O! O&"""
    if _take(p_format, 33) != 0:  # '!'
        expected = va_arg_ptr(cursor)
        out = va_arg_ptr(cursor)
        if pcc_capi_typecheck(arg, expected) == 0:
            return _must_be(state, load_ptr(expected, 32), arg)  # tp_name
        store_ptr(out, 0, arg)
        return 1
    if _take(p_format, 38) != 0:  # '&'
        converter = va_arg_ptr(cursor)
        address = va_arg_ptr(cursor)
        result: int = call_i64_ptr2(converter, arg, address) & 0xFFFFFFFF
        if result == 0:
            return _wrong(state, cstr("(unspecified)"))
        if result == 0x20000 and _clean_later(state, 3, address, converter) == 0:  # Py_CLEANUP_SUPPORTED
            return _pending(state)
        return 1
    store_ptr(va_arg_ptr(cursor), 0, arg)
    return 1


def _convert_simple(arg, p_format, cursor, state) -> int:
    """Convert ``arg`` as the format unit at ``p_format`` says: 1, or 0 with
    the reason in the parse state."""
    code: int = _peek(p_format)
    _advance(p_format)
    if code == 79:  # 'O'
        return _convert_object(arg, p_format, cursor, state)
    if (
        code == 98 or code == 66 or code == 104 or code == 72 or code == 105 or code == 73
        or code == 108 or code == 107 or code == 76 or code == 75 or code == 110
    ):  # b B h H i I l k L K n
        return _convert_int(arg, code, va_arg_ptr(cursor), state)
    if code == 115 or code == 122 or code == 121 or code == 119:  # s z y w
        return _convert_text(arg, code, p_format, cursor, state)
    if code == 102 or code == 100 or code == 68:  # f d D
        return _convert_float(arg, code, va_arg_ptr(cursor), state)
    if code == 99 or code == 67:  # c C
        return _convert_char(arg, code, va_arg_ptr(cursor), state)
    if code == 101:  # 'e'
        return _convert_encoded(arg, p_format, cursor, state)
    if code == 112:  # 'p'
        out = va_arg_ptr(cursor)
        truth: int = PyObject_IsTrue(arg)
        if truth < 0:
            return _pending(state)
        store_i32(out, 0, truth)
        return 1
    if code == 85 or code == 83 or code == 89:  # U S Y
        out = va_arg_ptr(cursor)
        if code == 85 and ptr_is_null(py_str_payload(arg)):
            return _must_be(state, cstr("str"), arg)
        if code == 83 and PyBytes_Check(arg) == 0:
            return _must_be(state, cstr("bytes"), arg)
        if code == 89 and PyByteArray_Check(arg) == 0:
            return _must_be(state, cstr("bytearray"), arg)
        store_ptr(out, 0, arg)
        return 1
    return _wrong(state, cstr("(impossible<bad format char>)"))


def _tuple_units(format) -> int:
    """How many arguments the format after '(' names, as -1 - count when one
    of them borrows storage from its argument."""
    count: int = 0
    level: int = 0
    borrows: int = 0
    while True:
        c: int = load_i8(format, 0)
        format = ptr_add(format, 1)
        if c == 40:
            if level == 0:
                count += 1
            level += 1
        elif c == 41:
            if level == 0:
                break
            level -= 1
        elif _at_end(c) != 0:
            break
        elif level == 0 and _is_letter(c) != 0:
            count += 1
            after: int = load_i8(format, 0)
            if (c == 121 or c == 115 or c == 122) and after != 42:  # y s z
                borrows = 1
            elif c == 83 or c == 89 or c == 85:  # S Y U
                borrows = 1
            elif c == 79 and after != 38:  # O without '&'
                borrows = 1
            if c == 101 and after != 0:  # es, et are one unit
                format = ptr_add(format, 1)
    if borrows != 0:
        return -1 - count
    return count


def _tuple_size_problem(state, kind, count: int, arg, length: int) -> int:
    out = ptr_add(state, 280)
    at: int = _put(out, 0, 256, cstr("must be "))
    if length < 0:
        at = _put_int(out, at, 256, count)
        at = _put(out, at, 256, cstr("-item tuple, not "))
        _put(out, at, 256, _type_name(arg))
        return 0
    at = _put(out, at, 256, kind)
    at = _put_int(out, _put(out, at, 256, cstr(" of length ")), 256, count)
    _put_int(out, _put(out, at, 256, cstr(", not ")), 256, length)
    return 0


def _convert_tuple(arg, p_format, cursor, state, level: int) -> int:
    """The units between '(' and ')', from the items of a tuple. Another
    sequence does too; when a unit borrows from an item, with a warning."""
    count: int = _tuple_units(load_ptr(p_format, 0))
    kind = cstr("sequence")
    if count < 0:
        count = -1 - count
        kind = cstr("tuple")
    items = arg
    made: int = 0
    if is_tagged_int(arg) or load_i32(arg, 8) != PY_TYPE_TUPLE:
        if (
            PySequence_Check(arg) == 0
            or not ptr_is_null(py_str_payload(arg))
            or PyBytes_Check(arg) != 0
            or PyByteArray_Check(arg) != 0
        ):
            return _tuple_size_problem(state, kind, count, arg, -1)
        if load_i8(kind, 0) == 116:  # "tuple"
            warning = stack_alloc(256)
            at: int = _put(warning, 0, 256, cstr("argument must be "))
            at = _put_int(warning, at, 256, count)
            at = _put(warning, at, 256, cstr("-item tuple, not "))
            _put(warning, at, 256, _type_name(arg))
            if PyErr_WarnEx(global_load_ptr("PyExc_DeprecationWarning"), warning, 0) != 0:
                return _pending(state)
        length: int = PySequence_Size(arg)
        if length != count:
            if length < 0:
                PyErr_Clear()
            return _tuple_size_problem(state, kind, count, arg, length)
        items = PySequence_Tuple(arg)
        if ptr_is_null(items):
            return _pending(state)
        made = 1
    held: int = py_tuple_len(items)
    ok: int = 1
    if held != count:
        ok = _tuple_size_problem(state, cstr("tuple"), count, arg, held)
    index: int = 0
    while ok != 0 and index < count:
        ok = _convert_item(items, index, p_format, cursor, state, level + 1)
        if ok == 0 and level < 31:
            store_i64(state, 24 + level * 8, index + 1)
        index += 1
    if made != 0:
        py_decref(items)
    return ok


def _convert(arg, p_format, cursor, state, level: int) -> int:
    if level < 32:
        store_i64(state, 24 + level * 8, 0)
    if _take(p_format, 40) != 0:  # '('
        if _convert_tuple(arg, p_format, cursor, state, level) == 0:
            return 0
        _advance(p_format)  # ')'
        return 1
    return _convert_simple(arg, p_format, cursor, state)


def _convert_item(items, index: int, p_format, cursor, state, level: int) -> int:
    """Convert one item. The caller borrows what it reads from the tuple."""
    item = py_tuple_get(items, index)
    converted: int = _convert(pcc_capi_class_to_type(item), p_format, cursor, state, level)
    if not is_tagged_int(item):
        py_decref(item)
    return converted


def _skip(p_format, cursor) -> int:
    """Step over the unit at ``p_format`` and its destinations; 0 when it is
    not a unit."""
    c: int = _peek(p_format)
    _advance(p_format)
    if c == 40:  # '('
        while True:
            c = _peek(p_format)
            if c == 41:
                _advance(p_format)
                return 1
            if _at_end(c) != 0 or _skip(p_format, cursor) == 0:
                return 0
    if (
        c == 98 or c == 66 or c == 104 or c == 72 or c == 105 or c == 73 or c == 108 or c == 107
        or c == 76 or c == 75 or c == 110 or c == 102 or c == 100 or c == 68 or c == 99 or c == 67
        or c == 112 or c == 83 or c == 89 or c == 85
    ):  # b B h H i I l k L K n f d D c C p S Y U
        va_arg_ptr(cursor)
        return 1
    if c == 79:  # 'O'
        va_arg_ptr(cursor)
        if _take(p_format, 33) != 0 or _take(p_format, 38) != 0:  # '!' '&'
            va_arg_ptr(cursor)
        return 1
    if c == 101:  # 'e'
        va_arg_ptr(cursor)
        c = _peek(p_format)
        if c != 115 and c != 116:
            return 0
        _advance(p_format)
    if c == 115 or c == 116 or c == 122 or c == 121 or c == 119:  # s t z y w
        va_arg_ptr(cursor)
        if _take(p_format, 35) != 0:  # '#'
            va_arg_ptr(cursor)
        else:
            _take(p_format, 42)  # '*'
        return 1
    return 0


# --- Whole calls -----------------------------------------------------------


def _after(format, mark: int) -> c_ptr:
    """The text after ``mark`` in ``format``, or NULL without one."""
    index: int = 0
    while True:
        c: int = load_i8(format, index)
        if c == 0:
            return null()
        if c == mark:
            return ptr_add(format, index + 1)
        index += 1


def _parse_positional(args, single: int, format, cursor, state) -> int:
    """PyArg_ParseTuple, or PyArg_Parse of the one object ``args``."""
    least: int = -1
    most: int = 0
    level: int = 0
    index: int = 0
    while True:
        c: int = load_i8(format, index)
        if _at_end(c) != 0:
            break
        if c == 40:
            if level == 0:
                most += 1
            level += 1
        elif c == 41:
            if level == 0:
                _raise(64, cstr("excess ')' in getargs format"))
                return 0
            level -= 1
        elif c == 124:  # '|'
            if level == 0:
                least = most
        elif level == 0 and _is_letter(c) != 0 and c != 101:  # es, et count once
            most += 1
        index += 1
    if level != 0:
        _raise(64, cstr("missing ')' in getargs format"))
        return 0
    if least < 0:
        least = most
    name = null()
    message = null()
    if load_i8(format, index) == 58:
        name = ptr_add(format, index + 1)
    elif load_i8(format, index) == 59:
        message = ptr_add(format, index + 1)
    p_format = stack_alloc(8)
    store_ptr(p_format, 0, format)
    if single != 0:
        if most == 0 and ptr_is_null(args):
            return 1
        if most != 1 or least != 1 or ptr_is_null(args):
            _raise(64, cstr("old style getargs format uses new features"))
            return 0
        if _convert(pcc_capi_class_to_type(args), p_format, cursor, state, 0) == 0:
            _raise_argument(state, 0, name, message)
            return 0
        return 1
    given: int = py_tuple_len(args)
    if given < least or given > most:
        if not ptr_is_null(message):
            _raise(3, message)
        elif least == most:
            _raise_count(name, cstr("exactly"), most, cstr("argument"), given)
        elif given < least:
            _raise_count(name, cstr("at least"), least, cstr("argument"), given)
        else:
            _raise_count(name, cstr("at most"), most, cstr("argument"), given)
        return 0
    position: int = 0
    while position < given:
        _take(p_format, 124)
        if _convert_item(args, position, p_format, cursor, state, 0) == 0:
            _raise_argument(state, position + 1, name, message)
            return 0
        position += 1
    rest: int = _peek(p_format)
    if _at_end(rest) == 0 and _is_letter(rest) == 0 and rest != 40 and rest != 124:
        _raise_format(cstr("bad format string: "), format, cstr(""))
        return 0
    return 1


def _raise_format(before, text, after) -> None:
    out = stack_alloc(512)
    at: int = _put(out, 0, 512, before)
    at = _put(out, at, 400, text)
    _put(out, at, 512, after)
    _raise(64, out)


def _keyword_problem(name, before, keyword, after, position: int, last) -> None:
    """name() BEFORE keyword AFTER position LAST"""
    out = stack_alloc(512)
    at: int = _function_part(out, name)
    at = _put(out, _put(out, at, 512, before), 400, keyword)
    at = _put(out, at, 512, after)
    if position > 0:
        at = _put_int(out, at, 512, position)
    _put(out, at, 512, last)
    _raise(3, out)


def _same_text(left, right) -> int:
    index: int = 0
    while True:
        c: int = load_i8(left, index)
        if c != load_i8(right, index):
            return 0
        if c == 0:
            return 1
        index += 1


def _check_keywords(kwargs, names, positional: int, total: int, given: int, name) -> int:
    """After the parse left keyword arguments unused: say which one is wrong."""
    index: int = positional
    while index < given:
        keyword = load_ptr(names, index * 8)
        if not ptr_is_null(PyDict_GetItemString(kwargs, keyword)):
            out = stack_alloc(512)
            at: int = _put(out, 0, 512, cstr("argument for "))
            if ptr_is_null(name):
                at = _put(out, at, 512, cstr("function"))
            else:
                at = _put(out, _put(out, at, 300, name), 512, cstr("()"))
            at = _put(out, at, 512, cstr(" given by name ('"))
            at = _put(out, _put(out, at, 400, keyword), 512, cstr("') and position ("))
            at = _put_int(out, at, 512, index + 1)
            _put(out, at, 512, cstr(")"))
            _raise(3, out)
            return 0
        index += 1
    cursor = stack_alloc(8)
    key = stack_alloc(8)
    store_i64(cursor, 0, 0)
    while PyDict_Next(kwargs, cursor, key, null()) != 0:
        text = py_str_payload(load_ptr(key, 0))
        if ptr_is_null(text):
            _raise(3, cstr("keywords must be strings"))
            return 0
        known: int = 0
        index = positional
        while index < total and known == 0:
            known = _same_text(py_str_utf8(text), load_ptr(names, index * 8))
            index += 1
        if known == 0:
            out = stack_alloc(512)
            if ptr_is_null(name):
                at = _put(out, 0, 512, cstr("this function"))
            else:
                at = _function_part(out, name)
            at = _put(out, at, 512, cstr(" got an unexpected keyword argument '"))
            at = _put(out, at, 400, py_str_utf8(text))
            _put(out, at, 512, cstr("'"))
            _raise(3, out)
            return 0
    return 1


def _parse_keywords(args, kwargs, format, names, cursor, state) -> int:
    name = _after(format, 58)
    message = null()
    if ptr_is_null(name):
        message = _after(format, 59)
    # Leading empty names are positional-only parameters.
    positional: int = 0
    while not ptr_is_null(load_ptr(names, positional * 8)) and load_i8(load_ptr(names, positional * 8), 0) == 0:
        positional += 1
    total: int = positional
    while not ptr_is_null(load_ptr(names, total * 8)):
        if load_i8(load_ptr(names, total * 8), 0) == 0:
            _raise(64, cstr("Empty keyword parameter name"))
            return 0
        total += 1
    given: int = py_tuple_len(args)
    unused: int = 0
    if not ptr_is_null(kwargs):
        unused = PyDict_Size(kwargs)
    if given + unused > total:
        # Without positional arguments the count is one of keywords.
        if given == 0:
            _raise_count(name, cstr("at most"), total, cstr("keyword argument"), unused)
        else:
            _raise_count(name, cstr("at most"), total, cstr("argument"), given + unused)
        return 0
    p_format = stack_alloc(8)
    store_ptr(p_format, 0, format)
    optional_from: int = 2147483647
    keyword_from: int = 2147483647
    missing: int = 0
    index: int = 0
    while index < total:
        if _take(p_format, 124) != 0:  # '|'
            if optional_from != 2147483647:
                _raise(64, cstr("Invalid format string (| specified twice)"))
                return 0
            if keyword_from != 2147483647:
                _raise(64, cstr("Invalid format string ($ before |)"))
                return 0
            optional_from = index
        if _take(p_format, 36) != 0:  # '$'
            if keyword_from != 2147483647:
                _raise(64, cstr("Invalid format string ($ specified twice)"))
                return 0
            keyword_from = index
            if keyword_from < positional:
                _raise(64, cstr("Empty parameter name after $"))
                return 0
            if missing == 0 and keyword_from < given:
                if optional_from != 2147483647:
                    _raise_count(name, cstr("at most"), keyword_from, cstr("positional argument"), given)
                else:
                    _raise_count(name, cstr("exactly"), keyword_from, cstr("positional argument"), given)
                return 0
        if _at_end(_peek(p_format)) != 0:
            out = stack_alloc(160)
            at: int = _put(out, 0, 160, cstr("More keyword list entries ("))
            at = _put_int(out, at, 160, total)
            at = _put_int(out, _put(out, at, 160, cstr(") than format specifiers (")), 160, index)
            _put(out, at, 160, cstr(")"))
            _raise(64, out)
            return 0
        if missing == 0:
            converted: int = -1
            if index < given:
                converted = _convert_item(args, index, p_format, cursor, state, 0)
            elif unused > 0 and index >= positional:
                value = PyDict_GetItemString(kwargs, load_ptr(names, index * 8))
                if not ptr_is_null(value):
                    unused -= 1
                    converted = _convert(value, p_format, cursor, state, 0)
                elif py_err_occurred() != 0:
                    return 0
            if converted == 0:
                _raise_argument(state, index + 1, name, message)
                return 0
            if converted == 1:
                index += 1
                continue
            if index < optional_from:
                if index < positional:
                    # How many positional-only parameters are required is
                    # known at the end of the format or at '|'.
                    missing = 1
                else:
                    _keyword_problem(
                        name, cstr(" missing required argument '"), load_ptr(names, index * 8),
                        cstr("' (pos "), index + 1, cstr(")"))
                    return 0
            if unused == 0 and missing == 0:
                return 1
        if _skip(p_format, cursor) == 0:
            _raise_format(cstr("impossible<bad format char>: '"), load_ptr(p_format, 0), cstr("'"))
            return 0
        index += 1
    if missing != 0:
        required: int = positional
        if optional_from < required:
            required = optional_from
        if required < index:
            _raise_count(name, cstr("at least"), required, cstr("positional argument"), given)
        else:
            _raise_count(name, cstr("exactly"), required, cstr("positional argument"), given)
        return 0
    rest: int = _peek(p_format)
    if _at_end(rest) == 0 and rest != 124 and rest != 36:
        _raise_format(
            cstr("more argument specifiers than keyword list entries (remaining format:'"),
            load_ptr(p_format, 0), cstr("')"))
        return 0
    if unused > 0:
        return _check_keywords(kwargs, names, positional, total, given, name)
    return 1


def _is_tuple(args) -> int:
    if ptr_is_null(args) or is_tagged_int(args):
        return 0
    if load_i32(args, 8) != PY_TYPE_TUPLE:
        return 0
    return 1


def _keyword_dict(kwargs) -> c_ptr:
    """``kwargs``, or NULL for the None pcc's callers pass without keywords."""
    if ptr_is_null(kwargs) or ptr_eq(kwargs, global_load_ptr("py_None")):
        return null()
    return kwargs


def _keywords_valid(args, kwargs, format, names) -> int:
    if _is_tuple(args) == 0 or ptr_is_null(format) or ptr_is_null(names):
        PyErr_BadInternalCall()
        return 0
    if not ptr_is_null(kwargs) and py_dict_check(kwargs) == 0:
        PyErr_BadInternalCall()
        return 0
    return 1


@c_abi_variadic_export("PyArg_ParseTuple")
def PyArg_ParseTuple(args, format) -> int:
    if _is_tuple(args) == 0:
        _raise(64, cstr("new style getargs format but argument is not a tuple"))
        return 0
    state = stack_alloc(536)
    memset(state, 0, 536)
    store_i64(state, 16, strlen(format))
    cursor = va_start()
    ok: int = _parse_positional(args, 0, format, cursor, state)
    va_end(cursor)
    return _finish(state, ok)


@c_abi_typed_export("PyArg_VaParse", "i32", ("ptr", "ptr", "ptr"))
def PyArg_VaParse(args, format, ap) -> int:
    if _is_tuple(args) == 0:
        _raise(64, cstr("new style getargs format but argument is not a tuple"))
        return 0
    state = stack_alloc(536)
    memset(state, 0, 536)
    store_i64(state, 16, strlen(format))
    cursor = va_cursor(ap)
    ok: int = _parse_positional(args, 0, format, cursor, state)
    va_end(cursor)
    return _finish(state, ok)


@c_abi_variadic_export("PyArg_Parse")
def PyArg_Parse(arg, format) -> int:
    state = stack_alloc(536)
    memset(state, 0, 536)
    store_i64(state, 16, strlen(format))
    cursor = va_start()
    ok: int = _parse_positional(arg, 1, format, cursor, state)
    va_end(cursor)
    return _finish(state, ok)


@c_abi_variadic_export("PyArg_ParseTupleAndKeywords")
def PyArg_ParseTupleAndKeywords(args, kwargs, format, kwlist) -> int:
    kwargs = _keyword_dict(kwargs)
    if _keywords_valid(args, kwargs, format, kwlist) == 0:
        return 0
    state = stack_alloc(536)
    memset(state, 0, 536)
    store_i64(state, 16, strlen(format))
    cursor = va_start()
    ok: int = _parse_keywords(args, kwargs, format, kwlist, cursor, state)
    va_end(cursor)
    return _finish(state, ok)


@c_abi_typed_export("PyArg_VaParseTupleAndKeywords", "i32", ("ptr", "ptr", "ptr", "ptr", "ptr"))
def PyArg_VaParseTupleAndKeywords(args, kwargs, format, kwlist, ap) -> int:
    kwargs = _keyword_dict(kwargs)
    if _keywords_valid(args, kwargs, format, kwlist) == 0:
        return 0
    state = stack_alloc(536)
    memset(state, 0, 536)
    store_i64(state, 16, strlen(format))
    cursor = va_cursor(ap)
    ok: int = _parse_keywords(args, kwargs, format, kwlist, cursor, state)
    va_end(cursor)
    return _finish(state, ok)


@c_abi_typed_export("PyArg_ValidateKeywordArguments", "i32", ("ptr",))
def PyArg_ValidateKeywordArguments(kwargs) -> int:
    if py_dict_check(kwargs) == 0:
        PyErr_BadInternalCall()
        return 0
    position = stack_alloc(8)
    key = stack_alloc(8)
    store_i64(position, 0, 0)
    while PyDict_Next(kwargs, position, key, null()) != 0:
        if ptr_is_null(py_str_payload(load_ptr(key, 0))):
            _raise(3, cstr("keywords must be strings"))
            return 0
    return 1


@c_abi_variadic_export("PyArg_UnpackTuple")
def PyArg_UnpackTuple(args, name, min_count: int, max_count: int) -> int:
    if _is_tuple(args) == 0:
        _raise(64, cstr("PyArg_UnpackTuple() argument list is not a tuple"))
        return 0
    given: int = py_tuple_len(args)
    if given < min_count or given > max_count:
        _raise_unpack(name, given, min_count, max_count)
        return 0
    cursor = va_start()
    index: int = 0
    while index < given:
        out = va_arg_ptr(cursor)
        item = py_tuple_get(args, index)
        store_ptr(out, 0, pcc_capi_class_to_type(item))
        if not is_tagged_int(item):
            py_decref(item)  # the caller borrows it from the tuple
        index += 1
    va_end(cursor)
    return 1


def _raise_unpack(name, given: int, least: int, most: int) -> None:
    limit: int = least
    bound = cstr("at least ")
    if given > most:
        limit = most
        bound = cstr("at most ")
    if least == most:
        bound = cstr("")
    out = stack_alloc(512)
    at: int = 0
    noun = cstr(" argument")
    before = cstr(", got ")
    if ptr_is_null(name):
        at = _put(out, 0, 512, cstr("unpacked tuple should have "))
        noun = cstr(" element")
        before = cstr(", but has ")
    else:
        at = _put(out, _put(out, 0, 200, name), 512, cstr(" expected "))
    at = _put_int(out, _put(out, at, 512, bound), 512, limit)
    at = _put(out, at, 512, noun)
    if limit != 1:
        at = _put(out, at, 512, cstr("s"))
    _put_int(out, _put(out, at, 512, before), 512, given)
    _raise(3, out)
