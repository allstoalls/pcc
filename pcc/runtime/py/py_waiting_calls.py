"""System calls that may wait, made in a blocking region.

Another thread may run, and a collector does not wait for the caller, until
the call is over. The addresses must be those of memory that stays where it is.
"""
__pcc_runtime_port__ = True
from pcc.extern import c_abi_export, c_int64, c_ptr, c_void, extern
from pcc.unsafe import frame_address

pcc_thread_blocking_enter = extern("pcc_thread_blocking_enter", (c_ptr,), c_int64)
pcc_thread_blocking_leave = extern("pcc_thread_blocking_leave", (c_int64,), c_void)
pcc_platform_read = extern("pcc_platform_read", (c_int64, c_ptr, c_int64), c_int64)
pcc_platform_write = extern("pcc_platform_write", (c_int64, c_ptr, c_int64), c_int64)
pcc_platform_pwrite = extern("pcc_platform_pwrite", (c_int64, c_ptr, c_int64, c_int64), c_int64)
pcc_platform_waitpid = extern("pcc_platform_waitpid", (c_int64, c_ptr, c_int64), c_int64)
pcc_platform_sleep_ns = extern("pcc_platform_sleep_ns", (c_int64,), c_int64)
pcc_platform_sleep_interruptible_ns = extern("pcc_platform_sleep_interruptible_ns", (c_int64,), c_int64)
pcc_platform_poll_fd = extern("pcc_platform_poll_fd", (c_int64, c_int64, c_int64), c_int64)
pcc_platform_poll_readable_pair = extern("pcc_platform_poll_readable_pair", (c_int64, c_int64, c_int64), c_int64)


@c_abi_export("pcc_waiting_read")
def pcc_waiting_read(fd: int, data, size: int) -> int:
    entered: int = pcc_thread_blocking_enter(frame_address())
    result: int = pcc_platform_read(fd, data, size)
    pcc_thread_blocking_leave(entered)
    return result


@c_abi_export("pcc_waiting_write")
def pcc_waiting_write(fd: int, data, size: int) -> int:
    entered: int = pcc_thread_blocking_enter(frame_address())
    result: int = pcc_platform_write(fd, data, size)
    pcc_thread_blocking_leave(entered)
    return result


@c_abi_export("pcc_waiting_pwrite")
def pcc_waiting_pwrite(fd: int, data, size: int, offset: int) -> int:
    entered: int = pcc_thread_blocking_enter(frame_address())
    result: int = pcc_platform_pwrite(fd, data, size, offset)
    pcc_thread_blocking_leave(entered)
    return result


@c_abi_export("pcc_waiting_waitpid")
def pcc_waiting_waitpid(process: int, status, options: int) -> int:
    entered: int = pcc_thread_blocking_enter(frame_address())
    result: int = pcc_platform_waitpid(process, status, options)
    pcc_thread_blocking_leave(entered)
    return result


@c_abi_export("pcc_waiting_sleep_ns")
def pcc_waiting_sleep_ns(duration: int) -> int:
    entered: int = pcc_thread_blocking_enter(frame_address())
    result: int = pcc_platform_sleep_ns(duration)
    pcc_thread_blocking_leave(entered)
    return result


@c_abi_export("pcc_waiting_sleep_interruptible_ns")
def pcc_waiting_sleep_interruptible_ns(duration: int) -> int:
    entered: int = pcc_thread_blocking_enter(frame_address())
    result: int = pcc_platform_sleep_interruptible_ns(duration)
    pcc_thread_blocking_leave(entered)
    return result


@c_abi_export("pcc_waiting_poll_fd")
def pcc_waiting_poll_fd(fd: int, events: int, wait_ms: int) -> int:
    entered: int = pcc_thread_blocking_enter(frame_address())
    result: int = pcc_platform_poll_fd(fd, events, wait_ms)
    pcc_thread_blocking_leave(entered)
    return result


@c_abi_export("pcc_waiting_poll_readable_pair")
def pcc_waiting_poll_readable_pair(first: int, second: int, wait_ms: int) -> int:
    entered: int = pcc_thread_blocking_enter(frame_address())
    result: int = pcc_platform_poll_readable_pair(first, second, wait_ms)
    pcc_thread_blocking_leave(entered)
    return result
