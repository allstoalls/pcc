"""CPython 3.15.3's Modules/_uuidmodule.c in Python, over macOS's libSystem.

Linux has the function in libuuid, which is no part of libc: ``uuid`` makes
its version 1 values itself there.
"""
from pcc.extern import c_obj, c_rawptr, c_void, c_int64, extern
from pcc.unsafe import stack_alloc

# CPython has these functions in C.
__pcc_builtin_functions__ = True

has_uuid_generate_time_safe = 0
has_stable_extractable_node = 0

_c_uuid_generate_time = extern("uuid_generate_time", (c_rawptr,), c_void)
_new_bytes = extern("py_bytes_new", (c_rawptr, c_int64), c_obj)


def generate_time_safe():
    value = stack_alloc(16)
    _c_uuid_generate_time(value)
    return _new_bytes(value, 16), None
