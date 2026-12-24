"""Calls of a system library's functions by address, for the standard library's
ports of C modules.

``pcc_library_call`` lets a collector on another thread go on during the call.
The library calls back through one of the numbered entries: the thread runs
managed code again and gets its blocking state back at the end.
"""

from pcc import i64
from pcc.extern import c_abi_export, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    call_c_abi, define_global_ptr_null, frame_address, function_addr, global_load_ptr,
    global_store_ptr, int_to_ptr, load_f64, load_i32, load_i64, load_ptr, null, ptr_is_null, stack_alloc,
    store_i64,
)

__pcc_freestanding__ = True

thread_blocking_enter = extern("pcc_thread_blocking_enter", (c_ptr,), c_int64)
thread_blocking_leave = extern("pcc_thread_blocking_leave", (c_int64,), c_void)
thread_blocking_interrupt = extern("pcc_thread_blocking_interrupt", (), c_ptr)

# (entry number, six arguments) -> result, in managed code.
define_global_ptr_null("pcc_library_callback_target")


@c_abi_export("pcc_library_call")
def pcc_library_call(function: i64, a: i64, b: i64, c: i64, d: i64, e: i64, f: i64, g: i64, h: i64) -> i64:
    """Call a function of integers and pointers. One that takes fewer
    arguments does not see the others."""
    result = stack_alloc(8)
    store_i64(result, 0, 0)
    entered: i64 = thread_blocking_enter(frame_address())
    call_c_abi(int_to_ptr(function), "i64", ("i64", "i64", "i64", "i64", "i64", "i64", "i64", "i64"),
               (a, b, c, d, e, f, g, h), result)
    thread_blocking_leave(entered)
    return load_i64(result, 0)


@c_abi_export("pcc_library_call_errno")
def pcc_library_call_errno(function: i64, errno_function: i64, errno: c_ptr, a: i64, b: i64, c: i64,
                           d: i64, e: i64, f: i64) -> i64:
    """Like pcc_library_call, and store the errno that the function left as a
    64-bit word. ``errno_function`` returns the address of the thread's errno.
    It is read here because waiting for a collector afterwards may change it."""
    result = stack_alloc(8)
    store_i64(result, 0, 0)
    location = stack_alloc(8)
    entered: i64 = thread_blocking_enter(frame_address())
    call_c_abi(int_to_ptr(function), "i64", ("i64", "i64", "i64", "i64", "i64", "i64"), (a, b, c, d, e, f), result)
    call_c_abi(int_to_ptr(errno_function), "ptr", (), (), location)
    store_i64(errno, 0, load_i32(load_ptr(location, 0), 0))
    thread_blocking_leave(entered)
    return load_i64(result, 0)


@c_abi_export("pcc_library_call_float")
def pcc_library_call_float(function: i64, a: i64, b: i64, value: float) -> float:
    """Call a function of two integers or pointers and a double that returns
    a double. A function without either does not see or set it."""
    result = stack_alloc(8)
    store_i64(result, 0, 0)
    entered: i64 = thread_blocking_enter(frame_address())
    call_c_abi(int_to_ptr(function), "f64", ("i64", "i64", "f64"), (a, b, value), result)
    thread_blocking_leave(entered)
    return load_f64(result, 0)


@c_abi_export("pcc_library_callback_set_target")
def pcc_library_callback_set_target(target) -> None:
    global_store_ptr("pcc_library_callback_target", target)


@c_abi_export("pcc_library_callback_enter")
def _enter(number: i64, a: i64, b: i64, c: i64, d: i64, e: i64, f: i64) -> i64:
    target = global_load_ptr("pcc_library_callback_target")
    if ptr_is_null(target) != 0:
        return 0
    result = stack_alloc(8)
    frame = thread_blocking_interrupt()
    call_c_abi(target, "i64", ("i64", "i64", "i64", "i64", "i64", "i64", "i64"),
               (number, a, b, c, d, e, f), result)
    if ptr_is_null(frame) == 0:
        thread_blocking_enter(frame)
    return load_i64(result, 0)


@c_abi_export("pcc_library_callback_0")
def _entry_0(a: i64, b: i64, c: i64, d: i64, e: i64, f: i64) -> i64:
    return _enter(0, a, b, c, d, e, f)


@c_abi_export("pcc_library_callback_1")
def _entry_1(a: i64, b: i64, c: i64, d: i64, e: i64, f: i64) -> i64:
    return _enter(1, a, b, c, d, e, f)


@c_abi_export("pcc_library_callback_2")
def _entry_2(a: i64, b: i64, c: i64, d: i64, e: i64, f: i64) -> i64:
    return _enter(2, a, b, c, d, e, f)


@c_abi_export("pcc_library_callback_3")
def _entry_3(a: i64, b: i64, c: i64, d: i64, e: i64, f: i64) -> i64:
    return _enter(3, a, b, c, d, e, f)


@c_abi_export("pcc_library_callback_4")
def _entry_4(a: i64, b: i64, c: i64, d: i64, e: i64, f: i64) -> i64:
    return _enter(4, a, b, c, d, e, f)


@c_abi_export("pcc_library_callback_5")
def _entry_5(a: i64, b: i64, c: i64, d: i64, e: i64, f: i64) -> i64:
    return _enter(5, a, b, c, d, e, f)


@c_abi_export("pcc_library_callback_6")
def _entry_6(a: i64, b: i64, c: i64, d: i64, e: i64, f: i64) -> i64:
    return _enter(6, a, b, c, d, e, f)


@c_abi_export("pcc_library_callback_7")
def _entry_7(a: i64, b: i64, c: i64, d: i64, e: i64, f: i64) -> i64:
    return _enter(7, a, b, c, d, e, f)


@c_abi_export("pcc_library_callback_8")
def _entry_8(a: i64, b: i64, c: i64, d: i64, e: i64, f: i64) -> i64:
    return _enter(8, a, b, c, d, e, f)


@c_abi_export("pcc_library_callback_9")
def _entry_9(a: i64, b: i64, c: i64, d: i64, e: i64, f: i64) -> i64:
    return _enter(9, a, b, c, d, e, f)


@c_abi_export("pcc_library_callback_10")
def _entry_10(a: i64, b: i64, c: i64, d: i64, e: i64, f: i64) -> i64:
    return _enter(10, a, b, c, d, e, f)


@c_abi_export("pcc_library_callback_11")
def _entry_11(a: i64, b: i64, c: i64, d: i64, e: i64, f: i64) -> i64:
    return _enter(11, a, b, c, d, e, f)


@c_abi_export("pcc_library_callback_12")
def _entry_12(a: i64, b: i64, c: i64, d: i64, e: i64, f: i64) -> i64:
    return _enter(12, a, b, c, d, e, f)


@c_abi_export("pcc_library_callback_13")
def _entry_13(a: i64, b: i64, c: i64, d: i64, e: i64, f: i64) -> i64:
    return _enter(13, a, b, c, d, e, f)


@c_abi_export("pcc_library_callback_14")
def _entry_14(a: i64, b: i64, c: i64, d: i64, e: i64, f: i64) -> i64:
    return _enter(14, a, b, c, d, e, f)


@c_abi_export("pcc_library_callback_15")
def _entry_15(a: i64, b: i64, c: i64, d: i64, e: i64, f: i64) -> i64:
    return _enter(15, a, b, c, d, e, f)


@c_abi_export("pcc_library_callback_entry")
def pcc_library_callback_entry(number: i64):
    """The C function of an entry, or NULL."""
    if number == 0:
        return function_addr("pcc_library_callback_0")
    if number == 1:
        return function_addr("pcc_library_callback_1")
    if number == 2:
        return function_addr("pcc_library_callback_2")
    if number == 3:
        return function_addr("pcc_library_callback_3")
    if number == 4:
        return function_addr("pcc_library_callback_4")
    if number == 5:
        return function_addr("pcc_library_callback_5")
    if number == 6:
        return function_addr("pcc_library_callback_6")
    if number == 7:
        return function_addr("pcc_library_callback_7")
    if number == 8:
        return function_addr("pcc_library_callback_8")
    if number == 9:
        return function_addr("pcc_library_callback_9")
    if number == 10:
        return function_addr("pcc_library_callback_10")
    if number == 11:
        return function_addr("pcc_library_callback_11")
    if number == 12:
        return function_addr("pcc_library_callback_12")
    if number == 13:
        return function_addr("pcc_library_callback_13")
    if number == 14:
        return function_addr("pcc_library_callback_14")
    if number == 15:
        return function_addr("pcc_library_callback_15")
    return null()
