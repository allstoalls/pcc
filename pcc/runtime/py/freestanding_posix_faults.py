"""The signal handlers of faulthandler on macOS and Linux."""

from pcc import i64
from pcc.extern import c_abi_export, c_int, c_int32, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    calloc,
    cstr,
    define_global_i32,
    define_global_i64,
    define_global_ptr_null,
    function_addr,
    global_addr,
    global_load_ptr,
    global_store_ptr,
    load_i32,
    load_i64,
    memset,
    null,
    ptr_add,
    ptr_is_null,
    ptr_to_int,
    stack_alloc,
    store_i32,
    store_i64,
    store_ptr,
)

__pcc_freestanding__ = True

sigaction = extern("sigaction", (c_int, c_ptr, c_ptr), c_int)
sigemptyset = extern("sigemptyset", (c_ptr,), c_int)
errno_get = extern("pcc_errno_get", (), c_int32)
errno_set = extern("pcc_errno_set", (c_int32,), c_void)
alternate_stack = extern("pcc_system_alternate_stack", (c_int64, c_int64), c_int64)
action_flags = extern("pcc_system_action_flags", (c_ptr, c_int64), c_void)
thread_identity = extern("pcc_system_thread_identity", (), c_int64)
thread_signal = extern("pcc_system_thread_signal", (c_int64, c_int64), c_int64)
put = extern("pcc_fault_put", (c_int64, c_ptr), c_void)
write_traceback = extern("pcc_fault_write_traceback", (c_int64, c_int64, c_int64), c_void)
write_native_stack = extern("pcc_fault_write_native_stack", (c_int64,), c_void)

# A record for each signal number, 0 to 64:
#   0 1 while the handler is installed, 8 file descriptor, 16 all threads,
#   24 chain, 32 the most threads, 40 the previous action.
_RECORD: i64 = 200
_PREVIOUS: i64 = 40
define_global_ptr_null("pcc_fault_records")
define_global_i32("pcc_fault_enabled", 0)
define_global_i64("pcc_fault_native_stack", 0)
define_global_i64("pcc_fault_alternate_stack", 0)


@c_abi_export("pcc_fault_record")
def _record(number: i64):
    return ptr_add(global_load_ptr("pcc_fault_records"), number * _RECORD)


@c_abi_export("pcc_fault_name")
def _name(number: i64):
    if number == 4:
        return cstr("Illegal instruction")
    if number == 6:
        return cstr("Aborted")
    if number == 8:
        return cstr("Floating-point exception")
    if number == 11:
        return cstr("Segmentation fault")
    return cstr("Bus error")


@c_abi_export("pcc_fault_fatal")
def _fatal(number: i64) -> None:
    """Report a fatal signal and let the previous action have it."""
    saved: i64 = errno_get()
    signal_number: i64 = number & 127
    if load_i32(global_addr("pcc_fault_enabled"), 0) == 0:
        return
    record = _record(signal_number)
    store_i64(record, 0, 0)
    sigaction(signal_number, ptr_add(record, _PREVIOUS), null())
    fd: i64 = load_i64(record, 8)
    put(fd, cstr("Fatal Python error: "))
    put(fd, _name(signal_number))
    put(fd, cstr("\n\n"))
    write_traceback(fd, load_i64(record, 16), load_i64(record, 32))
    if load_i64(global_addr("pcc_fault_native_stack"), 0) != 0:
        put(fd, cstr("\n"))
        write_native_stack(fd)
    errno_set(saved)
    # SA_NODEFER: the previous action takes the signal here.
    thread_signal(thread_identity(), signal_number)


@c_abi_export("pcc_fault_user")
def _user(number: i64) -> None:
    saved: i64 = errno_get()
    signal_number: i64 = number & 127
    record = _record(signal_number)
    if load_i64(record, 0) == 0:
        return
    write_traceback(load_i64(record, 8), load_i64(record, 16), load_i64(record, 32))
    if load_i64(record, 24) != 0:
        sigaction(signal_number, ptr_add(record, _PREVIOUS), null())
        errno_set(saved)
        thread_signal(thread_identity(), signal_number)
        saved = errno_get()
        _install(signal_number, 2, null())
    errno_set(saved)


@c_abi_export("pcc_fault_install")
def _install(number: i64, kind: i64, previous) -> i64:
    """kind 0: fatal; 1: a user's signal; 2: one that calls the previous
    handler, during which the signal may arrive again."""
    action = stack_alloc(160)
    memset(action, 0, 160)
    store_ptr(action, 0, function_addr("pcc_fault_fatal") if kind == 0 else function_addr("pcc_fault_user"))
    sigemptyset(ptr_add(action, 8))
    action_flags(action, 1 if kind == 1 else 0)
    return sigaction(number, action, previous)


@c_abi_export("pcc_fault_prepare")
def _prepare() -> i64:
    """The records, and a stack of its own for a handler in this thread."""
    if ptr_is_null(global_load_ptr("pcc_fault_records")):
        records = calloc(65, _RECORD)
        if ptr_is_null(records):
            errno_set(12)
            return -1
        global_store_ptr("pcc_fault_records", records)
    if load_i64(global_addr("pcc_fault_alternate_stack"), 0) == 0:
        stack = calloc(1, 262144)
        if ptr_is_null(stack):
            errno_set(12)
            return -1
        result: i64 = alternate_stack(ptr_to_int(stack), 262144)
        if result < 0:
            errno_set(-result)
            return -1
        store_i64(global_addr("pcc_fault_alternate_stack"), 0, ptr_to_int(stack))
    return 0


@c_abi_export("pcc_fault_set_handler")
def pcc_fault_set_handler(number: i64, kind: i64, fd: i64, all_threads: i64, max_threads: i64) -> i64:
    """Install the handler, or only change what it writes when it is there.
    -1 with errno set when the system refuses."""
    if _prepare() != 0:
        return -1
    record = _record(number)
    store_i64(record, 8, fd)
    store_i64(record, 16, all_threads)
    store_i64(record, 24, 1 if kind == 2 else 0)
    store_i64(record, 32, max_threads)
    if load_i64(record, 0) == 0:
        if _install(number, kind, ptr_add(record, _PREVIOUS)) != 0:
            return -1
        store_i64(record, 0, 1)
    return 0


@c_abi_export("pcc_fault_remove_handler")
def pcc_fault_remove_handler(number: i64) -> i64:
    """Restore the previous action; 0 when no handler was installed."""
    if ptr_is_null(global_load_ptr("pcc_fault_records")):
        return 0
    record = _record(number)
    if load_i64(record, 0) == 0:
        return 0
    store_i64(record, 0, 0)
    sigaction(number, ptr_add(record, _PREVIOUS), null())
    return 1


@c_abi_export("pcc_fault_set_enabled")
def pcc_fault_set_enabled(enabled: i64, native_stack: i64) -> None:
    store_i64(global_addr("pcc_fault_native_stack"), 0, native_stack)
    store_i32(global_addr("pcc_fault_enabled"), 0, enabled)
