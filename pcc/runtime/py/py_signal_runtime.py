"""Run the Python handlers of arrived signals on the main thread.

``freestanding_signal_flags`` records an arrival. Compiled code reaches
``py_signal_poll`` from the slow path of a function entry or a loop back
edge, and the runtime calls it when a blocking call returns. As in CPython,
only the main thread runs handlers, and an exception a handler raises
appears in the interrupted code.
"""

__pcc_runtime_port__ = True

from pcc.extern import c_abi_export, c_int32, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    atomic_load_i32,
    atomic_rmw_i32,
    atomic_rmw_i64,
    atomic_store_i32,
    atomic_store_i64,
    define_global_i32,
    define_global_ptr_null,
    define_thread_local_i32,
    global_addr,
    global_load_ptr,
    global_store_ptr,
    load_i32,
    null,
    ptr_is_null,
    store_i32,
)


pcc_signal_set_disposition = extern("pcc_signal_set_disposition", (c_int64, c_int64), c_int64)
pcc_signal_request_poll = extern("pcc_signal_request_poll", (), c_void)
pcc_thread_no_park_depth = extern("pcc_thread_no_park_depth", (), c_int64)
pcc_thread_world_stop_epoch_held = extern("pcc_thread_world_stop_epoch_held", (), c_int64)
py_recursion_entry_limit_publish = extern("py_recursion_entry_limit_publish", (), c_void)
pcc_extension_lock_poll = extern("pcc_extension_lock_poll", (), c_int64)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_tuple_set_item = extern("py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void)
py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
py_obj_call = extern("py_obj_call", (c_ptr, c_ptr, c_ptr), c_ptr)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_decref = extern("py_decref", (c_ptr,), c_void)

define_thread_local_i32("pcc_signal_main_thread", 0)
# signal._deliver, once the program has imported the signal module.
define_global_ptr_null("pcc_signal_deliver_function")
# SIGINT has its default Python handler, which raises KeyboardInterrupt.
define_global_i32("pcc_signal_interrupt_raises", 0)


@c_abi_export("py_signal_mark_main_thread")
def py_signal_mark_main_thread() -> None:
    """The start of a program. As in CPython, a write to a closed pipe and a
    file over the size limit are errors of the call and do not end the
    process. Windows has neither signal and refuses the numbers."""
    store_i32(global_addr("pcc_signal_main_thread"), 0, 1)
    pcc_signal_set_disposition(13, 1)  # SIGPIPE
    pcc_signal_set_disposition(25, 1)  # SIGXFSZ


@c_abi_export("py_signal_after_fork")
def py_signal_after_fork() -> None:
    """In the new process of a fork the calling thread is the main one. What
    arrived before the fork is for the old process."""
    store_i32(global_addr("pcc_signal_main_thread"), 0, 1)
    atomic_store_i32(global_addr("pcc_signal_pending"), 0, 0, "release")
    atomic_store_i64(global_addr("pcc_signal_arrived"), 0, 0, "release")


@c_abi_export("py_signal_on_main_thread")
def py_signal_on_main_thread() -> int:
    return load_i32(global_addr("pcc_signal_main_thread"), 0)


@c_abi_export("py_signal_set_deliver")
def py_signal_set_deliver(function) -> None:
    """Keep the function that calls the handler registered for a signal."""
    py_incref(function)
    previous = global_load_ptr("pcc_signal_deliver_function")
    global_store_ptr("pcc_signal_deliver_function", function)
    if ptr_is_null(previous) == 0:
        py_decref(previous)


@c_abi_export("py_signal_set_interrupt_raises")
def py_signal_set_interrupt_raises(raises: int) -> None:
    store_i32(global_addr("pcc_signal_interrupt_raises"), 0, raises)


def _deliver_one(number: int) -> int:
    """Run one Python handler; -1 when it raised."""
    if number == 2 and load_i32(global_addr("pcc_signal_interrupt_raises"), 0) != 0:
        # Raised here, so the traceback ends in the interrupted code.
        py_raise_owned(py_exc_new(54, null()))  # PY_EXC_KEYBOARDINTERRUPT
        return -1
    deliver = global_load_ptr("pcc_signal_deliver_function")
    if ptr_is_null(deliver):
        return 0
    args = py_tuple_new(1)
    if ptr_is_null(args):
        return -1
    boxed = py_int_from_i64(number)
    py_tuple_set_item(args, 0, boxed)
    py_decref(boxed)
    result = py_obj_call(deliver, args, null())
    py_decref(args)
    if ptr_is_null(result):
        return -1
    py_decref(result)
    return 0


@c_abi_export("py_signal_poll")
def py_signal_poll() -> int:
    """Run the handlers of the signals that arrived; -1 when one raised. A
    thread that waits to run extension code gets its turn here too."""
    if pcc_extension_lock_poll() != 0:
        py_recursion_entry_limit_publish()
    pending = global_addr("pcc_signal_pending")
    if atomic_load_i32(pending, 0, "acquire") == 0:
        return 0
    if load_i32(global_addr("pcc_signal_main_thread"), 0) == 0:
        return 0
    # A handler is ordinary Python code. It waits while this thread holds a
    # runtime lock or the stopped world, and while an exception is on its
    # way: running it would lose that exception. The request stays set.
    if (py_err_occurred() != 0 or pcc_thread_no_park_depth() != 0
            or pcc_thread_world_stop_epoch_held() != -1):
        return 0
    # Clear the request before reading the arrivals: a signal that arrives
    # in between sets both again.
    atomic_rmw_i32("xchg", pending, 0, 0, "acq_rel")
    py_recursion_entry_limit_publish()
    arrived: int = atomic_rmw_i64("xchg", global_addr("pcc_signal_arrived"), 0, 0, "acq_rel")
    number: int = 1
    while arrived != 0 and number <= 64:
        bit: int = 1 << (number - 1)
        if (arrived & bit) != 0:
            arrived = arrived ^ bit
            if _deliver_one(number) != 0:
                if arrived != 0:
                    # The rest run at the next poll, after this exception.
                    atomic_rmw_i64("or", global_addr("pcc_signal_arrived"), 0, arrived, "release")
                    pcc_signal_request_poll()
                return -1
        number = number + 1
    return 0
