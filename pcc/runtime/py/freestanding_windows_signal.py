"""The signals of the C library on Windows.

The system has no signals. SIGINT, SIGTERM and SIGBREAK come from the events of
the console, SIGSEGV, SIGILL and SIGFPE from a fault that nothing handled, and
SIGABRT from abort.
"""

from pcc import i64
from pcc.extern import (
    c_abi_export, c_abi_typed_export, c_ptr, c_int, c_int32, c_int64, c_void, extern,
)
from pcc.unsafe import (
    define_global_i64_array, define_global_i32, define_global_null_ptr_array, global_addr, atomic_load_i64, atomic_rmw_i64,
    atomic_load_i32, atomic_store_i32, atomic_cas_i32, load_i32, load_i64,
    function_addr, load_ptr, store_ptr, ptr_is_null, ptr_to_int, int_to_ptr,
    call_void_i32, memset,
)

__pcc_freestanding__ = True
__pcc_c_library__ = True

SetConsoleCtrlHandler = extern("SetConsoleCtrlHandler", (c_ptr, c_int), c_int)
GetCurrentProcess = extern("GetCurrentProcess", (), c_ptr)
TerminateProcess = extern("TerminateProcess", (c_ptr, c_int), c_int)
process_exit = extern("pcc_win_process_exit", (c_int64,), c_void)
set_errno = extern("pcc_errno_set", (c_int32,), c_void)

define_global_i64_array("pcc_win_console_signals", 0, 0, 0)
define_global_i32("pcc_win_console_initialized", 0)
# The handlers of the other signals, by number.
define_global_null_ptr_array("pcc_win_fault_signals", 23)


@c_abi_export("pcc_win_console_handler")
def console_handler(event: i64) -> i64:
    index: i64 = -1
    number: i64 = 0
    if event == 0:
        index = 0
        number = 2
    elif event == 1:
        index = 2
        number = 21
    elif event == 2 or event == 5 or event == 6:
        index = 1
        number = 15
    if index < 0:
        return 0
    bits: i64 = atomic_load_i64(global_addr("pcc_win_console_signals"), index * 8, "acquire")
    if bits == 0:
        return 0
    if bits != 1:
        call_void_i32(int_to_ptr(bits), number)
    return 1


@c_abi_export("pcc_windows_signal_ensure_handler")
def ensure_handler() -> i64:
    state = global_addr("pcc_win_console_initialized")
    while True:
        value: i64 = atomic_load_i32(state, 0, "acquire")
        if value == 2:
            return 0
        if value == 0 and atomic_cas_i32(state, 0, 0, 1, "acq_rel", "acquire") == 0:
            ok: i64 = SetConsoleCtrlHandler(function_addr("pcc_win_console_handler"), 1)
            atomic_store_i32(state, 0, 2 if ok else 0, "release")
            if ok:
                return 0
            return -1
    return -1


@c_abi_export("alarm")
def alarm(seconds: i64) -> i64:
    # Windows has no SIGALRM; signal.alarm raises before calling this.
    set_errno(38)
    return 0


@c_abi_export("sigemptyset")
def sigemptyset(mask: c_ptr) -> i64:
    if ptr_is_null(mask):
        set_errno(22)
        return -1
    memset(mask, 0, 128)
    return 0


@c_abi_export("sigaction")
def sigaction(number: i64, action: c_ptr, old_action: c_ptr) -> i64:
    index: i64 = 0 if number == 2 else 1 if number == 15 else 2 if number == 21 else -1
    if index < 0:
        set_errno(38)
        return -1
    handlers = global_addr("pcc_win_console_signals")
    previous: i64 = atomic_load_i64(handlers, index * 8, "acquire")
    if not ptr_is_null(action):
        if load_i32(action, 136) != 0:
            set_errno(38)
            return -1
        offset: i64 = 8
        while offset < 136:
            if load_i64(action, offset) != 0:
                set_errno(38)
                return -1
            offset = offset + 8
        if ensure_handler() != 0:
            set_errno(22)
            return -1
        previous = atomic_rmw_i64("xchg", handlers, index * 8, ptr_to_int(load_ptr(action, 0)), "acq_rel")
    if not ptr_is_null(old_action):
        memset(old_action, 0, 152)
        store_ptr(old_action, 0, int_to_ptr(previous))
    return 0


@c_abi_export("pcc_win_signal_exchange")
def exchange_handler(number: i64, handler: i64) -> i64:
    """Install a handler and return the one before it; -1 without such a signal."""
    index: i64 = 0 if number == 2 else 1 if number == 15 else 2 if number == 21 else -1
    if index >= 0:
        if ensure_handler() != 0:
            return -1
        return atomic_rmw_i64("xchg", global_addr("pcc_win_console_signals"), index * 8, handler, "acq_rel")
    if number == 6:  # SIGABRT_COMPAT
        number = 22
    if number == 4 or number == 8 or number == 11 or number == 22:
        return atomic_rmw_i64("xchg", global_addr("pcc_win_fault_signals"), number * 8, handler, "acq_rel")
    return -1


@c_abi_typed_export("signal", "ptr", ("i32", "ptr"))
def signal_c(number: i64, handler: c_ptr) -> c_ptr:
    previous: i64 = exchange_handler(number, ptr_to_int(handler))
    if previous == -1:
        set_errno(22)
    return int_to_ptr(previous)


@c_abi_export("pcc_win_signal_deliver")
def deliver(number: i64) -> i64:
    """Run the handler of a signal, which goes back to the default as in the C
    library. 1 when it ran or the signal is ignored, else 0 or -1."""
    handler: i64 = exchange_handler(number, 0)
    if handler == 1:
        exchange_handler(number, 1)
    elif handler != 0 and handler != -1:
        call_void_i32(int_to_ptr(handler), number)
        return 1
    return handler


@c_abi_typed_export("raise", "i32", ("i32",))
def raise_c(number: i64) -> i64:
    result: i64 = deliver(number)
    if result == -1:
        set_errno(22)
        return -1
    if result == 0:
        process_exit(3)
    return 0


@c_abi_export("pcc_win_signal_fault")
def fault(code: i64) -> i64:
    """1 when the program has a handler for a fault that nothing handled."""
    code = code & 4294967295
    number: i64 = 0
    if code == 3221225477:  # an access violation
        number = 11
    elif code == 3221225501 or code == 3221225622:  # an illegal or privileged instruction
        number = 4
    elif code >= 3221225613 and code <= 3221225619:  # floating point
        number = 8
    if number == 0:
        return 0
    return deliver(number)


@c_abi_export("abort")
def abort_c() -> None:
    deliver(22)
    while True:
        # The status of a fail-fast, with which the C library ends a program.
        TerminateProcess(GetCurrentProcess(), -1073740791)
