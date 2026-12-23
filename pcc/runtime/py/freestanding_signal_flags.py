"""Operating-system signal handlers that only record what arrived.

A handler written in Python cannot run where a signal interrupts a program:
the interrupted code may be halfway through an allocation or hold a lock.
The handler installed here stores a few words and returns. The main thread
runs the Python handler afterwards (py_signal_runtime), at the next
function entry, loop back edge or return from a blocking call.

Those polls cost nothing while no signal is pending. A function entry
already compares its depth with ``pcc_py_recursion_entry_limit``, and a loop
already reads ``pcc_gc_backend4_auto_step_pending``. The handler stores the
values that send both to their slow paths.

Linux and Darwin deliver a signal sent to the process to the main thread
unless it blocks that signal, so a blocking call of the main thread returns
EINTR. No ``SA_RESTART``: the caller first runs the Python handler, then
decides whether to wait again.
"""

from pcc import i64
from pcc.extern import c_abi_export, c_int, c_int32, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    atomic_load_i32,
    atomic_rmw_i32,
    atomic_rmw_i64,
    atomic_store_i32,
    define_global_i32,
    define_global_i64,
    function_addr,
    global_addr,
    int_to_ptr,
    load_ptr,
    memset,
    null,
    ptr_add,
    ptr_eq,
    ptr_to_int,
    stack_alloc,
    store_i8,
    store_ptr,
)


__pcc_freestanding__ = True


sigaction = extern("sigaction", (c_int, c_ptr, c_ptr), c_int)
sigemptyset = extern("sigemptyset", (c_ptr,), c_int)
errno_get = extern("pcc_errno_get", (), c_int32)
errno_set = extern("pcc_errno_set", (c_int32,), c_void)
platform_write = extern("pcc_platform_write", (c_int64, c_ptr, c_int64), c_int64)

# Nonzero from the arrival of a signal until the main thread takes it.
define_global_i32("pcc_signal_pending", 0)
# Bit n - 1 is set when signal n arrived and its handler has not run.
define_global_i64("pcc_signal_arrived", 0)
# signal.set_wakeup_fd: receives the number of each signal as one byte.
define_global_i32("pcc_signal_wakeup_fd", -1)


@c_abi_export("pcc_signal_request_poll")
def pcc_signal_request_poll() -> None:
    """Send the main thread's next function entry and loop back edge to a poll."""
    atomic_store_i32(global_addr("pcc_signal_pending"), 0, 1, "release")
    atomic_store_i32(global_addr("pcc_py_recursion_entry_limit"), 0, 0, "release")
    # Bit 0 asks for a collection step; see _gc_maybe_auto_collect.
    atomic_rmw_i32("or", global_addr("pcc_gc_backend4_auto_step_pending"), 0, 2, "release")


@c_abi_export("pcc_signal_arrive")
def pcc_signal_arrive(signal_number: i64) -> None:
    """The whole asynchronous handler."""
    number: i64 = signal_number & 127
    if number < 1 or number > 64:
        return
    atomic_rmw_i64("or", global_addr("pcc_signal_arrived"), 0, 1 << (number - 1), "release")
    pcc_signal_request_poll()
    fd: i64 = atomic_load_i32(global_addr("pcc_signal_wakeup_fd"), 0, "acquire")
    if fd >= 0:
        saved: i64 = errno_get()
        byte = stack_alloc(8)
        store_i8(byte, 0, number)
        platform_write(fd, byte, 1)
        errno_set(saved)


@c_abi_export("pcc_signal_set_disposition")
def pcc_signal_set_disposition(signal_number: i64, disposition: i64) -> i64:
    """Install the default action (0), ignoring (1) or a Python handler (2).

    Returns 0, or -1 with errno set.
    """
    action = stack_alloc(160)
    memset(action, 0, 160)
    if disposition == 2:
        store_ptr(action, 0, function_addr("pcc_signal_arrive"))
    else:
        store_ptr(action, 0, int_to_ptr(disposition))
    if sigemptyset(ptr_add(action, 8)) != 0:
        return -1
    if sigaction(signal_number, action, null()) != 0:
        return -1
    return 0


@c_abi_export("pcc_signal_disposition")
def pcc_signal_disposition(signal_number: i64) -> i64:
    """0 default, 1 ignored, 2 a Python handler, 3 another native handler.

    -1 with errno set for a number that names no signal.
    """
    action = stack_alloc(160)
    memset(action, 0, 160)
    if sigaction(signal_number, null(), action) != 0:
        return -1
    handler = load_ptr(action, 0)
    value: i64 = ptr_to_int(handler)
    if value == 0 or value == 1:
        return value
    if ptr_eq(handler, function_addr("pcc_signal_arrive")):
        return 2
    return 3


@c_abi_export("pcc_signal_swap_wakeup_fd")
def pcc_signal_swap_wakeup_fd(fd: i64) -> i64:
    """Set the wakeup descriptor (-1 for none) and return the previous one."""
    return atomic_rmw_i32("xchg", global_addr("pcc_signal_wakeup_fd"), 0, fd, "acq_rel")
