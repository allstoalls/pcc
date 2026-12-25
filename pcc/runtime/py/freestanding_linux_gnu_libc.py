"""Functions that only libraries of the host ask the C library for.

A library that was compiled against glibc calls these where its source calls
memcpy, or asserts, or keeps a stack guard. pcc's own code never does. The
program publishes them with the rest of its C library, see
``pcc/backend/linux_c_library.py``.
"""

from pcc import i64
from pcc.extern import (
    c_abi_export, c_abi_typed_export, c_abi_variadic_export, c_int64, c_ptr, c_void, extern,
)
from pcc.unsafe import (
    cstr, memcpy, memmove, memset, null, ptr_is_null, strlen, unsigned_greater_i64, va_cursor,
    va_end, va_start, write,
)

__pcc_freestanding__ = True

abort = extern("pcc_platform_abort", (), c_void)
format_core = extern("pcc_stdio_format_core", (c_ptr, c_int64, c_ptr, c_ptr, c_ptr), c_int64)


@c_abi_export("pcc_gnu_report")
def _report(text: c_ptr) -> None:
    if not ptr_is_null(text):
        write(2, text, strlen(text))


@c_abi_export("pcc_gnu_check_room")
def _check_room(length: i64, room: i64) -> None:
    """The caller knew the size of its destination, so an overflow stops here."""
    if unsigned_greater_i64(length, room):
        _report(cstr("*** buffer overflow detected ***: terminated\n"))
        abort()


@c_abi_export("__memcpy_chk")
def memcpy_chk(destination: c_ptr, source: c_ptr, length: i64, room: i64) -> c_ptr:
    _check_room(length, room)
    memcpy(destination, source, length)
    return destination


@c_abi_export("__memmove_chk")
def memmove_chk(destination: c_ptr, source: c_ptr, length: i64, room: i64) -> c_ptr:
    _check_room(length, room)
    memmove(destination, source, length)
    return destination


@c_abi_typed_export("__memset_chk", "ptr", ("ptr", "i32", "i64", "i64"))
def memset_chk(destination: c_ptr, value: i64, length: i64, room: i64) -> c_ptr:
    _check_room(length, room)
    memset(destination, value, length)
    return destination


@c_abi_export("__strcpy_chk")
def strcpy_chk(destination: c_ptr, source: c_ptr, room: i64) -> c_ptr:
    length: i64 = strlen(source) + 1
    _check_room(length, room)
    memcpy(destination, source, length)
    return destination


# strict says how to treat %n, which the owned formatter never accepts.
@c_abi_variadic_export("__snprintf_chk")
def snprintf_chk(output, capacity: i64, strict: i64, room: i64, format) -> i64:
    _check_room(capacity, room)
    cursor = va_start()
    result: i64 = format_core(output, capacity, null(), format, cursor)
    va_end(cursor)
    return result


@c_abi_export("__vsnprintf_chk")
def vsnprintf_chk(output, capacity: i64, strict: i64, room: i64, format, arguments) -> i64:
    _check_room(capacity, room)
    return format_core(output, capacity, null(), format, va_cursor(arguments))


@c_abi_variadic_export("__fprintf_chk")
def fprintf_chk(stream, strict: i64, format) -> i64:
    cursor = va_start()
    result: i64 = format_core(null(), 0, stream, format, cursor)
    va_end(cursor)
    return result


@c_abi_typed_export("__stack_chk_fail", "void", ())
def stack_chk_fail() -> None:
    _report(cstr("*** stack smashing detected ***: terminated\n"))
    abort()


@c_abi_typed_export("__assert_fail", "void", ("ptr", "ptr", "i32", "ptr"))
def assert_fail(assertion: c_ptr, file: c_ptr, line: i64, function: c_ptr) -> None:
    _report(file)
    _report(cstr(": "))
    _report(function)
    _report(cstr(": assertion failed: "))
    _report(assertion)
    _report(cstr("\n"))
    abort()
