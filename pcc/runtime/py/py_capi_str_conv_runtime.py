"""pcc-Python owners for the no-libpython string->number conversions.

Replaces PyFloat_FromString / PyLong_FromUnicodeObject in the removed py_capi_shim.c,
which used libc strtod / strtoll.  PyFloat_FromString parses with
py_float_value_of, the owner of float(str); PyLong_FromUnicodeObject keeps its
own integer parser for base 0/2/8/10/16.

Owned surface (stable C ABI names):

  PyFloat_FromString, PyLong_FromUnicodeObject
"""

__pcc_runtime_port__ = True

from pcc.extern import c_abi_typed_export, c_double, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    cstr,
    is_tagged_int,
    load_i8,
    null,
    ptr_is_null,
    stack_alloc,
    store_i64,
)

py_str_utf8 = extern("py_str_utf8", (c_ptr,), c_ptr)
py_str_payload = extern("py_str_payload", (c_ptr,), c_ptr)
py_raise = extern("py_raise", (c_ptr,), c_void)
# py_raise increfs; a caller that created the exception must release it.
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
py_float_from_f64 = extern("py_float_from_f64", (c_double,), c_ptr)
py_float_value_of = extern("py_float_value_of", (c_ptr,), c_double)
py_err_occurred = extern("py_err_occurred", (), c_int64)
PyUnicode_AsUTF8 = extern("PyUnicode_AsUTF8", (c_ptr,), c_ptr)


def _type_error(message) -> None:
    py_raise_owned(py_exc_new(3, message))  # PY_EXC_TYPEERROR


def _value_error(message) -> None:
    py_raise_owned(py_exc_new(2, message))  # PY_EXC_VALUEERROR


def _digit_value(c: int) -> int:
    if 48 <= c <= 57:  # 0-9
        return c - 48
    if 65 <= c <= 70:  # A-F
        return c - 55
    if 97 <= c <= 102:  # a-f
        return c - 87
    return -1


def _parse_int(s, base: int, end_ptr) -> c_ptr:
    # Returns PyInt object or NULL; sets end_ptr to the position after digits.
    i: int = 0
    c: int = load_i8(s, 0)
    neg: int = 0
    if c == 45:  # '-'
        neg = 1
        i = 1
    elif c == 43:  # '+'
        i = 1
    start: int = i
    if base == 0:
        c2: int = load_i8(s, i)
        if c2 == 48:  # '0'
            c3: int = load_i8(s, i + 1)
            if c3 == 120 or c3 == 88:  # 0x X
                base = 16
                i += 2
            elif c3 == 111 or c3 == 79:  # 0o O
                base = 8
                i += 2
            elif c3 == 98 or c3 == 66:  # 0b B
                base = 2
                i += 2
            else:
                base = 8
        else:
            base = 10
    elif base == 16:
        c2: int = load_i8(s, i)
        if c2 == 48 and (load_i8(s, i + 1) == 120 or load_i8(s, i + 1) == 88):
            i += 2  # skip 0x/0X prefix (strtoll semantics for explicit base 16)
    value: int = 0
    digits: int = 0
    while True:
        c4: int = load_i8(s, i)
        d = _digit_value(c4)
        if d < 0 or d >= base:
            break
        value = value * base + d
        digits += 1
        i += 1
    store_i64(end_ptr, 0, i)
    if digits == 0:
        return null()
    if neg != 0:
        value = -value
    return py_int_from_i64(value)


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
    end_slot = stack_alloc(8)
    store_i64(end_slot, 0, 0)
    result = _parse_int(s, base, end_slot)
    if ptr_is_null(result):
        _value_error(cstr("invalid literal for int()"))
        return null()
    return result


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
