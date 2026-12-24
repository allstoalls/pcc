"""Libraries of the system for the ports of C modules. Private to pcc."""
from __future__ import annotations

from _pcc_warn import error_pending, warn
from pcc.extern import c_int, c_int64, c_obj, c_rawptr, c_void, extern
from pcc.unsafe import (
    call_c_abi, dynamic_library_open, dynamic_library_symbol, int_to_ptr, load_i32, load_i64, load_ptr,
    ptr_is_null, ptr_to_int, stack_alloc, store_i32, store_i64, strlen,
)

_new_bytes = extern("py_bytes_new", (c_rawptr, c_int64), c_obj)
_bytes_data = extern("py_bytes_data_ptr", (c_obj,), c_rawptr)
_get_buffer = extern("PyObject_GetBuffer", (c_obj, c_rawptr, c_int), c_int)
_release_buffer = extern("PyBuffer_Release", (c_rawptr,), c_void)
_index_value = extern("py_obj_index", (c_obj,), c_obj)
_int_to_i64 = extern("py_int_to_i64", (c_obj, c_rawptr), c_int64)
_library_call = extern(
    "pcc_library_call",
    (c_int64, c_int64, c_int64, c_int64, c_int64, c_int64, c_int64, c_int64, c_int64), c_int64)
_callback_entry = extern("pcc_library_callback_entry", (c_int64,), c_rawptr)
_set_callback_function = extern("py_library_callback_set_function", (c_obj,), c_void)

UINT_MAX = 0xFFFFFFFF


def open_library(darwin, linux):
    """The first library of the running system's list that opens, or 0.
    Names are bytes that end with a null character."""
    for name in darwin:
        handle = dynamic_library_open(_bytes_data(name), "darwin")
        if not ptr_is_null(handle):
            return ptr_to_int(handle)
    for name in linux:
        handle = dynamic_library_open(_bytes_data(name), "linux")
        if not ptr_is_null(handle):
            return ptr_to_int(handle)
    return 0


def library_function(library, name):
    """The address of a library's function, or 0."""
    if not library:
        return 0
    return ptr_to_int(dynamic_library_symbol(int_to_ptr(library), _bytes_data(name)))


def c_octets(address):
    """The bytes of a C string, or None."""
    if not address:
        return None
    text = int_to_ptr(address)
    return _new_bytes(text, strlen(text))


def c_text(address):
    """The text of a C string, or None."""
    data = c_octets(address)
    return None if data is None else data.decode("utf-8", "replace")


def signed(result):
    """A C int result as a signed number."""
    result &= UINT_MAX
    return result - 0x100000000 if result & 0x80000000 else result


def octets(data):
    """The bytes of a bytes-like object."""
    if type(data) is bytes:
        return data
    view = stack_alloc(80)  # one Py_buffer
    _get_buffer(data, view, 0)
    if error_pending():
        raise
    try:
        return _new_bytes(load_ptr(view, 0), load_i64(view, 16))
    finally:
        _release_buffer(view)


def octets_address(data):
    """The address of a bytes object's data. The caller keeps the object."""
    return ptr_to_int(_bytes_data(data))


def index_argument(value):
    result = _index_value(value)
    if error_pending():
        raise
    return result


def _machine_integer(value, name):
    overflow = stack_alloc(4)
    store_i32(overflow, 0, 0)
    number = _int_to_i64(index_argument(value), overflow)
    if load_i32(overflow, 0):
        raise OverflowError("Python int too large to convert to C " + name)
    return number


def int_argument(value):
    number = _machine_integer(value, "int")
    if number < -2147483648 or number > 2147483647:
        raise OverflowError("Python int too large to convert to C int")
    return number


def size_argument(value):
    return _machine_integer(value, "ssize_t")


def bits_argument(value):
    """The low 32 bits of an integer, for a C unsigned int."""
    number = index_argument(value)
    if number > UINT_MAX or number < -0x80000000:
        warn(DeprecationWarning, "integer value out of range")
    return number & UINT_MAX


def direct(function, a=0, b=0, c=0, d=0, e=0, f=0):
    """Call a function that neither waits nor calls back, with integers and
    addresses."""
    result = stack_alloc(8)
    store_i64(result, 0, 0)
    call_c_abi(int_to_ptr(function), "i64", ("i64", "i64", "i64", "i64", "i64", "i64"), (a, b, c, d, e, f), result)
    return load_i64(result, 0)


def call(function, a=0, b=0, c=0, d=0, e=0, f=0, g=0, h=0):
    """Call a function that may wait or call back, with integers and
    addresses. Another thread's collector does not wait for it, so the
    addresses must not be those of managed objects."""
    return _library_call(function, a, b, c, d, e, f, g, h)


_callbacks = []


def _run_callback(number, a, b, c, d, e, f):
    return _callbacks[number](a, b, c, d, e, f)


def callback(function):
    """The address of a C function that calls ``function`` with its first six
    arguments, integers or addresses, and returns its integer result. The
    function must not raise. A program has 16 of them, so a port shares one
    among all its objects."""
    entry = ptr_to_int(_callback_entry(len(_callbacks)))
    if not entry:
        raise RuntimeError("too many library callbacks")
    if not _callbacks:
        _set_callback_function(_run_callback)
    _callbacks.append(function)
    return entry
