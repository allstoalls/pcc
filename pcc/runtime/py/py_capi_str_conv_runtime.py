"""pcc-Python owners for the no-libpython string->number conversions.

Use the same arbitrary-precision digit parser as int() for ASCII integer
literals, including underscores and explicit bases. PyLong_FromString reports
the stop position in the caller's original buffer. Float conversion delegates
to the float(str) owner.
"""

__pcc_runtime_port__ = True

from pcc.extern import c_abi_typed_export, c_double, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    cstr,
    is_tagged_int,
    null,
    ptr_is_null,
    strlen,
)

py_str_utf8 = extern("py_str_utf8", (c_ptr,), c_ptr)
py_str_payload = extern("py_str_payload", (c_ptr,), c_ptr)
py_raise = extern("py_raise", (c_ptr,), c_void)
# py_raise increfs; a caller that created the exception must release it.
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_str_byte_len = extern("py_str_byte_len", (c_ptr,), c_int64)
py_int_from_ascii_span = extern("py_int_from_ascii_span", (c_ptr, c_int64, c_int64, c_ptr), c_ptr)
py_float_from_f64 = extern("py_float_from_f64", (c_double,), c_ptr)
py_float_value_of = extern("py_float_value_of", (c_ptr,), c_double)
py_err_occurred = extern("py_err_occurred", (), c_int64)
PyUnicode_AsUTF8 = extern("PyUnicode_AsUTF8", (c_ptr,), c_ptr)


def _type_error(message) -> None:
    py_raise_owned(py_exc_new(3, message))  # PY_EXC_TYPEERROR


@c_abi_typed_export("PyLong_FromString", "ptr", ("ptr", "ptr", "i32"))
def PyLong_FromString(text, end, base: int) -> c_ptr:
    if ptr_is_null(text):
        _type_error(cstr("PyLong_FromString requires a string"))
        return null()
    return py_int_from_ascii_span(text, strlen(text), base, end)


@c_abi_typed_export("PyLong_FromUnicodeObject", "ptr", ("ptr", "i32"))
def PyLong_FromUnicodeObject(u, base: int) -> c_ptr:
    if ptr_is_null(u):
        _type_error(cstr("PyLong_FromUnicodeObject requires a str"))
        return null()
    if is_tagged_int(u):
        _type_error(cstr("PyLong_FromUnicodeObject requires a str"))
        return null()
    # A str subclass instance reads as the str it holds.
    u = py_str_payload(u)
    if ptr_is_null(u):
        _type_error(cstr("PyLong_FromUnicodeObject requires a str"))
        return null()
    s = py_str_utf8(u)
    if ptr_is_null(s):
        return null()
    return py_int_from_ascii_span(s, py_str_byte_len(u), base, null())


@c_abi_typed_export("PyFloat_FromString", "ptr", ("ptr",))
def PyFloat_FromString(text) -> c_ptr:
    if ptr_is_null(text):
        _type_error(cstr("PyFloat_FromString requires a str"))
        return null()
    if is_tagged_int(text):
        _type_error(cstr("PyFloat_FromString requires a str"))
        return null()
    text = py_str_payload(text)
    if ptr_is_null(text):
        _type_error(cstr("PyFloat_FromString requires a str"))
        return null()
    # float(str)'s parser: whitespace, PEP 515 underscores, inf/nan and
    # correctly rounded digits; it raises ValueError on bad text.
    value: float = py_float_value_of(text)
    if py_err_occurred() != 0:
        return null()
    return py_float_from_f64(value)
