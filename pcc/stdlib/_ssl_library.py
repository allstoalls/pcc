"""The OpenSSL 3 of the system, and how ``_ssl`` calls it. Private to pcc.

An argument of a library function is a number, an address or a bytes object,
whose data the function then reads or writes. Results are 64-bit words;
``call_int`` has that of a function which returns a C int.
"""
import sys as _sys

from _clibrary import c_text, library_function, open_library, signed
from pcc.extern import c_int64, c_obj, c_rawptr, extern
from pcc.unsafe import call_c_abi, int_to_ptr, load_i64, ptr_to_int, stack_alloc, store_i32

_bytes_data = extern("py_bytes_data_ptr", (c_obj,), c_rawptr)
# (function, errno's function, where errno goes, six arguments)
_library_call = extern(
    "pcc_library_call_errno",
    (c_int64, c_int64, c_rawptr, c_int64, c_int64, c_int64, c_int64, c_int64, c_int64), c_int64)

_library = open_library(
    (b"/opt/homebrew/opt/openssl@3/lib/libssl.3.dylib\0", b"/usr/local/opt/openssl@3/lib/libssl.3.dylib\0",
     b"/opt/local/libexec/openssl3/lib/libssl.3.dylib\0", b"/usr/local/lib/libssl.3.dylib\0"),
    (b"libssl.so.3\0",))
if not _library:
    raise ImportError("the OpenSSL library is not available", name="_ssl")

_functions = {}
# What runs when the library calls back, by the names in _ssl_events.
handlers = {}

NOTHING = b"\0"  # an empty C string


def function(name):
    """The address of a library function, or 0."""
    address = _functions.get(name)
    if address is None:
        address = library_function(_library, name.encode("ascii") + b"\0")
        _functions[name] = address
    return address


def _word(value):
    return value if type(value) is int else ptr_to_int(_bytes_data(value))


def call(name, a=0, b=0, c=0, d=0, e=0, f=0):
    result = stack_alloc(8)
    call_c_abi(
        int_to_ptr(function(name)), "i64", ("i64", "i64", "i64", "i64", "i64", "i64"),
        (_word(a), _word(b), _word(c), _word(d), _word(e), _word(f)), result)
    return load_i64(result, 0)


def call_int(name, a=0, b=0, c=0, d=0, e=0, f=0):
    return signed(call(name, a, b, c, d, e, f))


def text(name, a=0, b=0):
    """The C string that a function returns, or None."""
    return c_text(call(name, a, b))


_errno_function = library_function(_library, b"__error\0" if _sys.platform == "darwin" else b"__errno_location\0")


def run(name, a=0, b=0, c=0, d=0, e=0, f=0):
    """``(the C int result, errno)`` of a function that may wait. A collection
    of another thread does not wait for it, but the function may call back."""
    errno = stack_alloc(8)
    result = signed(_library_call(
        function(name), _errno_function, errno, _word(a), _word(b), _word(c), _word(d), _word(e), _word(f)))
    return result, load_i64(errno, 0)


def clear_errno():
    result = stack_alloc(8)
    call_c_abi(int_to_ptr(_errno_function), "i64", (), (), result)
    store_i32(int_to_ptr(load_i64(result, 0)), 0, 0)


def handle(name, a, b, c, d, e, f):
    """The answer to a call from the library."""
    return handlers[name](a, b, c, d, e, f)
