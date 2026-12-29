"""The end of C++ objects with thread storage, on every owned C library.

A thread ends its objects when its function returns. The thread that calls
``exit`` ends its own before any object of static storage (C++20
[basic.start.term]). macOS has ``_tlv_atexit`` for this.
"""

from pcc import i64
from pcc.extern import c_abi_export, c_abi_typed_export, c_ptr, c_void, extern
from pcc.unsafe import (
    call_void_ptr1, define_thread_local_ptr_null, free, function_addr, global_addr, load_ptr, malloc, ptr_is_null,
    store_ptr,
)

__pcc_freestanding__ = True
__pcc_c_library__ = True

run_first_at_exit = extern("pcc_c_run_first_at_exit", (c_ptr,), c_void)

# This thread's objects, last first: {next, destructor, object}.
define_thread_local_ptr_null("pcc_thread_objects")


@c_abi_export("pcc_thread_objects_end")
def thread_objects_end() -> None:
    head = global_addr("pcc_thread_objects")
    # A destructor may use another such object for the first time.
    while not ptr_is_null(load_ptr(head, 0)):
        node = load_ptr(head, 0)
        store_ptr(head, 0, load_ptr(node, 0))
        call_void_ptr1(load_ptr(node, 8), load_ptr(node, 16))
        free(node)


@c_abi_typed_export("__cxa_thread_atexit_impl", "i32", ("ptr", "ptr", "ptr"))
def thread_atexit(destructor: c_ptr, value: c_ptr, library: c_ptr) -> i64:
    """Have ``destructor(value)`` run at the end of this thread."""
    node = malloc(24)
    if ptr_is_null(node):
        return -1
    head = global_addr("pcc_thread_objects")
    store_ptr(node, 0, load_ptr(head, 0))
    store_ptr(node, 8, destructor)
    store_ptr(node, 16, value)
    store_ptr(head, 0, node)
    run_first_at_exit(function_addr("pcc_thread_objects_end"))
    return 0
