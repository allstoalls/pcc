"""pcc-Python owners for the PyThread locks, Py_FatalError and PyList_SetSlice.

A PyThread lock is one byte of raw memory with the protocol of PyMutex. It
belongs to no thread, so any thread can release it.

Owned surface (stable C ABI names):

  PyThread_allocate_lock, PyThread_free_lock, PyThread_acquire_lock,
  PyThread_acquire_lock_timed, PyThread_release_lock,
  PyThread_get_thread_ident, Py_FatalError, PyList_SetSlice
"""

__pcc_runtime_port__ = True

from pcc.extern import c_abi_typed_export, c_int32, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    atomic_clear,
    atomic_test_and_set,
    cstr,
    frame_address,
    null,
    ptr_is_null,
    store_i8,
    strlen,
)

PyMem_RawMalloc = extern("PyMem_RawMalloc", (c_int64,), c_ptr)
PyMem_RawFree = extern("PyMem_RawFree", (c_ptr,), c_void)
PyMutex_Lock = extern("PyMutex_Lock", (c_ptr,), c_void)
pcc_thread_blocking_enter = extern("pcc_thread_blocking_enter", (c_ptr,), c_int64)
pcc_thread_blocking_leave = extern("pcc_thread_blocking_leave", (c_int64,), c_void)
pcc_platform_sleep_ns = extern("pcc_platform_sleep_ns", (c_int64,), c_int64)
pcc_platform_monotonic_ns = extern("pcc_platform_monotonic_ns", (), c_int64)
pcc_platform_write = extern("pcc_platform_write", (c_int64, c_ptr, c_int64), c_int64)
pcc_platform_abort = extern("pcc_platform_abort", (), c_void)
pcc_current_thread_id = extern("pcc_current_thread_id", (), c_int64)
py_list_payload = extern("py_list_payload", (c_ptr,), c_ptr)
py_list_len = extern("py_list_len", (c_ptr,), c_int64)
py_list_set_slice = extern("py_list_set_slice", (c_ptr, c_ptr, c_ptr, c_ptr, c_ptr), c_int64)
py_list_del_slice = extern("py_list_del_slice", (c_ptr, c_ptr, c_ptr, c_ptr), c_int64)
py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)


@c_abi_typed_export("PyThread_allocate_lock", "ptr", ())
def PyThread_allocate_lock():
    lock = PyMem_RawMalloc(1)
    if ptr_is_null(lock) == 0:
        store_i8(lock, 0, 0)
    return lock


@c_abi_typed_export("PyThread_free_lock", "void", ("ptr",))
def PyThread_free_lock(lock) -> None:
    PyMem_RawFree(lock)


@c_abi_typed_export("PyThread_acquire_lock_timed", "i32", ("ptr", "i64", "i32"))
def PyThread_acquire_lock_timed(lock, microseconds: int, interruptible: int) -> int:
    """1 if acquired, otherwise 0. A negative time waits without a limit."""
    if atomic_test_and_set(lock, 0, "acquire") == 0:
        return 1
    if microseconds == 0:
        return 0
    if microseconds < 0:
        PyMutex_Lock(lock)
        return 1
    deadline: int = pcc_platform_monotonic_ns() + microseconds * 1000
    while atomic_test_and_set(lock, 0, "acquire") != 0:
        if pcc_platform_monotonic_ns() >= deadline:
            return 0
        entered: int = pcc_thread_blocking_enter(frame_address())
        pcc_platform_sleep_ns(50000)
        pcc_thread_blocking_leave(entered)
    return 1


@c_abi_typed_export("PyThread_acquire_lock", "i32", ("ptr", "i32"))
def PyThread_acquire_lock(lock, wait: int) -> int:
    if wait != 0:
        PyMutex_Lock(lock)
        return 1
    if atomic_test_and_set(lock, 0, "acquire") == 0:
        return 1
    return 0


@c_abi_typed_export("PyThread_release_lock", "void", ("ptr",))
def PyThread_release_lock(lock) -> None:
    atomic_clear(lock, 0, "release")


@c_abi_typed_export("PyThread_get_thread_ident", "i64", ())
def PyThread_get_thread_ident() -> int:
    return pcc_current_thread_id()


@c_abi_typed_export("Py_FatalError", "void", ("ptr",))
def Py_FatalError(message) -> None:
    pcc_platform_write(2, cstr("Fatal Python error: "), 20)
    if ptr_is_null(message) == 0:
        pcc_platform_write(2, message, strlen(message))
    pcc_platform_write(2, cstr("\n"), 1)
    pcc_platform_abort()


@c_abi_typed_export("PyList_SetSlice", "i32", ("ptr", "i64", "i64", "ptr"))
def PyList_SetSlice(obj, low: int, high: int, items) -> int:
    """`list[low:high] = items`, or a deletion for NULL. A bound outside the list is clamped, not counted from the end."""
    obj = py_list_payload(obj)
    if ptr_is_null(obj) != 0:
        py_raise_owned(py_exc_new(64, cstr("bad argument to internal function")))  # SystemError
        return -1
    size: int = py_list_len(obj)
    if low < 0:
        low = 0
    elif low > size:
        low = size
    if high < low:
        high = low
    elif high > size:
        high = size
    first = py_int_from_i64(low)
    last = py_int_from_i64(high)
    status: int = 0
    if ptr_is_null(items) != 0:
        status = py_list_del_slice(obj, first, last, null())
    else:
        status = py_list_set_slice(obj, first, last, null(), items)
    py_decref(first)
    py_decref(last)
    if status < 0:
        return -1
    return 0
