"""Calls from the runtime into extension code.

Each keeps the other threads out of extension code that expects a GIL
(freestanding_extension_lock.py). A slot can also hold a function of the
runtime itself, for which the lock is not needed and does no harm.
"""

__pcc_runtime_port__ = True

from pcc.extern import c_abi_typed_export, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    call_i32_ptr1,
    call_i64_ptr1,
    call_i64_ptr2,
    call_i64_ptr3,
    call_i64_ptr_i64_ptr,
    call_ptr0,
    call_ptr1,
    call_ptr2,
    call_ptr3,
    call_ptr_ptr_i64,
    call_ptr_ptr_ptr_i32,
    call_ptr_ptr_ptr_i64_ptr,
    call_void_ptr1,
    call_void_ptr2,
    cstr,
    null,
)

pcc_extension_lock_enter = extern("pcc_extension_lock_enter", (), c_int64)
pcc_extension_lock_leave = extern("pcc_extension_lock_leave", (c_int64,), c_void)
py_stack_exhausted = extern("py_stack_exhausted", (c_ptr,), c_int64)


@c_abi_typed_export("pcc_extension_call_ptr0", "ptr", ("ptr",))
def pcc_extension_call_ptr0(function) -> c_ptr:
    entered: int = pcc_extension_lock_enter()
    result = call_ptr0(function)
    pcc_extension_lock_leave(entered)
    return result


@c_abi_typed_export("pcc_extension_call_ptr1", "ptr", ("ptr", "ptr"))
def pcc_extension_call_ptr1(function, a) -> c_ptr:
    entered: int = pcc_extension_lock_enter()
    result = call_ptr1(function, a)
    pcc_extension_lock_leave(entered)
    return result


@c_abi_typed_export("pcc_extension_call_ptr2", "ptr", ("ptr", "ptr", "ptr"))
def pcc_extension_call_ptr2(function, a, b) -> c_ptr:
    entered: int = pcc_extension_lock_enter()
    result = call_ptr2(function, a, b)
    pcc_extension_lock_leave(entered)
    return result


@c_abi_typed_export("pcc_extension_call_ptr3", "ptr", ("ptr", "ptr", "ptr", "ptr"))
def pcc_extension_call_ptr3(function, a, b, c) -> c_ptr:
    # tp_call and tp_new: they can lead back here without end.
    if py_stack_exhausted(cstr(" while calling a Python object")) != 0:
        return null()
    entered: int = pcc_extension_lock_enter()
    result = call_ptr3(function, a, b, c)
    pcc_extension_lock_leave(entered)
    return result


@c_abi_typed_export("pcc_extension_call_i32_ptr1", "i64", ("ptr", "ptr"))
def pcc_extension_call_i32_ptr1(function, a) -> int:
    entered: int = pcc_extension_lock_enter()
    result: int = call_i32_ptr1(function, a)
    pcc_extension_lock_leave(entered)
    return result


@c_abi_typed_export("pcc_extension_call_i64_ptr1", "i64", ("ptr", "ptr"))
def pcc_extension_call_i64_ptr1(function, a) -> int:
    entered: int = pcc_extension_lock_enter()
    result: int = call_i64_ptr1(function, a)
    pcc_extension_lock_leave(entered)
    return result


@c_abi_typed_export("pcc_extension_call_i64_ptr2", "i64", ("ptr", "ptr", "ptr"))
def pcc_extension_call_i64_ptr2(function, a, b) -> int:
    entered: int = pcc_extension_lock_enter()
    result: int = call_i64_ptr2(function, a, b)
    pcc_extension_lock_leave(entered)
    return result


@c_abi_typed_export("pcc_extension_call_i64_ptr3", "i64", ("ptr", "ptr", "ptr", "ptr"))
def pcc_extension_call_i64_ptr3(function, a, b, c) -> int:
    entered: int = pcc_extension_lock_enter()
    result: int = call_i64_ptr3(function, a, b, c)
    pcc_extension_lock_leave(entered)
    return result


@c_abi_typed_export("pcc_extension_call_void_ptr1", "void", ("ptr", "ptr"))
def pcc_extension_call_void_ptr1(function, a) -> None:
    entered: int = pcc_extension_lock_enter()
    call_void_ptr1(function, a)
    pcc_extension_lock_leave(entered)


@c_abi_typed_export("pcc_extension_call_void_ptr2", "void", ("ptr", "ptr", "ptr"))
def pcc_extension_call_void_ptr2(function, a, b) -> None:
    entered: int = pcc_extension_lock_enter()
    call_void_ptr2(function, a, b)
    pcc_extension_lock_leave(entered)


@c_abi_typed_export("pcc_extension_call_ptr_ptr_i64", "ptr", ("ptr", "ptr", "i64"))
def pcc_extension_call_ptr_ptr_i64(function, a, b: int) -> c_ptr:
    entered: int = pcc_extension_lock_enter()
    result = call_ptr_ptr_i64(function, a, b)
    pcc_extension_lock_leave(entered)
    return result


@c_abi_typed_export("pcc_extension_call_i64_ptr_i64_ptr", "i64", ("ptr", "ptr", "i64", "ptr"))
def pcc_extension_call_i64_ptr_i64_ptr(function, a, b: int, c) -> int:
    entered: int = pcc_extension_lock_enter()
    result: int = call_i64_ptr_i64_ptr(function, a, b, c)
    pcc_extension_lock_leave(entered)
    return result


@c_abi_typed_export("pcc_extension_call_ptr_ptr_ptr_i32", "ptr", ("ptr", "ptr", "ptr", "i64"))
def pcc_extension_call_ptr_ptr_ptr_i32(function, a, b, c: int) -> c_ptr:
    entered: int = pcc_extension_lock_enter()
    result = call_ptr_ptr_ptr_i32(function, a, b, c)
    pcc_extension_lock_leave(entered)
    return result


@c_abi_typed_export("pcc_extension_call_ptr_ptr_ptr_i64_ptr", "ptr", ("ptr", "ptr", "ptr", "i64", "ptr"))
def pcc_extension_call_ptr_ptr_ptr_i64_ptr(function, a, b, c: int, d) -> c_ptr:
    entered: int = pcc_extension_lock_enter()
    result = call_ptr_ptr_ptr_i64_ptr(function, a, b, c, d)
    pcc_extension_lock_leave(entered)
    return result
